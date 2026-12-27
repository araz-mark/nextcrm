"""Facebook Lead Ads integration admin routes.

Tenant admins only: configuration summary, page access token save/verify and
activation switch. Business rules (encryption, auto-provisioned webhook
token, Graph API checks) live in the service.
"""

from typing import Any, Dict

from fastapi import APIRouter, Depends

from backend.libs.auth.permissions import UserRole, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.integrations.src.api.schemas import (
    FacebookConfigResponse,
    UpdateFacebookConfigRequest,
)
from backend.services.integrations.src.services.facebook_leads_service import (
    get_facebook_service,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/v1/integrations/facebook",
    tags=["Integrations"],
    redirect_slashes=False,
)

_FACEBOOK_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Integrations belong to a tenant; the platform superadmin has no workspace."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Integrations are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get(
    "",
    response_model=FacebookConfigResponse,
    summary="Get Facebook Lead Ads integration settings",
)
async def get_facebook_config(
    current_user: Dict[str, Any] = Depends(_FACEBOOK_ADMINS),
) -> FacebookConfigResponse:
    """Return the tenant's Facebook summary (masked token + webhook URL)."""
    data = await get_facebook_service().get_config_summary(
        tenant_id=_tenant_id(current_user)
    )
    return FacebookConfigResponse(**data)


@router.put(
    "",
    response_model=FacebookConfigResponse,
    summary="Save Facebook Lead Ads credentials",
)
async def update_facebook_config(
    payload: UpdateFacebookConfigRequest,
    current_user: Dict[str, Any] = Depends(_FACEBOOK_ADMINS),
) -> FacebookConfigResponse:
    """Save the page access token, page id and/or activation flag."""
    updates = payload.model_dump(exclude_unset=True)
    data = await get_facebook_service().update_config(
        tenant_id=_tenant_id(current_user), updates=updates
    )
    return FacebookConfigResponse(**data)


@router.post(
    "/verify",
    response_model=FacebookConfigResponse,
    summary="Verify the stored Facebook page access token",
)
async def verify_facebook_config(
    current_user: Dict[str, Any] = Depends(_FACEBOOK_ADMINS),
) -> FacebookConfigResponse:
    """Check the saved page access token against Graph API."""
    data = await get_facebook_service().verify_access_token(
        tenant_id=_tenant_id(current_user)
    )
    return FacebookConfigResponse(**data)
