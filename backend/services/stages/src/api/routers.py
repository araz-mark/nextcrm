"""Lead pipeline stage routes.

Thin by design: reads are open to any authenticated member of a tenant so the
pipeline can be fetched anywhere in the CRM; writes are restricted to tenant
admins. Built-in New/Won rules and ordering live in the service.
"""

from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.stages.src.api.schemas import (
    CreateStageRequest,
    DeleteStageResponse,
    ListStagesResponse,
    StageResponse,
    UpdateStageRequest,
)
from backend.services.stages.src.services.stage_service import get_stage_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/stages", tags=["Stages"], redirect_slashes=False)

_STAGE_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Stages belong to a tenant; the platform superadmin has no pipeline."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Stages are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=ListStagesResponse, summary="List tenant lead stages")
async def list_stages(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListStagesResponse:
    """Return the caller's tenant pipeline, ordered by position."""
    items = await get_stage_service().list_stages(tenant_id=_tenant_id(current_user))
    return ListStagesResponse(items=items)


@router.post(
    "",
    response_model=StageResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a lead stage",
)
async def create_stage(
    payload: CreateStageRequest,
    current_user: Dict[str, Any] = Depends(_STAGE_ADMINS),
) -> StageResponse:
    """Add a custom stage at the requested order (default: before Won)."""
    created = await get_stage_service().create_stage(
        tenant_id=_tenant_id(current_user),
        name=payload.name,
        position=payload.position,
    )
    return StageResponse(**created)


@router.patch("/{stage_id}", response_model=StageResponse, summary="Edit a lead stage")
async def update_stage(
    stage_id: UUID,
    payload: UpdateStageRequest,
    current_user: Dict[str, Any] = Depends(_STAGE_ADMINS),
) -> StageResponse:
    """Rename a custom stage and/or change any stage's order number."""
    updated = await get_stage_service().update_stage(
        str(stage_id),
        tenant_id=_tenant_id(current_user),
        name=payload.name,
        position=payload.position,
    )
    return StageResponse(**updated)


@router.delete(
    "/{stage_id}",
    response_model=DeleteStageResponse,
    summary="Delete a custom lead stage",
)
async def delete_stage(
    stage_id: UUID,
    current_user: Dict[str, Any] = Depends(_STAGE_ADMINS),
) -> DeleteStageResponse:
    """Remove a custom stage; built-in stages are rejected by the service."""
    await get_stage_service().delete_stage(
        str(stage_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteStageResponse(message="Stage deleted", stage_id=str(stage_id))
