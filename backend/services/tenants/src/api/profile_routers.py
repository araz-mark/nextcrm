"""Tenant company profile routes.

Scoped to the caller's tenant: reads are open to any authenticated member so
invoices and proposals can render the company identity anywhere in the CRM;
writes are restricted to tenant admins. The platform superadmin has no tenant
and is rejected.
"""

from typing import Any, Dict

from fastapi import APIRouter, Depends, File, UploadFile

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.tenants.src.api.schemas import (
    CompanyProfileResponse,
    UpdateCompanyProfileRequest,
)
from backend.services.tenants.src.services.tenant_profile_service import (
    get_tenant_profile_service,
)

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/v1/tenants/me/profile",
    tags=["Tenant profile"],
    redirect_slashes=False,
)

_PROFILE_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Company profiles belong to a tenant; the superadmin has none."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Company profile is scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=CompanyProfileResponse, summary="Get company profile")
async def get_company_profile(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> CompanyProfileResponse:
    """Return the caller's tenant company profile."""
    profile = await get_tenant_profile_service().get_company_profile(
        _tenant_id(current_user)
    )
    return CompanyProfileResponse(**profile)


@router.patch("", response_model=CompanyProfileResponse, summary="Update company profile")
async def update_company_profile(
    payload: UpdateCompanyProfileRequest,
    current_user: Dict[str, Any] = Depends(_PROFILE_ADMINS),
) -> CompanyProfileResponse:
    """Update the company details printed on invoices and proposals."""
    updated = await get_tenant_profile_service().update_company_profile(
        _tenant_id(current_user),
        payload.model_dump(exclude_unset=True),
    )
    return CompanyProfileResponse(**updated)


@router.post("/logo", response_model=CompanyProfileResponse, summary="Upload company logo")
async def upload_company_logo(
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(_PROFILE_ADMINS),
) -> CompanyProfileResponse:
    """Upload a logo image to storage and save it on the company profile."""
    data = await file.read()
    updated = await get_tenant_profile_service().upload_company_logo(
        _tenant_id(current_user),
        filename=file.filename,
        content_type=file.content_type,
        data=data,
    )
    return CompanyProfileResponse(**updated)
