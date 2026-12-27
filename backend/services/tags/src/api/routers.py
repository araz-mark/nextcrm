"""Lead tag routes.

Thin by design: reads are open to any authenticated member of a tenant so the
tag list can be fetched anywhere in the CRM; writes are restricted to tenant
admins. Slug generation and duplicate rules live in the service.
"""

from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.tags.src.api.schemas import (
    CreateTagRequest,
    DeleteTagResponse,
    ListTagsResponse,
    TagResponse,
    UpdateTagRequest,
)
from backend.services.tags.src.services.tag_service import get_tag_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/tags", tags=["Tags"], redirect_slashes=False)

_TAG_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Tags belong to a tenant; the platform superadmin has no tag list."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Tags are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=ListTagsResponse, summary="List tenant lead tags")
async def list_tags(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListTagsResponse:
    """Return the caller's tenant tags, ordered alphabetically."""
    items = await get_tag_service().list_tags(tenant_id=_tenant_id(current_user))
    return ListTagsResponse(items=items)


@router.post(
    "",
    response_model=TagResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a lead tag",
)
async def create_tag(
    payload: CreateTagRequest,
    current_user: Dict[str, Any] = Depends(_TAG_ADMINS),
) -> TagResponse:
    """Add a lead tag such as VIP or hot lead."""
    created = await get_tag_service().create_tag(
        tenant_id=_tenant_id(current_user),
        name=payload.name,
    )
    return TagResponse(**created)


@router.patch("/{tag_id}", response_model=TagResponse, summary="Edit a lead tag")
async def update_tag(
    tag_id: UUID,
    payload: UpdateTagRequest,
    current_user: Dict[str, Any] = Depends(_TAG_ADMINS),
) -> TagResponse:
    """Rename a lead tag."""
    updated = await get_tag_service().update_tag(
        str(tag_id),
        tenant_id=_tenant_id(current_user),
        name=payload.name,
    )
    return TagResponse(**updated)


@router.delete(
    "/{tag_id}",
    response_model=DeleteTagResponse,
    summary="Delete a lead tag",
)
async def delete_tag(
    tag_id: UUID,
    current_user: Dict[str, Any] = Depends(_TAG_ADMINS),
) -> DeleteTagResponse:
    """Remove a lead tag from the tenant's list."""
    await get_tag_service().delete_tag(
        str(tag_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteTagResponse(message="Tag deleted", tag_id=str(tag_id))
