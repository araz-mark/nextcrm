"""Products & services catalog models for the multi-tenant CRM.

Mirrors ``0006_catalog`` and the decision record in
``docs/catalog-products-services.md``:

* :class:`CatalogCategory` — tenant-scoped category / menu tree.
* :class:`CatalogItem` — unified product or service row. Prices live only on
  variants; the item carries industry-specific specs in ``attributes`` and a
  generated ``search_tsv`` for keyword/bot search.
* :class:`CatalogItemOption` — variant option definitions (Size, Color, ...).
* :class:`CatalogVariant` — SKU rows: price, compare-at price, cost, stock,
  barcode, ``option_values``.
* :class:`CatalogItemImage` — item-level and variant-level images.
* :class:`CatalogModifierGroup` / :class:`CatalogModifierOption` — non-stock
  configuration and price add-ons.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, Mapping

from sqlalchemy import (
    BigInteger,
    Boolean,
    CHAR,
    CheckConstraint,
    Column,
    Computed,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID

from backend.libs.contracts.models.base import BaseModel

# Allowed ISO-4217 codes; must mirror the CHECK constraints in 0006_catalog.
SUPPORTED_CURRENCIES = ("PKR", "USD", "GBP", "SAR", "AED")
DEFAULT_CURRENCY = "PKR"
_CURRENCY_CHECK = "currency IN ('PKR','USD','GBP','SAR','AED')"

# Generated full-text document: name (A), short description + tags (B),
# description (C). Uses the IMMUTABLE ``catalog_tags_text(text[])`` wrapper
# created in 0006_catalog (``array_to_string`` is STABLE on Postgres and
# would be rejected in a generated column).
_SEARCH_TSV_EXPR = (
    "setweight(to_tsvector('english'::regconfig, coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(short_description, '')), 'B') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(description, '')), 'C') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(catalog_tags_text(tags), '')), 'B')"
)


# Columns every API response may expose (``search_tsv`` stays server-side).
CATEGORY_PUBLIC_COLUMNS = (
    "id, tenant_id, parent_id, name, slug, description, image_url, "
    "position, is_active, created_at, updated_at"
)

ITEM_PUBLIC_COLUMNS = (
    "id, tenant_id, category_id, item_type, name, slug, short_description, "
    "description, brand, status, currency, taxable, tax_rate, "
    "track_inventory, requires_shipping, is_digital, is_bookable, "
    "duration_minutes, buffer_minutes, location_type, deposit_required, "
    "deposit_amount, cancellation_policy, is_featured, tags, attributes, "
    "created_at, updated_at"
)

OPTION_PUBLIC_COLUMNS = (
    "id, tenant_id, item_id, name, position, created_at, updated_at"
)

VARIANT_PUBLIC_COLUMNS = (
    "id, tenant_id, item_id, title, option_values, sku, barcode, price, "
    "compare_at_price, cost_price, stock_quantity, weight_grams, "
    "duration_minutes, attributes, is_default, is_active, position, "
    "created_at, updated_at"
)

IMAGE_PUBLIC_COLUMNS = (
    "id, tenant_id, item_id, variant_id, url, storage_path, alt_text, "
    "mime_type, width, height, size_bytes, checksum_sha256, position, "
    "is_primary, created_at, updated_at"
)

MODIFIER_GROUP_PUBLIC_COLUMNS = (
    "id, tenant_id, item_id, name, selection_type, is_required, min_select, "
    "max_select, position, created_at, updated_at"
)

MODIFIER_OPTION_PUBLIC_COLUMNS = (
    "id, tenant_id, group_id, name, price_delta, is_default, is_active, "
    "position, created_at, updated_at"
)


def _enum_value(value: Any) -> Any:
    """Return a plain string for enum-typed columns."""
    return value.value if isinstance(value, PyEnum) else value


def _maybe_str(value: Any) -> Any:
    return str(value) if value is not None else None


def serialize_category(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_categories`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "parent_id": _maybe_str(row["parent_id"]),
        "name": row["name"],
        "slug": row["slug"],
        "description": row["description"],
        "image_url": row["image_url"],
        "position": row["position"],
        "is_active": row["is_active"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_item(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_items`` row (without derived price fields)."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "category_id": _maybe_str(row["category_id"]),
        "item_type": _enum_value(row["item_type"]),
        "name": row["name"],
        "slug": row["slug"],
        "short_description": row["short_description"],
        "description": row["description"],
        "brand": row["brand"],
        "status": _enum_value(row["status"]),
        "currency": row["currency"],
        "taxable": row["taxable"],
        "tax_rate": row["tax_rate"],
        "track_inventory": row["track_inventory"],
        "requires_shipping": row["requires_shipping"],
        "is_digital": row["is_digital"],
        "is_bookable": row["is_bookable"],
        "duration_minutes": row["duration_minutes"],
        "buffer_minutes": row["buffer_minutes"],
        "location_type": _enum_value(row["location_type"]),
        "deposit_required": row["deposit_required"],
        "deposit_amount": row["deposit_amount"],
        "cancellation_policy": row["cancellation_policy"],
        "is_featured": row["is_featured"],
        "tags": list(row["tags"] or []),
        "attributes": dict(row["attributes"] or {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_option(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_item_options`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "item_id": str(row["item_id"]),
        "name": row["name"],
        "position": row["position"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_variant(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_variants`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "item_id": str(row["item_id"]),
        "title": row["title"],
        "option_values": dict(row["option_values"] or {}),
        "sku": row["sku"],
        "barcode": row["barcode"],
        "price": row["price"],
        "compare_at_price": row["compare_at_price"],
        "cost_price": row["cost_price"],
        "stock_quantity": row["stock_quantity"],
        "weight_grams": row["weight_grams"],
        "duration_minutes": row["duration_minutes"],
        "attributes": dict(row["attributes"] or {}),
        "is_default": row["is_default"],
        "is_active": row["is_active"],
        "position": row["position"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_image(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_item_images`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "item_id": str(row["item_id"]),
        "variant_id": _maybe_str(row["variant_id"]),
        "url": row["url"],
        "storage_path": row["storage_path"],
        "alt_text": row["alt_text"],
        "mime_type": row["mime_type"],
        "width": row["width"],
        "height": row["height"],
        "size_bytes": row["size_bytes"],
        "checksum_sha256": row["checksum_sha256"],
        "position": row["position"],
        "is_primary": row["is_primary"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_modifier_group(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_modifier_groups`` row (without its options)."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "item_id": str(row["item_id"]),
        "name": row["name"],
        "selection_type": _enum_value(row["selection_type"]),
        "is_required": row["is_required"],
        "min_select": row["min_select"],
        "max_select": row["max_select"],
        "position": row["position"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_modifier_option(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``catalog_modifier_options`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "group_id": str(row["group_id"]),
        "name": row["name"],
        "price_delta": row["price_delta"],
        "is_default": row["is_default"],
        "is_active": row["is_active"],
        "position": row["position"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class CatalogItemType(PyEnum):
    """What a catalog row sells."""

    PRODUCT = "product"
    SERVICE = "service"


class CatalogItemStatus(PyEnum):
    """Lifecycle; ``archived`` is the soft-hide path, hard delete is explicit."""

    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class ServiceLocationType(PyEnum):
    """Where a service is delivered."""

    ON_SITE = "on_site"
    REMOTE = "remote"
    CUSTOMER_LOCATION = "customer_location"


class ModifierSelectionType(PyEnum):
    """How many options a customer may pick from a modifier group."""

    SINGLE = "single"
    MULTIPLE = "multiple"


class CatalogCategory(BaseModel):
    """One node of a tenant's category / menu tree."""

    __tablename__ = "catalog_categories"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_catalog_categories_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    parent_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_categories.id",
            name="fk_catalog_categories_parent_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    name = Column(String(120), nullable=False)
    slug = Column(String(140), nullable=False)
    description = Column(Text, nullable=True)
    image_url = Column(Text, nullable=True)
    position = Column(Integer, nullable=False, server_default=text("0"))
    is_active = Column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_catalog_categories_tenant_slug"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_categories_name_not_blank"
        ),
        Index(
            "ix_catalog_categories_tenant_parent_position",
            "tenant_id",
            "parent_id",
            "position",
        ),
        {"extend_existing": True},
    )


class CatalogItem(BaseModel):
    """One product or service in a tenant's catalog."""

    __tablename__ = "catalog_items"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_catalog_items_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    category_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_categories.id",
            name="fk_catalog_items_category_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    item_type = Column(
        Enum(
            CatalogItemType,
            values_callable=lambda obj: [e.value for e in obj],
            name="catalogitemtype",
            native_enum=True,
        ),
        nullable=False,
    )
    name = Column(String(200), nullable=False)
    slug = Column(String(220), nullable=False)
    short_description = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)
    brand = Column(String(150), nullable=True)
    status = Column(
        Enum(
            CatalogItemStatus,
            values_callable=lambda obj: [e.value for e in obj],
            name="catalogitemstatus",
            native_enum=True,
        ),
        nullable=False,
        server_default=text("'draft'::catalogitemstatus"),
    )
    currency = Column(
        CHAR(3), nullable=False, server_default=text("'PKR'")
    )
    taxable = Column(Boolean, nullable=False, server_default=text("true"))
    tax_rate = Column(Numeric(5, 4), nullable=True)
    track_inventory = Column(Boolean, nullable=False, server_default=text("false"))
    requires_shipping = Column(Boolean, nullable=False, server_default=text("false"))
    is_digital = Column(Boolean, nullable=False, server_default=text("false"))
    is_bookable = Column(Boolean, nullable=False, server_default=text("false"))
    duration_minutes = Column(Integer, nullable=True)
    buffer_minutes = Column(Integer, nullable=True)
    location_type = Column(
        Enum(
            ServiceLocationType,
            values_callable=lambda obj: [e.value for e in obj],
            name="servicelocationtype",
            native_enum=True,
        ),
        nullable=True,
    )
    deposit_required = Column(Boolean, nullable=False, server_default=text("false"))
    deposit_amount = Column(Numeric(12, 2), nullable=True)
    cancellation_policy = Column(Text, nullable=True)
    is_featured = Column(Boolean, nullable=False, server_default=text("false"))
    tags = Column(
        ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")
    )
    attributes = Column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    search_tsv = Column(
        TSVECTOR, Computed(_SEARCH_TSV_EXPR, persisted=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_catalog_items_tenant_slug"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_items_name_not_blank"
        ),
        CheckConstraint(_CURRENCY_CHECK, name="ck_catalog_items_currency_allowed"),
        CheckConstraint(
            "item_type = 'product'::catalogitemtype OR requires_shipping = false",
            name="ck_catalog_items_service_not_shippable",
        ),
        CheckConstraint(
            "tax_rate IS NULL OR (tax_rate >= 0 AND tax_rate <= 1)",
            name="ck_catalog_items_tax_rate_range",
        ),
        CheckConstraint(
            "deposit_amount IS NULL OR deposit_amount >= 0",
            name="ck_catalog_items_deposit_non_negative",
        ),
        Index(
            "ix_catalog_items_tenant_type_status_created",
            "tenant_id",
            "item_type",
            "status",
            "created_at",
            "id",
        ),
        Index("ix_catalog_items_tenant_category", "tenant_id", "category_id"),
        Index("ix_catalog_items_tags_gin", "tags", postgresql_using="gin"),
        Index(
            "ix_catalog_items_attributes_gin",
            "attributes",
            postgresql_using="gin",
            postgresql_ops={"attributes": "jsonb_path_ops"},
        ),
        Index("ix_catalog_items_search_tsv_gin", "search_tsv", postgresql_using="gin"),
        # ``ix_catalog_items_name_trgm`` is created by the migration with a
        # dynamic opclass schema and intentionally not declared here.
        {"extend_existing": True},
    )


class CatalogItemOption(BaseModel):
    """One variant option definition on a catalog item (e.g. Size)."""

    __tablename__ = "catalog_item_options"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_catalog_item_options_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id", name="fk_catalog_item_options_item_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    name = Column(String(80), nullable=False)
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("item_id", "name", name="uq_catalog_item_options_item_name"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_item_options_name_not_blank"
        ),
        {"extend_existing": True},
    )


class CatalogVariant(BaseModel):
    """One SKU-level row of a catalog item. Prices live only here."""

    __tablename__ = "catalog_variants"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_catalog_variants_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id", name="fk_catalog_variants_item_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    title = Column(String(200), nullable=False)
    option_values = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    sku = Column(String(100), nullable=True)
    barcode = Column(String(64), nullable=True)
    price = Column(Numeric(12, 2), nullable=True)
    compare_at_price = Column(Numeric(12, 2), nullable=True)
    cost_price = Column(Numeric(12, 2), nullable=True)
    stock_quantity = Column(Integer, nullable=True)
    weight_grams = Column(Integer, nullable=True)
    duration_minutes = Column(Integer, nullable=True)
    attributes = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_default = Column(Boolean, nullable=False, server_default=text("false"))
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint("item_id", "title", name="uq_catalog_variants_item_title"),
        CheckConstraint(
            "price IS NULL OR price >= 0", name="ck_catalog_variants_price_non_negative"
        ),
        CheckConstraint(
            "stock_quantity IS NULL OR stock_quantity >= 0",
            name="ck_catalog_variants_stock_non_negative",
        ),
        CheckConstraint(
            "compare_at_price IS NULL OR price IS NULL OR compare_at_price >= price",
            name="ck_catalog_variants_compare_at_ge_price",
        ),
        Index(
            "uq_catalog_variants_tenant_sku",
            "tenant_id",
            "sku",
            unique=True,
            postgresql_where=text("sku IS NOT NULL"),
        ),
        Index(
            "uq_catalog_variants_one_default",
            "item_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        Index(
            "ix_catalog_variants_tenant_item_position",
            "tenant_id",
            "item_id",
            "position",
        ),
        Index(
            "ix_catalog_variants_option_values_gin",
            "option_values",
            postgresql_using="gin",
            postgresql_ops={"option_values": "jsonb_path_ops"},
        ),
        {"extend_existing": True},
    )


class CatalogItemImage(BaseModel):
    """One image of a catalog item (optionally scoped to a variant)."""

    __tablename__ = "catalog_item_images"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_catalog_item_images_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id", name="fk_catalog_item_images_item_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id",
            name="fk_catalog_item_images_variant_id",
            ondelete="CASCADE",
        ),
        nullable=True,
    )
    url = Column(Text, nullable=False)
    storage_path = Column(Text, nullable=True)
    alt_text = Column(String(255), nullable=True)
    mime_type = Column(String(80), nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    size_bytes = Column(BigInteger, nullable=True)
    checksum_sha256 = Column(CHAR(64), nullable=True)
    position = Column(Integer, nullable=False, server_default=text("0"))
    is_primary = Column(Boolean, nullable=False, server_default=text("false"))

    __table_args__ = (
        Index(
            "uq_catalog_item_images_one_primary",
            "item_id",
            unique=True,
            postgresql_where=text("is_primary AND variant_id IS NULL"),
        ),
        Index(
            "uq_catalog_item_images_one_primary_per_variant",
            "variant_id",
            unique=True,
            postgresql_where=text("is_primary AND variant_id IS NOT NULL"),
        ),
        Index(
            "ix_catalog_item_images_tenant_item_position",
            "tenant_id",
            "item_id",
            "position",
        ),
        {"extend_existing": True},
    )


class CatalogModifierGroup(BaseModel):
    """A non-stock configuration group (e.g. Choose size, Extra toppings)."""

    __tablename__ = "catalog_modifier_groups"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_catalog_modifier_groups_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id",
            name="fk_catalog_modifier_groups_item_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    name = Column(String(100), nullable=False)
    selection_type = Column(
        Enum(
            ModifierSelectionType,
            values_callable=lambda obj: [e.value for e in obj],
            name="modifierseltype",
            native_enum=True,
        ),
        nullable=False,
        server_default=text("'single'::modifierseltype"),
    )
    is_required = Column(Boolean, nullable=False, server_default=text("false"))
    min_select = Column(SmallInteger, nullable=False, server_default=text("0"))
    max_select = Column(SmallInteger, nullable=True)
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint(
            "item_id", "name", name="uq_catalog_modifier_groups_item_name"
        ),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_modifier_groups_name_not_blank"
        ),
        CheckConstraint(
            "min_select >= 0", name="ck_catalog_modifier_groups_min_non_negative"
        ),
        CheckConstraint(
            "max_select IS NULL OR max_select >= min_select",
            name="ck_catalog_modifier_groups_max_ge_min",
        ),
        CheckConstraint(
            "selection_type = 'multiple'::modifierseltype "
            "OR max_select IS NULL OR max_select <= 1",
            name="ck_catalog_modifier_groups_single_max_one",
        ),
        {"extend_existing": True},
    )


class CatalogModifierOption(BaseModel):
    """One option inside a modifier group with an optional price delta."""

    __tablename__ = "catalog_modifier_options"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id",
            name="fk_catalog_modifier_options_tenant_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    group_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_modifier_groups.id",
            name="fk_catalog_modifier_options_group_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    name = Column(String(100), nullable=False)
    price_delta = Column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    is_default = Column(Boolean, nullable=False, server_default=text("false"))
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        UniqueConstraint(
            "group_id", "name", name="uq_catalog_modifier_options_group_name"
        ),
        CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_catalog_modifier_options_name_not_blank",
        ),
        {"extend_existing": True},
    )
