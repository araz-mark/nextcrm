"""Tenant management routes.

Thin by design: every endpoint is superadmin-only, guards live here, and
business rules live in the service. Typed domain exceptions bubble up to the
handlers registered by the API gateway.
"""

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status

from backend.libs.auth.permissions import require_superadmin
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.tenant import (
    SubscriptionPlan,
    SubscriptionType,
    TenantStatus,
)
from backend.services.tenants.src.api.schemas import (
    CreateTenantRequest,
    CreateTenantResponse,
    ListTenantsResponse,
    TenantResponse,
    UpdateTenantRequest,
)
from backend.services.tenants.src.services.tenant_service import get_tenant_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/tenants", tags=["Tenants"], redirect_slashes=False)


@router.get("", response_model=ListTenantsResponse, summary="List tenants")
async def list_tenants(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=100, description="Match name or email"),
    subscription_type: Optional[SubscriptionType] = Query(None),
    subscription_plan: Optional[SubscriptionPlan] = Query(None),
    status: Optional[TenantStatus] = Query(None),
    _: Dict[str, Any] = Depends(require_superadmin),
) -> ListTenantsResponse:
    """Return a page of customer tenants."""
    result = await get_tenant_service().list_tenants(
        page=page,
        page_size=page_size,
        search=search,
        subscription_type=subscription_type,
        subscription_plan=subscription_plan,
        status=status,
    )
    return ListTenantsResponse(**result)


@router.post(
    "",
    response_model=CreateTenantResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create tenant with its admin account",
)
async def create_tenant(
    payload: CreateTenantRequest,
    _: Dict[str, Any] = Depends(require_superadmin),
) -> CreateTenantResponse:
    """Create a tenant and provision its first admin with the chosen password."""
    created = await get_tenant_service().create_tenant(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        industry=payload.industry,
        subscription_type=payload.subscription_type,
        subscription_plan=payload.subscription_plan,
        subscription_started_at=payload.subscription_started_at,
        subscription_expires_at=payload.subscription_expires_at,
        admin_email=payload.admin_email,
        admin_name=payload.admin_name,
        admin_password=payload.admin_password,
    )
    return CreateTenantResponse(**created)


@router.get("/{tenant_id}", response_model=TenantResponse, summary="Get one tenant")
async def get_tenant(
    tenant_id: UUID,
    _: Dict[str, Any] = Depends(require_superadmin),
) -> TenantResponse:
    """Return a single tenant by id."""
    return TenantResponse(**await get_tenant_service().get_tenant(str(tenant_id)))


@router.patch("/{tenant_id}", response_model=TenantResponse, summary="Update tenant")
async def update_tenant(
    tenant_id: UUID,
    payload: UpdateTenantRequest,
    _: Dict[str, Any] = Depends(require_superadmin),
) -> TenantResponse:
    """Change a tenant's details, subscription plan or status."""
    updated = await get_tenant_service().update_tenant(
        str(tenant_id),
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        industry=payload.industry,
        subscription_type=payload.subscription_type,
        subscription_plan=payload.subscription_plan,
        status=payload.status,
        subscription_expires_at=payload.subscription_expires_at,
    )
    return TenantResponse(**updated)
