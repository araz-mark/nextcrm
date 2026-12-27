"""SQL builders and cursor helpers for catalog listing and search.

Kept free of business rules: the catalog service validates input, calls these
builders, and serializes the rows. Filters are always tenant-scoped first so
every query can use the tenant-leading indexes from ``0006_catalog``.
"""

import base64
import binascii
from datetime import datetime
from typing import Any, List, Optional, Sequence, Tuple
from uuid import UUID

from backend.libs.common.exceptions import ValidationException
from backend.libs.contracts.models.catalog import ITEM_PUBLIC_COLUMNS

_ITEM_FROM = "FROM catalog_items i"


def encode_cursor(created_at: datetime, item_id: Any) -> str:
    """Encode the keyset position ``(created_at, id)`` for the next page."""
    raw = f"{created_at.isoformat()}|{item_id}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str) -> Tuple[datetime, UUID]:
    """Decode a cursor produced by :func:`encode_cursor`."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        created_raw, id_raw = raw.split("|", 1)
        return datetime.fromisoformat(created_raw), UUID(id_raw)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValidationException("Invalid pagination cursor") from exc


def like_pattern(value: str) -> str:
    """Escape LIKE wildcards for a ``%value%`` ILIKE pattern."""
    escaped = (
        value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    return f"%{escaped}%"


def _apply_common_filters(
    *,
    tenant_id: str,
    item_type: Optional[str],
    status: Optional[str],
    category_id: Optional[UUID],
    is_featured: Optional[bool],
    in_stock: Optional[bool],
    include_archived: bool,
    q: Optional[str],
) -> Tuple[List[str], List[Any]]:
    clauses: List[str] = ["i.tenant_id = %s"]
    params: List[Any] = [tenant_id]

    if item_type:
        clauses.append("i.item_type = %s::catalogitemtype")
        params.append(item_type)
    if status:
        clauses.append("i.status = %s::catalogitemstatus")
        params.append(status)
    elif not include_archived:
        clauses.append("i.status <> 'archived'::catalogitemstatus")
    if category_id is not None:
        clauses.append("i.category_id = %s")
        params.append(category_id)
    if is_featured is not None:
        clauses.append("i.is_featured = %s")
        params.append(is_featured)
    if in_stock:
        clauses.append(
            "EXISTS (SELECT 1 FROM catalog_variants v "
            "WHERE v.item_id = i.id AND v.tenant_id = i.tenant_id "
            "AND v.is_active "
            "AND (v.stock_quantity IS NULL OR v.stock_quantity > 0))"
        )
    if q:
        clauses.append(
            "(i.search_tsv @@ websearch_to_tsquery('english', %s) "
            "OR i.name ILIKE %s)"
        )
        params.extend([q, like_pattern(q)])
    return clauses, params


def build_list_items_query(
    *,
    tenant_id: str,
    item_type: Optional[str] = None,
    status: Optional[str] = None,
    category_id: Optional[UUID] = None,
    q: Optional[str] = None,
    is_featured: Optional[bool] = None,
    in_stock: Optional[bool] = None,
    include_archived: bool = False,
    cursor: Optional[Tuple[datetime, UUID]] = None,
    limit: int = 50,
) -> Tuple[str, List[Any]]:
    """Build the keyset-paginated list query (returns ``limit + 1`` rows)."""
    clauses, params = _apply_common_filters(
        tenant_id=tenant_id,
        item_type=item_type,
        status=status,
        category_id=category_id,
        is_featured=is_featured,
        in_stock=in_stock,
        include_archived=include_archived,
        q=q,
    )
    if cursor is not None:
        clauses.append("(i.created_at, i.id) < (%s, %s)")
        params.extend([cursor[0], cursor[1]])
    params.append(limit + 1)

    sql = (
        f"SELECT {ITEM_PUBLIC_COLUMNS} {_ITEM_FROM} "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY i.created_at DESC, i.id DESC LIMIT %s"
    )
    return sql, params


def build_search_items_query(
    *,
    tenant_id: str,
    q: Optional[str] = None,
    item_type: Optional[str] = None,
    category_id: Optional[UUID] = None,
    in_stock: bool = False,
    include_archived: bool = False,
    limit: int = 20,
) -> Tuple[str, List[Any]]:
    """Build the bot/retrieval search query ordered by relevance then name."""
    clauses, params = _apply_common_filters(
        tenant_id=tenant_id,
        item_type=item_type,
        status=None,
        category_id=category_id,
        is_featured=None,
        in_stock=in_stock,
        include_archived=include_archived,
        q=q,
    )
    if q:
        order = (
            "ORDER BY ts_rank(i.search_tsv, websearch_to_tsquery('english', %s)) DESC, "
            "i.is_featured DESC, i.name ASC, i.id ASC"
        )
        params.append(q)
    else:
        order = "ORDER BY i.is_featured DESC, i.name ASC, i.id ASC"
    params.append(limit)

    sql = (
        f"SELECT {ITEM_PUBLIC_COLUMNS} {_ITEM_FROM} "
        f"WHERE {' AND '.join(clauses)} {order} LIMIT %s"
    )
    return sql, params


DERIVED_VARIANT_STATS_SQL = """
SELECT
    v.item_id AS item_id,
    COUNT(*) AS variant_count,
    MIN(v.price) FILTER (WHERE v.is_active AND v.price IS NOT NULL) AS price_min,
    MAX(v.price) FILTER (WHERE v.is_active AND v.price IS NOT NULL) AS price_max,
    COALESCE(
        bool_or(
            v.is_active
            AND v.price IS NOT NULL
            AND v.compare_at_price IS NOT NULL
            AND v.compare_at_price > v.price
        ),
        false
    ) AS has_discount
FROM catalog_variants v
WHERE v.tenant_id = %s AND v.item_id = ANY(%s)
GROUP BY v.item_id
"""


def uuid_list(ids: Sequence[Any]) -> List[UUID]:
    """Coerce a sequence of ids to UUID objects for ``ANY(%s)`` parameters."""
    return [item if isinstance(item, UUID) else UUID(str(item)) for item in ids]
