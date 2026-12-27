"""Products & services catalog routes.

Thin by design: reads are open to any authenticated tenant member; writes
(item/category CRUD and image upload) are restricted to tenant admins. All
validation and persistence live in ``CatalogService``.
"""

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.catalog.src.api.schemas import (
    CatalogItemCreateRequest,
    CatalogItemResponse,
    CatalogItemUpdateRequest,
    CategoryCreateRequest,
    CategoryResponse,
    CategoryUpdateRequest,
    DeleteCategoryResponse,
    DeleteItemResponse,
    ImageUploadResponse,
    ItemStatusLiteral,
    ItemTypeLiteral,
    ListCategoriesResponse,
    ListItemsResponse,
    SearchResponse,
)
from backend.services.catalog.src.services.catalog_service import get_catalog_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/catalog", tags=["Catalog"], redirect_slashes=False)

_CATALOG_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Catalog data belongs to a tenant; the platform superadmin has none."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Catalog is scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------


@router.get("/items", response_model=ListItemsResponse, summary="List catalog items")
async def list_items(
    item_type: Optional[ItemTypeLiteral] = Query(None),
    status: Optional[ItemStatusLiteral] = Query(None),
    category_id: Optional[UUID] = Query(None),
    q: Optional[str] = Query(None, max_length=200),
    is_featured: Optional[bool] = Query(None),
    in_stock: Optional[bool] = Query(None),
    include_archived: bool = Query(False),
    cursor: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListItemsResponse:
    """Return the tenant's items with filters and keyset pagination."""
    result = await get_catalog_service().list_items(
        tenant_id=_tenant_id(current_user),
        item_type=item_type,
        status=status,
        category_id=category_id,
        q=q,
        is_featured=is_featured,
        in_stock=in_stock,
        include_archived=include_archived,
        cursor=cursor,
        limit=limit,
    )
    return ListItemsResponse(**result)


@router.post(
    "/items",
    response_model=CatalogItemResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a catalog item",
)
async def create_item(
    payload: CatalogItemCreateRequest,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> CatalogItemResponse:
    """Create a product or service with its variants, options, images and modifiers."""
    created = await get_catalog_service().create_item(
        _tenant_id(current_user),
        payload.model_dump(exclude_none=True),
    )
    return CatalogItemResponse(**created)


@router.get("/search", response_model=SearchResponse, summary="Search catalog")
async def search_catalog(
    q: Optional[str] = Query(None, max_length=200),
    item_type: Optional[ItemTypeLiteral] = Query(None),
    category_id: Optional[UUID] = Query(None),
    in_stock: bool = Query(False),
    include_archived: bool = Query(False),
    limit: int = Query(20, ge=1, le=50),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> SearchResponse:
    """Bot/retrieval search returning full aggregates with live prices."""
    result = await get_catalog_service().search_items(
        tenant_id=_tenant_id(current_user),
        q=q,
        item_type=item_type,
        category_id=category_id,
        in_stock=in_stock,
        include_archived=include_archived,
        limit=limit,
    )
    return SearchResponse(**result)


@router.get(
    "/items/{item_id}",
    response_model=CatalogItemResponse,
    summary="Get a catalog item",
)
async def get_item(
    item_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> CatalogItemResponse:
    """Return the full item aggregate including variants and modifiers."""
    item = await get_catalog_service().get_item(
        str(item_id), tenant_id=_tenant_id(current_user)
    )
    return CatalogItemResponse(**item)


@router.patch(
    "/items/{item_id}",
    response_model=CatalogItemResponse,
    summary="Update a catalog item",
)
async def update_item(
    item_id: UUID,
    payload: CatalogItemUpdateRequest,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> CatalogItemResponse:
    """Patch an item; nested lists replace existing rows when present."""
    updated = await get_catalog_service().update_item(
        str(item_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return CatalogItemResponse(**updated)


@router.delete(
    "/items/{item_id}",
    response_model=DeleteItemResponse,
    summary="Delete a catalog item",
)
async def delete_item(
    item_id: UUID,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> DeleteItemResponse:
    """Hard-delete an item and cascade its nested rows."""
    await get_catalog_service().delete_item(
        str(item_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteItemResponse(message="Catalog item deleted", item_id=str(item_id))


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


@router.get(
    "/categories",
    response_model=ListCategoriesResponse,
    summary="List catalog categories",
)
async def list_categories(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListCategoriesResponse:
    """Flat category list ordered by parent, position, name."""
    items = await get_catalog_service().list_categories(
        tenant_id=_tenant_id(current_user)
    )
    return ListCategoriesResponse(items=items)


@router.post(
    "/categories",
    response_model=CategoryResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a catalog category",
)
async def create_category(
    payload: CategoryCreateRequest,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> CategoryResponse:
    created = await get_catalog_service().create_category(
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_none=True),
    )
    return CategoryResponse(**created)


@router.patch(
    "/categories/{category_id}",
    response_model=CategoryResponse,
    summary="Update a catalog category",
)
async def update_category(
    category_id: UUID,
    payload: CategoryUpdateRequest,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> CategoryResponse:
    updated = await get_catalog_service().update_category(
        str(category_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return CategoryResponse(**updated)


@router.delete(
    "/categories/{category_id}",
    response_model=DeleteCategoryResponse,
    summary="Delete a catalog category",
)
async def delete_category(
    category_id: UUID,
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> DeleteCategoryResponse:
    await get_catalog_service().delete_category(
        str(category_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteCategoryResponse(
        message="Category deleted", category_id=str(category_id)
    )


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


@router.post(
    "/images",
    response_model=ImageUploadResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Upload a catalog image",
)
async def upload_image(
    file: UploadFile = File(...),
    item_id: Optional[UUID] = Form(None),
    variant_id: Optional[UUID] = Form(None),
    current_user: Dict[str, Any] = Depends(_CATALOG_ADMINS),
) -> ImageUploadResponse:
    """Validate and upload an image to Supabase Storage, returning metadata."""
    data = await file.read()
    uploaded = await get_catalog_service().upload_image(
        tenant_id=_tenant_id(current_user),
        filename=file.filename,
        content_type=file.content_type,
        data=data,
        item_id=str(item_id) if item_id is not None else None,
        variant_id=str(variant_id) if variant_id is not None else None,
    )
    return ImageUploadResponse(**uploaded)
