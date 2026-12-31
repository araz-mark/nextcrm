"""Lead routes.

Thin by design: reads and writes (create/update) are open to any authenticated
member of a tenant; deleting a lead is restricted to tenant admins. Every
validation and persistence rule lives in ``LeadService``.
"""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.leads.src.api.schemas import (
    CreateLeadRequest,
    DeleteLeadResponse,
    LeadDashboardResponse,
    LeadFormOptionsResponse,
    LeadPriorityLiteral,
    LeadResponse,
    LeadStatusLiteral,
    ListLeadAssigneesResponse,
    ListLeadEventsResponse,
    ListLeadsResponse,
    UpdateLeadRequest,
)
from backend.services.leads.src.services.dashboard_service import (
    get_lead_dashboard_service,
)
from backend.services.leads.src.services.lead_service import get_lead_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/leads", tags=["Leads"], redirect_slashes=False)

_LEAD_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Leads belong to a tenant; the platform superadmin has no lead list."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Leads are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=ListLeadsResponse, summary="List tenant leads")
async def list_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(
        None, max_length=200, description="Match name, email, phone or city"
    ),
    stage_id: Optional[UUID] = Query(None),
    source_id: Optional[UUID] = Query(None),
    tag_id: Optional[UUID] = Query(None),
    assignee_id: Optional[UUID] = Query(
        None, description="Match leads owned by or following this user"
    ),
    priority: Optional[LeadPriorityLiteral] = Query(None),
    active_status: Optional[LeadStatusLiteral] = Query(None),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListLeadsResponse:
    """Return a newest-first page of the caller's tenant leads."""
    result = await get_lead_service().list_leads(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        q=q,
        stage_id=str(stage_id) if stage_id else None,
        source_id=str(source_id) if source_id else None,
        tag_id=str(tag_id) if tag_id else None,
        assignee_id=str(assignee_id) if assignee_id else None,
        priority=priority,
        active_status=active_status,
    )
    return ListLeadsResponse(**result)


@router.get(
    "/form-options",
    response_model=LeadFormOptionsResponse,
    summary="List lead form dropdown options",
)
async def get_lead_form_options(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LeadFormOptionsResponse:
    """Tenant stages, sources, tags, active users and catalog items/variants."""
    result = await get_lead_service().get_form_options(
        tenant_id=_tenant_id(current_user)
    )
    return LeadFormOptionsResponse(**result)


@router.get(
    "/assignees",
    response_model=ListLeadAssigneesResponse,
    summary="List lead assignees",
)
async def list_lead_assignees(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListLeadAssigneesResponse:
    """Active tenant members who can own a lead (available to every member)."""
    items = await get_lead_service().list_assignees(tenant_id=_tenant_id(current_user))
    return ListLeadAssigneesResponse(items=items)


@router.get(
    "/dashboard",
    response_model=LeadDashboardResponse,
    summary="Lead dashboard metrics",
)
async def get_lead_dashboard(
    start_at: Optional[datetime] = Query(
        None, alias="from", description="Window start (ISO 8601); defaults to month start"
    ),
    end_at: Optional[datetime] = Query(
        None, alias="to", description="Window end (ISO 8601); defaults to now"
    ),
    tz_offset_minutes: int = Query(
        0,
        ge=-840,
        le=840,
        description="Client UTC offset in minutes used to align trend buckets",
    ),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LeadDashboardResponse:
    """KPI cards, trend series and open-lead funnel for the caller's tenant.

    Available to every authenticated tenant member, not just admins.
    """
    result = await get_lead_dashboard_service().get_dashboard(
        tenant_id=_tenant_id(current_user),
        start_at=start_at,
        end_at=end_at,
        tz_offset_minutes=tz_offset_minutes,
    )
    return LeadDashboardResponse(**result)


@router.post(
    "",
    response_model=LeadResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a lead",
)
async def create_lead(
    payload: CreateLeadRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LeadResponse:
    """Create a lead; stage defaults to the tenant's New stage."""
    created = await get_lead_service().create_lead(
        tenant_id=_tenant_id(current_user),
        created_by=current_user["user_id"],
        actor_id=current_user["user_id"],
        event_source="crm",
        payload=payload.model_dump(exclude_none=True),
    )
    return LeadResponse(**created)


@router.get("/{lead_id}", response_model=LeadResponse, summary="Get a lead")
async def get_lead(
    lead_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LeadResponse:
    """Return a single lead by id within the caller's tenant."""
    lead = await get_lead_service().get_lead(
        str(lead_id), tenant_id=_tenant_id(current_user)
    )
    return LeadResponse(**lead)


@router.patch("/{lead_id}", response_model=LeadResponse, summary="Update a lead")
async def update_lead(
    lead_id: UUID,
    payload: UpdateLeadRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LeadResponse:
    """Patch a lead; explicit nulls clear nullable fields."""
    updated = await get_lead_service().update_lead(
        str(lead_id),
        tenant_id=_tenant_id(current_user),
        actor_id=current_user["user_id"],
        event_source="crm",
        payload=payload.model_dump(exclude_unset=True),
    )
    return LeadResponse(**updated)


@router.delete(
    "/{lead_id}",
    response_model=DeleteLeadResponse,
    summary="Delete a lead",
)
async def delete_lead(
    lead_id: UUID,
    current_user: Dict[str, Any] = Depends(_LEAD_ADMINS),
) -> DeleteLeadResponse:
    """Remove a lead from the tenant's pipeline."""
    await get_lead_service().delete_lead(
        str(lead_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteLeadResponse(message="Lead deleted", lead_id=str(lead_id))


@router.get(
    "/{lead_id}/events",
    response_model=ListLeadEventsResponse,
    summary="List a lead's journey events",
)
async def list_lead_events(
    lead_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListLeadEventsResponse:
    """Newest-first history of creation, updates and integration events."""
    result = await get_lead_service().list_events(
        str(lead_id),
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
    )
    return ListLeadEventsResponse(**result)
