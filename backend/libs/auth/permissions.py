"""Authentication and authorisation dependencies.

Multi-tenant model: a token identifies one staff user and every guard reads
that user's role (and tenant) straight from the row. Only the platform owner
(``superadmin``) has no tenant; every other role carries ``tenant_id``.
``require_role`` remains the authorisation surface, and tenant scoping is done
against the returned ``tenant_id``.
"""

from typing import Any, Callable, Dict, Optional

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.libs.auth.jwt_handler import decode_token
from backend.libs.auth.tenant_access import ensure_tenant_access
from backend.libs.common.exceptions import (
    AuthenticationException,
    AuthorizationException,
    ErrorCode,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.user import UserRole, UserStatus
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

__all__ = [
    "UserRole",
    "UserStatus",
    "get_current_user",
    "require_role",
    "require_admin",
    "require_superadmin",
]

security = HTTPBearer()

_USER_COLUMNS = (
    "u.id, u.tenant_id, u.email, u.name, u.role, u.status, u.token_version, "
    "t.status AS tenant_status, t.subscription_expires_at"
)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Dict[str, Any]:
    """Resolve the caller from the bearer token and load their account row.

    Every guarded request re-checks the account status, the token revocation
    counter and the tenant subscription, so deactivation, logout, password
    change or an expired plan take effect on the very next API call — an open
    browser tab cannot outlive them.
    """
    payload = decode_token(credentials.credentials)
    if payload.get("type") != "access":
        raise AuthenticationException("A refresh token cannot be used to authenticate")

    user_id = str(payload.get("user_id") or "").strip()
    if not user_id:
        raise AuthenticationException("Token is missing the user id")

    async def _fetch_user() -> Optional[Dict[str, Any]]:
        async with get_db_connection(autocommit=True) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    f"SELECT {_USER_COLUMNS} FROM users u "
                    "LEFT JOIN tenants t ON t.id = u.tenant_id WHERE u.id = %s",
                    (user_id,),
                )
                return await cur.fetchone()

    row = await with_connection_retry(_fetch_user)

    if not row:
        raise AuthenticationException("Account no longer exists")
    if str(row["status"]) != UserStatus.ACTIVE.value:
        raise AuthenticationException("Account is deactivated")
    if int(payload.get("ver") or 0) != int(row["token_version"]):
        raise AuthenticationException("Session is no longer valid. Please sign in again.")

    tenant_id = row["tenant_id"]
    if tenant_id is not None:
        ensure_tenant_access(
            {
                "status": row["tenant_status"],
                "subscription_expires_at": row["subscription_expires_at"],
            }
        )
    return {
        "user_id": str(row["id"]),
        "tenant_id": str(tenant_id) if tenant_id is not None else None,
        "email": row["email"],
        "name": row["name"],
        "role": str(row["role"]),
        "status": str(row["status"]),
    }


def require_role(*allowed_roles: UserRole) -> Callable[..., Any]:
    """Build a dependency that admits only the given roles.

    Usage::

        AdminOnly = require_role(UserRole.ADMIN)
        @router.post("", dependencies=[Depends(AdminOnly)])
    """
    allowed = {r.value if isinstance(r, UserRole) else str(r) for r in allowed_roles}

    async def _guard(
        current_user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        if current_user["role"] not in allowed:
            logger.warning(
                "Role denied: user=%s role=%s required=%s",
                current_user["user_id"],
                current_user["role"],
                sorted(allowed),
            )
            raise AuthorizationException(
                "You do not have permission to perform this action",
                error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
            )
        return current_user

    return _guard


# The platform owner can act on any tenant; tenant admins manage their own.
require_admin = require_role(UserRole.SUPERADMIN, UserRole.ADMIN)
require_superadmin = require_role(UserRole.SUPERADMIN)
