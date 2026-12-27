"""Products & services catalog schemas.

Request models mirror the aggregate payload in
``docs/catalog-products-services.md`` §4.4; nested entries are complete rows
on create and partial (merge-by-id) on PATCH with replace semantics.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, condecimal

CurrencyCode = Literal["PKR", "USD", "GBP", "SAR", "AED"]
ItemTypeLiteral = Literal["product", "service"]
ItemStatusLiteral = Literal["draft", "active", "archived"]
LocationTypeLiteral = Literal["on_site", "remote", "customer_location"]
SelectionTypeLiteral = Literal["single", "multiple"]

Price = condecimal(max_digits=12, decimal_places=2, ge=0)
PriceDelta = condecimal(max_digits=12, decimal_places=2)
TaxRate = condecimal(max_digits=5, decimal_places=4, ge=0, le=1)


# ---------------------------------------------------------------------------
# Nested request models
# ---------------------------------------------------------------------------


class OptionInput(BaseModel):
    """A variant option definition (e.g. Size, Color)."""

    id: Optional[UUID] = None
    name: Optional[str] = Field(None, max_length=80)
    position: Optional[int] = None


class VariantInput(BaseModel):
    """A SKU-bearing variant row."""

    id: Optional[UUID] = None
    title: Optional[str] = Field(None, max_length=200)
    option_values: Optional[Dict[str, str]] = None
    sku: Optional[str] = Field(None, max_length=100)
    barcode: Optional[str] = Field(None, max_length=64)
    price: Optional[Price] = None
    compare_at_price: Optional[Price] = None
    cost_price: Optional[Price] = None
    stock_quantity: Optional[int] = Field(None, ge=0)
    weight_grams: Optional[int] = Field(None, ge=0)
    duration_minutes: Optional[int] = Field(None, ge=0)
    attributes: Optional[Dict[str, Any]] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    position: Optional[int] = None


class ImageInput(BaseModel):
    """An item-level or variant-scoped image."""

    id: Optional[UUID] = None
    variant_id: Optional[UUID] = None
    url: Optional[str] = None
    storage_path: Optional[str] = None
    alt_text: Optional[str] = Field(None, max_length=255)
    mime_type: Optional[str] = Field(None, max_length=80)
    width: Optional[int] = Field(None, ge=0)
    height: Optional[int] = Field(None, ge=0)
    size_bytes: Optional[int] = Field(None, ge=0)
    checksum_sha256: Optional[str] = Field(None, max_length=64)
    position: Optional[int] = None
    is_primary: Optional[bool] = None


class ModifierOptionInput(BaseModel):
    """One option of a modifier group with an optional price delta."""

    id: Optional[UUID] = None
    name: Optional[str] = Field(None, max_length=100)
    price_delta: Optional[PriceDelta] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    position: Optional[int] = None


class ModifierGroupInput(BaseModel):
    """A non-stock modifier group (e.g. Size, Extra toppings)."""

    id: Optional[UUID] = None
    name: Optional[str] = Field(None, max_length=100)
    selection_type: Optional[SelectionTypeLiteral] = None
    is_required: Optional[bool] = None
    min_select: Optional[int] = Field(None, ge=0)
    max_select: Optional[int] = Field(None, ge=0)
    position: Optional[int] = None
    options: Optional[List[ModifierOptionInput]] = None


# ---------------------------------------------------------------------------
# Item request models
# ---------------------------------------------------------------------------


class CatalogItemCreateRequest(BaseModel):
    """Aggregate payload to create a product or service."""

    item_type: ItemTypeLiteral
    name: str = Field(..., min_length=1, max_length=200)
    category_id: Optional[UUID] = None
    short_description: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    brand: Optional[str] = Field(None, max_length=150)
    status: ItemStatusLiteral = "draft"
    currency: Optional[CurrencyCode] = None
    taxable: bool = True
    tax_rate: Optional[TaxRate] = None
    track_inventory: bool = False
    requires_shipping: bool = False
    is_digital: bool = False
    is_bookable: bool = False
    duration_minutes: Optional[int] = Field(None, ge=0)
    buffer_minutes: Optional[int] = Field(None, ge=0)
    location_type: Optional[LocationTypeLiteral] = None
    deposit_required: bool = False
    deposit_amount: Optional[Price] = None
    cancellation_policy: Optional[str] = None
    is_featured: bool = False
    tags: List[str] = Field(default_factory=list)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    options: List[OptionInput] = Field(default_factory=list)
    variants: List[VariantInput] = Field(default_factory=list)
    images: List[ImageInput] = Field(default_factory=list)
    modifier_groups: List[ModifierGroupInput] = Field(default_factory=list)


class CatalogItemUpdateRequest(BaseModel):
    """Partial aggregate patch; nested lists replace when present."""

    item_type: Optional[ItemTypeLiteral] = None
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    category_id: Optional[UUID] = None
    short_description: Optional[str] = Field(None, max_length=500)
    description: Optional[str] = None
    brand: Optional[str] = Field(None, max_length=150)
    status: Optional[ItemStatusLiteral] = None
    currency: Optional[CurrencyCode] = None
    taxable: Optional[bool] = None
    tax_rate: Optional[TaxRate] = None
    track_inventory: Optional[bool] = None
    requires_shipping: Optional[bool] = None
    is_digital: Optional[bool] = None
    is_bookable: Optional[bool] = None
    duration_minutes: Optional[int] = Field(None, ge=0)
    buffer_minutes: Optional[int] = Field(None, ge=0)
    location_type: Optional[LocationTypeLiteral] = None
    deposit_required: Optional[bool] = None
    deposit_amount: Optional[Price] = None
    cancellation_policy: Optional[str] = None
    is_featured: Optional[bool] = None
    tags: Optional[List[str]] = None
    attributes: Optional[Dict[str, Any]] = None
    options: Optional[List[OptionInput]] = None
    variants: Optional[List[VariantInput]] = None
    images: Optional[List[ImageInput]] = None
    modifier_groups: Optional[List[ModifierGroupInput]] = None


class CategoryCreateRequest(BaseModel):
    """Payload to create a category node."""

    name: str = Field(..., min_length=1, max_length=120)
    parent_id: Optional[UUID] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    position: int = 0
    is_active: bool = True


class CategoryUpdateRequest(BaseModel):
    """Partial category update (parent_id null moves to the root)."""

    name: Optional[str] = Field(None, min_length=1, max_length=120)
    parent_id: Optional[UUID] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    position: Optional[int] = None
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class CategoryResponse(BaseModel):
    """A tenant catalog category."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    parent_id: Optional[UUID] = None
    name: str
    slug: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    position: int
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListCategoriesResponse(BaseModel):
    items: List[CategoryResponse]


class DeleteCategoryResponse(BaseModel):
    message: str
    category_id: str


class OptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    item_id: UUID
    name: str
    position: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class VariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    item_id: UUID
    title: str
    option_values: Dict[str, Any] = Field(default_factory=dict)
    sku: Optional[str] = None
    barcode: Optional[str] = None
    price: Optional[Decimal] = None
    compare_at_price: Optional[Decimal] = None
    cost_price: Optional[Decimal] = None
    stock_quantity: Optional[int] = None
    weight_grams: Optional[int] = None
    duration_minutes: Optional[int] = None
    attributes: Dict[str, Any] = Field(default_factory=dict)
    is_default: bool
    is_active: bool
    position: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    item_id: UUID
    variant_id: Optional[UUID] = None
    url: str
    storage_path: Optional[str] = None
    alt_text: Optional[str] = None
    mime_type: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    size_bytes: Optional[int] = None
    checksum_sha256: Optional[str] = None
    position: int
    is_primary: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ModifierOptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    group_id: UUID
    name: str
    price_delta: Decimal
    is_default: bool
    is_active: bool
    position: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ModifierGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    item_id: UUID
    name: str
    selection_type: str
    is_required: bool
    min_select: int
    max_select: Optional[int] = None
    position: int
    options: List[ModifierOptionResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CatalogItemSummary(BaseModel):
    """Item columns plus derived price/discount fields (no nested rows)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    category_id: Optional[UUID] = None
    item_type: str
    name: str
    slug: str
    short_description: Optional[str] = None
    description: Optional[str] = None
    brand: Optional[str] = None
    status: str
    currency: str
    taxable: bool
    tax_rate: Optional[Decimal] = None
    track_inventory: bool
    requires_shipping: bool
    is_digital: bool
    is_bookable: bool
    duration_minutes: Optional[int] = None
    buffer_minutes: Optional[int] = None
    location_type: Optional[str] = None
    deposit_required: bool
    deposit_amount: Optional[Decimal] = None
    cancellation_policy: Optional[str] = None
    is_featured: bool
    tags: List[str] = Field(default_factory=list)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    price_min: Optional[Decimal] = None
    price_max: Optional[Decimal] = None
    variant_count: int = 0
    has_discount: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CatalogItemResponse(CatalogItemSummary):
    """Full item aggregate used by detail, create/patch and search."""

    options: List[OptionResponse] = Field(default_factory=list)
    variants: List[VariantResponse] = Field(default_factory=list)
    images: List[ImageResponse] = Field(default_factory=list)
    modifier_groups: List[ModifierGroupResponse] = Field(default_factory=list)


class ListItemsResponse(BaseModel):
    items: List[CatalogItemSummary]
    next_cursor: Optional[str] = None


class SearchResponse(BaseModel):
    items: List[CatalogItemResponse]


class DeleteItemResponse(BaseModel):
    message: str
    item_id: str


class ImageUploadResponse(BaseModel):
    url: str
    storage_path: str
    mime_type: str
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    checksum_sha256: str
