"""Lead source routes.

Thin by design: reads are open to any authenticated member of a tenant so the
source list can be fetched anywhere in the CRM; writes are restricted to tenant
admins. Slug generation and duplicate rules live in the service.
"""

from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.sources.src.api.schemas import (
    CreateSourceRequest,
    DeleteSourceResponse,
    ListSourcesResponse,
    SourceResponse,
    UpdateSourceRequest,
)
from backend.services.sources.src.services.source_service import get_source_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/sources", tags=["Sources"], redirect_slashes=False)

_SOURCE_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Sources belong to a tenant; the platform superadmin has no source list."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Sources are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=ListSourcesResponse, summary="List tenant lead sources")
async def list_sources(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListSourcesResponse:
    """Return the caller's tenant sources, ordered alphabetically."""
    items = await get_source_service().list_sources(tenant_id=_tenant_id(current_user))
    return ListSourcesResponse(items=items)


@router.post(
    "",
    response_model=SourceResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a lead source",
)
async def create_source(
    payload: CreateSourceRequest,
    current_user: Dict[str, Any] = Depends(_SOURCE_ADMINS),
) -> SourceResponse:
    """Add a lead source such as Google or Facebook."""
    created = await get_source_service().create_source(
        tenant_id=_tenant_id(current_user),
        name=payload.name,
    )
    return SourceResponse(**created)


@router.patch("/{source_id}", response_model=SourceResponse, summary="Edit a lead source")
async def update_source(
    source_id: UUID,
    payload: UpdateSourceRequest,
    current_user: Dict[str, Any] = Depends(_SOURCE_ADMINS),
) -> SourceResponse:
    """Rename a lead source."""
    updated = await get_source_service().update_source(
        str(source_id),
        tenant_id=_tenant_id(current_user),
        name=payload.name,
    )
    return SourceResponse(**updated)


@router.delete(
    "/{source_id}",
    response_model=DeleteSourceResponse,
    summary="Delete a lead source",
)
async def delete_source(
    source_id: UUID,
    current_user: Dict[str, Any] = Depends(_SOURCE_ADMINS),
) -> DeleteSourceResponse:
    """Remove a lead source from the tenant's list."""
    await get_source_service().delete_source(
        str(source_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteSourceResponse(message="Source deleted", source_id=str(source_id))
