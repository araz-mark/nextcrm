"""Accounting reports: ledger statement, receivables, payables, P&L, balance sheet.

All reports read the double-entry journal (``journal_lines`` joined to
``journal_entries``), so every figure reconciles with the source documents that
posted it. The overview endpoint aggregates the last N days (default 60) and is
cached in Redis under the tenant revision counter; any accounting write bumps
the revision and invalidates it in one ``INCR``.
"""

import math
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.accounting import (
    DEFAULT_CURRENCY,
    PAYMENT_DIRECTIONS,
    serialize_payment,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.accounting.src.services.cache import (
    get_overview,
    set_overview,
)
from backend.services.accounting.src.services.helpers import parse_date
from backend.services.accounting.src.services.posting import ZERO, money

logger = get_logger(__name__)

_MONEY_FORMAT = "{:.2f}"


def _fmt(value: Any) -> str:
    """Render a money value as a fixed 2-decimal string for JSON-safe payloads."""
    return _MONEY_FORMAT.format(money(value or 0))


def _pagination(page: int, page_size: int, total: int) -> Dict[str, Any]:
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return {
        "page": page,
        "page_size": page_size,
        "total_items": total,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_prev": page > 1,
    }


class ReportingService:
    """Read-only accounting statements and dashboard metrics."""

    # ------------------------------------------------------------------
    # Ledger statement (bank-statement style)
    # ------------------------------------------------------------------

    async def ledger_statement(
        self,
        *,
        tenant_id: str,
        ledger_account_id: Optional[str] = None,
        financial_account_id: Optional[str] = None,
        contact_id: Optional[str] = None,
        direction: Optional[str] = None,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        q: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        """Return journal lines with running balances for one account or all."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        start = parse_date(from_date, "From date")
        end = parse_date(to_date, "To date")
        if start and end and end < start:
            raise ValidationException("To date cannot be earlier than the from date")
        if direction:
            if direction not in PAYMENT_DIRECTIONS:
                raise ValidationException("Direction must be 'in' or 'out'")

        brief: Optional[Dict[str, Any]] = None
        scoped_ledger_id: Optional[str] = ledger_account_id

        async def _query() -> Dict[str, Any]:
            nonlocal brief, scoped_ledger_id
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    if financial_account_id:
                        await cur.execute(
                            """
                            SELECT fa.name AS money_account_name,
                                   la.id, la.code, la.name,
                                   la.account_type::text AS account_type
                            FROM financial_accounts fa
                            JOIN ledger_accounts la
                              ON la.id = fa.ledger_account_id
                             AND la.tenant_id = fa.tenant_id
                            WHERE fa.id = %s AND fa.tenant_id = %s
                            """,
                            (financial_account_id, tenant_id),
                        )
                        account_row = await cur.fetchone()
                        if account_row is None:
                            raise BusinessLogicException(
                                "Money account not found",
                                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                            )
                        scoped_ledger_id = str(account_row["id"])
                        brief = {
                            "id": str(account_row["id"]),
                            "code": account_row["code"],
                            "name": account_row["name"],
                            "account_type": account_row["account_type"],
                            "financial_account_id": financial_account_id,
                            "financial_account_name": account_row["money_account_name"],
                        }
                    elif scoped_ledger_id:
                        await cur.execute(
                            """
                            SELECT id, code, name,
                                   account_type::text AS account_type
                            FROM ledger_accounts
                            WHERE id = %s AND tenant_id = %s
                            """,
                            (scoped_ledger_id, tenant_id),
                        )
                        account_row = await cur.fetchone()
                        if account_row is None:
                            raise BusinessLogicException(
                                "Ledger account not found",
                                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                            )
                        brief = {
                            "id": str(account_row["id"]),
                            "code": account_row["code"],
                            "name": account_row["name"],
                            "account_type": account_row["account_type"],
                            "financial_account_id": None,
                            "financial_account_name": None,
                        }

                    filters = ["jl.tenant_id = %s"]
                    params: List[Any] = [tenant_id]
                    if scoped_ledger_id:
                        filters.append("jl.ledger_account_id = %s")
                        params.append(scoped_ledger_id)
                    if contact_id:
                        filters.append("jl.contact_id = %s")
                        params.append(contact_id)
                    if direction:
                        filters.append("p.direction::text = %s")
                        params.append(direction)
                    term = (q or "").strip()
                    if term:
                        pattern = f"%{term}%"
                        filters.append(
                            "("
                            "je.entry_number ILIKE %s OR "
                            "COALESCE(jl.description, '') ILIKE %s OR "
                            "COALESCE(p.payment_number, '') ILIKE %s OR "
                            "COALESCE(p.party_name, '') ILIKE %s OR "
                            "COALESCE(i.invoice_number, '') ILIKE %s OR "
                            "COALESCE(b.bill_number, '') ILIKE %s OR "
                            "COALESCE(fa.name, '') ILIKE %s OR "
                            "COALESCE(je.memo, '') ILIKE %s OR "
                            "COALESCE(c.name, '') ILIKE %s"
                            ")"
                        )
                        params.extend([pattern] * 9)
                    if end:
                        filters.append("je.entry_date <= %s")
                        params.append(end)
                    where_sql = " AND ".join(filters)

                    base_cte = f"""
                        WITH base AS (
                            SELECT jl.id, jl.entry_id, je.entry_number, je.entry_date,
                                   je.created_at AS entry_created_at,
                                   je.source_type::text AS source_type,
                                   je.memo AS entry_memo,
                                   jl.description, jl.debit, jl.credit,
                                   jl.created_at AS line_created_at,
                                   jl.ledger_account_id,
                                   la.code AS account_code, la.name AS account_name,
                                   la.account_type::text AS account_type,
                                   jl.contact_id, c.name AS contact_name,
                                   CASE
                                       WHEN la.account_type IN ('liability', 'equity', 'income')
                                           THEN jl.credit - jl.debit
                                       ELSE jl.debit - jl.credit
                                   END AS signed_amount,
                                   p.direction::text AS payment_direction,
                                   p.payment_number, p.party_name,
                                   p.reference AS payment_reference,
                                   fa.id AS fin_account_id,
                                   fa.name AS channel_name,
                                   fa.kind::text AS channel_kind,
                                   i.invoice_number,
                                   i.customer_name AS invoice_customer_name,
                                   b.bill_number,
                                   b.vendor_name AS bill_vendor_name
                            FROM journal_lines jl
                            JOIN journal_entries je
                              ON je.id = jl.entry_id AND je.tenant_id = jl.tenant_id
                            JOIN ledger_accounts la
                              ON la.id = jl.ledger_account_id
                             AND la.tenant_id = jl.tenant_id
                            LEFT JOIN accounting_contacts c
                                   ON c.id = jl.contact_id AND c.tenant_id = jl.tenant_id
                            LEFT JOIN accounting_payments p
                                   ON p.id = je.source_id
                                  AND je.source_type = 'payment'::journalsourcetype
                                  AND p.tenant_id = jl.tenant_id
                            LEFT JOIN financial_accounts fa
                                   ON fa.id = p.financial_account_id
                                  AND fa.tenant_id = jl.tenant_id
                            LEFT JOIN invoices i
                                   ON i.id = p.invoice_id AND i.tenant_id = jl.tenant_id
                            LEFT JOIN vendor_bills b
                                   ON b.id = p.bill_id AND b.tenant_id = jl.tenant_id
                            WHERE {where_sql}
                        )
                    """

                    # Summary: opening balance before the window, closing up to
                    # the end date, and the period's debit/credit totals.
                    await cur.execute(
                        base_cte
                        + """
                        SELECT
                            COALESCE(SUM(signed_amount) FILTER (
                                WHERE %s::date IS NOT NULL AND entry_date < %s::date
                            ), 0) AS opening_balance,
                            COALESCE(SUM(signed_amount), 0) AS closing_balance,
                            COALESCE(SUM(debit) FILTER (
                                WHERE %s::date IS NULL OR entry_date >= %s::date
                            ), 0) AS period_debit,
                            COALESCE(SUM(credit) FILTER (
                                WHERE %s::date IS NULL OR entry_date >= %s::date
                            ), 0) AS period_credit
                        FROM base
                        """,
                        (*params, start, start, start, start, start, start),
                    )
                    summary = await cur.fetchone()

                    await cur.execute(
                        base_cte
                        + """
                        SELECT COUNT(*) AS total
                        FROM base
                        WHERE %s::date IS NULL OR entry_date >= %s::date
                        """,
                        (*params, start, start),
                    )
                    total = int((await cur.fetchone())["total"])

                    await cur.execute(
                        base_cte
                        + """
                        , running AS (
                            SELECT base.*,
                                   SUM(signed_amount) OVER (
                                       ORDER BY entry_date, entry_created_at,
                                                line_created_at, id
                                       ROWS BETWEEN UNBOUNDED PRECEDING
                                            AND CURRENT ROW
                                   ) AS running_balance
                            FROM base
                        )
                        SELECT * FROM running
                        WHERE %s::date IS NULL OR entry_date >= %s::date
                        ORDER BY entry_date DESC, entry_created_at DESC,
                                 line_created_at DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (*params, start, start, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
            return {"summary": summary, "rows": rows, "total": total}

        result = await with_connection_retry(_query)
        items = []
        for row in result["rows"]:
            document_number = (
                row["invoice_number"]
                or row["bill_number"]
                or row["payment_number"]
                or row["entry_number"]
            )
            items.append(
                {
                    "id": str(row["id"]),
                    "entry_id": str(row["entry_id"]),
                    "entry_number": row["entry_number"],
                    "entry_date": row["entry_date"],
                    "source_type": row["source_type"],
                    "memo": row["entry_memo"],
                    "description": row["description"],
                    "ledger_account_id": str(row["ledger_account_id"]),
                    "account_code": row["account_code"],
                    "account_name": row["account_name"],
                    "account_type": row["account_type"],
                    "contact_id": str(row["contact_id"]) if row["contact_id"] else None,
                    "contact_name": row["contact_name"],
                    "debit": row["debit"],
                    "credit": row["credit"],
                    "amount": row["signed_amount"],
                    "running_balance": row["running_balance"],
                    "payment_direction": row["payment_direction"],
                    "payment_number": row["payment_number"],
                    "party_name": row["party_name"],
                    "reference": row["payment_reference"],
                    "financial_account_id": (
                        str(row["fin_account_id"]) if row["fin_account_id"] else None
                    ),
                    "channel_name": row["channel_name"],
                    "channel_kind": row["channel_kind"],
                    "invoice_number": row["invoice_number"],
                    "bill_number": row["bill_number"],
                    "document_number": document_number,
                }
            )
        summary = result["summary"]
        return {
            "account": brief,
            "opening_balance": summary["opening_balance"] or ZERO,
            "closing_balance": summary["closing_balance"] or ZERO,
            "period_debit": summary["period_debit"] or ZERO,
            "period_credit": summary["period_credit"] or ZERO,
            "from_date": start,
            "to_date": end,
            "items": items,
            "meta": _pagination(page, page_size, result["total"]),
        }

    # ------------------------------------------------------------------
    # Receivables (customer invoices)
    # ------------------------------------------------------------------

    async def receivables(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        q: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Customer invoices with paid amount, balance due and overdue state."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        inner_filters = ["i.tenant_id = %s"]
        inner_params: List[Any] = [tenant_id]
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            inner_filters.append(
                "(i.invoice_number ILIKE %s OR i.customer_name ILIKE %s "
                "OR i.customer_email ILIKE %s)"
            )
            inner_params.extend([pattern, pattern, pattern])
        outer_filters: List[str] = []
        outer_params: List[Any] = []
        if status:
            status_value = status.strip().lower()
            if status_value == "overdue":
                outer_filters.append("is_overdue = true")
            elif status_value in {"unpaid", "partial", "paid"}:
                outer_filters.append("payment_status = %s")
                outer_params.append(status_value)
            else:
                raise ValidationException(
                    "Status must be one of: unpaid, partial, paid, overdue"
                )
        inner_where = " AND ".join(inner_filters)
        outer_where = (" WHERE " + " AND ".join(outer_filters)) if outer_filters else ""
        cte = f"""
            WITH paid AS (
                SELECT invoice_id, SUM(amount) AS paid
                FROM accounting_payments
                WHERE tenant_id = %s
                  AND direction = 'in'::paymentdirection
                  AND invoice_id IS NOT NULL
                GROUP BY invoice_id
            ),
            receivables AS (
                SELECT i.id, i.invoice_number, i.issue_date, i.due_date,
                       i.currency, i.customer_name, i.customer_email, i.total,
                       COALESCE(p.paid, 0) AS paid_amount,
                       GREATEST(i.total - COALESCE(p.paid, 0), 0) AS balance_due,
                       CASE
                           WHEN COALESCE(p.paid, 0) <= 0 THEN 'unpaid'
                           WHEN COALESCE(p.paid, 0) < i.total THEN 'partial'
                           ELSE 'paid'
                       END AS payment_status,
                       (i.due_date IS NOT NULL AND i.due_date < CURRENT_DATE
                        AND i.total - COALESCE(p.paid, 0) > 0) AS is_overdue
                FROM invoices i
                LEFT JOIN paid p ON p.invoice_id = i.id
                WHERE {inner_where}
            )
        """
        base_params = (tenant_id, *inner_params)

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        cte
                        + f"""
                        SELECT COUNT(*) AS total_documents,
                               COALESCE(SUM(total), 0) AS total_invoiced,
                               COALESCE(SUM(paid_amount), 0) AS total_paid,
                               COALESCE(SUM(balance_due), 0) AS total_outstanding
                        FROM receivables{outer_where}
                        """,
                        (*base_params, *outer_params),
                    )
                    summary = await cur.fetchone()
                    await cur.execute(
                        cte
                        + f"""
                        SELECT * FROM receivables{outer_where}
                        ORDER BY issue_date DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (*base_params, *outer_params, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
            return {"summary": summary, "rows": rows}

        result = await with_connection_retry(_query)
        summary = result["summary"]
        total = int(summary["total_documents"])
        items = []
        for row in result["rows"]:
            currency = row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY
            items.append(
                {
                    "id": str(row["id"]),
                    "invoice_number": row["invoice_number"],
                    "issue_date": row["issue_date"],
                    "due_date": row["due_date"],
                    "currency": currency,
                    "customer_name": row["customer_name"],
                    "customer_email": row["customer_email"],
                    "total": row["total"],
                    "paid_amount": row["paid_amount"],
                    "balance_due": row["balance_due"],
                    "payment_status": row["payment_status"],
                    "is_overdue": bool(row["is_overdue"]),
                }
            )
        return {
            "items": items,
            "summary": {
                "total_documents": total,
                "total_invoiced": summary["total_invoiced"] or ZERO,
                "total_paid": summary["total_paid"] or ZERO,
                "total_outstanding": summary["total_outstanding"] or ZERO,
            },
            "meta": _pagination(page, page_size, total),
        }

    # ------------------------------------------------------------------
    # Payables (vendor bills)
    # ------------------------------------------------------------------

    async def payables(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        q: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Vendor bills with paid amount, balance due and overdue state."""
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        inner_filters = ["b.tenant_id = %s"]
        inner_params: List[Any] = [tenant_id]
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            inner_filters.append(
                "(b.bill_number ILIKE %s OR b.vendor_name ILIKE %s)"
            )
            inner_params.extend([pattern, pattern])
        outer_filters: List[str] = []
        outer_params: List[Any] = []
        if status:
            status_value = status.strip().lower()
            if status_value == "overdue":
                outer_filters.append("is_overdue = true")
            elif status_value in {"unpaid", "partial", "paid"}:
                outer_filters.append("payment_status = %s")
                outer_params.append(status_value)
            else:
                raise ValidationException(
                    "Status must be one of: unpaid, partial, paid, overdue"
                )
        inner_where = " AND ".join(inner_filters)
        outer_where = (" WHERE " + " AND ".join(outer_filters)) if outer_filters else ""
        cte = f"""
            WITH paid AS (
                SELECT bill_id, SUM(amount) AS paid
                FROM accounting_payments
                WHERE tenant_id = %s
                  AND direction = 'out'::paymentdirection
                  AND bill_id IS NOT NULL
                GROUP BY bill_id
            ),
            payables AS (
                SELECT b.id, b.bill_number, b.issue_date, b.due_date,
                       b.currency, b.vendor_name, b.total,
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
        base_params = (tenant_id, *inner_params)

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        cte
                        + f"""
                        SELECT COUNT(*) AS total_documents,
                               COALESCE(SUM(total), 0) AS total_billed,
                               COALESCE(SUM(paid_amount), 0) AS total_paid,
                               COALESCE(SUM(balance_due), 0) AS total_outstanding
                        FROM payables{outer_where}
                        """,
                        (*base_params, *outer_params),
                    )
                    summary = await cur.fetchone()
                    await cur.execute(
                        cte
                        + f"""
                        SELECT * FROM payables{outer_where}
                        ORDER BY issue_date DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        (*base_params, *outer_params, page_size, (page - 1) * page_size),
                    )
                    rows = list(await cur.fetchall())
            return {"summary": summary, "rows": rows}

        result = await with_connection_retry(_query)
        summary = result["summary"]
        total = int(summary["total_documents"])
        items = []
        for row in result["rows"]:
            currency = row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY
            items.append(
                {
                    "id": str(row["id"]),
                    "bill_number": row["bill_number"],
                    "issue_date": row["issue_date"],
                    "due_date": row["due_date"],
                    "currency": currency,
                    "vendor_name": row["vendor_name"],
                    "total": row["total"],
                    "paid_amount": row["paid_amount"],
                    "balance_due": row["balance_due"],
                    "payment_status": row["payment_status"],
                    "is_overdue": bool(row["is_overdue"]),
                }
            )
        return {
            "items": items,
            "summary": {
                "total_documents": total,
                "total_billed": summary["total_billed"] or ZERO,
                "total_paid": summary["total_paid"] or ZERO,
                "total_outstanding": summary["total_outstanding"] or ZERO,
            },
            "meta": _pagination(page, page_size, total),
        }

    # ------------------------------------------------------------------
    # Profit & Loss statement
    # ------------------------------------------------------------------

    async def profit_loss(
        self,
        *,
        tenant_id: str,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Income and expense account movements with gross and net profit."""
        start = parse_date(from_date, "From date")
        end = parse_date(to_date, "To date")
        if start and end and end < start:
            raise ValidationException("To date cannot be earlier than the from date")

        async def _query() -> List[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT la.id, la.code, la.name,
                               la.account_type::text AS account_type,
                               la.account_subtype,
                               COALESCE(SUM(
                                   CASE WHEN la.account_type = 'income'
                                        THEN x.credit - x.debit
                                        ELSE x.debit - x.credit END
                               ), 0) AS amount
                        FROM ledger_accounts la
                        LEFT JOIN (
                            SELECT jl.ledger_account_id, jl.debit, jl.credit
                            FROM journal_lines jl
                            JOIN journal_entries je
                              ON je.id = jl.entry_id AND je.tenant_id = jl.tenant_id
                            WHERE jl.tenant_id = %s
                              AND (%s::date IS NULL OR je.entry_date >= %s::date)
                              AND (%s::date IS NULL OR je.entry_date <= %s::date)
                        ) x ON x.ledger_account_id = la.id
                        WHERE la.tenant_id = %s
                          AND la.account_type IN ('income', 'expense')
                        GROUP BY la.id
                        ORDER BY la.code ASC
                        """,
                        (tenant_id, start, start, end, end, tenant_id),
                    )
                    return list(await cur.fetchall())

        rows = await with_connection_retry(_query)
        income_rows: List[Dict[str, Any]] = []
        expense_rows: List[Dict[str, Any]] = []
        total_income = ZERO
        total_expense = ZERO
        cogs_total = ZERO
        for row in rows:
            amount = money(row["amount"])
            account = {
                "id": str(row["id"]),
                "code": row["code"],
                "name": row["name"],
                "account_subtype": row["account_subtype"],
                "amount": amount,
            }
            if row["account_type"] == "income":
                income_rows.append(account)
                total_income += amount
            else:
                expense_rows.append(account)
                total_expense += amount
                if row["account_subtype"] == "cost_of_goods_sold":
                    cogs_total += amount
        total_income = money(total_income)
        total_expense = money(total_expense)
        gross_profit = money(total_income - cogs_total)
        net_profit = money(total_income - total_expense)
        return {
            "from_date": start,
            "to_date": end,
            "income": income_rows,
            "expenses": expense_rows,
            "total_income": total_income,
            "total_expense": total_expense,
            "cogs": money(cogs_total),
            "gross_profit": gross_profit,
            "net_profit": net_profit,
        }

    # ------------------------------------------------------------------
    # Balance sheet
    # ------------------------------------------------------------------

    async def balance_sheet(
        self, *, tenant_id: str, as_of: Optional[str] = None
    ) -> Dict[str, Any]:
        """Assets, liabilities and equity (with retained earnings) as of a date."""
        as_of_date = parse_date(as_of, "As-of date") or date.today()

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT la.id, la.code, la.name,
                               la.account_type::text AS account_type,
                               la.account_subtype,
                               COALESCE(SUM(
                                   CASE WHEN la.account_type = 'asset'
                                        THEN x.debit - x.credit
                                        ELSE x.credit - x.debit END
                               ), 0) AS balance
                        FROM ledger_accounts la
                        LEFT JOIN (
                            SELECT jl.ledger_account_id, jl.debit, jl.credit
                            FROM journal_lines jl
                            JOIN journal_entries je
                              ON je.id = jl.entry_id AND je.tenant_id = jl.tenant_id
                            WHERE jl.tenant_id = %s
                              AND je.entry_date <= %s::date
                        ) x ON x.ledger_account_id = la.id
                        WHERE la.tenant_id = %s
                          AND la.account_type IN ('asset', 'liability', 'equity')
                        GROUP BY la.id
                        ORDER BY la.code ASC
                        """,
                        (tenant_id, as_of_date, tenant_id),
                    )
                    accounts = list(await cur.fetchall())
                    await cur.execute(
                        """
                        SELECT
                            COALESCE(SUM(CASE WHEN la.account_type = 'income'
                                              THEN x.credit - x.debit END), 0) AS total_income,
                            COALESCE(SUM(CASE WHEN la.account_type = 'expense'
                                              THEN x.debit - x.credit END), 0) AS total_expense
                        FROM ledger_accounts la
                        LEFT JOIN (
                            SELECT jl.ledger_account_id, jl.debit, jl.credit
                            FROM journal_lines jl
                            JOIN journal_entries je
                              ON je.id = jl.entry_id AND je.tenant_id = jl.tenant_id
                            WHERE jl.tenant_id = %s
                              AND je.entry_date <= %s::date
                        ) x ON x.ledger_account_id = la.id
                        WHERE la.tenant_id = %s
                          AND la.account_type IN ('income', 'expense')
                        """,
                        (tenant_id, as_of_date, tenant_id),
                    )
                    earnings_row = await cur.fetchone()
            return {"accounts": accounts, "earnings": earnings_row}

        result = await with_connection_retry(_query)
        assets: List[Dict[str, Any]] = []
        liabilities: List[Dict[str, Any]] = []
        equity: List[Dict[str, Any]] = []
        total_assets = ZERO
        total_liabilities = ZERO
        equity_posted = ZERO
        for row in result["accounts"]:
            balance = money(row["balance"])
            account = {
                "id": str(row["id"]),
                "code": row["code"],
                "name": row["name"],
                "account_subtype": row["account_subtype"],
                "balance": balance,
            }
            account_type = row["account_type"]
            if account_type == "asset":
                assets.append(account)
                total_assets += balance
            elif account_type == "liability":
                liabilities.append(account)
                total_liabilities += balance
            else:
                equity.append(account)
                equity_posted += balance
        earnings = result["earnings"]
        retained_earnings = money(
            money(earnings["total_income"] or 0) - money(earnings["total_expense"] or 0)
        )
        equity.append(
            {
                "id": "retained-earnings",
                "code": "3900",
                "name": "Retained Earnings",
                "account_subtype": "retained_earnings",
                "balance": retained_earnings,
            }
        )
        total_assets = money(total_assets)
        total_liabilities = money(total_liabilities)
        total_equity = money(equity_posted + retained_earnings)
        is_balanced = money(total_assets) == money(total_liabilities + total_equity)
        return {
            "as_of": as_of_date,
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "total_assets": total_assets,
            "total_liabilities": total_liabilities,
            "total_equity": total_equity,
            "retained_earnings": retained_earnings,
            "is_balanced": is_balanced,
        }

    # ------------------------------------------------------------------
    # Dashboard overview (cached last-60-days window)
    # ------------------------------------------------------------------

    async def overview(self, *, tenant_id: str, days: int = 60) -> Dict[str, Any]:
        """Metric cards, daily cashflow, channel breakdown and recent payments."""
        days = int(days)
        if days < 1 or days > 365:
            raise ValidationException("Days must be between 1 and 365")

        cached = await get_overview(tenant_id, days)
        if cached is not None:
            return cached

        today = date.today()
        start = today - timedelta(days=days - 1)

        async def _query() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT
                            COALESCE(SUM(CASE WHEN direction = 'in'::paymentdirection
                                              THEN amount END), 0) AS amount_received,
                            COALESCE(SUM(CASE WHEN direction = 'out'::paymentdirection
                                              THEN amount END), 0) AS amount_paid
                        FROM accounting_payments
                        WHERE tenant_id = %s
                          AND payment_date BETWEEN %s AND %s
                        """,
                        (tenant_id, start, today),
                    )
                    payments = await cur.fetchone()

                    await cur.execute(
                        """
                        SELECT
                            COALESCE(SUM(CASE WHEN la.account_type = 'income'
                                              THEN jl.credit - jl.debit END), 0) AS total_income,
                            COALESCE(SUM(CASE WHEN la.account_type = 'expense'
                                              THEN jl.debit - jl.credit END), 0) AS total_expense,
                            COALESCE(SUM(CASE WHEN la.account_type = 'expense'
                                               AND la.account_subtype = 'cost_of_goods_sold'
                                              THEN jl.debit - jl.credit END), 0) AS cogs
                        FROM journal_lines jl
                        JOIN journal_entries je
                          ON je.id = jl.entry_id AND je.tenant_id = jl.tenant_id
                        JOIN ledger_accounts la
                          ON la.id = jl.ledger_account_id
                         AND la.tenant_id = jl.tenant_id
                        WHERE jl.tenant_id = %s
                          AND je.entry_date BETWEEN %s AND %s
                        """,
                        (tenant_id, start, today),
                    )
                    pnl = await cur.fetchone()

                    await cur.execute(
                        """
                        SELECT
                            COALESCE(SUM(CASE WHEN la.account_subtype = 'accounts_receivable'
                                              THEN jl.debit - jl.credit END), 0)
                                AS receivables_outstanding,
                            COALESCE(SUM(CASE WHEN la.account_subtype = 'accounts_payable'
                                              THEN jl.credit - jl.debit END), 0)
                                AS payables_outstanding
                        FROM journal_lines jl
                        JOIN ledger_accounts la
                          ON la.id = jl.ledger_account_id
                         AND la.tenant_id = jl.tenant_id
                        WHERE jl.tenant_id = %s
                        """,
                        (tenant_id,),
                    )
                    outstanding = await cur.fetchone()

                    await cur.execute(
                        """
                        SELECT d::date AS day,
                               COALESCE(SUM(CASE WHEN p.direction = 'in'::paymentdirection
                                                 THEN p.amount END), 0) AS received,
                               COALESCE(SUM(CASE WHEN p.direction = 'out'::paymentdirection
                                                 THEN p.amount END), 0) AS paid
                        FROM generate_series(%s::date, %s::date, '1 day') AS d
                        LEFT JOIN accounting_payments p
                               ON p.tenant_id = %s
                              AND p.payment_date = d::date
                        GROUP BY d
                        ORDER BY d ASC
                        """,
                        (start, today, tenant_id),
                    )
                    daily_rows = list(await cur.fetchall())

                    await cur.execute(
                        """
                        SELECT fa.id, fa.name, fa.kind::text AS kind, fa.provider,
                               fa.currency, fa.is_active,
                               COALESCE(SUM(CASE
                                   WHEN p.direction = 'in'::paymentdirection
                                    AND p.payment_date BETWEEN %s AND %s
                                   THEN p.amount END), 0) AS received,
                               COALESCE(SUM(CASE
                                   WHEN p.direction = 'out'::paymentdirection
                                    AND p.payment_date BETWEEN %s AND %s
                                   THEN p.amount END), 0) AS paid
                        FROM financial_accounts fa
                        LEFT JOIN accounting_payments p
                               ON p.financial_account_id = fa.id
                              AND p.tenant_id = fa.tenant_id
                        WHERE fa.tenant_id = %s
                        GROUP BY fa.id
                        ORDER BY fa.is_active DESC, lower(fa.name) ASC
                        """,
                        (start, today, start, today, tenant_id),
                    )
                    channel_rows = list(await cur.fetchall())

                    await cur.execute(
                        """
                        SELECT fa.id, COALESCE(SUM(jl.debit - jl.credit), 0) AS balance
                        FROM financial_accounts fa
                        JOIN ledger_accounts la
                          ON la.id = fa.ledger_account_id
                         AND la.tenant_id = fa.tenant_id
                        LEFT JOIN journal_lines jl
                               ON jl.ledger_account_id = fa.ledger_account_id
                              AND jl.tenant_id = fa.tenant_id
                        WHERE fa.tenant_id = %s
                        GROUP BY fa.id
                        """,
                        (tenant_id,),
                    )
                    channel_balances = {
                        str(row["id"]): row["balance"] for row in await cur.fetchall()
                    }

                    await cur.execute(
                        """
                        SELECT p.id, p.tenant_id, p.payment_number,
                               p.direction::text AS direction,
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
                        WHERE p.tenant_id = %s
                          AND p.payment_date BETWEEN %s AND %s
                        ORDER BY p.payment_date DESC, p.created_at DESC, p.id DESC
                        LIMIT 8
                        """,
                        (tenant_id, start, today),
                    )
                    recent_rows = list(await cur.fetchall())
            return {
                "payments": payments,
                "pnl": pnl,
                "outstanding": outstanding,
                "daily": daily_rows,
                "channels": channel_rows,
                "channel_balances": channel_balances,
                "recent": recent_rows,
            }

        result = await with_connection_retry(_query)
        payments = result["payments"]
        pnl = result["pnl"]
        outstanding = result["outstanding"]

        amount_received = money(payments["amount_received"] or 0)
        amount_paid = money(payments["amount_paid"] or 0)
        total_income = money(pnl["total_income"] or 0)
        total_expense = money(pnl["total_expense"] or 0)
        cogs = money(pnl["cogs"] or 0)
        profit_loss = money(total_income - total_expense)
        gross_profit = money(total_income - cogs)
        channel_balances = result["channel_balances"]
        channels = []
        money_balance = ZERO
        for row in result["channels"]:
            balance = money(channel_balances.get(str(row["id"]), 0))
            money_balance += balance
            channels.append(
                {
                    "id": str(row["id"]),
                    "name": row["name"],
                    "kind": row["kind"],
                    "provider": row["provider"],
                    "currency": row["currency"].strip()
                    if row["currency"]
                    else DEFAULT_CURRENCY,
                    "is_active": bool(row["is_active"]),
                    "received": _fmt(row["received"]),
                    "paid": _fmt(row["paid"]),
                    "balance": _fmt(balance),
                }
            )
        daily_series = []
        for row in result["daily"]:
            received = money(row["received"] or 0)
            paid = money(row["paid"] or 0)
            daily_series.append(
                {
                    "date": row["day"].isoformat(),
                    "received": _fmt(received),
                    "paid": _fmt(paid),
                    "net": _fmt(received - paid),
                }
            )

        payload = {
            "window": {
                "days": days,
                "start_date": start.isoformat(),
                "end_date": today.isoformat(),
            },
            "metrics": {
                "amount_received": _fmt(amount_received),
                "amount_paid": _fmt(amount_paid),
                "net_cash_flow": _fmt(amount_received - amount_paid),
                "total_income": _fmt(total_income),
                "total_expense": _fmt(total_expense),
                "gross_profit": _fmt(gross_profit),
                "profit_loss": _fmt(profit_loss),
                "receivables_outstanding": _fmt(outstanding["receivables_outstanding"] or 0),
                "payables_outstanding": _fmt(outstanding["payables_outstanding"] or 0),
                "money_balance": _fmt(money_balance),
            },
            "daily_series": daily_series,
            "channels": channels,
            "recent_payments": [
                {
                    **serialize_payment(row),
                    "amount": _fmt(row["amount"]),
                    "payment_date": row["payment_date"].isoformat(),
                }
                for row in result["recent"]
            ],
        }
        await set_overview(tenant_id, days, payload)
        return payload


_reporting_service: Optional[ReportingService] = None


def get_reporting_service() -> ReportingService:
    """Return the process-wide reporting service."""
    global _reporting_service
    if _reporting_service is None:
        _reporting_service = ReportingService()
    return _reporting_service
