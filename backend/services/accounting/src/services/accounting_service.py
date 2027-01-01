"""Accounting documents: vendor bills, receipts/payments and form options.

Bills and payments are the source documents of the ledger. Every write runs in
one transaction that (1) validates the document and its money limits, (2)
inserts/updates the row, (3) (re)posts its balanced journal entry through
``journal`` and (4) bumps the tenant's accounting cache revision after commit.
Receipts can be applied to an invoice and payments to a vendor bill, which is
how a tenant sees who paid what against which sale and through which channel.
"""

import math
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional, Sequence
from uuid import UUID

from psycopg import errors as psycopg_errors

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.accounting import (
    ACCOUNT_TYPES,
    CONTACT_COLUMNS,
    DEFAULT_CURRENCY,
    LEDGER_ACCOUNT_COLUMNS,
    PAYMENT_COLUMNS,
    PAYMENT_DIRECTIONS,
    SUPPORTED_CURRENCIES,
    VENDOR_BILL_COLUMNS,
    serialize_contact,
    serialize_financial_account,
    serialize_ledger_account,
    serialize_payment,
    serialize_vendor_bill,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.accounting.src.services.cache import bump_revision
from backend.services.accounting.src.services.helpers import (
    decimal_field,
    enum_value,
    normalize_text,
    optional_uuid,
    parse_date,
)
from backend.services.accounting.src.services.journal import (
    allocate_tenant_number,
    bill_paid_total_cur,
    ensure_system_accounts,
    invoice_received_total_cur,
    post_bill_entry_cur,
    post_payment_entry_cur,
    delete_source_entry,
)
from backend.services.accounting.src.services.master_service import MasterDataService
from backend.services.accounting.src.services.posting import compute_bill_totals

logger = get_logger(__name__)

_MAX_ITEMS = 200


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------


def _optional_bool(value: Any, label: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    raise ValidationException(f"{label} must be true or false")


def _parse_currency(value: Any) -> str:
    currency = str(value).strip().upper() if value else DEFAULT_CURRENCY
    if currency not in SUPPORTED_CURRENCIES:
        raise ValidationException(
            "Currency must be one of: " + ", ".join(SUPPORTED_CURRENCIES)
        )
    return currency


def _normalize_bill_items(raw_items: Any) -> List[Dict[str, Any]]:
    """Validate and normalise the ordered line items of a vendor bill."""
    if not isinstance(raw_items, (list, tuple)) or len(raw_items) == 0:
        raise ValidationException("A bill needs at least one line item")
    if len(raw_items) > _MAX_ITEMS:
        raise ValidationException(f"A bill can have at most {_MAX_ITEMS} line items")

    items: List[Dict[str, Any]] = []
    for index, entry in enumerate(raw_items, start=1):
        if not isinstance(entry, Mapping):
            raise ValidationException(f"Line item {index} is invalid")
        description = normalize_text(
            entry.get("description"),
            f"Line item {index} description",
            max_length=500,
            required=True,
        )
        quantity = decimal_field(
            entry.get("quantity"), f"Line item {index} quantity", strictly_positive=True
        )
        unit_cost = decimal_field(
            entry.get("unit_cost"),
            f"Line item {index} unit cost",
            minimum=Decimal("0"),
        )
        items.append(
            {
                "catalog_item_id": optional_uuid(
                    entry.get("catalog_item_id"), f"Line item {index} catalog item"
                ),
                "catalog_variant_id": optional_uuid(
                    entry.get("catalog_variant_id"), f"Line item {index} catalog variant"
                ),
                "description": description,
                "quantity": quantity,
                "unit_cost": unit_cost,
            }
        )
    return items


def _validate_bill_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate the static (non-DB) fields of a bill payload."""
    vendor_name = normalize_text(
        payload.get("vendor_name"), "Vendor name", max_length=200
    )
    vendor_email = normalize_text(
        payload.get("vendor_email"), "Vendor email", max_length=255
    )
    vendor_phone = normalize_text(
        payload.get("vendor_phone"), "Vendor phone", max_length=50
    )
    vendor_address = normalize_text(
        payload.get("vendor_address"), "Vendor address", max_length=2000
    )
    notes = normalize_text(payload.get("notes"), "Notes", max_length=10000)
    bill_number = normalize_text(
        payload.get("bill_number"), "Bill number", max_length=40
    )

    issue_date = parse_date(payload.get("issue_date"), "Issue date") or date.today()
    due_date = parse_date(payload.get("due_date"), "Due date")
    if due_date is not None and due_date < issue_date:
        raise ValidationException("Due date cannot be earlier than the issue date")

    tax_percent = decimal_field(
        payload.get("tax_percent", Decimal("0")) or Decimal("0"),
        "Tax percent",
        minimum=Decimal("0"),
    )
    if tax_percent > Decimal("100"):
        raise ValidationException("Tax percent cannot be greater than 100")

    return {
        "vendor_id": optional_uuid(payload.get("vendor_id"), "Vendor id"),
        "bill_number": bill_number,
        "issue_date": issue_date,
        "due_date": due_date,
        "currency": _parse_currency(payload.get("currency")),
        "vendor_name": vendor_name,
        "vendor_email": vendor_email,
        "vendor_phone": vendor_phone,
        "vendor_address": vendor_address,
        "notes": notes,
        "tax_percent": tax_percent,
        "items": _normalize_bill_items(payload.get("items")),
    }


def _validate_payment_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Validate the static fields of a receipt/payment payload."""
    direction = payload.get("direction")
    if not isinstance(direction, str) or direction.strip().lower() not in PAYMENT_DIRECTIONS:
        raise ValidationException("Payment direction must be 'in' or 'out'")
    direction = direction.strip().lower()

    financial_account_id = optional_uuid(
        payload.get("financial_account_id"), "Money account"
    )
    if financial_account_id is None:
        raise ValidationException("Money account is required")

    amount = decimal_field(payload.get("amount"), "Amount", strictly_positive=True)
    payment_date = parse_date(payload.get("payment_date"), "Payment date") or date.today()
    reference = normalize_text(payload.get("reference"), "Reference", max_length=120)
    notes = normalize_text(payload.get("notes"), "Notes", max_length=10000)

    return {
        "direction": direction,
        "financial_account_id": financial_account_id,
        "contact_id": optional_uuid(payload.get("contact_id"), "Contact id"),
        "party_name": normalize_text(payload.get("party_name"), "Party name", max_length=200),
        "invoice_id": optional_uuid(payload.get("invoice_id"), "Invoice id"),
        "bill_id": optional_uuid(payload.get("bill_id"), "Bill id"),
        "category_account_id": optional_uuid(
            payload.get("category_account_id"), "Category account"
        ),
        "amount": amount,
        "payment_date": payment_date,
        "reference": reference,
        "notes": notes,
    }


def _add_overdue_flag(bill: Dict[str, Any]) -> Dict[str, Any]:
    due_date = bill.get("due_date")
    balance_due = bill.get("balance_due") or 0
    is_overdue = bool(
        due_date is not None
        and Decimal(str(balance_due)) > 0
        and due_date < date.today()
    )
    bill["is_overdue"] = is_overdue
    return bill


class AccountingService(MasterDataService):
    """Accounting documents (bills, payments), master data and form options."""

    # ------------------------------------------------------------------
    # Vendor bills
    # ------------------------------------------------------------------

    async def _resolve_bill_vendor(
        self, cur: Any, tenant_id: str, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate an optional vendor contact and fill blank snapshot fields."""
        vendor_id = data.get("vendor_id")
        if vendor_id is None:
            if not data.get("vendor_name"):
                raise ValidationException("Vendor name is required")
            return data
        await cur.execute(
            f"""
            SELECT {CONTACT_COLUMNS}
            FROM accounting_contacts
            WHERE id = %s AND tenant_id = %s
            """,
            (vendor_id, tenant_id),
        )
        contact = await cur.fetchone()
        if contact is None:
            raise ValidationException("Selected vendor does not exist for this tenant")
        if not data.get("vendor_name"):
            data["vendor_name"] = contact["name"]
        if not data.get("vendor_email"):
            data["vendor_email"] = contact["email"]
        if not data.get("vendor_phone"):
            data["vendor_phone"] = contact["phone"]
        if not data.get("vendor_address"):
            data["vendor_address"] = contact["address"]
        return data

    @staticmethod
    async def _resolve_bill_catalog_refs(
        cur: Any, tenant_id: str, items: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Keep only catalog references that belong to the tenant."""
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
                "SELECT id, item_id FROM catalog_variants WHERE tenant_id = %s AND id = ANY(%s)",
                (tenant_id, list(variant_ids)),
            )
            variant_items = {
                str(row["id"]): str(row["item_id"]) for row in await cur.fetchall()
            }
        resolved: List[Dict[str, Any]] = []
        for item in items:
            item_id = str(item["catalog_item_id"]) if item["catalog_item_id"] else None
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
    async def _insert_bill_items(
        cur: Any,
        tenant_id: str,
        bill_id: str,
        items: Sequence[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for position, item in enumerate(items):
            await cur.execute(
                """
                INSERT INTO vendor_bill_items (
                    tenant_id, bill_id, catalog_item_id, catalog_variant_id,
                    description, quantity, unit_cost, amount, position
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    tenant_id,
                    bill_id,
                    item["catalog_item_id"],
                    item["catalog_variant_id"],
                    item["description"],
                    item["quantity"],
                    item["unit_cost"],
                    item["amount"],
                    position,
                ),
            )
            rows.append(await cur.fetchone())
        return rows

    async def _load_bill_items(
        self, cur: Any, tenant_id: str, bill_ids: Sequence[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        if not bill_ids:
            return {}
        await cur.execute(
            """
            SELECT * FROM vendor_bill_items
            WHERE tenant_id = %s AND bill_id = ANY(%s)
            ORDER BY position ASC, created_at ASC, id ASC
            """,
            (tenant_id, [UUID(str(bill_id)) for bill_id in bill_ids]),
        )
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for row in await cur.fetchall():
            grouped.setdefault(str(row["bill_id"]), []).append(row)
        return grouped

    async def list_bills(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        q: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a paginated list of vendor bills with settlement state."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))

        outer_filters: List[str] = []
        outer_params: List[Any] = []
        inner_filters = ["b.tenant_id = %s"]
        inner_params: List[Any] = [tenant_id]
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            inner_filters.append("(b.bill_number ILIKE %s OR b.vendor_name ILIKE %s)")
            inner_params.extend([pattern, pattern])
        if status:
            status_value = status.strip().lower()
            if status_value == "overdue":
                outer_filters.append("is_overdue = true")
            elif status_value in {"unpaid", "partial", "paid"}:
                outer_filters.append("payment_status = %s")
                outer_params.append(status_value)
            else:
                raise ValidationException("Status must be one of: unpaid, partial, paid, overdue")
        inner_where = " AND ".join(inner_filters)
        outer_where = (" WHERE " + " AND ".join(outer_filters)) if outer_filters else ""

        base_cte = f"""
            WITH paid AS (
                SELECT bill_id, SUM(amount) AS paid
                FROM accounting_payments
                WHERE tenant_id = %s
                  AND direction = 'out'::paymentdirection
                  AND bill_id IS NOT NULL
                GROUP BY bill_id
            ),
            bills AS (
                SELECT b.id, b.tenant_id, b.vendor_id, b.bill_number, b.issue_date,
                       b.due_date, b.currency, b.vendor_name, b.vendor_email,
                       b.vendor_phone, b.vendor_address, b.notes, b.subtotal,
                       b.tax_percent, b.total, b.created_by, b.created_at, b.updated_at,
                       COALESCE(p.paid, 0) AS paid_amount,
                       GREATEST(b.total - COALESCE(p.paid, 0), 0) AS balance_due,
                       CASE
                           WHEN COALESCE(p.paid, 0) <= 0 THEN 'unpaid'
                           WHEN COALESCE(p.paid, 0) < b.total THEN 'partial'
                           ELSE 'paid'
                       END AS payment_status,
                       (b.due_date IS NOT NULL AND b.due_date < CURRENT_DATE
                        AND b.total - COALESCE(p.paid, 0) > 0) AS is_overdue
                FROM vendor_bills b
                LEFT JOIN paid p ON p.bill_id = b.id
                WHERE {inner_where}
            )
        """

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        base_cte
                        + f"SELECT COUNT(*) AS total FROM bills{outer_where}",
                        (tenant_id, *inner_params, *outer_params),
                    )
                    total = int((await cur.fetchone())["total"])
                    await cur.execute(
                        base_cte
                        + f"""
                        SELECT * FROM bills{outer_where}
                        ORDER BY issue_date DESC, created_at DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (
                            tenant_id,
                            *inner_params,
                            *outer_params,
                            page_size,
                            (page - 1) * page_size,
                        ),
                    )
                    rows = list(await cur.fetchall())
                    items_by_bill = await self._load_bill_items(
                        cur, tenant_id, [str(row["id"]) for row in rows]
                    )
            return {"rows": rows, "items": items_by_bill, "total": total}

        result = await with_connection_retry(_query)
        total = result["total"]
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        items = []
        for row in result["rows"]:
            bill = serialize_vendor_bill(
                row,
                result["items"].get(str(row["id"]), []),
                paid_amount=row["paid_amount"],
                payment_status=row["payment_status"],
            )
            bill["is_overdue"] = bool(row["is_overdue"])
            items.append(bill)
        return {
            "items": items,
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def get_bill(self, bill_id: str, *, tenant_id: str) -> Dict[str, Any]:
        """Return one vendor bill with its items and settlement state."""

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT b.*, COALESCE(p.paid, 0) AS paid_amount
                        FROM vendor_bills b
                        LEFT JOIN (
                            SELECT bill_id, SUM(amount) AS paid
                            FROM accounting_payments
                            WHERE tenant_id = %s
                              AND direction = 'out'::paymentdirection
                              AND bill_id IS NOT NULL
                            GROUP BY bill_id
                        ) p ON p.bill_id = b.id
                        WHERE b.id = %s AND b.tenant_id = %s
                        """,
                        (tenant_id, bill_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        return None
                    grouped = await self._load_bill_items(cur, tenant_id, [bill_id])
            return {"row": row, "items": grouped.get(bill_id, [])}

        result = await with_connection_retry(_query)
        if result is None:
            raise BusinessLogicException(
                "Bill not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        row = result["row"]
        paid = row["paid_amount"] or Decimal("0")
        total = row["total"] or Decimal("0")
        if paid <= 0:
            status = "unpaid"
        elif paid < total:
            status = "partial"
        else:
            status = "paid"
        bill = serialize_vendor_bill(
            row, result["items"], paid_amount=paid, payment_status=status
        )
        return _add_overdue_flag(bill)

    async def create_bill(
        self,
        *,
        tenant_id: str,
        created_by: Optional[str],
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Record a vendor bill and post its journal entry atomically."""
        data = _validate_bill_payload(payload)

        async def _create() -> str:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    data_with_vendor = await self._resolve_bill_vendor(
                        cur, tenant_id, dict(data)
                    )
                    resolved_items = await self._resolve_bill_catalog_refs(
                        cur, tenant_id, data_with_vendor["items"]
                    )
                    priced_items, subtotal, _tax_amount, total = compute_bill_totals(
                        resolved_items, data_with_vendor["tax_percent"]
                    )
                    bill_number = data_with_vendor["bill_number"]
                    if not bill_number:
                        bill_number = await allocate_tenant_number(
                            cur,
                            tenant_id,
                            table="vendor_bills",
                            column="bill_number",
                            prefix="BILL",
                        )
                    await cur.execute(
                        f"""
                        INSERT INTO vendor_bills (
                            tenant_id, vendor_id, bill_number, issue_date, due_date,
                            currency, vendor_name, vendor_email, vendor_phone,
                            vendor_address, notes, subtotal, tax_percent, total,
                            created_by
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                        )
                        RETURNING {VENDOR_BILL_COLUMNS}
                        """,
                        (
                            tenant_id,
                            data_with_vendor["vendor_id"],
                            bill_number,
                            data_with_vendor["issue_date"],
                            data_with_vendor["due_date"],
                            data_with_vendor["currency"],
                            data_with_vendor["vendor_name"],
                            data_with_vendor["vendor_email"],
                            data_with_vendor["vendor_phone"],
                            data_with_vendor["vendor_address"],
                            data_with_vendor["notes"],
                            subtotal,
                            data_with_vendor["tax_percent"],
                            total,
                            created_by,
                        ),
                    )
                    row = await cur.fetchone()
                    item_rows = await self._insert_bill_items(
                        cur, tenant_id, str(row["id"]), priced_items
                    )
                    await post_bill_entry_cur(
                        cur, tenant_id, row, item_rows, created_by
                    )
                await conn.commit()
            return str(row["id"])

        try:
            bill_id = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "A bill with that number already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        await bump_revision(tenant_id)
        logger.info("Vendor bill created: tenant_id=%s bill_id=%s", tenant_id, bill_id)
        return await self.get_bill(bill_id, tenant_id=tenant_id)

    async def update_bill(
        self,
        bill_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch a vendor bill, repost its journal and honour paid amounts."""

        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {VENDOR_BILL_COLUMNS}
                        FROM vendor_bills
                        WHERE id = %s AND tenant_id = %s
                        FOR UPDATE
                        """,
                        (bill_id, tenant_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise BusinessLogicException(
                            "Bill not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    existing_items = (
                        await self._load_bill_items(cur, tenant_id, [bill_id])
                    ).get(bill_id, [])
                    updates = {key: value for key, value in payload.items() if key != "items"}
                    # Explicit nulls on required columns are ignored.
                    for required_key in ("issue_date", "currency", "tax_percent"):
                        if required_key in updates and updates[required_key] is None:
                            updates.pop(required_key)
                    replace_items = payload.get("items") is not None
                    effective = {
                        "vendor_id": updates.get("vendor_id", row["vendor_id"]),
                        "bill_number": updates.get("bill_number", row["bill_number"]),
                        "issue_date": updates.get("issue_date", row["issue_date"]),
                        "due_date": updates.get("due_date", row["due_date"]),
                        "currency": updates.get("currency", row["currency"]),
                        "vendor_name": updates.get("vendor_name", row["vendor_name"]),
                        "vendor_email": updates.get("vendor_email", row["vendor_email"]),
                        "vendor_phone": updates.get("vendor_phone", row["vendor_phone"]),
                        "vendor_address": updates.get(
                            "vendor_address", row["vendor_address"]
                        ),
                        "notes": updates.get("notes", row["notes"]),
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
                                    "unit_cost": item["unit_cost"],
                                }
                                for item in existing_items
                            ]
                        ),
                    }
                    data = _validate_bill_payload(effective)
                    data = await self._resolve_bill_vendor(cur, tenant_id, data)
                    if not data["vendor_name"]:
                        raise ValidationException("Vendor name is required")
                    resolved_items = await self._resolve_bill_catalog_refs(
                        cur, tenant_id, data["items"]
                    )
                    priced_items, subtotal, _tax_amount, total = compute_bill_totals(
                        resolved_items, data["tax_percent"]
                    )
                    paid = await bill_paid_total_cur(cur, tenant_id, bill_id)
                    if paid > total:
                        raise BusinessLogicException(
                            "Bill total cannot be lower than the amount already paid "
                            f"({paid:.2f}).",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    bill_number = data["bill_number"]
                    if not bill_number:
                        raise ValidationException("Bill number is required")
                    await cur.execute(
                        f"""
                        UPDATE vendor_bills SET
                            vendor_id = %s,
                            bill_number = %s,
                            issue_date = %s,
                            due_date = %s,
                            currency = %s,
                            vendor_name = %s,
                            vendor_email = %s,
                            vendor_phone = %s,
                            vendor_address = %s,
                            notes = %s,
                            subtotal = %s,
                            tax_percent = %s,
                            total = %s
                        WHERE id = %s AND tenant_id = %s
                        RETURNING {VENDOR_BILL_COLUMNS}
                        """,
                        (
                            data["vendor_id"],
                            bill_number,
                            data["issue_date"],
                            data["due_date"],
                            data["currency"],
                            data["vendor_name"],
                            data["vendor_email"],
                            data["vendor_phone"],
                            data["vendor_address"],
                            data["notes"],
                            subtotal,
                            data["tax_percent"],
                            total,
                            bill_id,
                            tenant_id,
                        ),
                    )
                    updated_row = await cur.fetchone()
                    if replace_items:
                        await cur.execute(
                            "DELETE FROM vendor_bill_items WHERE bill_id = %s AND tenant_id = %s",
                            (bill_id, tenant_id),
                        )
                        item_rows = await self._insert_bill_items(
                            cur, tenant_id, bill_id, priced_items
                        )
                    else:
                        item_rows = existing_items
                    await post_bill_entry_cur(
                        cur, tenant_id, updated_row, item_rows, None
                    )
                await conn.commit()

        try:
            await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "A bill with that number already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )
        await bump_revision(tenant_id)
        return await self.get_bill(bill_id, tenant_id=tenant_id)

    async def delete_bill(self, bill_id: str, *, tenant_id: str) -> None:
        """Delete a vendor bill that has no payments, removing its journal."""

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM vendor_bills WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (bill_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Bill not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    paid = await bill_paid_total_cur(cur, tenant_id, bill_id)
                    if paid > 0:
                        raise BusinessLogicException(
                            "Cannot delete a vendor bill that has payments recorded. "
                            "Delete the payments first.",
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    await delete_source_entry(cur, tenant_id, "bill", bill_id)
                    await cur.execute(
                        "DELETE FROM vendor_bills WHERE id = %s AND tenant_id = %s",
                        (bill_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        await bump_revision(tenant_id)

    # ------------------------------------------------------------------
    # Payments / receipts
    # ------------------------------------------------------------------

    _PAYMENT_SELECT = """
        SELECT p.id, p.tenant_id, p.payment_number, p.direction::text AS direction,
               p.financial_account_id, fa.name AS financial_account_name,
               p.contact_id, c.name AS contact_name, p.party_name,
               p.invoice_id, i.invoice_number,
               p.bill_id, b.bill_number,
               p.category_account_id, la.name AS category_account_name,
               p.amount, p.payment_date, p.reference, p.notes,
               p.created_by, p.created_at, p.updated_at
        FROM accounting_payments p
        JOIN financial_accounts fa
          ON fa.id = p.financial_account_id AND fa.tenant_id = p.tenant_id
        LEFT JOIN accounting_contacts c
               ON c.id = p.contact_id AND c.tenant_id = p.tenant_id
        LEFT JOIN invoices i
               ON i.id = p.invoice_id AND i.tenant_id = p.tenant_id
        LEFT JOIN vendor_bills b
               ON b.id = p.bill_id AND b.tenant_id = p.tenant_id
        LEFT JOIN ledger_accounts la
               ON la.id = p.category_account_id AND la.tenant_id = p.tenant_id
    """

    async def list_payments(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        direction: Optional[str] = None,
        financial_account_id: Optional[str] = None,
        contact_id: Optional[str] = None,
        invoice_id: Optional[str] = None,
        bill_id: Optional[str] = None,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        q: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a paginated list of receipts/payments with channel labels."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        filters = ["p.tenant_id = %s"]
        params: List[Any] = [tenant_id]

        if direction:
            if direction not in PAYMENT_DIRECTIONS:
                raise ValidationException("Direction must be 'in' or 'out'")
            filters.append("p.direction::text = %s")
            params.append(direction)
        for column, value in (
            ("p.financial_account_id", financial_account_id),
            ("p.contact_id", contact_id),
            ("p.invoice_id", invoice_id),
            ("p.bill_id", bill_id),
        ):
            if value:
                filters.append(f"{column} = %s")
                params.append(value)
        start = parse_date(from_date, "From date")
        end = parse_date(to_date, "To date")
        if start and end and end < start:
            raise ValidationException("To date cannot be earlier than the from date")
        if start:
            filters.append("p.payment_date >= %s")
            params.append(start)
        if end:
            filters.append("p.payment_date <= %s")
            params.append(end)
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            filters.append(
                "(p.payment_number ILIKE %s OR p.party_name ILIKE %s "
                "OR p.reference ILIKE %s OR i.invoice_number ILIKE %s "
                "OR b.bill_number ILIKE %s OR fa.name ILIKE %s)"
            )
            params.extend([pattern] * 6)
        where_sql = " AND ".join(filters)

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT COUNT(*) AS total
                        FROM accounting_payments p
                        JOIN financial_accounts fa
                          ON fa.id = p.financial_account_id AND fa.tenant_id = p.tenant_id
                        LEFT JOIN invoices i
                               ON i.id = p.invoice_id AND i.tenant_id = p.tenant_id
                        LEFT JOIN vendor_bills b
                               ON b.id = p.bill_id AND b.tenant_id = p.tenant_id
                        WHERE {where_sql}
                        """,
                        params,
                    )
                    total = int((await cur.fetchone())["total"])
                    await cur.execute(
                        self._PAYMENT_SELECT
                        + f"""
                        WHERE {where_sql}
                        ORDER BY p.payment_date DESC, p.created_at DESC, p.id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (*params, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
            return {"rows": rows, "total": total}

        result = await with_connection_retry(_query)
        total = result["total"]
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return {
            "items": [serialize_payment(row) for row in result["rows"]],
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def get_payment(self, payment_id: str, *, tenant_id: str) -> Dict[str, Any]:
        """Return one receipt/payment with joined labels."""

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        self._PAYMENT_SELECT
                        + " WHERE p.id = %s AND p.tenant_id = %s",
                        (payment_id, tenant_id),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if row is None:
            raise BusinessLogicException(
                "Payment not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return serialize_payment(row)

    async def _prepare_payment_cur(
        self,
        cur: Any,
        tenant_id: str,
        data: Dict[str, Any],
        *,
        exclude_payment: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Validate references and money limits inside the write transaction."""
        direction = data["direction"]
        if direction == "in" and data["bill_id"] is not None:
            raise ValidationException("A receipt cannot be linked to a vendor bill")
        if direction == "out" and data["invoice_id"] is not None:
            raise ValidationException("A payment cannot be linked to a customer invoice")
        if (data["invoice_id"] or data["bill_id"]) and data["category_account_id"]:
            raise ValidationException(
                "Category account is only used when the payment is not linked "
                "to an invoice or bill"
            )

        await cur.execute(
            """
            SELECT id, name, kind::text AS kind, is_active, ledger_account_id
            FROM financial_accounts
            WHERE id = %s AND tenant_id = %s
            """,
            (data["financial_account_id"], tenant_id),
        )
        financial = await cur.fetchone()
        if financial is None:
            raise ValidationException(
                "Selected money account does not exist for this tenant"
            )
        if not financial["is_active"] and (
            exclude_payment is None
            or str(exclude_payment["financial_account_id"])
            != str(data["financial_account_id"])
        ):
            raise ValidationException("Selected money account is inactive")

        contact = None
        if data["contact_id"] is not None:
            await cur.execute(
                "SELECT id, name FROM accounting_contacts WHERE id = %s AND tenant_id = %s",
                (data["contact_id"], tenant_id),
            )
            contact = await cur.fetchone()
            if contact is None:
                raise ValidationException("Selected contact does not exist for this tenant")

        if data["invoice_id"] is not None:
            await cur.execute(
                """
                SELECT id, invoice_number, customer_name, total
                FROM invoices
                WHERE id = %s AND tenant_id = %s
                """,
                (data["invoice_id"], tenant_id),
            )
            invoice = await cur.fetchone()
            if invoice is None:
                raise ValidationException("Selected invoice does not exist for this tenant")
            applied = await invoice_received_total_cur(cur, tenant_id, str(invoice["id"]))
            if (
                exclude_payment is not None
                and exclude_payment.get("direction") == "in"
                and exclude_payment.get("invoice_id")
                and str(exclude_payment["invoice_id"]) == str(invoice["id"])
            ):
                applied -= Decimal(str(exclude_payment["amount"]))
            balance_due = Decimal(str(invoice["total"])) - applied
            if data["amount"] > balance_due:
                raise BusinessLogicException(
                    f"Receipt exceeds the invoice balance due ({balance_due:.2f}).",
                    error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                )
            if not data["party_name"]:
                data["party_name"] = invoice["customer_name"]

        if data["bill_id"] is not None:
            await cur.execute(
                """
                SELECT id, bill_number, vendor_id, vendor_name, total
                FROM vendor_bills
                WHERE id = %s AND tenant_id = %s
                """,
                (data["bill_id"], tenant_id),
            )
            bill = await cur.fetchone()
            if bill is None:
                raise ValidationException(
                    "Selected vendor bill does not exist for this tenant"
                )
            applied = await bill_paid_total_cur(cur, tenant_id, str(bill["id"]))
            if (
                exclude_payment is not None
                and exclude_payment.get("direction") == "out"
                and exclude_payment.get("bill_id")
                and str(exclude_payment["bill_id"]) == str(bill["id"])
            ):
                applied -= Decimal(str(exclude_payment["amount"]))
            balance_due = Decimal(str(bill["total"])) - applied
            if data["amount"] > balance_due:
                raise BusinessLogicException(
                    f"Payment exceeds the bill balance due ({balance_due:.2f}).",
                    error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                )
            if not data["party_name"]:
                data["party_name"] = bill["vendor_name"]
            if data["contact_id"] is None and bill["vendor_id"]:
                data["contact_id"] = bill["vendor_id"]

        if data["category_account_id"] is not None:
            await cur.execute(
                """
                SELECT id, account_type::text AS account_type
                FROM ledger_accounts
                WHERE id = %s AND tenant_id = %s
                """,
                (data["category_account_id"], tenant_id),
            )
            category = await cur.fetchone()
            if category is None:
                raise ValidationException("Selected category account does not exist")
            required_type = "income" if direction == "in" else "expense"
            if enum_value(category["account_type"]) != required_type:
                raise ValidationException(
                    "Category account must be an income account for receipts"
                    if direction == "in"
                    else "Category account must be an expense account for payments"
                )

        if not data["party_name"]:
            if contact is not None:
                data["party_name"] = contact["name"]
            else:
                raise ValidationException("Party name is required")
        if len(data["party_name"]) > 200:
            raise ValidationException("Party name must be 200 characters or fewer")
        return data

    @staticmethod
    def _payment_row_for_posting(payment_id: str, data: Dict[str, Any], number: str) -> Dict[str, Any]:
        return {
            "id": payment_id,
            "payment_number": number,
            "direction": data["direction"],
            "financial_account_id": data["financial_account_id"],
            "contact_id": data["contact_id"],
            "invoice_id": data["invoice_id"],
            "bill_id": data["bill_id"],
            "category_account_id": data["category_account_id"],
            "amount": data["amount"],
            "payment_date": data["payment_date"],
            "party_name": data["party_name"],
        }

    async def create_payment(
        self,
        *,
        tenant_id: str,
        created_by: Optional[str],
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Record a receipt (``in``) or payment (``out``) and post its journal."""
        data = _validate_payment_payload(payload)

        async def _create() -> str:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    data_ready = await self._prepare_payment_cur(
                        cur, tenant_id, dict(data)
                    )
                    payment_number = await allocate_tenant_number(
                        cur,
                        tenant_id,
                        table="accounting_payments",
                        column="payment_number",
                        prefix="PMT",
                    )
                    await cur.execute(
                        f"""
                        INSERT INTO accounting_payments (
                            tenant_id, payment_number, direction, financial_account_id,
                            contact_id, party_name, invoice_id, bill_id,
                            category_account_id, amount, payment_date, reference,
                            notes, created_by
                        )
                        VALUES (
                            %s, %s, %s::paymentdirection, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s
                        )
                        RETURNING {PAYMENT_COLUMNS}
                        """,
                        (
                            tenant_id,
                            payment_number,
                            data_ready["direction"],
                            data_ready["financial_account_id"],
                            data_ready["contact_id"],
                            data_ready["party_name"],
                            data_ready["invoice_id"],
                            data_ready["bill_id"],
                            data_ready["category_account_id"],
                            data_ready["amount"],
                            data_ready["payment_date"],
                            data_ready["reference"],
                            data_ready["notes"],
                            created_by,
                        ),
                    )
                    row = await cur.fetchone()
                    payment_row = self._payment_row_for_posting(
                        str(row["id"]), data_ready, payment_number
                    )
                    await post_payment_entry_cur(cur, tenant_id, payment_row, created_by)
                await conn.commit()
            return str(row["id"])

        payment_id = await with_connection_retry(_create)
        await bump_revision(tenant_id)
        logger.info(
            "Accounting payment created: tenant_id=%s payment_id=%s",
            tenant_id,
            payment_id,
        )
        return await self.get_payment(payment_id, tenant_id=tenant_id)

    async def update_payment(
        self,
        payment_id: str,
        *,
        tenant_id: str,
        payload: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Patch a payment, re-validating limits and reposting its journal."""

        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {PAYMENT_COLUMNS}
                        FROM accounting_payments
                        WHERE id = %s AND tenant_id = %s
                        FOR UPDATE
                        """,
                        (payment_id, tenant_id),
                    )
                    existing = await cur.fetchone()
                    if existing is None:
                        raise BusinessLogicException(
                            "Payment not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    merged = {
                        "direction": payload.get("direction", existing["direction"]),
                        "financial_account_id": payload.get(
                            "financial_account_id", existing["financial_account_id"]
                        ),
                        "contact_id": payload.get("contact_id", existing["contact_id"]),
                        "party_name": payload.get("party_name", existing["party_name"]),
                        "invoice_id": payload.get("invoice_id", existing["invoice_id"]),
                        "bill_id": payload.get("bill_id", existing["bill_id"]),
                        "category_account_id": payload.get(
                            "category_account_id", existing["category_account_id"]
                        ),
                        "amount": payload.get("amount", existing["amount"]),
                        "payment_date": payload.get(
                            "payment_date", existing["payment_date"]
                        ),
                        "reference": payload.get("reference", existing["reference"]),
                        "notes": payload.get("notes", existing["notes"]),
                    }
                    data = _validate_payment_payload(merged)
                    data_ready = await self._prepare_payment_cur(
                        cur, tenant_id, dict(data), exclude_payment=existing
                    )
                    await cur.execute(
                        """
                        UPDATE accounting_payments SET
                            direction = %s::paymentdirection,
                            financial_account_id = %s,
                            contact_id = %s,
                            party_name = %s,
                            invoice_id = %s,
                            bill_id = %s,
                            category_account_id = %s,
                            amount = %s,
                            payment_date = %s,
                            reference = %s,
                            notes = %s
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (
                            data_ready["direction"],
                            data_ready["financial_account_id"],
                            data_ready["contact_id"],
                            data_ready["party_name"],
                            data_ready["invoice_id"],
                            data_ready["bill_id"],
                            data_ready["category_account_id"],
                            data_ready["amount"],
                            data_ready["payment_date"],
                            data_ready["reference"],
                            data_ready["notes"],
                            payment_id,
                            tenant_id,
                        ),
                    )
                    payment_row = self._payment_row_for_posting(
                        payment_id, data_ready, existing["payment_number"]
                    )
                    await post_payment_entry_cur(cur, tenant_id, payment_row, None)
                await conn.commit()

        await with_connection_retry(_update)
        await bump_revision(tenant_id)
        return await self.get_payment(payment_id, tenant_id=tenant_id)

    async def delete_payment(self, payment_id: str, *, tenant_id: str) -> None:
        """Delete a receipt/payment and remove its journal entry."""

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT id FROM accounting_payments "
                        "WHERE id = %s AND tenant_id = %s FOR UPDATE",
                        (payment_id, tenant_id),
                    )
                    if await cur.fetchone() is None:
                        raise BusinessLogicException(
                            "Payment not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    await delete_source_entry(cur, tenant_id, "payment", payment_id)
                    await cur.execute(
                        "DELETE FROM accounting_payments WHERE id = %s AND tenant_id = %s",
                        (payment_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_delete)
        await bump_revision(tenant_id)

    # ------------------------------------------------------------------
    # Drawer form options
    # ------------------------------------------------------------------

    async def get_form_options(self, *, tenant_id: str) -> Dict[str, Any]:
        """Everything the bill and payment drawers need in one read."""

        async def _query() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await ensure_system_accounts(cur, tenant_id)
                    await cur.execute(
                        """
                        SELECT COALESCE(
                            MAX(CAST(SUBSTRING(bill_number FROM 6) AS INTEGER)), 0
                        ) + 1 AS next_value
                        FROM vendor_bills
                        WHERE tenant_id = %s AND bill_number ~ '^BILL-[0-9]+$'
                        """,
                        (tenant_id,),
                    )
                    next_bill = int((await cur.fetchone())["next_value"])
                    await cur.execute(
                        """
                        SELECT COALESCE(
                            MAX(CAST(SUBSTRING(payment_number FROM 5) AS INTEGER)), 0
                        ) + 1 AS next_value
                        FROM accounting_payments
                        WHERE tenant_id = %s AND payment_number ~ '^PMT-[0-9]+$'
                        """,
                        (tenant_id,),
                    )
                    next_payment = int((await cur.fetchone())["next_value"])

                    accounts = await self._financial_accounts_query(
                        cur, tenant_id, include_inactive=False
                    )
                    await cur.execute(
                        f"""
                        SELECT {CONTACT_COLUMNS}
                        FROM accounting_contacts
                        WHERE tenant_id = %s AND is_active = true
                        ORDER BY lower(name) ASC
                        """,
                        (tenant_id,),
                    )
                    contacts = list(await cur.fetchall())
                    await cur.execute(
                        """
                        SELECT id, tenant_id, code, name,
                               account_type::text AS account_type,
                               account_subtype, system_key, description,
                               is_active, created_at, updated_at
                        FROM ledger_accounts
                        WHERE tenant_id = %s AND is_active = true
                        ORDER BY code ASC
                        """,
                        (tenant_id,),
                    )
                    ledger_rows = list(await cur.fetchall())
                    await cur.execute(
                        """
                        SELECT i.id, i.invoice_number, i.issue_date, i.due_date,
                               i.currency, i.customer_name, i.total,
                               COALESCE(p.paid, 0) AS paid_amount,
                               GREATEST(i.total - COALESCE(p.paid, 0), 0) AS balance_due
                        FROM invoices i
                        LEFT JOIN (
                            SELECT invoice_id, SUM(amount) AS paid
                            FROM accounting_payments
                            WHERE tenant_id = %s
                              AND direction = 'in'::paymentdirection
                              AND invoice_id IS NOT NULL
                            GROUP BY invoice_id
                        ) p ON p.invoice_id = i.id
                        WHERE i.tenant_id = %s
                          AND i.total - COALESCE(p.paid, 0) > 0
                        ORDER BY i.issue_date DESC, i.created_at DESC
                        LIMIT 100
                        """,
                        (tenant_id, tenant_id),
                    )
                    open_invoices = list(await cur.fetchall())
                    await cur.execute(
                        """
                        SELECT b.id, b.bill_number, b.issue_date, b.due_date,
                               b.currency, b.vendor_name, b.total,
                               COALESCE(p.paid, 0) AS paid_amount,
                               GREATEST(b.total - COALESCE(p.paid, 0), 0) AS balance_due
                        FROM vendor_bills b
                        LEFT JOIN (
                            SELECT bill_id, SUM(amount) AS paid
                            FROM accounting_payments
                            WHERE tenant_id = %s
                              AND direction = 'out'::paymentdirection
                              AND bill_id IS NOT NULL
                            GROUP BY bill_id
                        ) p ON p.bill_id = b.id
                        WHERE b.tenant_id = %s
                          AND b.total - COALESCE(p.paid, 0) > 0
                        ORDER BY b.issue_date DESC, b.created_at DESC
                        LIMIT 100
                        """,
                        (tenant_id, tenant_id),
                    )
                    open_bills = list(await cur.fetchall())

                    await cur.execute(
                        """
                        SELECT id, name, item_type::text AS item_type, currency
                        FROM catalog_items
                        WHERE tenant_id = %s
                          AND status <> 'archived'::catalogitemstatus
                        ORDER BY item_type ASC, lower(name) ASC
                        """,
                        (tenant_id,),
                    )
                    catalog_rows = list(await cur.fetchall())
                    variants_by_item: Dict[str, List[Dict[str, Any]]] = {}
                    item_ids = [row["id"] for row in catalog_rows]
                    if item_ids:
                        await cur.execute(
                            """
                            SELECT id, item_id, title, price, cost_price, is_default
                            FROM catalog_variants
                            WHERE tenant_id = %s AND item_id = ANY(%s) AND is_active = true
                            ORDER BY position ASC, lower(title) ASC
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
                                    "cost_price": row["cost_price"],
                                    "is_default": bool(row["is_default"]),
                                }
                            )
                await conn.commit()
            return {
                "next_bill_number": f"BILL-{next_bill:04d}",
                "next_payment_number": f"PMT-{next_payment:04d}",
                "accounts": accounts,
                "contacts": contacts,
                "ledger_rows": ledger_rows,
                "open_invoices": open_invoices,
                "open_bills": open_bills,
                "catalog_rows": catalog_rows,
                "variants_by_item": variants_by_item,
            }

        result = await with_connection_retry(_query)
        return {
            "next_bill_number": result["next_bill_number"],
            "next_payment_number": result["next_payment_number"],
            "financial_accounts": [
                serialize_financial_account(row) for row in result["accounts"]
            ],
            "contacts": [serialize_contact(row) for row in result["contacts"]],
            "ledger_accounts": [
                serialize_ledger_account(row) for row in result["ledger_rows"]
            ],
            "open_invoices": [
                {
                    "id": str(row["id"]),
                    "invoice_number": row["invoice_number"],
                    "issue_date": row["issue_date"],
                    "due_date": row["due_date"],
                    "currency": row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY,
                    "customer_name": row["customer_name"],
                    "total": row["total"],
                    "paid_amount": row["paid_amount"],
                    "balance_due": row["balance_due"],
                }
                for row in result["open_invoices"]
            ],
            "open_bills": [
                {
                    "id": str(row["id"]),
                    "bill_number": row["bill_number"],
                    "issue_date": row["issue_date"],
                    "due_date": row["due_date"],
                    "currency": row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY,
                    "vendor_name": row["vendor_name"],
                    "total": row["total"],
                    "paid_amount": row["paid_amount"],
                    "balance_due": row["balance_due"],
                }
                for row in result["open_bills"]
            ],
            "catalog_items": [
                {
                    "id": str(row["id"]),
                    "name": row["name"],
                    "item_type": enum_value(row["item_type"]),
                    "currency": row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY,
                    "variants": result["variants_by_item"].get(str(row["id"]), []),
                }
                for row in result["catalog_rows"]
            ],
        }


_accounting_service: Optional[AccountingService] = None


def get_accounting_service() -> AccountingService:
    """Return the process-wide accounting service."""
    global _accounting_service
    if _accounting_service is None:
        _accounting_service = AccountingService()
    return _accounting_service
