"""Products & services catalog service.

Business logic for every catalog table from ``0006_catalog`` +
``0007_catalog_image_primary_scope``. The contract lives in
``docs/catalog-products-services.md`` (§3 invariants, §4 payloads, §6 API).

Writes are aggregate: one transaction persists the item row and its options,
variants, images and modifier groups. Routers stay thin; this module owns
validation, slug/SKU rules, replace semantics and derived price fields.
"""

import hashlib
import re
import uuid as uuid_lib
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple
from uuid import UUID

from psycopg import errors as psycopg_errors
from psycopg.types.json import Jsonb

from backend.libs.common.config import get_config
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.catalog import (
    CATEGORY_PUBLIC_COLUMNS,
    DEFAULT_CURRENCY,
    IMAGE_PUBLIC_COLUMNS,
    ITEM_PUBLIC_COLUMNS,
    MODIFIER_GROUP_PUBLIC_COLUMNS,
    MODIFIER_OPTION_PUBLIC_COLUMNS,
    OPTION_PUBLIC_COLUMNS,
    SUPPORTED_CURRENCIES,
    VARIANT_PUBLIC_COLUMNS,
    serialize_category,
    serialize_image,
    serialize_item,
    serialize_modifier_group,
    serialize_modifier_option,
    serialize_option,
    serialize_variant,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.catalog.src.adapters.supabase_storage import (
    build_storage_adapter,
)
from backend.services.catalog.src.services import search as search_sql

logger = get_logger(__name__)

_SLUG_CLEANUP = re.compile(r"[^a-z0-9]+")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")

_ITEM_TYPES = ("product", "service")
_STATUSES = ("draft", "active", "archived")
_LOCATION_TYPES = ("on_site", "remote", "customer_location")
_SELECTION_TYPES = ("single", "multiple")

_MAX_OPTIONS = 3
_MAX_CATEGORY_DEPTH = 3

_ENUM_CASTS = {
    "item_type": "catalogitemtype",
    "status": "catalogitemstatus",
    "location_type": "servicelocationtype",
}

_ITEM_SCALAR_KEYS = (
    "category_id",
    "item_type",
    "name",
    "short_description",
    "description",
    "brand",
    "status",
    "currency",
    "taxable",
    "tax_rate",
    "track_inventory",
    "requires_shipping",
    "is_digital",
    "is_bookable",
    "duration_minutes",
    "buffer_minutes",
    "location_type",
    "deposit_required",
    "deposit_amount",
    "cancellation_policy",
    "is_featured",
    "tags",
    "attributes",
)

_FLAG_FIELDS = (
    "taxable",
    "track_inventory",
    "requires_shipping",
    "is_digital",
    "is_bookable",
    "deposit_required",
    "is_featured",
)

_UNIQUE_MESSAGES = {
    "uq_catalog_items_tenant_slug": "A catalog item with that identifier already exists",
    "uq_catalog_categories_tenant_slug": "A category with that identifier already exists",
    "uq_catalog_item_options_item_name": "Duplicate option name on this item",
    "uq_catalog_variants_item_title": "Duplicate variant title on this item",
    "uq_catalog_variants_tenant_sku": "A variant with that SKU already exists",
    "uq_catalog_variants_one_default": "Only one variant can be the default",
    "uq_catalog_item_images_one_primary": "Only one item-level primary image is allowed",
    "uq_catalog_item_images_one_primary_per_variant": "Only one primary image is allowed per variant",
    "uq_catalog_modifier_groups_item_name": "Duplicate modifier group name on this item",
    "uq_catalog_modifier_options_group_name": "Duplicate option name in a modifier group",
}

_DB_WRITE_ERRORS = (
    psycopg_errors.UniqueViolation,
    psycopg_errors.CheckViolation,
    psycopg_errors.ForeignKeyViolation,
    psycopg_errors.DataError,
)


def _raise_db_error(exc: Exception) -> None:
    """Translate Postgres constraint violations into platform exceptions."""
    constraint = getattr(getattr(exc, "diag", None), "constraint_name", None)
    if isinstance(exc, psycopg_errors.UniqueViolation):
        message = _UNIQUE_MESSAGES.get(
            constraint or "", "A conflicting catalog record already exists"
        )
        raise BusinessLogicException(
            message,
            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            details={"constraint": constraint},
        ) from exc
    if isinstance(exc, (psycopg_errors.CheckViolation, psycopg_errors.DataError)):
        raise ValidationException(
            "Invalid catalog value" + (f" ({constraint})" if constraint else ""),
            details={"constraint": constraint},
        ) from exc
    if isinstance(exc, psycopg_errors.ForeignKeyViolation):
        raise ValidationException(
            "Referenced catalog record does not exist",
            details={"constraint": constraint},
        ) from exc
    raise exc


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------


def _label(value: Any, field: str, max_length: int) -> str:
    if value is None:
        raise ValidationException(f"{field} is required")
    cleaned = " ".join(str(value).split())
    if not cleaned:
        raise ValidationException(f"{field} is required")
    if len(cleaned) > max_length:
        raise ValidationException(f"{field} must be {max_length} characters or fewer")
    return cleaned


def _optional_text(value: Any, field: str, max_length: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        return None
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationException(f"{field} must be {max_length} characters or fewer")
    return cleaned


def _to_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationException(f"{field} must be true or false")
    return value


def _to_int(
    value: Any, field: str, minimum: Optional[int] = None, maximum: Optional[int] = None
) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValidationException(f"{field} must be an integer")
    if isinstance(value, float) and not value.is_integer():
        raise ValidationException(f"{field} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationException(f"{field} must be an integer") from exc
    if minimum is not None and number < minimum:
        raise ValidationException(f"{field} must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ValidationException(f"{field} must be <= {maximum}")
    return number


def _to_money(value: Any, field: str, *, allow_negative: bool = False) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationException(f"{field} must be a valid amount") from exc
    if amount < 0 and not allow_negative:
        raise ValidationException(f"{field} cannot be negative")
    if abs(amount) >= Decimal("10000000000"):
        raise ValidationException(f"{field} is too large")
    return amount


def _to_tax_rate(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        rate = Decimal(str(value)).quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationException("tax_rate must be a valid rate") from exc
    if rate < 0 or rate > 1:
        raise ValidationException("tax_rate must be between 0 and 1")
    return rate


def _normalize_tags(value: Any) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise ValidationException("tags must be a list of strings")
    tags: List[str] = []
    seen: Set[str] = set()
    for raw in value:
        if raw is None:
            continue
        tag = " ".join(str(raw).split())
        if not tag:
            continue
        if len(tag) > 60:
            raise ValidationException("Each tag must be 60 characters or fewer")
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag)
    if len(tags) > 50:
        raise ValidationException("An item can have at most 50 tags")
    return tags


def _json_object(value: Any, field: str) -> Dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationException(f"{field} must be a JSON object")
    return value


def _option_values(value: Any, field: str = "option_values") -> Dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationException(f"{field} must map option names to values")
    result: Dict[str, str] = {}
    for raw_key, raw_value in value.items():
        key = " ".join(str(raw_key).split())
        if not key:
            raise ValidationException(f"{field} keys cannot be blank")
        if raw_value is None or not str(raw_value).strip():
            raise ValidationException(f'{field}["{key}"] cannot be blank')
        result[key] = " ".join(str(raw_value).split())
    return result


def _normalize_sku(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip().upper()
    if not cleaned:
        return None
    if len(cleaned) > 100:
        raise ValidationException("SKU must be 100 characters or fewer")
    return cleaned


def _slugify(name: str, fallback: str) -> str:
    slug = _SLUG_CLEANUP.sub("_", name.strip().lower()).strip("_")
    return slug or fallback


async def _unique_slug(
    cur: Any, table: str, tenant_id: str, base: str, max_length: int
) -> str:
    """Pick the first free ``slug`` for the tenant (``base``, ``base_2``, ...)."""
    base = base[:max_length].strip("_") or "item"
    candidate = base
    suffix = 2
    while True:
        await cur.execute(
            f"SELECT 1 FROM {table} WHERE tenant_id = %s AND slug = %s LIMIT 1",
            (tenant_id, candidate),
        )
        if await cur.fetchone() is None:
            return candidate
        tail = f"_{suffix}"
        candidate = f"{base[: max_length - len(tail)].rstrip('_')}{tail}"
        suffix += 1


# ---------------------------------------------------------------------------
# Nested payload preparation (validation before persistence)
# ---------------------------------------------------------------------------


def _variant_base(row: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    if row is None:
        return {
            "title": None,
            "option_values": {},
            "sku": None,
            "barcode": None,
            "price": None,
            "compare_at_price": None,
            "cost_price": None,
            "stock_quantity": None,
            "weight_grams": None,
            "duration_minutes": None,
            "attributes": {},
            "is_default": False,
            "is_active": True,
            "position": 0,
        }
    return {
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
    }


def _apply_variant_fields(target: Dict[str, Any], entry: Mapping[str, Any]) -> None:
    if "title" in entry:
        target["title"] = (
            _label(entry["title"], "Variant title", 200)
            if entry["title"] is not None
            else None
        )
    if "option_values" in entry:
        target["option_values"] = _option_values(entry["option_values"])
    if "sku" in entry:
        target["sku"] = _normalize_sku(entry["sku"])
    if "barcode" in entry:
        target["barcode"] = _optional_text(entry["barcode"], "barcode", 64)
    if "price" in entry:
        target["price"] = _to_money(entry["price"], "price")
    if "compare_at_price" in entry:
        target["compare_at_price"] = _to_money(
            entry["compare_at_price"], "compare_at_price"
        )
    if "cost_price" in entry:
        target["cost_price"] = _to_money(entry["cost_price"], "cost_price")
    for field in ("stock_quantity", "weight_grams", "duration_minutes"):
        if field in entry:
            target[field] = _to_int(entry[field], field, minimum=0)
    if "attributes" in entry:
        target["attributes"] = _json_object(entry["attributes"], "variant attributes")
    if "is_default" in entry:
        target["is_default"] = _to_bool(entry["is_default"], "is_default")
    if "is_active" in entry:
        target["is_active"] = _to_bool(entry["is_active"], "is_active")
    if "position" in entry:
        target["position"] = _to_int(entry["position"], "position") or 0


def _validate_variant_set(
    variants: List[Dict[str, Any]], option_names: List[str]
) -> None:
    """Enforce default-variant, option consistency, title and SKU rules."""
    if not variants:
        raise ValidationException("An item must have at least one variant")
    titles: Set[str] = set()
    skus: Set[str] = set()
    for variant in variants:
        if not variant["title"]:
            raise ValidationException("Variant title is required")
        title_key = variant["title"].casefold()
        if title_key in titles:
            raise ValidationException(
                f'Duplicate variant title "{variant["title"]}"'
            )
        titles.add(title_key)

        values = variant["option_values"] or {}
        if option_names:
            unknown = [k for k in values.keys() if k not in option_names]
            if unknown:
                raise ValidationException(
                    f'Variant "{variant["title"]}" has unknown option(s): '
                    f'{", ".join(sorted(unknown))}'
                )
            missing = [
                name for name in option_names if not str(values.get(name, "")).strip()
            ]
            if missing:
                raise ValidationException(
                    f'Variant "{variant["title"]}" is missing option value(s): '
                    f'{", ".join(missing)}'
                )
        elif values:
            raise ValidationException(
                f'Variant "{variant["title"]}" has option values but the item '
                "declares no options"
            )

        sku = variant["sku"]
        if sku:
            sku_key = sku.upper()
            if sku_key in skus:
                raise ValidationException(f'Duplicate SKU "{sku_key}"')
            skus.add(sku_key)

        price = variant["price"]
        compare_at = variant["compare_at_price"]
        if price is not None and compare_at is not None and compare_at < price:
            raise ValidationException(
                f'Variant "{variant["title"]}" compare_at_price cannot be lower than price'
            )

    defaults = sum(1 for variant in variants if variant["is_default"])
    if defaults > 1:
        raise ValidationException("Only one variant can be the default")
    if defaults == 0:
        variants[0]["is_default"] = True


def _merge_variants(
    existing: List[Mapping[str, Any]],
    entries: List[Mapping[str, Any]],
    option_names: List[str],
) -> Tuple[List[Dict[str, Any]], List[Any]]:
    existing_by_id = {str(row["id"]): row for row in existing}
    referenced: Set[str] = set()
    merged: List[Dict[str, Any]] = []
    for index, entry in enumerate(entries):
        entry_id = entry.get("id")
        if entry_id is not None:
            key = str(entry_id)
            if key not in existing_by_id:
                raise BusinessLogicException(
                    "Variant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                )
            if key in referenced:
                raise ValidationException("Duplicate variant id in payload")
            referenced.add(key)
            values = _variant_base(existing_by_id[key])
        else:
            values = _variant_base()
            if "position" not in entry:
                values["position"] = index
        _apply_variant_fields(values, entry)
        values["id"] = entry_id
        merged.append(values)

    if not merged:
        if existing:
            raise ValidationException("An item must have at least one variant")
        if option_names:
            raise ValidationException(
                "Provide variants for each option combination when options are declared"
            )
        defaults = _variant_base()
        defaults["title"] = "Default"
        defaults["is_default"] = True
        defaults["id"] = None
        merged = [defaults]
    elif len(merged) == 1 and not merged[0]["title"]:
        merged[0]["title"] = "Default"

    _validate_variant_set(merged, option_names)
    delete_ids = [row["id"] for row in existing if str(row["id"]) not in referenced]
    return merged, delete_ids


def _image_base(row: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    if row is None:
        return {
            "variant_id": None,
            "url": None,
            "storage_path": None,
            "alt_text": None,
            "mime_type": None,
            "width": None,
            "height": None,
            "size_bytes": None,
            "checksum_sha256": None,
            "position": 0,
            "is_primary": False,
        }
    return {
        "variant_id": row["variant_id"],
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
    }


def _validate_media_url(value: Any, field: str) -> str:
    url = _optional_text(value, field)
    if not url:
        raise ValidationException(f"{field} is required")
    if len(url) > 2000:
        raise ValidationException(f"{field} is too long")
    if not (
        url.startswith("http://") or url.startswith("https://") or url.startswith("/")
    ):
        raise ValidationException(
            f"{field} must be an absolute http(s) URL or an app-relative path"
        )
    return url


def _apply_image_fields(target: Dict[str, Any], entry: Mapping[str, Any]) -> None:
    if "variant_id" in entry:
        target["variant_id"] = entry["variant_id"]
    if "url" in entry:
        target["url"] = _validate_media_url(entry["url"], "Image url")
    if "storage_path" in entry:
        target["storage_path"] = _optional_text(entry["storage_path"], "storage_path")
    if "alt_text" in entry:
        target["alt_text"] = _optional_text(entry["alt_text"], "alt_text", 255)
    if "mime_type" in entry:
        target["mime_type"] = _optional_text(entry["mime_type"], "mime_type", 80)
    for field in ("width", "height", "size_bytes"):
        if field in entry:
            target[field] = _to_int(entry[field], field, minimum=0)
    if "checksum_sha256" in entry:
        checksum = _optional_text(entry["checksum_sha256"], "checksum_sha256")
        if checksum is not None:
            checksum = checksum.lower()
            if not _HEX64.match(checksum):
                raise ValidationException(
                    "checksum_sha256 must be 64 hex characters"
                )
        target["checksum_sha256"] = checksum
    if "position" in entry:
        target["position"] = _to_int(entry["position"], "position") or 0
    if "is_primary" in entry:
        target["is_primary"] = _to_bool(entry["is_primary"], "is_primary")


def _merge_images(
    existing: List[Mapping[str, Any]],
    entries: List[Mapping[str, Any]],
    variant_ids: Set[str],
) -> Tuple[List[Dict[str, Any]], List[Mapping[str, Any]]]:
    existing_by_id = {str(row["id"]): row for row in existing}
    referenced: Set[str] = set()
    merged: List[Dict[str, Any]] = []
    for index, entry in enumerate(entries):
        entry_id = entry.get("id")
        if entry_id is not None:
            key = str(entry_id)
            if key not in existing_by_id:
                raise BusinessLogicException(
                    "Image not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                )
            if key in referenced:
                raise ValidationException("Duplicate image id in payload")
            referenced.add(key)
            values = _image_base(existing_by_id[key])
        else:
            values = _image_base()
            if "position" not in entry:
                values["position"] = index
        _apply_image_fields(values, entry)
        values["id"] = entry_id
        if not values["url"]:
            raise ValidationException("Image url is required")
        variant_id = values["variant_id"]
        if variant_id is not None and str(variant_id) not in variant_ids:
            raise BusinessLogicException(
                "Variant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        merged.append(values)

    item_primaries = [
        row for row in merged if row["is_primary"] and row["variant_id"] is None
    ]
    if len(item_primaries) > 1:
        raise ValidationException("Only one item-level primary image is allowed")
    variant_primaries: Set[str] = set()
    for row in merged:
        if row["is_primary"] and row["variant_id"] is not None:
            key = str(row["variant_id"])
            if key in variant_primaries:
                raise ValidationException(
                    "Only one primary image is allowed per variant"
                )
            variant_primaries.add(key)

    delete_rows = [row for row in existing if str(row["id"]) not in referenced]
    return merged, delete_rows


def _modifier_option_base(row: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    if row is None:
        return {
            "name": None,
            "price_delta": Decimal("0.00"),
            "is_default": False,
            "is_active": True,
            "position": 0,
        }
    return {
        "name": row["name"],
        "price_delta": row["price_delta"],
        "is_default": row["is_default"],
        "is_active": row["is_active"],
        "position": row["position"],
    }


def _apply_modifier_option_fields(
    target: Dict[str, Any], entry: Mapping[str, Any]
) -> None:
    if "name" in entry:
        target["name"] = (
            _label(entry["name"], "Modifier option name", 100)
            if entry["name"] is not None
            else None
        )
    if "price_delta" in entry:
        target["price_delta"] = _to_money(
            entry["price_delta"], "price_delta", allow_negative=True
        ) or Decimal("0.00")
    if "is_default" in entry:
        target["is_default"] = _to_bool(entry["is_default"], "is_default")
    if "is_active" in entry:
        target["is_active"] = _to_bool(entry["is_active"], "is_active")
    if "position" in entry:
        target["position"] = _to_int(entry["position"], "position") or 0


def _merge_modifier_options(
    existing: List[Mapping[str, Any]],
    entries: List[Mapping[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Any]]:
    existing_by_id = {str(row["id"]): row for row in existing}
    referenced: Set[str] = set()
    merged: List[Dict[str, Any]] = []
    for index, entry in enumerate(entries):
        entry_id = entry.get("id")
        if entry_id is not None:
            key = str(entry_id)
            if key not in existing_by_id:
                raise BusinessLogicException(
                    "Modifier option not found",
                    error_code=ErrorCode.RESOURCE_NOT_FOUND,
                )
            if key in referenced:
                raise ValidationException("Duplicate modifier option id in payload")
            referenced.add(key)
            values = _modifier_option_base(existing_by_id[key])
        else:
            values = _modifier_option_base()
            if "position" not in entry:
                values["position"] = index
        _apply_modifier_option_fields(values, entry)
        values["id"] = entry_id
        if not values["name"]:
            raise ValidationException("Modifier option name is required")
        merged.append(values)

    seen_names: Set[str] = set()
    for option in merged:
        key = option["name"].casefold()
        if key in seen_names:
            raise ValidationException(
                f'Duplicate modifier option name "{option["name"]}"'
            )
        seen_names.add(key)

    delete_ids = [row["id"] for row in existing if str(row["id"]) not in referenced]
    return merged, delete_ids


def _group_base(row: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    if row is None:
        return {
            "name": None,
            "selection_type": "single",
            "is_required": False,
            "min_select": 0,
            "max_select": None,
            "position": 0,
        }
    return {
        "name": row["name"],
        "selection_type": row["selection_type"],
        "is_required": row["is_required"],
        "min_select": row["min_select"],
        "max_select": row["max_select"],
        "position": row["position"],
    }


def _apply_group_fields(target: Dict[str, Any], entry: Mapping[str, Any]) -> None:
    if "name" in entry:
        target["name"] = (
            _label(entry["name"], "Modifier group name", 100)
            if entry["name"] is not None
            else None
        )
    if "selection_type" in entry:
        selection = entry["selection_type"]
        if selection not in _SELECTION_TYPES:
            raise ValidationException("selection_type must be 'single' or 'multiple'")
        target["selection_type"] = selection
    if "is_required" in entry:
        target["is_required"] = _to_bool(entry["is_required"], "is_required")
    if "min_select" in entry:
        target["min_select"] = (
            0 if entry["min_select"] is None else _to_int(entry["min_select"], "min_select", minimum=0)
        )
    if "max_select" in entry:
        target["max_select"] = _to_int(entry["max_select"], "max_select", minimum=0)
    if "position" in entry:
        target["position"] = _to_int(entry["position"], "position") or 0


def _normalize_modifier_group(group: Dict[str, Any]) -> None:
    if not group["name"]:
        raise ValidationException("Modifier group name is required")
    name = group["name"]
    if group["selection_type"] == "single":
        if group["max_select"] is not None and group["max_select"] > 1:
            raise ValidationException(
                f'Modifier group "{name}" is single-select so max_select cannot exceed 1'
            )
        group["max_select"] = 1
    if group["is_required"] and group["min_select"] < 1:
        group["min_select"] = 1
    if group["max_select"] is not None and group["max_select"] < group["min_select"]:
        raise ValidationException(
            f'Modifier group "{name}": max_select must be >= min_select'
        )


def _prepare_item_updates(
    payload: Mapping[str, Any], current: Optional[Mapping[str, Any]]
) -> Dict[str, Any]:
    """Validate/normalize scalar item fields present in ``payload``."""
    updates: Dict[str, Any] = {}
    if "item_type" in payload:
        value = payload["item_type"]
        if value not in _ITEM_TYPES:
            raise ValidationException("item_type must be 'product' or 'service'")
        updates["item_type"] = value
    if "name" in payload:
        updates["name"] = _label(payload["name"], "name", 200)
    if "status" in payload:
        value = payload["status"]
        if value not in _STATUSES:
            raise ValidationException("status must be 'draft', 'active' or 'archived'")
        updates["status"] = value
    if "currency" in payload:
        value = payload["currency"]
        if value is None or str(value).strip().upper() not in SUPPORTED_CURRENCIES:
            raise ValidationException(
                f"currency must be one of {', '.join(SUPPORTED_CURRENCIES)}"
            )
        updates["currency"] = str(value).strip().upper()
    if "category_id" in payload:
        updates["category_id"] = payload["category_id"]
    if "short_description" in payload:
        updates["short_description"] = _optional_text(
            payload["short_description"], "short_description", 500
        )
    if "description" in payload:
        updates["description"] = _optional_text(payload["description"], "description")
    if "brand" in payload:
        updates["brand"] = _optional_text(payload["brand"], "brand", 150)
    for flag in _FLAG_FIELDS:
        if flag in payload:
            updates[flag] = _to_bool(payload[flag], flag)
    if "tax_rate" in payload:
        updates["tax_rate"] = _to_tax_rate(payload["tax_rate"])
    if "duration_minutes" in payload:
        updates["duration_minutes"] = _to_int(
            payload["duration_minutes"], "duration_minutes", minimum=0
        )
    if "buffer_minutes" in payload:
        updates["buffer_minutes"] = _to_int(
            payload["buffer_minutes"], "buffer_minutes", minimum=0
        )
    if "location_type" in payload:
        value = payload["location_type"]
        if value is not None and value not in _LOCATION_TYPES:
            raise ValidationException(
                "location_type must be 'on_site', 'remote' or 'customer_location'"
            )
        updates["location_type"] = value
    if "deposit_amount" in payload:
        updates["deposit_amount"] = _to_money(
            payload["deposit_amount"], "deposit_amount"
        )
    if "cancellation_policy" in payload:
        updates["cancellation_policy"] = _optional_text(
            payload["cancellation_policy"], "cancellation_policy"
        )
    if "tags" in payload:
        updates["tags"] = _normalize_tags(payload["tags"])
    if "attributes" in payload:
        updates["attributes"] = _json_object(payload["attributes"], "attributes")

    effective_type = updates.get(
        "item_type", current["item_type"] if current is not None else "product"
    )
    effective_shipping = updates.get(
        "requires_shipping",
        current["requires_shipping"] if current is not None else False,
    )
    if effective_type == "service" and effective_shipping:
        raise ValidationException("Services cannot require shipping")
    return updates


def _detect_image_mime(extension: str, data: bytes) -> Optional[str]:
    if extension in ("jpg", "jpeg"):
        return "image/jpeg" if data.startswith(b"\xff\xd8\xff") else None
    if extension == "png":
        return "image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else None
    if extension == "gif":
        return "image/gif" if data.startswith((b"GIF87a", b"GIF89a")) else None
    if extension == "webp":
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return None
    return None


class CatalogService:
    """CRUD and search for a tenant's products & services catalog."""

    def __init__(self) -> None:
        self._storage = None

    @property
    def storage(self):
        if self._storage is None:
            self._storage = build_storage_adapter()
        return self._storage

    # -- low-level loaders -------------------------------------------------

    @staticmethod
    async def _tenant_default_currency(cur: Any, tenant_id: str) -> str:
        await cur.execute(
            "SELECT default_currency FROM tenants WHERE id = %s", (tenant_id,)
        )
        row = await cur.fetchone()
        if row is None:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return row["default_currency"] or DEFAULT_CURRENCY

    @staticmethod
    async def _assert_category(cur: Any, tenant_id: str, category_id: Any) -> None:
        await cur.execute(
            "SELECT 1 FROM catalog_categories WHERE id = %s AND tenant_id = %s",
            (category_id, tenant_id),
        )
        if await cur.fetchone() is None:
            raise BusinessLogicException(
                "Category not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

    @staticmethod
    async def _load_item_options(cur: Any, tenant_id: str, item_id: Any) -> List[Dict[str, Any]]:
        await cur.execute(
            f"""
            SELECT {OPTION_PUBLIC_COLUMNS} FROM catalog_item_options
            WHERE tenant_id = %s AND item_id = %s
            ORDER BY position ASC, lower(name) ASC, id ASC
            """,
            (tenant_id, item_id),
        )
        return list(await cur.fetchall())

    @staticmethod
    async def _load_variants(cur: Any, tenant_id: str, item_id: Any) -> List[Dict[str, Any]]:
        await cur.execute(
            f"""
            SELECT {VARIANT_PUBLIC_COLUMNS} FROM catalog_variants
            WHERE tenant_id = %s AND item_id = %s
            ORDER BY position ASC, lower(title) ASC, id ASC
            """,
            (tenant_id, item_id),
        )
        return list(await cur.fetchall())

    @staticmethod
    async def _load_images(cur: Any, tenant_id: str, item_id: Any) -> List[Dict[str, Any]]:
        await cur.execute(
            f"""
            SELECT {IMAGE_PUBLIC_COLUMNS} FROM catalog_item_images
            WHERE tenant_id = %s AND item_id = %s
            ORDER BY position ASC, created_at ASC, id ASC
            """,
            (tenant_id, item_id),
        )
        return list(await cur.fetchall())

    @staticmethod
    async def _load_modifier_groups(
        cur: Any, tenant_id: str, item_id: Any
    ) -> List[Dict[str, Any]]:
        await cur.execute(
            f"""
            SELECT {MODIFIER_GROUP_PUBLIC_COLUMNS} FROM catalog_modifier_groups
            WHERE tenant_id = %s AND item_id = %s
            ORDER BY position ASC, lower(name) ASC, id ASC
            """,
            (tenant_id, item_id),
        )
        return list(await cur.fetchall())

    @staticmethod
    async def _load_modifier_options_by_group(
        cur: Any, tenant_id: str, group_ids: List[Any]
    ) -> Dict[str, List[Dict[str, Any]]]:
        if not group_ids:
            return {}
        await cur.execute(
            f"""
            SELECT {MODIFIER_OPTION_PUBLIC_COLUMNS} FROM catalog_modifier_options
            WHERE tenant_id = %s AND group_id = ANY(%s)
            ORDER BY position ASC, lower(name) ASC, id ASC
            """,
            (tenant_id, search_sql.uuid_list(group_ids)),
        )
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for row in await cur.fetchall():
            grouped.setdefault(str(row["group_id"]), []).append(row)
        return grouped

    async def _load_aggregates(
        self, cur: Any, tenant_id: str, item_rows: List[Mapping[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Assemble full item aggregates for a page of item rows."""
        if not item_rows:
            return []
        ids_param = search_sql.uuid_list([row["id"] for row in item_rows])

        await cur.execute(
            f"""
            SELECT {OPTION_PUBLIC_COLUMNS} FROM catalog_item_options
            WHERE tenant_id = %s AND item_id = ANY(%s)
            ORDER BY position ASC, lower(name) ASC, id ASC
            """,
            (tenant_id, ids_param),
        )
        options = list(await cur.fetchall())

        await cur.execute(
            f"""
            SELECT {VARIANT_PUBLIC_COLUMNS} FROM catalog_variants
            WHERE tenant_id = %s AND item_id = ANY(%s)
            ORDER BY position ASC, lower(title) ASC, id ASC
            """,
            (tenant_id, ids_param),
        )
        variants = list(await cur.fetchall())

        await cur.execute(
            f"""
            SELECT {IMAGE_PUBLIC_COLUMNS} FROM catalog_item_images
            WHERE tenant_id = %s AND item_id = ANY(%s)
            ORDER BY position ASC, created_at ASC, id ASC
            """,
            (tenant_id, ids_param),
        )
        images = list(await cur.fetchall())

        await cur.execute(
            f"""
            SELECT {MODIFIER_GROUP_PUBLIC_COLUMNS} FROM catalog_modifier_groups
            WHERE tenant_id = %s AND item_id = ANY(%s)
            ORDER BY position ASC, lower(name) ASC, id ASC
            """,
            (tenant_id, ids_param),
        )
        groups = list(await cur.fetchall())
        options_by_group = await self._load_modifier_options_by_group(
            cur, tenant_id, [row["id"] for row in groups]
        )

        await cur.execute(
            search_sql.DERIVED_VARIANT_STATS_SQL, (tenant_id, ids_param)
        )
        stats = {str(row["item_id"]): row for row in await cur.fetchall()}

        options_by_item: Dict[str, List[Any]] = {}
        for row in options:
            options_by_item.setdefault(str(row["item_id"]), []).append(row)
        variants_by_item: Dict[str, List[Any]] = {}
        for row in variants:
            variants_by_item.setdefault(str(row["item_id"]), []).append(row)
        images_by_item: Dict[str, List[Any]] = {}
        for row in images:
            images_by_item.setdefault(str(row["item_id"]), []).append(row)
        groups_by_item: Dict[str, List[Any]] = {}
        for row in groups:
            groups_by_item.setdefault(str(row["item_id"]), []).append(row)

        aggregates: List[Dict[str, Any]] = []
        for row in item_rows:
            item = serialize_item(row)
            item_id = item["id"]
            stat = stats.get(item_id)
            item["price_min"] = stat["price_min"] if stat else None
            item["price_max"] = stat["price_max"] if stat else None
            item["variant_count"] = int(stat["variant_count"]) if stat else 0
            item["has_discount"] = bool(stat["has_discount"]) if stat else False
            item["options"] = [
                serialize_option(opt) for opt in options_by_item.get(item_id, [])
            ]
            item["variants"] = [
                serialize_variant(var) for var in variants_by_item.get(item_id, [])
            ]
            item["images"] = [
                serialize_image(img) for img in images_by_item.get(item_id, [])
            ]
            item_groups: List[Dict[str, Any]] = []
            for group_row in groups_by_item.get(item_id, []):
                group = serialize_modifier_group(group_row)
                group["options"] = [
                    serialize_modifier_option(opt)
                    for opt in options_by_group.get(group["id"], [])
                ]
                item_groups.append(group)
            item["modifier_groups"] = item_groups
            aggregates.append(item)
        return aggregates

    # -- nested writers ----------------------------------------------------

    async def _replace_options(
        self,
        cur: Any,
        tenant_id: str,
        item_id: Any,
        entries: List[Mapping[str, Any]],
        existing: List[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        existing_by_id = {str(row["id"]): row for row in existing}
        referenced: Set[str] = set()
        merged: List[Dict[str, Any]] = []
        for index, entry in enumerate(entries):
            entry_id = entry.get("id")
            if entry_id is not None:
                key = str(entry_id)
                if key not in existing_by_id:
                    raise BusinessLogicException(
                        "Option not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                    )
                if key in referenced:
                    raise ValidationException("Duplicate option id in payload")
                referenced.add(key)
                base = {
                    "name": existing_by_id[key]["name"],
                    "position": existing_by_id[key]["position"],
                }
            else:
                base = {"name": None, "position": index}
            if "name" in entry:
                base["name"] = (
                    _label(entry["name"], "Option name", 80)
                    if entry["name"] is not None
                    else None
                )
            if "position" in entry and entry["position"] is not None:
                base["position"] = _to_int(entry["position"], "position") or 0
            if not base["name"]:
                raise ValidationException("Option name is required")
            base["id"] = entry_id
            merged.append(base)

        if len(merged) > _MAX_OPTIONS:
            raise ValidationException(
                f"An item can have at most {_MAX_OPTIONS} variant options"
            )
        seen: Set[str] = set()
        for option in merged:
            key = option["name"].casefold()
            if key in seen:
                raise ValidationException(f'Duplicate option name "{option["name"]}"')
            seen.add(key)

        removed_ids = [
            row["id"] for row in existing if str(row["id"]) not in referenced
        ]
        if removed_ids:
            await cur.execute(
                """
                DELETE FROM catalog_item_options
                WHERE tenant_id = %s AND item_id = %s AND id = ANY(%s)
                """,
                (tenant_id, item_id, search_sql.uuid_list(removed_ids)),
            )
        for option in merged:
            if option["id"] is not None:
                await cur.execute(
                    """
                    UPDATE catalog_item_options SET name = %s, position = %s
                    WHERE id = %s AND tenant_id = %s AND item_id = %s
                    """,
                    (option["name"], option["position"], option["id"], tenant_id, item_id),
                )
            else:
                await cur.execute(
                    """
                    INSERT INTO catalog_item_options (tenant_id, item_id, name, position)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (tenant_id, item_id, option["name"], option["position"]),
                )
        return await self._load_item_options(cur, tenant_id, item_id)

    async def _collect_variant_image_paths(
        self, cur: Any, tenant_id: str, item_id: Any, variant_ids: List[Any]
    ) -> List[str]:
        await cur.execute(
            """
            SELECT storage_path FROM catalog_item_images
            WHERE tenant_id = %s AND item_id = %s
              AND variant_id = ANY(%s) AND storage_path IS NOT NULL
            """,
            (tenant_id, item_id, search_sql.uuid_list(variant_ids)),
        )
        return [row["storage_path"] for row in await cur.fetchall()]

    async def _write_variants(
        self,
        cur: Any,
        tenant_id: str,
        item_id: Any,
        merged: List[Dict[str, Any]],
        delete_ids: List[Any],
    ) -> None:
        if delete_ids:
            await cur.execute(
                "DELETE FROM catalog_variants WHERE tenant_id = %s AND item_id = %s AND id = ANY(%s)",
                (tenant_id, item_id, search_sql.uuid_list(delete_ids)),
            )
        # Clearing default/SKU first avoids transient unique-index conflicts
        # while swapping flags or SKUs within one replace batch.
        await cur.execute(
            "UPDATE catalog_variants SET is_default = false, sku = NULL WHERE tenant_id = %s AND item_id = %s",
            (tenant_id, item_id),
        )
        for variant in merged:
            values = (
                variant["title"],
                Jsonb(variant["option_values"] or {}),
                variant["sku"],
                variant["barcode"],
                variant["price"],
                variant["compare_at_price"],
                variant["cost_price"],
                variant["stock_quantity"],
                variant["weight_grams"],
                variant["duration_minutes"],
                Jsonb(variant["attributes"] or {}),
                variant["is_default"],
                variant["is_active"],
                variant["position"],
            )
            if variant["id"] is not None:
                await cur.execute(
                    """
                    UPDATE catalog_variants SET
                        title = %s, option_values = %s, sku = %s, barcode = %s,
                        price = %s, compare_at_price = %s, cost_price = %s,
                        stock_quantity = %s, weight_grams = %s, duration_minutes = %s,
                        attributes = %s, is_default = %s, is_active = %s, position = %s
                    WHERE id = %s AND tenant_id = %s AND item_id = %s
                    """,
                    (*values, variant["id"], tenant_id, item_id),
                )
            else:
                await cur.execute(
                    """
                    INSERT INTO catalog_variants (
                        tenant_id, item_id, title, option_values, sku, barcode,
                        price, compare_at_price, cost_price, stock_quantity,
                        weight_grams, duration_minutes, attributes, is_default,
                        is_active, position
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (tenant_id, item_id, *values),
                )

    async def _write_images(
        self,
        cur: Any,
        tenant_id: str,
        item_id: Any,
        merged: List[Dict[str, Any]],
        delete_rows: List[Mapping[str, Any]],
    ) -> List[str]:
        removed_paths = [
            row["storage_path"] for row in delete_rows if row.get("storage_path")
        ]
        if delete_rows:
            await cur.execute(
                "DELETE FROM catalog_item_images WHERE tenant_id = %s AND item_id = %s AND id = ANY(%s)",
                (
                    tenant_id,
                    item_id,
                    search_sql.uuid_list([row["id"] for row in delete_rows]),
                ),
            )
        await cur.execute(
            "UPDATE catalog_item_images SET is_primary = false WHERE tenant_id = %s AND item_id = %s",
            (tenant_id, item_id),
        )
        for image in merged:
            values = (
                image["variant_id"],
                image["url"],
                image["storage_path"],
                image["alt_text"],
                image["mime_type"],
                image["width"],
                image["height"],
                image["size_bytes"],
                image["checksum_sha256"],
                image["position"],
                image["is_primary"],
            )
            if image["id"] is not None:
                await cur.execute(
                    """
                    UPDATE catalog_item_images SET
                        variant_id = %s, url = %s, storage_path = %s, alt_text = %s,
                        mime_type = %s, width = %s, height = %s, size_bytes = %s,
                        checksum_sha256 = %s, position = %s, is_primary = %s
                    WHERE id = %s AND tenant_id = %s AND item_id = %s
                    """,
                    (*values, image["id"], tenant_id, item_id),
                )
            else:
                await cur.execute(
                    """
                    INSERT INTO catalog_item_images (
                        tenant_id, item_id, variant_id, url, storage_path, alt_text,
                        mime_type, width, height, size_bytes, checksum_sha256,
                        position, is_primary
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (tenant_id, item_id, *values),
                )
        return removed_paths

    async def _write_modifier_options(
        self,
        cur: Any,
        tenant_id: str,
        group_id: Any,
        merged: List[Dict[str, Any]],
        delete_ids: List[Any],
    ) -> None:
        if delete_ids:
            await cur.execute(
                "DELETE FROM catalog_modifier_options WHERE tenant_id = %s AND group_id = %s AND id = ANY(%s)",
                (tenant_id, group_id, search_sql.uuid_list(delete_ids)),
            )
        for option in merged:
            values = (
                option["name"],
                option["price_delta"],
                option["is_default"],
                option["is_active"],
                option["position"],
            )
            if option["id"] is not None:
                await cur.execute(
                    """
                    UPDATE catalog_modifier_options SET
                        name = %s, price_delta = %s, is_default = %s,
                        is_active = %s, position = %s
                    WHERE id = %s AND tenant_id = %s AND group_id = %s
                    """,
                    (*values, option["id"], tenant_id, group_id),
                )
            else:
                await cur.execute(
                    """
                    INSERT INTO catalog_modifier_options (
                        tenant_id, group_id, name, price_delta, is_default,
                        is_active, position
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (tenant_id, group_id, *values),
                )

    async def _replace_modifier_groups(
        self,
        cur: Any,
        tenant_id: str,
        item_id: Any,
        entries: List[Mapping[str, Any]],
        existing_groups: List[Mapping[str, Any]],
        existing_options: Dict[str, List[Mapping[str, Any]]],
    ) -> None:
        existing_by_id = {str(row["id"]): row for row in existing_groups}
        referenced: Set[str] = set()
        for entry in entries:
            entry_id = entry.get("id")
            if entry_id is None:
                continue
            key = str(entry_id)
            if key not in existing_by_id:
                raise BusinessLogicException(
                    "Modifier group not found",
                    error_code=ErrorCode.RESOURCE_NOT_FOUND,
                )
            if key in referenced:
                raise ValidationException("Duplicate modifier group id in payload")
            referenced.add(key)

        delete_group_ids = [
            row["id"] for row in existing_groups if str(row["id"]) not in referenced
        ]
        if delete_group_ids:
            await cur.execute(
                "DELETE FROM catalog_modifier_groups WHERE tenant_id = %s AND item_id = %s AND id = ANY(%s)",
                (tenant_id, item_id, search_sql.uuid_list(delete_group_ids)),
            )

        seen_names: Set[str] = set()
        for index, entry in enumerate(entries):
            entry_id = entry.get("id")
            key = str(entry_id) if entry_id is not None else None
            if key is not None:
                base = _group_base(existing_by_id[key])
            else:
                base = _group_base()
                if "position" not in entry:
                    base["position"] = index
            _apply_group_fields(base, entry)
            _normalize_modifier_group(base)
            name_key = base["name"].casefold()
            if name_key in seen_names:
                raise ValidationException(
                    f'Duplicate modifier group name "{base["name"]}"'
                )
            seen_names.add(name_key)

            if key is None:
                await cur.execute(
                    """
                    INSERT INTO catalog_modifier_groups (
                        tenant_id, item_id, name, selection_type, is_required,
                        min_select, max_select, position
                    ) VALUES (%s, %s, %s, %s::modifierseltype, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        tenant_id,
                        item_id,
                        base["name"],
                        base["selection_type"],
                        base["is_required"],
                        base["min_select"],
                        base["max_select"],
                        base["position"],
                    ),
                )
                group_id = (await cur.fetchone())["id"]
                existing_for_options: List[Mapping[str, Any]] = []
            else:
                group_id = entry_id
                await cur.execute(
                    """
                    UPDATE catalog_modifier_groups SET
                        name = %s, selection_type = %s::modifierseltype,
                        is_required = %s, min_select = %s, max_select = %s,
                        position = %s
                    WHERE id = %s AND tenant_id = %s AND item_id = %s
                    """,
                    (
                        base["name"],
                        base["selection_type"],
                        base["is_required"],
                        base["min_select"],
                        base["max_select"],
                        base["position"],
                        group_id,
                        tenant_id,
                        item_id,
                    ),
                )
                existing_for_options = existing_options.get(key, [])

            if key is not None and "options" not in entry:
                continue
            merged_options, delete_option_ids = _merge_modifier_options(
                existing_for_options, entry.get("options") or []
            )
            await self._write_modifier_options(
                cur, tenant_id, group_id, merged_options, delete_option_ids
            )

    # -- item write pipeline ----------------------------------------------

    async def _insert_item(
        self, cur: Any, tenant_id: str, payload: Mapping[str, Any]
    ) -> Any:
        item_type = payload.get("item_type")
        if item_type not in _ITEM_TYPES:
            raise ValidationException("item_type must be 'product' or 'service'")
        name = _label(payload.get("name"), "name", 200)
        status = payload.get("status") or "draft"
        if status not in _STATUSES:
            raise ValidationException("status must be 'draft', 'active' or 'archived'")

        tenant_currency = await self._tenant_default_currency(cur, tenant_id)
        currency = str(payload.get("currency") or tenant_currency).strip().upper()
        if currency not in SUPPORTED_CURRENCIES:
            raise ValidationException(
                f"currency must be one of {', '.join(SUPPORTED_CURRENCIES)}"
            )

        scalar_payload = {
            key: payload[key] for key in _ITEM_SCALAR_KEYS if key in payload
        }
        updates = _prepare_item_updates(
            scalar_payload,
            {"item_type": item_type, "requires_shipping": False},
        )
        category_id = updates.get("category_id")
        if category_id is not None:
            await self._assert_category(cur, tenant_id, category_id)

        slug = await _unique_slug(
            cur, "catalog_items", tenant_id, _slugify(name, "item"), 220
        )
        await cur.execute(
            """
            INSERT INTO catalog_items (
                tenant_id, item_type, name, slug, short_description, description,
                brand, status, currency, taxable, tax_rate, track_inventory,
                requires_shipping, is_digital, is_bookable, duration_minutes,
                buffer_minutes, location_type, deposit_required, deposit_amount,
                cancellation_policy, is_featured, tags, attributes, category_id
            ) VALUES (
                %s, %s::catalogitemtype, %s, %s, %s, %s, %s,
                %s::catalogitemstatus, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s::servicelocationtype, %s, %s,
                %s, %s, %s, %s, %s
            ) RETURNING id
            """,
            (
                tenant_id,
                item_type,
                name,
                slug,
                updates.get("short_description"),
                updates.get("description"),
                updates.get("brand"),
                status,
                currency,
                updates.get("taxable", True),
                updates.get("tax_rate"),
                updates.get("track_inventory", False),
                updates.get("requires_shipping", False),
                updates.get("is_digital", False),
                updates.get("is_bookable", False),
                updates.get("duration_minutes"),
                updates.get("buffer_minutes"),
                updates.get("location_type"),
                updates.get("deposit_required", False),
                updates.get("deposit_amount"),
                updates.get("cancellation_policy"),
                updates.get("is_featured", False),
                updates.get("tags", []),
                Jsonb(updates.get("attributes", {})),
                category_id,
            ),
        )
        item_id = (await cur.fetchone())["id"]

        option_rows = await self._replace_options(
            cur, tenant_id, item_id, list(payload.get("options") or []), []
        )
        option_names = [row["name"] for row in option_rows]

        merged_variants, _ = _merge_variants(
            [], list(payload.get("variants") or []), option_names
        )
        await self._write_variants(cur, tenant_id, item_id, merged_variants, [])

        image_entries = list(payload.get("images") or [])
        if image_entries:
            await cur.execute(
                "SELECT id FROM catalog_variants WHERE tenant_id = %s AND item_id = %s",
                (tenant_id, item_id),
            )
            variant_ids = {str(row["id"]) for row in await cur.fetchall()}
            merged_images, delete_rows = _merge_images(
                [], image_entries, variant_ids
            )
            await self._write_images(cur, tenant_id, item_id, merged_images, delete_rows)

        await self._replace_modifier_groups(
            cur,
            tenant_id,
            item_id,
            list(payload.get("modifier_groups") or []),
            [],
            {},
        )
        return item_id

    async def _update_item(
        self,
        cur: Any,
        tenant_id: str,
        item_id: Any,
        payload: Mapping[str, Any],
    ) -> List[str]:
        await cur.execute(
            f"""
            SELECT {ITEM_PUBLIC_COLUMNS} FROM catalog_items
            WHERE id = %s AND tenant_id = %s FOR UPDATE
            """,
            (item_id, tenant_id),
        )
        current = await cur.fetchone()
        if current is None:
            raise BusinessLogicException(
                "Catalog item not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        storage_paths: List[str] = []

        scalar_payload = {
            key: payload[key] for key in _ITEM_SCALAR_KEYS if key in payload
        }
        updates = _prepare_item_updates(scalar_payload, current)
        if updates.get("category_id") is not None:
            await self._assert_category(cur, tenant_id, updates["category_id"])
        if updates:
            set_parts: List[str] = []
            values: List[Any] = []
            for column, value in updates.items():
                cast = _ENUM_CASTS.get(column)
                if column == "attributes":
                    values.append(Jsonb(value))
                else:
                    values.append(value)
                set_parts.append(
                    f"{column} = %s::{cast}" if cast else f"{column} = %s"
                )
            await cur.execute(
                f"UPDATE catalog_items SET {', '.join(set_parts)} "
                "WHERE id = %s AND tenant_id = %s",
                (*values, item_id, tenant_id),
            )

        if "options" in payload:
            existing_options = await self._load_item_options(cur, tenant_id, item_id)
            option_rows = await self._replace_options(
                cur,
                tenant_id,
                item_id,
                list(payload.get("options") or []),
                existing_options,
            )
        else:
            option_rows = await self._load_item_options(cur, tenant_id, item_id)
        option_names = [row["name"] for row in option_rows]

        if "variants" in payload:
            existing_variants = await self._load_variants(cur, tenant_id, item_id)
            merged_variants, delete_variant_ids = _merge_variants(
                existing_variants, list(payload.get("variants") or []), option_names
            )
            if delete_variant_ids:
                storage_paths.extend(
                    await self._collect_variant_image_paths(
                        cur, tenant_id, item_id, delete_variant_ids
                    )
                )
            await self._write_variants(
                cur, tenant_id, item_id, merged_variants, delete_variant_ids
            )
        elif "options" in payload:
            existing_variants = await self._load_variants(cur, tenant_id, item_id)
            check_set = [
                {
                    "title": row["title"],
                    "option_values": dict(row["option_values"] or {}),
                    "sku": row["sku"],
                    "price": row["price"],
                    "compare_at_price": row["compare_at_price"],
                    "is_default": row["is_default"],
                }
                for row in existing_variants
            ]
            _validate_variant_set(check_set, option_names)

        if "images" in payload:
            await cur.execute(
                "SELECT id FROM catalog_variants WHERE tenant_id = %s AND item_id = %s",
                (tenant_id, item_id),
            )
            variant_ids = {str(row["id"]) for row in await cur.fetchall()}
            existing_images = await self._load_images(cur, tenant_id, item_id)
            merged_images, delete_image_rows = _merge_images(
                existing_images, list(payload.get("images") or []), variant_ids
            )
            storage_paths.extend(
                await self._write_images(
                    cur, tenant_id, item_id, merged_images, delete_image_rows
                )
            )

        if "modifier_groups" in payload:
            existing_groups = await self._load_modifier_groups(cur, tenant_id, item_id)
            existing_options = await self._load_modifier_options_by_group(
                cur, tenant_id, [row["id"] for row in existing_groups]
            )
            await self._replace_modifier_groups(
                cur,
                tenant_id,
                item_id,
                list(payload.get("modifier_groups") or []),
                existing_groups,
                existing_options,
            )

        return storage_paths

    async def _delete_storage_paths(self, paths: List[str]) -> None:
        for path in {p for p in paths if p}:
            try:
                await self.storage.delete(path)
            except Exception as exc:  # noqa: BLE001 - cleanup is best-effort
                logger.warning("Catalog image cleanup failed: path=%s error=%s", path, exc)

    # -- item public API ---------------------------------------------------

    async def create_item(self, tenant_id: str, payload: Mapping[str, Any]) -> Dict[str, Any]:
        """Create an item with its nested options/variants/images/modifiers."""
        async def _create() -> str:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    new_id = await self._insert_item(cur, tenant_id, payload)
                await conn.commit()
            return str(new_id)

        try:
            item_id = await with_connection_retry(_create)
        except _DB_WRITE_ERRORS as exc:
            _raise_db_error(exc)
        logger.info("Catalog item created: tenant_id=%s item_id=%s", tenant_id, item_id)
        return await self.get_item(item_id, tenant_id=tenant_id)

    async def get_item(self, item_id: str, *, tenant_id: str) -> Dict[str, Any]:
        """Return one item aggregate; cross-tenant ids answer 404."""
        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {ITEM_PUBLIC_COLUMNS} FROM catalog_items WHERE id = %s AND tenant_id = %s",
                        (item_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Catalog item not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )
                    aggregates = await self._load_aggregates(cur, tenant_id, [row])
                    return aggregates[0]

        return await with_connection_retry(_query)

    async def update_item(
        self, item_id: str, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Patch an item; nested lists replace when present in ``payload``."""
        async def _update() -> List[str]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    removed = await self._update_item(cur, tenant_id, item_id, payload)
                await conn.commit()
            return removed

        try:
            removed_paths = await with_connection_retry(_update)
        except _DB_WRITE_ERRORS as exc:
            _raise_db_error(exc)
        await self._delete_storage_paths(removed_paths)
        logger.info("Catalog item updated: tenant_id=%s item_id=%s", tenant_id, item_id)
        return await self.get_item(item_id, tenant_id=tenant_id)

    async def delete_item(self, item_id: str, *, tenant_id: str) -> None:
        """Hard-delete an item (cascade) and best-effort clean up storage."""
        async def _delete() -> List[str]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM catalog_items WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (item_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Catalog item not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )
                    await cur.execute(
                        """
                        SELECT storage_path FROM catalog_item_images
                        WHERE tenant_id = %s AND item_id = %s
                          AND storage_path IS NOT NULL
                        """,
                        (tenant_id, item_id),
                    )
                    paths = [row["storage_path"] for row in await cur.fetchall()]
                    await cur.execute(
                        "DELETE FROM catalog_items WHERE id = %s AND tenant_id = %s",
                        (item_id, tenant_id),
                    )
                await conn.commit()
            return paths

        paths = await with_connection_retry(_delete)
        await self._delete_storage_paths(paths)
        logger.info("Catalog item deleted: tenant_id=%s item_id=%s", tenant_id, item_id)

    async def list_items(
        self,
        *,
        tenant_id: str,
        item_type: Optional[str] = None,
        status: Optional[str] = None,
        category_id: Optional[UUID] = None,
        q: Optional[str] = None,
        is_featured: Optional[bool] = None,
        in_stock: Optional[bool] = None,
        include_archived: bool = False,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Keyset-paginated item list with derived price fields."""
        if limit < 1 or limit > 200:
            raise ValidationException("limit must be between 1 and 200")
        decoded = search_sql.decode_cursor(cursor) if cursor else None
        sql, params = search_sql.build_list_items_query(
            tenant_id=tenant_id,
            item_type=item_type,
            status=status,
            category_id=category_id,
            q=(q or "").strip() or None,
            is_featured=is_featured,
            in_stock=in_stock,
            include_archived=include_archived,
            cursor=decoded,
            limit=limit,
        )

        async def _query() -> Tuple[List[Mapping[str, Any]], bool, Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(sql, params)
                    rows = list(await cur.fetchall())
                    has_more = len(rows) > limit
                    page = rows[:limit]
                    stats: Dict[str, Any] = {}
                    if page:
                        await cur.execute(
                            search_sql.DERIVED_VARIANT_STATS_SQL,
                            (
                                tenant_id,
                                search_sql.uuid_list([row["id"] for row in page]),
                            ),
                        )
                        stats = {
                            str(row["item_id"]): row for row in await cur.fetchall()
                        }
                    return page, has_more, stats

        page, has_more, stats = await with_connection_retry(_query)
        items: List[Dict[str, Any]] = []
        for row in page:
            item = serialize_item(row)
            stat = stats.get(item["id"])
            item["price_min"] = stat["price_min"] if stat else None
            item["price_max"] = stat["price_max"] if stat else None
            item["variant_count"] = int(stat["variant_count"]) if stat else 0
            item["has_discount"] = bool(stat["has_discount"]) if stat else False
            items.append(item)
        next_cursor = (
            search_sql.encode_cursor(page[-1]["created_at"], page[-1]["id"])
            if has_more and page
            else None
        )
        return {"items": items, "next_cursor": next_cursor}

    async def search_items(
        self,
        *,
        tenant_id: str,
        q: Optional[str] = None,
        item_type: Optional[str] = None,
        category_id: Optional[UUID] = None,
        in_stock: bool = False,
        include_archived: bool = False,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """Bot/retrieval search returning full aggregates (archived hidden)."""
        if limit < 1 or limit > 50:
            raise ValidationException("limit must be between 1 and 50")
        sql, params = search_sql.build_search_items_query(
            tenant_id=tenant_id,
            q=(q or "").strip() or None,
            item_type=item_type,
            category_id=category_id,
            in_stock=in_stock,
            include_archived=include_archived,
            limit=limit,
        )

        async def _query() -> List[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(sql, params)
                    rows = list(await cur.fetchall())
                    return await self._load_aggregates(cur, tenant_id, rows)

        items = await with_connection_retry(_query)
        return {"items": items}

    # -- images ------------------------------------------------------------

    async def upload_image(
        self,
        *,
        tenant_id: str,
        filename: Optional[str],
        content_type: Optional[str],
        data: bytes,
        item_id: Optional[Any] = None,
        variant_id: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Validate image bytes, upload to Supabase Storage, return metadata."""
        if not data:
            raise ValidationException("Image file is empty")
        cfg = get_config()
        allowed = cfg.media.get_allowed_extensions_list()
        ext = ""
        if filename and "." in filename:
            ext = filename.rsplit(".", 1)[-1].strip().lower()
        if ext not in allowed:
            raise ValidationException(
                f"Unsupported image type; allowed: {', '.join(allowed)}"
            )
        if len(data) > cfg.media.get_max_file_size_bytes():
            raise ValidationException(
                f"Image exceeds the {cfg.media.max_file_size} MB limit"
            )
        detected_mime = _detect_image_mime(ext, data)
        if detected_mime is None:
            raise ValidationException(
                "File content does not match the declared image type"
            )
        declared = (content_type or "").split(";")[0].strip().lower()
        if declared and declared not in (detected_mime, "application/octet-stream"):
            raise ValidationException(
                "File content does not match the declared content type"
            )
        checksum = hashlib.sha256(data).hexdigest()

        if variant_id is not None and item_id is None:
            raise ValidationException("item_id is required when variant_id is provided")
        if item_id is not None:
            async def _check() -> None:
                async with get_db_connection(autocommit=True) as conn:
                    async with conn.cursor() as cur:
                        await cur.execute(
                            "SELECT 1 FROM catalog_items WHERE id = %s AND tenant_id = %s",
                            (item_id, tenant_id),
                        )
                        if await cur.fetchone() is None:
                            raise BusinessLogicException(
                                "Catalog item not found",
                                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                            )
                        if variant_id is not None:
                            await cur.execute(
                                """
                                SELECT 1 FROM catalog_variants
                                WHERE id = %s AND item_id = %s AND tenant_id = %s
                                """,
                                (variant_id, item_id, tenant_id),
                            )
                            if await cur.fetchone() is None:
                                raise BusinessLogicException(
                                    "Variant not found",
                                    error_code=ErrorCode.RESOURCE_NOT_FOUND,
                                )

            await with_connection_retry(_check)

        object_id = str(uuid_lib.uuid4())
        if item_id is not None and variant_id is not None:
            path = (
                f"catalog/{tenant_id}/items/{item_id}/variants/{variant_id}/"
                f"{object_id}.{ext}"
            )
        elif item_id is not None:
            path = f"catalog/{tenant_id}/items/{item_id}/{object_id}.{ext}"
        else:
            path = f"catalog/{tenant_id}/uploads/{object_id}.{ext}"

        url = await self.storage.upload(path, data, detected_mime)
        return {
            "url": url,
            "storage_path": path,
            "mime_type": detected_mime,
            "size_bytes": len(data),
            "width": None,
            "height": None,
            "checksum_sha256": checksum,
        }

    # -- categories --------------------------------------------------------

    async def list_categories(self, *, tenant_id: str) -> List[Dict[str, Any]]:
        async def _query() -> List[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {CATEGORY_PUBLIC_COLUMNS} FROM catalog_categories
                        WHERE tenant_id = %s
                        ORDER BY parent_id ASC NULLS FIRST, position ASC,
                                 lower(name) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    return list(await cur.fetchall())

        rows = await with_connection_retry(_query)
        return [serialize_category(row) for row in rows]

    @staticmethod
    async def _category_chain(cur: Any, tenant_id: str, category_id: Any) -> List[Any]:
        await cur.execute(
            """
            WITH RECURSIVE chain AS (
                SELECT id, parent_id FROM catalog_categories
                WHERE id = %s AND tenant_id = %s
                UNION ALL
                SELECT c.id, c.parent_id FROM catalog_categories c
                JOIN chain ch ON c.id = ch.parent_id
                WHERE c.tenant_id = %s
            )
            SELECT id FROM chain
            """,
            (category_id, tenant_id, tenant_id),
        )
        return [row["id"] for row in await cur.fetchall()]

    @staticmethod
    async def _category_subtree_height(cur: Any, tenant_id: str, category_id: Any) -> int:
        await cur.execute(
            """
            WITH RECURSIVE tree AS (
                SELECT id, 1 AS lvl FROM catalog_categories
                WHERE id = %s AND tenant_id = %s
                UNION ALL
                SELECT c.id, tree.lvl + 1 FROM catalog_categories c
                JOIN tree ON c.parent_id = tree.id
                WHERE c.tenant_id = %s
            )
            SELECT COALESCE(MAX(lvl), 1) AS height FROM tree
            """,
            (category_id, tenant_id, tenant_id),
        )
        row = await cur.fetchone()
        return int(row["height"]) if row else 1

    async def create_category(
        self, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        name = _label(payload.get("name"), "Category name", 120)
        parent_id = payload.get("parent_id")
        description = _optional_text(payload.get("description"), "description")
        image_url_raw = payload.get("image_url")
        image_url = (
            _validate_media_url(image_url_raw, "image_url")
            if image_url_raw is not None and str(image_url_raw).strip()
            else None
        )
        position = _to_int(payload.get("position", 0), "position") or 0
        is_active = _to_bool(payload.get("is_active", True), "is_active")

        async def _create() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    if parent_id is not None:
                        await cur.execute(
                            "SELECT 1 FROM catalog_categories WHERE id = %s AND tenant_id = %s",
                            (parent_id, tenant_id),
                        )
                        if await cur.fetchone() is None:
                            raise BusinessLogicException(
                                "Parent category not found",
                                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                            )
                        parent_chain = await self._category_chain(
                            cur, tenant_id, parent_id
                        )
                        if len(parent_chain) + 1 > _MAX_CATEGORY_DEPTH:
                            raise ValidationException(
                                f"Categories can be nested up to {_MAX_CATEGORY_DEPTH} levels"
                            )
                    slug = await _unique_slug(
                        cur,
                        "catalog_categories",
                        tenant_id,
                        _slugify(name, "category"),
                        140,
                    )
                    await cur.execute(
                        f"""
                        INSERT INTO catalog_categories (
                            tenant_id, parent_id, name, slug, description,
                            image_url, position, is_active
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING {CATEGORY_PUBLIC_COLUMNS}
                        """,
                        (
                            tenant_id,
                            parent_id,
                            name,
                            slug,
                            description,
                            image_url,
                            position,
                            is_active,
                        ),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_create)
        except _DB_WRITE_ERRORS as exc:
            _raise_db_error(exc)
        logger.info("Catalog category created: tenant_id=%s category_id=%s", tenant_id, row["id"])
        return serialize_category(row)

    async def update_category(
        self, category_id: str, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        async def _update() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {CATEGORY_PUBLIC_COLUMNS} FROM catalog_categories
                        WHERE id = %s AND tenant_id = %s FOR UPDATE
                        """,
                        (category_id, tenant_id),
                    )
                    current = await cur.fetchone()
                    if current is None:
                        raise BusinessLogicException(
                            "Category not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    updates: Dict[str, Any] = {}
                    if "name" in payload:
                        updates["name"] = _label(payload["name"], "Category name", 120)
                    if "description" in payload:
                        updates["description"] = _optional_text(
                            payload["description"], "description"
                        )
                    if "image_url" in payload:
                        raw = payload["image_url"]
                        updates["image_url"] = (
                            _validate_media_url(raw, "image_url")
                            if raw is not None and str(raw).strip()
                            else None
                        )
                    if "position" in payload:
                        if payload["position"] is None:
                            raise ValidationException("position cannot be null")
                        updates["position"] = _to_int(payload["position"], "position") or 0
                    if "is_active" in payload:
                        updates["is_active"] = _to_bool(payload["is_active"], "is_active")
                    if "parent_id" in payload:
                        new_parent = payload["parent_id"]
                        if new_parent is not None:
                            if str(new_parent) == str(category_id):
                                raise ValidationException(
                                    "A category cannot be its own parent"
                                )
                            await cur.execute(
                                "SELECT 1 FROM catalog_categories WHERE id = %s AND tenant_id = %s",
                                (new_parent, tenant_id),
                            )
                            if await cur.fetchone() is None:
                                raise BusinessLogicException(
                                    "Parent category not found",
                                    error_code=ErrorCode.RESOURCE_NOT_FOUND,
                                )
                            parent_chain = await self._category_chain(
                                cur, tenant_id, new_parent
                            )
                            if any(str(node) == str(category_id) for node in parent_chain):
                                raise ValidationException(
                                    "A category cannot be moved under its own descendant"
                                )
                            new_depth = len(parent_chain) + 1
                        else:
                            new_depth = 1
                        height = await self._category_subtree_height(
                            cur, tenant_id, category_id
                        )
                        if new_depth + height - 1 > _MAX_CATEGORY_DEPTH:
                            raise ValidationException(
                                f"Categories can be nested up to {_MAX_CATEGORY_DEPTH} levels"
                            )
                        updates["parent_id"] = new_parent

                    if updates:
                        set_clause = ", ".join(f"{col} = %s" for col in updates)
                        await cur.execute(
                            f"UPDATE catalog_categories SET {set_clause} WHERE id = %s AND tenant_id = %s",
                            (*updates.values(), category_id, tenant_id),
                        )
                    await cur.execute(
                        f"SELECT {CATEGORY_PUBLIC_COLUMNS} FROM catalog_categories WHERE id = %s AND tenant_id = %s",
                        (category_id, tenant_id),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_update)
        except _DB_WRITE_ERRORS as exc:
            _raise_db_error(exc)
        logger.info("Catalog category updated: tenant_id=%s category_id=%s", tenant_id, category_id)
        return serialize_category(row)

    async def delete_category(self, category_id: str, *, tenant_id: str) -> None:
        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM catalog_categories WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (category_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Category not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await cur.execute(
                        """
                        SELECT 1 FROM catalog_categories
                        WHERE tenant_id = %s AND parent_id = %s LIMIT 1
                        """,
                        (tenant_id, category_id),
                    )
                    if await cur.fetchone() is not None:
                        raise BusinessLogicException(
                            "Category has child categories; move or delete them first",
                            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
                        )
                    await cur.execute(
                        "DELETE FROM catalog_categories WHERE id = %s AND tenant_id = %s",
                        (category_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        logger.info("Catalog category deleted: tenant_id=%s category_id=%s", tenant_id, category_id)


_catalog_service: Optional[CatalogService] = None


def get_catalog_service() -> CatalogService:
    """Return the process-wide catalog service."""
    global _catalog_service
    if _catalog_service is None:
        _catalog_service = CatalogService()
    return _catalog_service
