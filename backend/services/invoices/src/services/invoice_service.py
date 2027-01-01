"""Invoice service.

Every tenant owns its invoices. An invoice snapshots the billed customer
(name, email, phone, address) plus ordered line items that optionally keep a
reference to the tenant's catalog item/variant while preserving the billed
description and unit price. Invoice numbers are sequential per tenant
(``INV-0001``, ``INV-0002``, ...) and allocated under a tenant row lock so
concurrent saves never collide.

Totals are always computed here with ``ROUND_HALF_UP``:

* ``amount = quantity * unit_price`` (per line, 2 decimals)
* ``subtotal = sum(amount)``
* ``discount_amount = subtotal * discount_percent / 100``
* ``tax_amount = (subtotal - discount_amount) * tax_percent / 100``
* ``total = subtotal - discount_amount + tax_amount``

Writes commit here — routers stay thin and never touch the database directly.
"""

import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum as PyEnum
from typing import Any, Dict, List, Mapping, Optional, Sequence
from uuid import UUID

from psycopg import errors as psycopg_errors

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.invoice import (
    DEFAULT_CURRENCY,
    INVOICE_ITEM_PUBLIC_COLUMNS,
    INVOICE_PUBLIC_COLUMNS,
    SUPPORTED_CURRENCIES,
    serialize_invoice,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.accounting.src.services.cache import (
    bump_revision as bump_accounting_revision,
)
from backend.services.accounting.src.services.journal import (
    invoice_received_total_cur,
    post_invoice_entry_cur,
    remove_invoice_accounting_cur,
)

logger = get_logger(__name__)

_MONEY_QUANT = Decimal("0.01")
_MAX_MONEY = Decimal("9999999999.99")
_HUNDRED = Decimal("100")

_NAME_MAX_LENGTH = 200
_EMAIL_MAX_LENGTH = 255
_PHONE_MAX_LENGTH = 50
_DESCRIPTION_MAX_LENGTH = 500
_MAX_ITEMS = 200

# Fields that may never be cleared to NULL on patch; explicit nulls are ignored.
_NON_NULLABLE_UPDATE_FIELDS = frozenset(
    {"issue_date", "currency", "discount_percent", "tax_percent"}
)


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------


def _enum_value(value: Any) -> Any:
    """Return the plain string for enum-typed columns."""
    return value.value if isinstance(value, PyEnum) else value


def _normalize_text(
    value: Any,
    label: str,
    *,
    max_length: int,
    required: bool = False,
) -> Optional[str]:
    """Trim a text field and enforce its length; blanks become ``None``."""
    if value is None:
        if required:
            raise ValidationException(f"{label} is required")
        return None
    if not isinstance(value, str):
        value = str(value)
    cleaned = value.strip()
    if cleaned == "":
        if required:
            raise ValidationException(f"{label} is required")
        return None
    if len(cleaned) > max_length:
        raise ValidationException(f"{label} must be {max_length} characters or fewer")
    return cleaned


def _decimal_field(
    value: Any,
    label: str,
    *,
    minimum: Optional[Decimal] = None,
    strictly_positive: bool = False,
) -> Decimal:
    """Parse a numeric input to a 2-decimal ``Decimal`` within limits."""
    if value is None or isinstance(value, bool):
        raise ValidationException(f"{label} must be a number")
    if isinstance(value, Decimal):
        number = value
    else:
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, TypeError):
            raise ValidationException(f"{label} must be a number")
    if not number.is_finite():
        raise ValidationException(f"{label} must be a number")
    number = number.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    if strictly_positive and number <= 0:
        raise ValidationException(f"{label} must be greater than 0")
    if minimum is not None and number < minimum:
        raise ValidationException(f"{label} must be at least {minimum}")
    if number > _MAX_MONEY:
        raise ValidationException(f"{label} is too large")
    return number


def _parse_date(value: Any, label: str) -> Optional[date]:
    """Accept ``date``/``datetime``/ISO strings and return a plain ``date``."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            pass
    raise ValidationException(f"{label} must be a valid date (YYYY-MM-DD)")


def _optional_uuid(value: Any, label: str) -> Optional[UUID]:
    """Parse an optional UUID reference; blanks become ``None``."""
    if value is None or value == "":
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValidationException(f"{label} is invalid")


def _normalize_items(raw_items: Any) -> List[Dict[str, Any]]:
    """Validate and normalise the ordered line items of a payload."""
    if not isinstance(raw_items, (list, tuple)) or len(raw_items) == 0:
        raise ValidationException("An invoice needs at least one line item")
    if len(raw_items) > _MAX_ITEMS:
        raise ValidationException(f"An invoice can have at most {_MAX_ITEMS} line items")

    items: List[Dict[str, Any]] = []
    for index, entry in enumerate(raw_items, start=1):
        if not isinstance(entry, Mapping):
            raise ValidationException(f"Line item {index} is invalid")
        description = _normalize_text(
            entry.get("description"),
            f"Line item {index} description",
            max_length=_DESCRIPTION_MAX_LENGTH,
            required=True,
        )
        quantity = _decimal_field(
            entry.get("quantity"), f"Line item {index} quantity", strictly_positive=True
        )
        unit_price = _decimal_field(
            entry.get("unit_price"),
            f"Line item {index} unit price",
            minimum=Decimal("0"),
        )
        items.append(
            {
                "catalog_item_id": _optional_uuid(
                    entry.get("catalog_item_id"), f"Line item {index} catalog item"
                ),
                "catalog_variant_id": _optional_uuid(
                    entry.get("catalog_variant_id"), f"Line item {index} catalog variant"
                ),
                "description": description,
                "quantity": quantity,
                "unit_price": unit_price,
            }
        )
    return items


def _compute_totals(
    items: Sequence[Mapping[str, Any]],
    discount_percent: Decimal,
    tax_percent: Decimal,
) -> tuple:
    """Compute rounded line amounts plus subtotal and grand total."""
    priced: List[Dict[str, Any]] = []
    subtotal = Decimal("0.00")
    for item in items:
        amount = (item["quantity"] * item["unit_price"]).quantize(
            _MONEY_QUANT, rounding=ROUND_HALF_UP
        )
        if amount > _MAX_MONEY:
            raise ValidationException("Line item amount is too large")
        subtotal += amount
        priced.append({**item, "amount": amount})

    subtotal = subtotal.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    if subtotal > _MAX_MONEY:
        raise ValidationException("Invoice subtotal is too large")
    discount_amount = (subtotal * discount_percent / _HUNDRED).quantize(
        _MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    taxable = subtotal - discount_amount
    tax_amount = (taxable * tax_percent / _HUNDRED).quantize(
        _MONEY_QUANT, rounding=ROUND_HALF_UP
    )
    total = (taxable + tax_amount).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    if total > _MAX_MONEY:
        raise ValidationException("Invoice total is too large")
    return priced, subtotal, total


def _validate_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate a full (create or merged-update) invoice payload."""
    customer_name = _normalize_text(
        payload.get("customer_name"),
        "Customer name",
        max_length=_NAME_MAX_LENGTH,
        required=True,
    )
    customer_email = _normalize_text(
        payload.get("customer_email"),
        "Customer email",
        max_length=_EMAIL_MAX_LENGTH,
    )
    customer_phone = _normalize_text(
        payload.get("customer_phone"),
        "Customer phone",
        max_length=_PHONE_MAX_LENGTH,
    )
    customer_address = _normalize_text(
        payload.get("customer_address"), "Customer address", max_length=2000
    )
    notes = _normalize_text(payload.get("notes"), "Notes", max_length=10000)

    issue_date = _parse_date(payload.get("issue_date"), "Issue date") or date.today()
    due_date = _parse_date(payload.get("due_date"), "Due date")
    if due_date is not None and due_date < issue_date:
        raise ValidationException("Due date cannot be earlier than the issue date")

    raw_currency = payload.get("currency")
    currency = str(raw_currency).strip().upper() if raw_currency else DEFAULT_CURRENCY
    if currency not in SUPPORTED_CURRENCIES:
        raise ValidationException(
            "Currency must be one of: " + ", ".join(SUPPORTED_CURRENCIES)
        )

    discount_percent = _decimal_field(
        payload.get("discount_percent", Decimal("0")) or Decimal("0"),
        "Discount percent",
        minimum=Decimal("0"),
    )
    if discount_percent > _HUNDRED:
        raise ValidationException("Discount percent cannot be greater than 100")
    tax_percent = _decimal_field(
        payload.get("tax_percent", Decimal("0")) or Decimal("0"),
        "Tax percent",
        minimum=Decimal("0"),
    )
    if tax_percent > _HUNDRED:
        raise ValidationException("Tax percent cannot be greater than 100")

    return {
        "lead_id": _optional_uuid(payload.get("lead_id"), "Lead id"),
        "issue_date": issue_date,
        "due_date": due_date,
        "currency": currency,
        "customer_name": customer_name,
        "customer_email": customer_email,
        "customer_phone": customer_phone,
        "customer_address": customer_address,
        "notes": notes,
        "discount_percent": discount_percent,
        "tax_percent": tax_percent,
        "items": _normalize_items(payload.get("items")),
    }


class InvoiceService:
    """CRUD, numbering and totals for a tenant's invoices."""

    async def _load_items_for(
        self, cur: Any, tenant_id: str, invoice_ids: Sequence[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Return ``{invoice_id: [item rows]}`` ordered by position."""
        if not invoice_ids:
            return {}
        await cur.execute(
            f"""
            SELECT {INVOICE_ITEM_PUBLIC_COLUMNS}
            FROM invoice_items
            WHERE tenant_id = %s AND invoice_id = ANY(%s)
            ORDER BY position ASC, created_at ASC, id ASC
            """,
            (tenant_id, [UUID(str(invoice_id)) for invoice_id in invoice_ids]),
        )
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for row in await cur.fetchall():
            grouped.setdefault(str(row["invoice_id"]), []).append(row)
        return grouped

    @staticmethod
    async def _next_number_value(cur: Any, tenant_id: str) -> int:
        """Next per-tenant sequence value derived from ``INV-####`` rows."""
        await cur.execute(
            """
            SELECT COALESCE(MAX(CAST(SUBSTRING(invoice_number FROM 5) AS INTEGER)), 0) + 1
                AS next_value
            FROM invoices
            WHERE tenant_id = %s AND invoice_number ~ '^INV-[0-9]+$'
            """,
            (tenant_id,),
        )
        row = await cur.fetchone()
        return int(row["next_value"]) if row and row["next_value"] is not None else 1

    async def _allocate_invoice_number(self, cur: Any, tenant_id: str) -> str:
        """Allocate ``INV-####`` under the tenant row lock (serialises saves)."""
        await cur.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
        if await cur.fetchone() is None:
            raise ValidationException("Tenant account not found")
        next_value = await self._next_number_value(cur, tenant_id)
        return f"INV-{next_value:04d}"

    @staticmethod
    async def _resolve_lead(
        cur: Any, tenant_id: str, lead_id: Optional[UUID]
    ) -> Optional[UUID]:
        """Ensure a referenced lead belongs to the tenant."""
        if lead_id is None:
            return None
        await cur.execute(
            "SELECT id FROM leads WHERE id = %s AND tenant_id = %s",
            (lead_id, tenant_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise ValidationException("Selected lead does not exist for this tenant")
        return row["id"]

    @staticmethod
    async def _resolve_catalog_refs(
        cur: Any, tenant_id: str, items: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Keep only catalog references that belong to the tenant.

        Unknown references are cleared (mirrors the ``SET NULL`` foreign keys)
        so the billed description and price are still saved as a snapshot.
        """
        item_ids = {item["catalog_item_id"] for item in items if item["catalog_item_id"]}
        variant_ids = {
            item["catalog_variant_id"] for item in items if item["catalog_variant_id"]
        }

        valid_items: set = set()
        if item_ids:
            await cur.execute(
                "SELECT id FROM catalog_items WHERE tenant_id = %s AND id = ANY(%s)",
                (tenant_id, list(item_ids)),
            )
            valid_items = {str(row["id"]) for row in await cur.fetchall()}

        variant_items: Dict[str, str] = {}
        if variant_ids:
            await cur.execute(
                """
                SELECT id, item_id FROM catalog_variants
                WHERE tenant_id = %s AND id = ANY(%s)
                """,
                (tenant_id, list(variant_ids)),
            )
            variant_items = {
                str(row["id"]): str(row["item_id"]) for row in await cur.fetchall()
            }

        resolved: List[Dict[str, Any]] = []
        for item in items:
            item_id = (
                str(item["catalog_item_id"]) if item["catalog_item_id"] else None
            )
            variant_id = (
                str(item["catalog_variant_id"]) if item["catalog_variant_id"] else None
            )
            if item_id not in valid_items:
                item_id = None
            if variant_id is not None:
                variant_item = variant_items.get(variant_id)
                if variant_item is None:
                    variant_id = None
                elif item_id is None:
                    if variant_item in valid_items:
                        item_id = variant_item
                    else:
                        variant_id = None
                elif variant_item != item_id:
                    variant_id = None
            resolved.append(
                {
                    **item,
                    "catalog_item_id": UUID(item_id) if item_id else None,
                    "catalog_variant_id": UUID(variant_id) if variant_id else None,
                }
            )
        return resolved

    @staticmethod
    async def _insert_items(
        cur: Any,
        tenant_id: str,
        invoice_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Insert priced line items in order and return the created rows."""
        rows: List[Dict[str, Any]] = []
        for position, item in enumerate(items):
            await cur.execute(
                f"""
                INSERT INTO invoice_items (
                    tenant_id, invoice_id, catalog_item_id, catalog_variant_id,
                    description, quantity, unit_price, amount, position
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {INVOICE_ITEM_PUBLIC_COLUMNS}
                """,
                (
                    tenant_id,
                    invoice_id,
                    item["catalog_item_id"],
                    item["catalog_variant_id"],
                    item["description"],
                    item["quantity"],
                    item["unit_price"],
                    item["amount"],
                    position,
                ),
            )
            rows.append(await cur.fetchone())
        return rows

    async def list_invoices(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        q: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a newest-first page of the tenant's invoices with items."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))

        filters = ["tenant_id = %s"]
        params: List[Any] = [tenant_id]
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            filters.append(
                "(invoice_number ILIKE %s OR customer_name ILIKE %s "
                "OR customer_email ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern])
        where_sql = " AND ".join(filters)

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT COUNT(*) AS total FROM invoices WHERE {where_sql}",
                        params,
                    )
                    total_row = await cur.fetchone()
                    total = int(total_row["total"]) if total_row else 0
                    await cur.execute(
                        f"""
                        SELECT {INVOICE_PUBLIC_COLUMNS}
                        FROM invoices
                        WHERE {where_sql}
                        ORDER BY created_at DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (*params, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
                    items_by_invoice = await self._load_items_for(
                        cur, tenant_id, [str(row["id"]) for row in rows]
                    )
            return {"rows": rows, "items_by_invoice": items_by_invoice, "total": total}

        result = await with_connection_retry(_query)
        rows = result["rows"]
        items_by_invoice = result["items_by_invoice"]
        total = result["total"]
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return {
            "items": [
                serialize_invoice(row, items_by_invoice.get(str(row["id"]), []))
                for row in rows
            ],
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def get_invoice(self, invoice_id: str, *, tenant_id: str) -> Dict[str, Any]:
        """Return one invoice with its ordered line items."""

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {INVOICE_PUBLIC_COLUMNS}
                        FROM invoices
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (invoice_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Invoice not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    items_by_invoice = await self._load_items_for(
                        cur, tenant_id, [invoice_id]
                    )
            return {"row": row, "items": items_by_invoice.get(invoice_id, [])}

        result = await with_connection_retry(_query)
        return serialize_invoice(result["row"], result["items"])

    async def get_form_options(self, *, tenant_id: str) -> Dict[str, Any]:
        """Next invoice number plus non-archived catalog items with active variants."""

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    next_value = await self._next_number_value(cur, tenant_id)
                    await cur.execute(
                        """
                        SELECT id, name, item_type, currency, taxable, tax_rate
                        FROM catalog_items
                        WHERE tenant_id = %s
                          AND status <> 'archived'::catalogitemstatus
                        ORDER BY item_type ASC, lower(name) ASC, id ASC
                        """,
                        (tenant_id,),
                    )
                    item_rows = list(await cur.fetchall())
                    variants_by_item: Dict[str, List[Dict[str, Any]]] = {}
                    item_ids = [row["id"] for row in item_rows]
                    if item_ids:
                        await cur.execute(
                            """
                            SELECT id, item_id, title, price, is_default
                            FROM catalog_variants
                            WHERE tenant_id = %s AND item_id = ANY(%s)
                              AND is_active = true
                            ORDER BY position ASC, lower(title) ASC, id ASC
                            """,
                            (tenant_id, item_ids),
                        )
                        for row in await cur.fetchall():
                            variants_by_item.setdefault(
                                str(row["item_id"]), []
                            ).append(
                                {
                                    "id": str(row["id"]),
                                    "title": row["title"],
                                    "price": row["price"],
                                    "is_default": bool(row["is_default"]),
                                }
                            )
            return {
                "next_number": f"INV-{next_value:04d}",
                "item_rows": item_rows,
                "variants_by_item": variants_by_item,
            }

        result = await with_connection_retry(_query)
        return {
            "next_number": result["next_number"],
            "catalog_items": [
                {
                    "id": str(row["id"]),
                    "name": row["name"],
                    "item_type": _enum_value(row["item_type"]),
                    "currency": row["currency"],
                    "taxable": bool(row["taxable"]),
                    "tax_rate": row["tax_rate"],
                    "variants": result["variants_by_item"].get(str(row["id"]), []),
                }
                for row in result["item_rows"]
            ],
        }

    async def create_invoice(
        self,
        *,
        tenant_id: str,
        created_by: Optional[str],
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Issue a new invoice with the next per-tenant number."""
        effective = {
            "lead_id": payload.get("lead_id"),
            "issue_date": payload.get("issue_date"),
            "due_date": payload.get("due_date"),
            "currency": payload.get("currency") or DEFAULT_CURRENCY,
            "customer_name": payload.get("customer_name"),
            "customer_email": payload.get("customer_email"),
            "customer_phone": payload.get("customer_phone"),
            "customer_address": payload.get("customer_address"),
            "notes": payload.get("notes"),
            "discount_percent": payload.get("discount_percent", Decimal("0")),
            "tax_percent": payload.get("tax_percent", Decimal("0")),
            "items": payload.get("items"),
        }
        data = _validate_payload(effective)

        async def _create() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    lead_id = await self._resolve_lead(cur, tenant_id, data["lead_id"])
                    resolved_items = await self._resolve_catalog_refs(
                        cur, tenant_id, data["items"]
                    )
                    priced_items, subtotal, total = _compute_totals(
                        resolved_items, data["discount_percent"], data["tax_percent"]
                    )
                    invoice_number = await self._allocate_invoice_number(cur, tenant_id)
                    await cur.execute(
                        f"""
                        INSERT INTO invoices (
                            tenant_id, lead_id, invoice_number, issue_date, due_date,
                            currency, customer_name, customer_email, customer_phone,
                            customer_address, notes, subtotal, discount_percent,
                            tax_percent, total, created_by
                        )
                        VALUES (
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s, %s
                        )
                        RETURNING {INVOICE_PUBLIC_COLUMNS}
                        """,
                        (
                            tenant_id,
                            lead_id,
                            invoice_number,
                            data["issue_date"],
                            data["due_date"],
                            data["currency"],
                            data["customer_name"],
                            data["customer_email"],
                            data["customer_phone"],
                            data["customer_address"],
                            data["notes"],
                            subtotal,
                            data["discount_percent"],
                            data["tax_percent"],
                            total,
                            created_by,
                        ),
                    )
                    row = await cur.fetchone()
                    item_rows = await self._insert_items(
                        cur, tenant_id, str(row["id"]), priced_items
                    )
                    # Post the balanced journal entry in the same transaction so
                    # the ledger can never drift from the invoice.
                    await post_invoice_entry_cur(cur, tenant_id, row, item_rows, created_by)
                await conn.commit()
            return serialize_invoice(row, item_rows)

        try:
            invoice = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "An invoice with that number already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )

        logger.info(
            "Invoice created: tenant_id=%s invoice_id=%s number=%s",
            tenant_id,
            invoice["id"],
            invoice["invoice_number"],
        )
        await bump_accounting_revision(tenant_id)
        return invoice

    async def update_invoice(
        self,
        invoice_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch an invoice; ``items`` replaces the line items, totals recompute."""
        async def _update() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {INVOICE_PUBLIC_COLUMNS}
                        FROM invoices
                        WHERE id = %s AND tenant_id = %s
                        FOR UPDATE
                        """,
                        (invoice_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Invoice not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    existing_items = (
                        await self._load_items_for(cur, tenant_id, [invoice_id])
                    ).get(invoice_id, [])

                    updates = {
                        key: value
                        for key, value in payload.items()
                        if key != "items"
                        and not (
                            key in _NON_NULLABLE_UPDATE_FIELDS and value is None
                        )
                    }
                    replace_items = payload.get("items") is not None
                    effective = {
                        "lead_id": updates.get("lead_id", row["lead_id"]),
                        "issue_date": updates.get("issue_date", row["issue_date"]),
                        "due_date": updates.get("due_date", row["due_date"]),
                        "currency": updates.get("currency", row["currency"]),
                        "customer_name": updates.get(
                            "customer_name", row["customer_name"]
                        ),
                        "customer_email": updates.get(
                            "customer_email", row["customer_email"]
                        ),
                        "customer_phone": updates.get(
                            "customer_phone", row["customer_phone"]
                        ),
                        "customer_address": updates.get(
                            "customer_address", row["customer_address"]
                        ),
                        "notes": updates.get("notes", row["notes"]),
                        "discount_percent": updates.get(
                            "discount_percent", row["discount_percent"]
                        ),
                        "tax_percent": updates.get("tax_percent", row["tax_percent"]),
                        "items": (
                            payload.get("items")
                            if replace_items
                            else [
                                {
                                    "catalog_item_id": item["catalog_item_id"],
                                    "catalog_variant_id": item["catalog_variant_id"],
                                    "description": item["description"],
                                    "quantity": item["quantity"],
                                    "unit_price": item["unit_price"],
                                }
                                for item in existing_items
                            ]
                        ),
                    }
                    data = _validate_payload(effective)
                    lead_id = await self._resolve_lead(cur, tenant_id, data["lead_id"])
                    resolved_items = await self._resolve_catalog_refs(
                        cur, tenant_id, data["items"]
                    )
                    priced_items, subtotal, total = _compute_totals(
                        resolved_items, data["discount_percent"], data["tax_percent"]
                    )
                    received = await invoice_received_total_cur(
                        cur, tenant_id, invoice_id
                    )
                    if received > total:
                        raise BusinessLogicException(
                            "Invoice total cannot be lower than the amount already "
                            f"received ({received:.2f}).",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    await cur.execute(
                        """
                        UPDATE invoices SET
                            lead_id = %s,
                            issue_date = %s,
                            due_date = %s,
                            currency = %s,
                            customer_name = %s,
                            customer_email = %s,
                            customer_phone = %s,
                            customer_address = %s,
                            notes = %s,
                            subtotal = %s,
                            discount_percent = %s,
                            tax_percent = %s,
                            total = %s
                        WHERE id = %s AND tenant_id = %s
                        RETURNING """
                        + INVOICE_PUBLIC_COLUMNS,
                        (
                            lead_id,
                            data["issue_date"],
                            data["due_date"],
                            data["currency"],
                            data["customer_name"],
                            data["customer_email"],
                            data["customer_phone"],
                            data["customer_address"],
                            data["notes"],
                            subtotal,
                            data["discount_percent"],
                            data["tax_percent"],
                            total,
                            invoice_id,
                            tenant_id,
                        ),
                    )
                    updated_row = await cur.fetchone()
                    if replace_items:
                        await cur.execute(
                            "DELETE FROM invoice_items WHERE invoice_id = %s AND tenant_id = %s",
                            (invoice_id, tenant_id),
                        )
                        item_rows = await self._insert_items(
                            cur, tenant_id, invoice_id, priced_items
                        )
                    else:
                        item_rows = existing_items
                    await post_invoice_entry_cur(
                        cur, tenant_id, updated_row, item_rows, None
                    )
                await conn.commit()
            return serialize_invoice(updated_row, item_rows)

        updated = await with_connection_retry(_update)
        logger.info(
            "Invoice updated: tenant_id=%s invoice_id=%s", tenant_id, invoice_id
        )
        await bump_accounting_revision(tenant_id)
        return updated

    async def delete_invoice(self, invoice_id: str, *, tenant_id: str) -> None:
        """Delete an invoice; its line items cascade."""

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await remove_invoice_accounting_cur(cur, tenant_id, invoice_id)
                    await cur.execute(
                        "DELETE FROM invoices WHERE id = %s AND tenant_id = %s RETURNING id",
                        (invoice_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Invoice not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                await conn.commit()

        await with_connection_retry(_delete)
        await bump_accounting_revision(tenant_id)
        logger.info("Invoice deleted: tenant_id=%s invoice_id=%s", tenant_id, invoice_id)


_invoice_service: Optional[InvoiceService] = None


def get_invoice_service() -> InvoiceService:
    """Return the process-wide invoice service."""
    global _invoice_service
    if _invoice_service is None:
        _invoice_service = InvoiceService()
    return _invoice_service
