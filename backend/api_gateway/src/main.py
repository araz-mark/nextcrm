import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Receive, Scope, Send

# Add project root to path so Python can find 'backend' as a module
# This file is at: backend/api_gateway/src/main.py
# Project root is three levels up
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from backend.libs.common.config import get_config
from backend.libs.common.logging import setup_logging, get_logger
from backend.libs.common.exceptions import (
    HUPlatformException,
    AuthenticationException,
    AuthorizationException,
    ErrorCode,
    InfrastructureException,
)
from backend.libs.db.connection import initialize_database, cleanup_database
from backend.libs.security import (
    SecurityHeadersMiddleware,
    RateLimitMiddleware,
    CSRFProtectionMiddleware,
    RequestLimitsMiddleware
)

# Initialize logging
setup_logging("api_gateway")
logger = get_logger(__name__)


_HEALTHCHECK_PATHS = frozenset({"/", "/health", "/health/"})
_RAILWAY_PROBE_HOST = "healthcheck.railway.app"


class TrustedHostMiddlewareAllowHealth(TrustedHostMiddleware):
    """TrustedHost that never blocks liveness probes on ``/health``.

    Railway sends ``Host: healthcheck.railway.app``, which is missing from
    local ``.env.development`` allow-lists and otherwise returns 400.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") in _HEALTHCHECK_PATHS:
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


def _trusted_hosts_with_railway_probe(base_hosts: list[str]) -> list[str]:
    """
    Ensure the Host headers Railway sends are allowed.

    Health probes arrive with Host ``healthcheck.railway.app`` and generated
    domains use ``*.up.railway.app``; without this TrustedHostMiddleware
    answers 400 Invalid host header and the deploy looks unhealthy.
    """
    hosts = [str(h).strip() for h in base_hosts if str(h).strip()]
    seen = {h.lower() for h in hosts}

    def _add(host: str, source: str) -> None:
        value = host.strip()
        if not value or value.lower() in seen:
            return
        hosts.append(value)
        seen.add(value.lower())
        logger.info("Trusted hosts: added %s from %s", value, source)

    _add(_RAILWAY_PROBE_HOST, "railway healthcheck")
    if os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"):
        _add("*.up.railway.app", "railway generated domain")
        public_domain = (os.getenv("RAILWAY_PUBLIC_DOMAIN") or "").strip()
        if public_domain:
            hostname = urlparse(
                public_domain if "://" in public_domain else f"https://{public_domain}"
            ).hostname
            _add(hostname or public_domain.split(":")[0], "RAILWAY_PUBLIC_DOMAIN")
    return hosts


async def _request_trace_middleware(request: Request, call_next):
    """
    Outermost middleware — logs every inbound HTTP request before any other
    middleware or route handler runs, so 4xx/5xx responses can be traced back
    to the exact request that produced them.
    """
    logger.info(
        "GATEWAY_INBOUND method=%s path=%s query=%s origin=%s user_agent=%s cf_ip=%s",
        request.method,
        request.url.path,
        str(request.url.query) or "-",
        request.headers.get("origin", "-"),
        (request.headers.get("user-agent") or "-")[:120],
        request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for") or request.client.host if request.client else "-",
    )
    response = await call_next(request)
    logger.info(
        "GATEWAY_OUTBOUND method=%s path=%s status=%s",
        request.method,
        request.url.path,
        response.status_code,
    )
    return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    logger.info("[START] Starting API Gateway...")
    
    try:
        await initialize_database()
        logger.info("[OK] Database connection initialized")
    except Exception as e:
        # Do not block Cloud Run startup — bind :8080 and surface DB status via /health.
        logger.error(
            "[ERROR] Database init failed (gateway will start; /health reports unhealthy): %s",
            e,
        )

    yield

    logger.info("[END] Shutting down API Gateway...")
    try:
        from backend.libs.cache import store as cache_store

        await cache_store.close()
    except Exception as e:
        logger.warning("[WARN] Cache shutdown failed: %s", e)
    try:
        await cleanup_database(wait_for_connections=True, timeout=30.0)
        logger.info("[OK] Cleanup completed")
    except Exception as e:
        logger.error(f"[ERROR] Error during cleanup: {e}")


# Get configuration
config = get_config()

# Create FastAPI app
# Note: redirect_slashes=False prevents automatic redirects that break CORS
# Interactive docs are development-only: in production they would hand every
# visitor a complete map of the API surface.
_docs_enabled = config.is_development()
app = FastAPI(
    title="Next CRM API",
    description="API for the CRM (tenants, users, auth)",
    version="1.0.1",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
    lifespan=lifespan,
    redirect_slashes=False  # Disable automatic trailing slash redirects to prevent CORS issues
)

# Log CORS configuration for debugging
logger.info(f"CORS Origins: {config.security.cors_origins}")
logger.info(f"CORS Methods: {config.security.cors_allow_methods}")
logger.info(f"CORS Credentials: {config.security.cors_allow_credentials}")
logger.info(f"Trusted hosts (Host header): {config.security.trusted_hosts}")

# ===========================================
# SECURITY MIDDLEWARE (Order matters!)
# ===========================================
# Starlette wraps middleware so the LAST one added runs FIRST (outermost).
# Inbound order, outermost to innermost:
#   request trace -> CORS -> security headers -> error envelope ->
#   CSRF -> rate limit -> request limits -> trusted host -> app
#
# CORSMiddleware must wrap every middleware that can answer on its own (rate
# limit 429, request limits 413/414/431, trusted host 400, CSRF 403). A
# rejection rendered outside CORS carries no Access-Control-Allow-Origin, and
# the browser then reports "blocked by CORS policy" instead of the real 4xx.

# 1. Trusted Host — validate Host header (SECURITY_TRUSTED_HOSTS; see env.template)
# Also auto-allow the hostnames Railway uses for health probes and domains.
_allowed_hosts = _trusted_hosts_with_railway_probe(list(config.security.trusted_hosts))
logger.info("Trusted hosts (effective): %s", _allowed_hosts)
app.add_middleware(
    TrustedHostMiddlewareAllowHealth,
    allowed_hosts=_allowed_hosts,
)

# 2. Request Limits - Prevent DoS attacks by limiting request size
app.add_middleware(RequestLimitsMiddleware)

# 3. Rate Limiting - Protect against brute force and API abuse
# Stricter limits for the credential endpoints; every other route uses the
# global limit from SecurityConfig. Development triples the allowance.
_dev = config.is_development()
_login_limit = config.security.auth_login_limit * (3 if _dev else 1)
_refresh_limit = config.security.auth_refresh_limit * (2 if _dev else 1)

auth_limits = {
    "/api/v1/auth/login": (_login_limit, 60),
    "/api/v1/auth/change-password": (_login_limit, 60),
    "/api/v1/auth/refresh": (_refresh_limit, 60),
    # Token guessing and verification-mail bombing get the strict allowance.
    "/api/v1/auth/verify-email": (_login_limit, 60),
    "/api/v1/auth/resend-verification": (5, 60),
}

app.add_middleware(
    RateLimitMiddleware,
    strict_paths=auth_limits
)

# 4. CSRF Protection - Protect against cross-site request forgery
# Note: For JWT-based auth, CSRF is less critical but still recommended
app.add_middleware(CSRFProtectionMiddleware, enable_csrf=config.security.enable_csrf)

# 5. Error envelope - a crash must answer INSIDE the CORS layer. Middleware
# added later wraps earlier ones, so this sits under CORSMiddleware deliberately;
# it is registered after the security middlewares above so a crash in any of
# them is also converted into the JSON envelope. An unhandled exception that
# escapes to ServerErrorMiddleware comes back with no Access-Control-Allow-Origin,
# and the browser then reports a CORS failure, hiding the real 500.
async def _error_envelope_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:  # noqa: BLE001 - last-resort guard, logged below
        logger.error(
            "Unhandled error on %s %s: %s",
            request.method,
            request.url.path,
            exc,
            exc_info=True,
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error",
                "error_code": "1000",
                "message": "An unexpected error occurred",
            },
        )


app.middleware("http")(_error_envelope_middleware)

# 6. Security Headers - Add security headers to all responses
app.add_middleware(SecurityHeadersMiddleware)

# 7. CORS - Configure cross-origin resource sharing
# Registered after the middlewares that can short-circuit a request so every
# response — including 429/413/431/400 rejections and crash envelopes — is
# decorated with Access-Control-Allow-Origin before it leaves the app.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.security.cors_origins,
    allow_credentials=config.security.cors_allow_credentials,
    allow_methods=config.security.cors_allow_methods,
    allow_headers=config.security.cors_allow_headers,
)

# 8. Request Trace — MUST be added last so it wraps all other middleware
# and therefore executes first on every inbound request.
app.middleware("http")(_request_trace_middleware)


@app.exception_handler(HUPlatformException)
async def platform_exception_handler(request: Request, exc: HUPlatformException):
    """Handle platform-specific exceptions."""
    logger.error(f"Platform exception: {exc.message}", extra=exc.to_dict())
    
    # Return appropriate status code based on exception type
    status_code = 400  # Default
    
    # Authentication exceptions should return 401
    if isinstance(exc, AuthenticationException):
        status_code = 401
    # Authorization exceptions should return 403
    elif isinstance(exc, AuthorizationException):
        status_code = 403
    # Database/config failures are server-side, not the caller's fault
    elif isinstance(exc, InfrastructureException):
        status_code = 500

    # Business outcomes override the type-based default so the client can react
    if exc.error_code == ErrorCode.RESOURCE_NOT_FOUND:
        status_code = 404
    elif exc.error_code == ErrorCode.RESOURCE_ALREADY_EXISTS:
        status_code = 409

    # An exception may carry its own status and headers.
    if getattr(exc, "http_status", None):
        status_code = exc.http_status
    
    response = JSONResponse(
        status_code=status_code,
        content=exc.to_dict(),
        headers=getattr(exc, "headers", None) or None,
    )
    
    # CORS middleware should handle this, but ensure headers are set
    # The CORS middleware will add headers automatically
    return response


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle general exceptions."""
    logger.error(f"Unexpected error: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "error_code": "1000",
            "message": "An unexpected error occurred"
        }
    )


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "SIAL CRM API",
        "version": "1.0.1",
        "status": "healthy"
    }


@app.get("/api/v1/pool-stats")
async def pool_statistics():
    """Get database connection pool statistics for monitoring."""
    try:
        from backend.libs.db.connection import get_pool_statistics
        stats = await get_pool_statistics()
        return {
            "status": "success",
            "pool": stats
        }
    except Exception as e:
        logger.error(f"Failed to get pool statistics: {e}")
        return {
            "status": "error",
            "error": str(e)
        }


@app.get("/api/v1/status")
async def api_status():
    """API status endpoint."""
    return {
        "api_version": "v1",
        "status": "operational",
        "services": {
            "tenants": "operational",
            "tenant_profile": "operational",
            "users": "operational",
            "stages": "operational",
            "sources": "operational",
            "tags": "operational",
            "catalog": "operational",
            "leads": "operational",
            "invoices": "operational",
            "accounting": "operational",
            "analytics": "operational",
            "integrations": "operational",
            "inbox": "operational",
        }
    }


# ===========================================
# ROUTER REGISTRATION
# ===========================================
# The gateway re-exports each service router so the routes run in-process
# (one deployable, no premature microservices).
#
# Legacy Hajj & Umrah / solar-CRM routers (analytics, branches, channels,
# chatbot_proxy, chatbot_testing, contacts, documents, facebook_leads, inbox,
# notes, platform, products, realtime, settings, whatsapp, whatsapp_proxy) were
# moved to backend/_archive/legacy_hajj_umrah_solar/ and are no longer imported.

from backend.api_gateway.src.routes.health import router as health_router
from backend.api_gateway.src.routes.auth import router as auth_router
from backend.api_gateway.src.routes.users import router as users_router
from backend.api_gateway.src.routes.tenants import router as tenants_router
from backend.api_gateway.src.routes.tenant_profile import router as tenant_profile_router
from backend.api_gateway.src.routes.stages import router as stages_router
from backend.api_gateway.src.routes.sources import router as sources_router
from backend.api_gateway.src.routes.tags import router as tags_router
from backend.api_gateway.src.routes.catalog import router as catalog_router
from backend.api_gateway.src.routes.leads import router as leads_router
from backend.api_gateway.src.routes.invoices import router as invoices_router
from backend.api_gateway.src.routes.accounting import router as accounting_router
from backend.api_gateway.src.routes.analytics import router as analytics_router
from backend.api_gateway.src.routes.integrations import (
    facebook_router,
    router as integrations_router,
    webhooks_router,
)
from backend.api_gateway.src.routes.inbox import router as inbox_router

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(tenants_router)
app.include_router(tenant_profile_router)
app.include_router(stages_router)
app.include_router(sources_router)
app.include_router(tags_router)
app.include_router(catalog_router)
app.include_router(leads_router)
app.include_router(invoices_router)
app.include_router(accounting_router)
app.include_router(analytics_router)
app.include_router(integrations_router)
app.include_router(facebook_router)
app.include_router(webhooks_router)
app.include_router(inbox_router)

logger.info(
    "Mounted routers: health, auth, users, tenants, tenant_profile, stages, "
    "sources, tags, catalog, leads, invoices, accounting, analytics, integrations, webhooks, inbox"
)


# ===========================================
# MEDIA FILES SERVING (Development Only)
# ===========================================
# Mount media files for local development
# In production, files should be served via CDN or external storage
if config.media.serve_files and config.media.storage_backend == "local":
    media_root_path = Path(config.media.media_root)
    
    # Resolve absolute path
    if not media_root_path.is_absolute():
        # If relative path, resolve from project root
        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../'))
        media_root_path = Path(project_root) / media_root_path
    
    # Ensure media directory exists
    media_root_path.mkdir(parents=True, exist_ok=True)
    
    # Mount static files
    try:
        app.mount(
            config.media.media_url,
            StaticFiles(directory=str(media_root_path)),
            name="media"
        )
        logger.info(f"[OK] Media files mounted at {config.media.media_url} from {media_root_path}")
    except Exception as e:
        logger.warning(f"[WARN] Failed to mount media files: {e}")
        logger.warning("[WARN] Media files will not be served via API Gateway")
else:
    if config.media.storage_backend != "local":
        logger.info(f"[INFO] Media storage backend is '{config.media.storage_backend}' - files will be served via external storage")
    else:
        logger.info("[INFO] Media file serving is disabled - files should be served via CDN or external storage")


if __name__ == "__main__":
    import uvicorn
    
    # Get configuration
    config = get_config()
    
    # Run the server
    uvicorn.run(
        "main:app",
        host=config.microservice.service_host,
        port=config.microservice.service_port,
        reload=config.is_development(),
        log_level=config.observability.log_level.lower()
    )
