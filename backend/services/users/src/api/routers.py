"""User management routes.

Thin by design: guards live here, business rules live in the service, and typed
domain exceptions bubble up to the handlers registered by the API gateway.
"""

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, require_admin, require_role
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.user import UserStatus
from backend.services.users.src.api.schemas import (
    CreateUserRequest,
    DeleteUserResponse,
    ListUsersResponse,
    SetPasswordRequest,
    UpdateUserRequest,
    UserResponse,
)
from backend.services.users.src.services.user_service import get_user_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/users", tags=["Users"], redirect_slashes=False)

# Managers, tenant admins and the platform owner may read the roster; only
# admins and the platform owner may write.
_ROSTER_READERS = require_role(UserRole.SUPERADMIN, UserRole.ADMIN, UserRole.MANAGER)


def _tenant_scope(current_user: Dict[str, Any]) -> Optional[str]:
    """Superadmin sees the platform; every tenant role is pinned to its tenant."""
    if current_user["role"] == UserRole.SUPERADMIN.value:
        return None
    return current_user["tenant_id"]


@router.get("", response_model=ListUsersResponse, summary="List staff accounts")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=100, description="Match email or name"),
    role: Optional[UserRole] = Query(None),
    status: Optional[UserStatus] = Query(None),
    current_user: Dict[str, Any] = Depends(_ROSTER_READERS),
) -> ListUsersResponse:
    """Return a page of the staff roster, scoped to the caller's tenant."""
    result = await get_user_service().list_users(
        page=page,
        page_size=page_size,
        search=search,
        role=role,
        status=status,
        scope_tenant_id=_tenant_scope(current_user),
    )
    return ListUsersResponse(**result)


@router.post(
    "",
    response_model=UserResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create staff account",
)
async def create_user(
    payload: CreateUserRequest,
    current_user: Dict[str, Any] = Depends(require_admin),
) -> UserResponse:
    """Create an account with an administrator-chosen password."""
    created = await get_user_service().create_user(
        email=payload.email,
        password=payload.password,
        name=payload.name,
        role=payload.role,
        tenant_id=str(payload.tenant_id) if payload.tenant_id else None,
        scope_tenant_id=_tenant_scope(current_user),
    )
    return UserResponse(**created)


@router.get("/{user_id}", response_model=UserResponse, summary="Get one staff account")
async def get_user(
    user_id: UUID,
    current_user: Dict[str, Any] = Depends(_ROSTER_READERS),
) -> UserResponse:
    """Return a single account by id within the caller's tenant scope."""
    return UserResponse(
        **await get_user_service().get_user(
            str(user_id), scope_tenant_id=_tenant_scope(current_user)
        )
    )


@router.patch("/{user_id}", response_model=UserResponse, summary="Update staff account")
async def update_user(
    user_id: UUID,
    payload: UpdateUserRequest,
    current_user: Dict[str, Any] = Depends(require_admin),
) -> UserResponse:
    """Change an account's profile, role or status."""
    updated = await get_user_service().update_user(
        str(user_id),
        name=payload.name,
        email=payload.email,
        role=payload.role,
        status=payload.status,
        tenant_id=str(payload.tenant_id) if payload.tenant_id else None,
        scope_tenant_id=_tenant_scope(current_user),
    )
    return UserResponse(**updated)


@router.post(
    "/{user_id}/password",
    status_code=http_status.HTTP_204_NO_CONTENT,
    summary="Set a user's password",
)
async def set_password(
    user_id: UUID,
    payload: SetPasswordRequest,
    current_user: Dict[str, Any] = Depends(require_admin),
) -> None:
    """Administrator override of a user's password (the no-email recovery path)."""
    await get_user_service().set_password(
        str(user_id),
        payload.new_password,
        scope_tenant_id=_tenant_scope(current_user),
    )


@router.delete("/{user_id}", response_model=DeleteUserResponse, summary="Deactivate a staff account")
async def deactivate_user(
    user_id: UUID,
    current_user: Dict[str, Any] = Depends(require_admin),
) -> DeleteUserResponse:
    """Deactivate rather than delete, so audit rows keep their author."""
    await get_user_service().deactivate_user(
        str(user_id),
        actor_id=current_user["user_id"],
        scope_tenant_id=_tenant_scope(current_user),
    )
    return DeleteUserResponse(message="Account deactivated", user_id=str(user_id))
