"""Journal engine: system chart accounts, numbering and automatic postings.

All functions accept an open psycopg cursor so they run inside the caller's
transaction (invoice create/update, bill save, payment save). Keeping the
journal write in the same transaction as its source document guarantees the
ledger can never drift from the document that produced it.
"""

from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional, Sequence

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.contracts.models.accounting import (
    SYSTEM_ACCOUNTS,
    serialize_ledger_account,
)
from backend.services.accounting.src.services.helpers import enum_value
from backend.services.accounting.src.services.posting import (
    ZERO,
    build_bill_lines,
    build_invoice_lines,
    build_payment_lines,
    lines_are_balanced,
    money,
)


async def ensure_system_accounts(cur: Any, tenant_id: str) -> None:
    """Create any missing default chart-of-accounts rows for a tenant."""
    for account in SYSTEM_ACCOUNTS:
        await cur.execute(
            """
            INSERT INTO ledger_accounts (
                tenant_id, code, name, account_type, account_subtype,
                system_key, description
            )
            VALUES (%s, %s, %s, %s::ledgeraccounttype, %s, %s, %s)
            ON CONFLICT (tenant_id, system_key) DO NOTHING
            """,
            (
                tenant_id,
                account["code"],
                account["name"],
                account["account_type"],
                account["account_subtype"],
                account["system_key"],
                account["description"],
            ),
        )


async def fetch_system_accounts(cur: Any, tenant_id: str) -> Dict[str, Dict[str, Any]]:
    """Return ``{system_key: ledger account row}`` for one tenant."""
    await cur.execute(
        """
        SELECT id, tenant_id, code, name, account_type, account_subtype,
               system_key, description, is_active, created_at, updated_at
        FROM ledger_accounts
        WHERE tenant_id = %s AND system_key IS NOT NULL
        """,
        (tenant_id,),
    )
    return {row["system_key"]: row for row in await cur.fetchall()}


async def ensure_and_fetch_system_accounts(
    cur: Any, tenant_id: str
) -> Dict[str, Dict[str, Any]]:
    """Seed the default chart when needed and return the system accounts."""
    await ensure_system_accounts(cur, tenant_id)
    return await fetch_system_accounts(cur, tenant_id)


async def allocate_tenant_number(
    cur: Any,
    tenant_id: str,
    *,
    table: str,
    column: str,
    prefix: str,
    width: int = 4,
) -> str:
    """Allocate the next ``PREFIX-0001`` style number under the tenant lock.

    ``table``/``column``/``prefix`` are internal constants (never request
    input) so interpolating them into the SQL is safe.
    """
    await cur.execute("SELECT id FROM tenants WHERE id = %s FOR UPDATE", (tenant_id,))
    if await cur.fetchone() is None:
        raise ValidationException("Tenant account not found")
    start_index = len(prefix) + 2
    await cur.execute(
        f"""
        SELECT COALESCE(
            MAX(CAST(SUBSTRING({column} FROM {start_index}) AS INTEGER)), 0
        ) + 1 AS next_value
        FROM {table}
        WHERE tenant_id = %s AND {column} ~ %s
        """,
        (tenant_id, f"^{prefix}-[0-9]+$"),
    )
    row = await cur.fetchone()
    next_value = int(row["next_value"]) if row and row["next_value"] is not None else 1
    return f"{prefix}-{next_value:0{width}d}"


async def delete_source_entry(
    cur: Any, tenant_id: str, source_type: str, source_id: str
) -> None:
    """Remove the journal entry (lines cascade) posted for a source document."""
    await cur.execute(
        """
        DELETE FROM journal_entries
        WHERE tenant_id = %s
          AND source_type = %s::journalsourcetype
          AND source_id = %s
        """,
        (tenant_id, source_type, source_id),
    )


async def insert_journal_entry(
    cur: Any,
    tenant_id: str,
    *,
    entry_date: Any,
    memo: str,
    source_type: str,
    source_id: Optional[str],
    created_by: Optional[str],
    lines: Sequence[Mapping[str, Any]],
    accounts: Mapping[str, Mapping[str, Any]],
) -> Optional[str]:
    """Write one balanced journal entry plus its lines; returns the entry id.

    Returns ``None`` when every line nets to zero (e.g. a zero-total invoice).
    """
    resolved: List[Dict[str, Any]] = []
    debit_total = ZERO
    credit_total = ZERO
    for line in lines:
        debit = money(line.get("debit") or 0)
        credit = money(line.get("credit") or 0)
        if debit <= 0 and credit <= 0:
            continue
        ledger_id = line.get("ledger_account_id")
        if ledger_id is None:
            key = line.get("system_key")
            account = accounts.get(key) if key else None
            if account is None:
                raise BusinessLogicException(
                    f"Missing ledger account '{key}' for this tenant",
                    error_code=ErrorCode.CONFIGURATION_ERROR,
                )
            ledger_id = account["id"]
        resolved.append(
            {
                "ledger_account_id": ledger_id,
                "contact_id": line.get("contact_id"),
                "description": line.get("description"),
                "debit": debit,
                "credit": credit,
            }
        )
        debit_total += debit
        credit_total += credit
    if not resolved:
        return None
    if not lines_are_balanced(resolved):
        raise BusinessLogicException(
            "Journal entry is not balanced",
            error_code=ErrorCode.INTERNAL_ERROR,
        )

    entry_number = await allocate_tenant_number(
        cur, tenant_id, table="journal_entries", column="entry_number", prefix="JE"
    )
    await cur.execute(
        """
        INSERT INTO journal_entries (
            tenant_id, entry_number, entry_date, memo, source_type,
            source_id, created_by
        )
        VALUES (%s, %s, %s, %s, %s::journalsourcetype, %s, %s)
        RETURNING id
        """,
        (
            tenant_id,
            entry_number,
            entry_date,
            memo[:500] if memo else None,
            source_type,
            source_id,
            created_by,
        ),
    )
    entry_row = await cur.fetchone()
    entry_id = entry_row["id"]
    for line in resolved:
        await cur.execute(
            """
            INSERT INTO journal_lines (
                tenant_id, entry_id, ledger_account_id, contact_id,
                description, debit, credit
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                tenant_id,
                entry_id,
                line["ledger_account_id"],
                line["contact_id"],
                line["description"][:500] if line["description"] else None,
                line["debit"],
                line["credit"],
            ),
        )
    return str(entry_id)


async def invoice_received_total_cur(
    cur: Any, tenant_id: str, invoice_id: str
) -> Decimal:
    """Sum of receipts applied to one invoice."""
    await cur.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS paid
        FROM accounting_payments
        WHERE tenant_id = %s
          AND direction = 'in'::paymentdirection
          AND invoice_id = %s
        """,
        (tenant_id, invoice_id),
    )
    row = await cur.fetchone()
    return money(row["paid"]) if row else ZERO


async def bill_paid_total_cur(cur: Any, tenant_id: str, bill_id: str) -> Decimal:
    """Sum of outgoing payments applied to one vendor bill."""
    await cur.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS paid
        FROM accounting_payments
        WHERE tenant_id = %s
          AND direction = 'out'::paymentdirection
          AND bill_id = %s
        """,
        (tenant_id, bill_id),
    )
    row = await cur.fetchone()
    return money(row["paid"]) if row else ZERO


async def post_invoice_entry_cur(
    cur: Any,
    tenant_id: str,
    invoice_row: Mapping[str, Any],
    items: Sequence[Mapping[str, Any]],
    actor_id: Optional[str],
) -> Optional[str]:
    """(Re)post the invoice journal: DR receivable, CR revenue/tax, COGS."""
    await ensure_system_accounts(cur, tenant_id)
    invoice_id = str(invoice_row["id"])
    await delete_source_entry(cur, tenant_id, "invoice", invoice_id)

    item_ids = {
        str(item["catalog_item_id"])
        for item in items
        if item.get("catalog_item_id")
    }
    variant_ids = {
        str(item["catalog_variant_id"])
        for item in items
        if item.get("catalog_variant_id")
    }

    item_types: Dict[str, str] = {}
    if item_ids:
        await cur.execute(
            """
            SELECT id, item_type::text AS item_type
            FROM catalog_items
            WHERE tenant_id = %s AND id = ANY(%s)
            """,
            (tenant_id, list(item_ids)),
        )
        item_types = {
            str(row["id"]): enum_value(row["item_type"])
            for row in await cur.fetchall()
        }

    variant_costs: Dict[str, Decimal] = {}
    if variant_ids:
        await cur.execute(
            """
            SELECT id, cost_price
            FROM catalog_variants
            WHERE tenant_id = %s AND id = ANY(%s) AND cost_price IS NOT NULL
            """,
            (tenant_id, list(variant_ids)),
        )
        variant_costs = {
            str(row["id"]): money(row["cost_price"])
            for row in await cur.fetchall()
        }

    cogs_total = ZERO
    posted_items: List[Dict[str, Any]] = []
    for item in items:
        variant_id = str(item["catalog_variant_id"]) if item.get("catalog_variant_id") else None
        unit_cost = variant_costs.get(variant_id) if variant_id else None
        if unit_cost is not None and unit_cost > 0:
            cogs_total += money(Decimal(str(item["quantity"])) * unit_cost)
        item_id = str(item["catalog_item_id"]) if item.get("catalog_item_id") else None
        posted_items.append(
            {
                "amount": item["amount"],
                "item_type": item_types.get(item_id) if item_id else None,
            }
        )

    lines = build_invoice_lines(invoice_row, posted_items, cogs_total)
    if not lines:
        return None
    accounts = await fetch_system_accounts(cur, tenant_id)
    memo = f"Invoice {invoice_row['invoice_number']} — {invoice_row['customer_name']}"
    return await insert_journal_entry(
        cur,
        tenant_id,
        entry_date=invoice_row["issue_date"],
        memo=memo,
        source_type="invoice",
        source_id=invoice_id,
        created_by=actor_id,
        lines=lines,
        accounts=accounts,
    )


async def remove_invoice_accounting_cur(
    cur: Any, tenant_id: str, invoice_id: str
) -> None:
    """Block deleting an invoice with receipts, otherwise drop its journal."""
    received = await invoice_received_total_cur(cur, tenant_id, invoice_id)
    if received > 0:
        raise BusinessLogicException(
            "Cannot delete an invoice that has receipts recorded. Delete the receipts first.",
            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
        )
    await delete_source_entry(cur, tenant_id, "invoice", invoice_id)


async def post_bill_entry_cur(
    cur: Any,
    tenant_id: str,
    bill_row: Mapping[str, Any],
    items: Sequence[Mapping[str, Any]],
    actor_id: Optional[str],
) -> Optional[str]:
    """(Re)post a vendor bill journal: DR inventory/expense/tax, CR payable."""
    await ensure_system_accounts(cur, tenant_id)
    bill_id = str(bill_row["id"])
    await delete_source_entry(cur, tenant_id, "bill", bill_id)

    item_ids = {
        str(item["catalog_item_id"])
        for item in items
        if item.get("catalog_item_id")
    }
    item_types: Dict[str, str] = {}
    if item_ids:
        await cur.execute(
            """
            SELECT id, item_type::text AS item_type
            FROM catalog_items
            WHERE tenant_id = %s AND id = ANY(%s)
            """,
            (tenant_id, list(item_ids)),
        )
        item_types = {
            str(row["id"]): enum_value(row["item_type"])
            for row in await cur.fetchall()
        }

    posted_items = [
        {
            "amount": item["amount"],
            "is_inventory": bool(
                item.get("catalog_item_id")
                and item_types.get(str(item["catalog_item_id"])) == "product"
            ),
        }
        for item in items
    ]
    lines = build_bill_lines(bill_row, posted_items)
    if not lines:
        return None
    accounts = await fetch_system_accounts(cur, tenant_id)
    memo = f"Bill {bill_row['bill_number']} — {bill_row['vendor_name']}"
    return await insert_journal_entry(
        cur,
        tenant_id,
        entry_date=bill_row["issue_date"],
        memo=memo,
        source_type="bill",
        source_id=bill_id,
        created_by=actor_id,
        lines=lines,
        accounts=accounts,
    )


async def post_payment_entry_cur(
    cur: Any,
    tenant_id: str,
    payment_row: Mapping[str, Any],
    actor_id: Optional[str],
) -> Optional[str]:
    """(Re)post a receipt/payment journal against the money account ledger."""
    await ensure_system_accounts(cur, tenant_id)
    payment_id = str(payment_row["id"])
    await delete_source_entry(cur, tenant_id, "payment", payment_id)

    await cur.execute(
        "SELECT ledger_account_id FROM financial_accounts WHERE id = %s AND tenant_id = %s",
        (payment_row["financial_account_id"], tenant_id),
    )
    financial = await cur.fetchone()
    if financial is None:
        raise ValidationException("Selected money account does not exist for this tenant")

    category_account = None
    if payment_row.get("category_account_id"):
        await cur.execute(
            """
            SELECT id, code, name, account_type, account_subtype
            FROM ledger_accounts
            WHERE id = %s AND tenant_id = %s
            """,
            (payment_row["category_account_id"], tenant_id),
        )
        category_row = await cur.fetchone()
        if category_row is None:
            raise ValidationException("Selected category account does not exist")
        category_account = {
            "id": category_row["id"],
            "name": category_row["name"],
            "account_type": enum_value(category_row["account_type"]),
        }

    direction = enum_value(payment_row["direction"])
    party_name = payment_row["party_name"]
    lines = build_payment_lines(
        {
            "direction": direction,
            "amount": payment_row["amount"],
            "party_name": party_name,
            "contact_id": payment_row.get("contact_id"),
            "invoice_id": payment_row.get("invoice_id"),
            "bill_id": payment_row.get("bill_id"),
            "financial_ledger_account_id": financial["ledger_account_id"],
        },
        category_account,
    )
    if not lines:
        return None
    accounts = await fetch_system_accounts(cur, tenant_id)
    verb = "Receipt from" if direction == "in" else "Payment to"
    memo = f"{verb} {party_name} — {payment_row['payment_number']}"
    return await insert_journal_entry(
        cur,
        tenant_id,
        entry_date=payment_row["payment_date"],
        memo=memo,
        source_type="payment",
        source_id=payment_id,
        created_by=actor_id,
        lines=lines,
        accounts=accounts,
    )


def serialize_account_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Convenience wrapper used by routers/tests to expose a ledger account."""
    return serialize_ledger_account(row)
