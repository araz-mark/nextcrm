"""HTTP routes for the tenant analytics report.

Public surface (mounted through the gateway as ``/api/v1``)::

    GET "/analytics/leads"    the lead report: cards, monthly chart and tables

The reports are admin-facing: tenant admins read the whole tenant's leads.
The handlers stay thin — validate the query string, call the service, map the
result onto the response schema.
"""

from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Query

from backend.libs.auth.permissions import UserRole, require_role
from backend.libs.common.exceptions import AuthorizationException
from backend.services.analytics.src.api.schemas import AnalyticsReportResponse
from backend.services.analytics.src.services.analytics_service import (
    get_analytics_service,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["Analytics"])

# Deep reports are restricted to tenant admins.
_ANALYTICS_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Analytics belongs to a tenant; a caller without one has no report."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException("Analytics is scoped to a tenant account")
    return str(tenant_id)


@router.get(
    "/leads",
    response_model=AnalyticsReportResponse,
    summary="Lead analytics report",
)
async def get_lead_analytics(
    start_at: Optional[datetime] = Query(
        None,
        alias="from",
        description="Window start (ISO 8601); defaults to 90 days ago",
    ),
    end_at: Optional[datetime] = Query(
        None,
        alias="to",
        description="Window end (ISO 8601); defaults to now",
    ),
    user_ids: Optional[str] = Query(
        None,
        description="Comma-separated user UUIDs to narrow the report to leads they own",
    ),
    category_ids: Optional[str] = Query(
        None,
        description="Comma-separated catalogue category UUIDs to narrow the report to leads asking for them",
    ),
    current_user: Dict[str, Any] = Depends(_ANALYTICS_ADMINS),
) -> AnalyticsReportResponse:
    """KPI cards, monthly flow, pipeline distributions and breakdown tables."""
    result = await get_analytics_service().get_lead_report(
        tenant_id=_tenant_id(current_user),
        start_at=start_at,
        end_at=end_at,
        user_ids=user_ids,
        category_ids=category_ids,
    )
    return AnalyticsReportResponse(**result)
