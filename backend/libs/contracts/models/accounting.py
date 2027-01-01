"""Accounting models for the multi-tenant CRM.

Mirrors ``0019_accounting``:

* :class:`LedgerAccount` — per-tenant chart of accounts with stable
  ``system_key`` rows resolved by automatic postings.
* :class:`FinancialAccount` — money accounts / receiving modes (cash, bank,
  JazzCash, ...), each backed by its own asset ledger account.
* :class:`AccountingContact` — customers and vendors.
* :class:`VendorBill` / :class:`VendorBillItem` — payables documents.
* :class:`AccountingPayment` — receipts (direction ``in``) and payments
  (direction ``out``), optionally applied to an invoice or vendor bill.
* :class:`JournalEntry` / :class:`JournalLine` — the balanced double-entry
  ledger every source document posts into.
"""

from typing import Any, Dict, List, Mapping

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from backend.libs.contracts.models.base import BaseModel

# Allowed ISO-4217 codes; must mirror the CHECK constraints in 0019_accounting.
SUPPORTED_CURRENCIES = ("PKR", "USD", "GBP", "SAR", "AED")
DEFAULT_CURRENCY = "PKR"
_CURRENCY_CHECK = "currency IN ('PKR','USD','GBP','SAR','AED')"

ACCOUNT_TYPES = ("asset", "liability", "equity", "income", "expense")
FINANCIAL_ACCOUNT_KINDS = ("cash", "bank", "mobile_wallet", "card", "other")
CONTACT_TYPES = ("customer", "vendor", "both")
PAYMENT_DIRECTIONS = ("in", "out")
JOURNAL_SOURCE_TYPES = ("invoice", "bill", "payment", "adjustment", "opening")

# Stable system keys automatic postings resolve to a tenant's ledger account.
SYSTEM_AR = "accounts_receivable"
SYSTEM_INVENTORY = "inventory"
SYSTEM_TAX_RECEIVABLE = "tax_receivable"
SYSTEM_AP = "accounts_payable"
SYSTEM_TAX_PAYABLE = "tax_payable"
SYSTEM_EQUITY = "equity"
SYSTEM_SALES = "sales"
SYSTEM_SERVICE_REVENUE = "service_revenue"
SYSTEM_OTHER_INCOME = "other_income"
SYSTEM_COGS = "cost_of_goods_sold"
SYSTEM_OPERATING_EXPENSE = "operating_expense"

# Default chart of accounts created lazily for every tenant.
SYSTEM_ACCOUNTS = (
    {
        "code": "1100",
        "name": "Accounts Receivable",
        "account_type": "asset",
        "account_subtype": "accounts_receivable",
        "system_key": SYSTEM_AR,
        "description": "Amounts owed by customers for issued invoices.",
    },
    {
        "code": "1120",
        "name": "Inventory",
        "account_type": "asset",
        "account_subtype": "inventory",
        "system_key": SYSTEM_INVENTORY,
        "description": "Cost value of stock purchased for resale.",
    },
    {
        "code": "1130",
        "name": "Tax Receivable",
        "account_type": "asset",
        "account_subtype": "tax_receivable",
        "system_key": SYSTEM_TAX_RECEIVABLE,
        "description": "Input tax paid on vendor bills.",
    },
    {
        "code": "2100",
        "name": "Accounts Payable",
        "account_type": "liability",
        "account_subtype": "accounts_payable",
        "system_key": SYSTEM_AP,
        "description": "Amounts owed to vendors for received bills.",
    },
    {
        "code": "2110",
        "name": "Tax Payable",
        "account_type": "liability",
        "account_subtype": "tax_payable",
        "system_key": SYSTEM_TAX_PAYABLE,
        "description": "Output tax collected on customer invoices.",
    },
    {
        "code": "3000",
        "name": "Owner's Equity",
        "account_type": "equity",
        "account_subtype": "equity",
        "system_key": SYSTEM_EQUITY,
        "description": "Owner capital and retained earnings.",
    },
    {
        "code": "4000",
        "name": "Sales Revenue",
        "account_type": "income",
        "account_subtype": "sales",
        "system_key": SYSTEM_SALES,
        "description": "Revenue from product sales.",
    },
    {
        "code": "4100",
        "name": "Service Revenue",
        "account_type": "income",
        "account_subtype": "service",
        "system_key": SYSTEM_SERVICE_REVENUE,
        "description": "Revenue from services rendered.",
    },
    {
        "code": "4200",
        "name": "Other Income",
        "account_type": "income",
        "account_subtype": "other_income",
        "system_key": SYSTEM_OTHER_INCOME,
        "description": "Income not tied to invoices.",
    },
    {
        "code": "5000",
        "name": "Cost of Goods Sold",
        "account_type": "expense",
        "account_subtype": "cost_of_goods_sold",
        "system_key": SYSTEM_COGS,
        "description": "Cost of products sold, valued at catalog variant cost.",
    },
    {
        "code": "6000",
        "name": "Operating Expenses",
        "account_type": "expense",
        "account_subtype": "operating_expense",
        "system_key": SYSTEM_OPERATING_EXPENSE,
        "description": "General operating costs and vendor bills.",
    },
)

# Columns every API response may expose.
LEDGER_ACCOUNT_COLUMNS = (
    "id, tenant_id, code, name, account_type, account_subtype, system_key, "
    "description, is_active, created_at, updated_at"
)
FINANCIAL_ACCOUNT_COLUMNS = (
    "id, tenant_id, name, kind, provider, account_number, currency, "
    "ledger_account_id, is_active, notes, created_at, updated_at"
)
CONTACT_COLUMNS = (
    "id, tenant_id, name, contact_type, email, phone, address, notes, "
    "is_active, created_at, updated_at"
)
VENDOR_BILL_COLUMNS = (
    "id, tenant_id, vendor_id, bill_number, issue_date, due_date, currency, "
    "vendor_name, vendor_email, vendor_phone, vendor_address, notes, subtotal, "
    "tax_percent, total, created_by, created_at, updated_at"
)
VENDOR_BILL_ITEM_COLUMNS = (
    "id, tenant_id, bill_id, catalog_item_id, catalog_variant_id, description, "
    "quantity, unit_cost, amount, position, created_at, updated_at"
)
PAYMENT_COLUMNS = (
    "id, tenant_id, payment_number, direction, financial_account_id, "
    "contact_id, party_name, invoice_id, bill_id, category_account_id, amount, "
    "payment_date, reference, notes, created_by, created_at, updated_at"
)
JOURNAL_ENTRY_COLUMNS = (
    "id, tenant_id, entry_number, entry_date, memo, source_type, source_id, "
    "created_by, created_at, updated_at"
)
JOURNAL_LINE_COLUMNS = (
    "id, tenant_id, entry_id, ledger_account_id, contact_id, description, "
    "debit, credit, created_at, updated_at"
)


def _maybe_str(value: Any) -> Any:
    return str(value) if value is not None else None


def serialize_ledger_account(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``ledger_accounts`` row (plus optional totals) to the API shape."""
    debit_total = row.get("debit_total")
    credit_total = row.get("credit_total")
    balance = row.get("balance")
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "code": row["code"],
        "name": row["name"],
        "account_type": row["account_type"],
        "account_subtype": row["account_subtype"],
        "system_key": row["system_key"],
        "description": row["description"],
        "is_active": bool(row["is_active"]),
        "debit_total": debit_total if debit_total is not None else 0,
        "credit_total": credit_total if credit_total is not None else 0,
        "balance": balance if balance is not None else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_financial_account(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``financial_accounts`` row (plus balance/ledger join) to the API shape."""
    balance = row.get("balance")
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "kind": row["kind"],
        "provider": row["provider"],
        "account_number": row["account_number"],
        "currency": row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY,
        "ledger_account_id": str(row["ledger_account_id"]),
        "ledger_account_code": row.get("ledger_account_code"),
        "is_active": bool(row["is_active"]),
        "notes": row["notes"],
        "balance": balance if balance is not None else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_contact(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map an ``accounting_contacts`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "name": row["name"],
        "contact_type": row["contact_type"],
        "email": row["email"],
        "phone": row["phone"],
        "address": row["address"],
        "notes": row["notes"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_bill_item(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``vendor_bill_items`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "bill_id": str(row["bill_id"]),
        "catalog_item_id": _maybe_str(row["catalog_item_id"]),
        "catalog_variant_id": _maybe_str(row["catalog_variant_id"]),
        "description": row["description"],
        "quantity": row["quantity"],
        "unit_cost": row["unit_cost"],
        "amount": row["amount"],
        "position": int(row["position"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_vendor_bill(
    row: Mapping[str, Any],
    items: List[Mapping[str, Any]],
    *,
    paid_amount: Any = 0,
    payment_status: str = "unpaid",
) -> Dict[str, Any]:
    """Map a ``vendor_bills`` row plus items and settlement state."""
    total = row["total"]
    balance_due = total - paid_amount if paid_amount else total
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "vendor_id": _maybe_str(row["vendor_id"]),
        "bill_number": row["bill_number"],
        "issue_date": row["issue_date"],
        "due_date": row["due_date"],
        "currency": row["currency"].strip() if row["currency"] else DEFAULT_CURRENCY,
        "vendor_name": row["vendor_name"],
        "vendor_email": row["vendor_email"],
        "vendor_phone": row["vendor_phone"],
        "vendor_address": row["vendor_address"],
        "notes": row["notes"],
        "subtotal": row["subtotal"],
        "tax_percent": row["tax_percent"],
        "total": total,
        "paid_amount": paid_amount if paid_amount is not None else 0,
        "balance_due": balance_due if balance_due and balance_due > 0 else 0,
        "payment_status": payment_status,
        "created_by": _maybe_str(row["created_by"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "items": [serialize_bill_item(item) for item in items],
    }


def serialize_payment(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map an ``accounting_payments`` row (plus joined labels) to the API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "payment_number": row["payment_number"],
        "direction": row["direction"],
        "financial_account_id": str(row["financial_account_id"]),
        "financial_account_name": row.get("financial_account_name"),
        "contact_id": _maybe_str(row["contact_id"]),
        "contact_name": row.get("contact_name"),
        "party_name": row["party_name"],
        "invoice_id": _maybe_str(row["invoice_id"]),
        "invoice_number": row.get("invoice_number"),
        "bill_id": _maybe_str(row["bill_id"]),
        "bill_number": row.get("bill_number"),
        "category_account_id": _maybe_str(row["category_account_id"]),
        "category_account_name": row.get("category_account_name"),
        "amount": row["amount"],
        "payment_date": row["payment_date"],
        "reference": row["reference"],
        "notes": row["notes"],
        "created_by": _maybe_str(row["created_by"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class LedgerAccount(BaseModel):
    """One tenant chart-of-accounts row."""

    __tablename__ = "ledger_accounts"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_ledger_accounts_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    code = Column(String(20), nullable=False)
    name = Column(String(120), nullable=False)
    account_type = Column(String(20), nullable=False)
    account_subtype = Column(
        String(40), nullable=False, server_default=text("'general'")
    )
    system_key = Column(String(40), nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_ledger_accounts_tenant_code"),
        UniqueConstraint(
            "tenant_id", "system_key", name="uq_ledger_accounts_tenant_system_key"
        ),
        CheckConstraint(
            "length(btrim(code)) > 0", name="ck_ledger_accounts_code_not_blank"
        ),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_ledger_accounts_name_not_blank"
        ),
        Index("ix_ledger_accounts_tenant_type", "tenant_id", "account_type", "code"),
        {"extend_existing": True},
    )


class FinancialAccount(BaseModel):
    """A money account / receiving mode (cash, bank, mobile wallet, ...)."""

    __tablename__ = "financial_accounts"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_financial_accounts_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    name = Column(String(120), nullable=False)
    kind = Column(String(20), nullable=False, server_default=text("'bank'"))
    provider = Column(String(120), nullable=True)
    account_number = Column(String(60), nullable=True)
    currency = Column(CHAR(3), nullable=False, server_default=text("'PKR'"))
    ledger_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "ledger_accounts.id",
            name="fk_financial_accounts_ledger_account_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    is_active = Column(Boolean, nullable=False, server_default=text("true"))
    notes = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_financial_accounts_tenant_name"),
        UniqueConstraint(
            "ledger_account_id", name="uq_financial_accounts_ledger_account"
        ),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_financial_accounts_name_not_blank"
        ),
        CheckConstraint(_CURRENCY_CHECK, name="ck_financial_accounts_currency_allowed"),
        Index(
            "ix_financial_accounts_tenant_active", "tenant_id", "is_active", "name"
        ),
        {"extend_existing": True},
    )


class AccountingContact(BaseModel):
    """A customer or vendor used on accounting documents."""

    __tablename__ = "accounting_contacts"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_accounting_contacts_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    name = Column(String(200), nullable=False)
    contact_type = Column(String(20), nullable=False, server_default=text("'customer'"))
    email = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    address = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_accounting_contacts_tenant_name"),
        CheckConstraint(
            "length(btrim(name)) > 0", name="ck_accounting_contacts_name_not_blank"
        ),
        Index("ix_accounting_contacts_tenant_type", "tenant_id", "contact_type", "name"),
        {"extend_existing": True},
    )


class VendorBill(BaseModel):
    """One vendor bill (payable)."""

    __tablename__ = "vendor_bills"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_vendor_bills_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    vendor_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "accounting_contacts.id",
            name="fk_vendor_bills_vendor_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    bill_number = Column(String(40), nullable=False)
    issue_date = Column(Date, nullable=False, server_default=text("CURRENT_DATE"))
    due_date = Column(Date, nullable=True)
    currency = Column(CHAR(3), nullable=False, server_default=text("'PKR'"))
    vendor_name = Column(String(200), nullable=False)
    vendor_email = Column(String(255), nullable=True)
    vendor_phone = Column(String(50), nullable=True)
    vendor_address = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    subtotal = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    tax_percent = Column(Numeric(5, 2), nullable=False, server_default=text("0"))
    total = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_vendor_bills_created_by", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "bill_number", name="uq_vendor_bills_tenant_number"),
        CheckConstraint(
            "length(btrim(bill_number)) > 0", name="ck_vendor_bills_number_not_blank"
        ),
        CheckConstraint(
            "length(btrim(vendor_name)) > 0",
            name="ck_vendor_bills_vendor_name_not_blank",
        ),
        CheckConstraint(_CURRENCY_CHECK, name="ck_vendor_bills_currency_allowed"),
        CheckConstraint("subtotal >= 0", name="ck_vendor_bills_subtotal_non_negative"),
        CheckConstraint(
            "tax_percent >= 0 AND tax_percent <= 100",
            name="ck_vendor_bills_tax_percent_range",
        ),
        CheckConstraint("total >= 0", name="ck_vendor_bills_total_non_negative"),
        CheckConstraint(
            "due_date IS NULL OR due_date >= issue_date",
            name="ck_vendor_bills_due_date_after_issue",
        ),
        Index("ix_vendor_bills_tenant_created_at", "tenant_id", "created_at", "id"),
        Index("ix_vendor_bills_tenant_issue_date", "tenant_id", "issue_date"),
        Index("ix_vendor_bills_tenant_vendor", "tenant_id", "vendor_id"),
        {"extend_existing": True},
    )


class VendorBillItem(BaseModel):
    """One ordered line item of a vendor bill."""

    __tablename__ = "vendor_bill_items"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_vendor_bill_items_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    bill_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vendor_bills.id",
            name="fk_vendor_bill_items_bill_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    catalog_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id",
            name="fk_vendor_bill_items_catalog_item_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    catalog_variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id",
            name="fk_vendor_bill_items_catalog_variant_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    description = Column(String(500), nullable=False)
    quantity = Column(Numeric(12, 2), nullable=False, server_default=text("1"))
    unit_cost = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    amount = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint(
            "length(btrim(description)) > 0",
            name="ck_vendor_bill_items_description_not_blank",
        ),
        CheckConstraint("quantity > 0", name="ck_vendor_bill_items_quantity_positive"),
        CheckConstraint(
            "unit_cost >= 0", name="ck_vendor_bill_items_unit_cost_non_negative"
        ),
        CheckConstraint("amount >= 0", name="ck_vendor_bill_items_amount_non_negative"),
        CheckConstraint(
            "position >= 0", name="ck_vendor_bill_items_position_non_negative"
        ),
        Index(
            "ix_vendor_bill_items_tenant_bill_position",
            "tenant_id",
            "bill_id",
            "position",
        ),
        {"extend_existing": True},
    )


class AccountingPayment(BaseModel):
    """A receipt (``in``) or payment (``out``) recorded against a money account."""

    __tablename__ = "accounting_payments"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_accounting_payments_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    payment_number = Column(String(40), nullable=False)
    direction = Column(String(10), nullable=False)
    financial_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "financial_accounts.id",
            name="fk_accounting_payments_financial_account_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    contact_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "accounting_contacts.id",
            name="fk_accounting_payments_contact_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    party_name = Column(String(200), nullable=False)
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "invoices.id", name="fk_accounting_payments_invoice_id", ondelete="SET NULL"
        ),
        nullable=True,
    )
    bill_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vendor_bills.id",
            name="fk_accounting_payments_bill_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    category_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "ledger_accounts.id",
            name="fk_accounting_payments_category_account_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    amount = Column(Numeric(12, 2), nullable=False)
    payment_date = Column(Date, nullable=False, server_default=text("CURRENT_DATE"))
    reference = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id", name="fk_accounting_payments_created_by", ondelete="SET NULL"
        ),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "payment_number", name="uq_accounting_payments_tenant_number"
        ),
        CheckConstraint(
            "length(btrim(payment_number)) > 0",
            name="ck_accounting_payments_number_not_blank",
        ),
        CheckConstraint(
            "length(btrim(party_name)) > 0",
            name="ck_accounting_payments_party_name_not_blank",
        ),
        CheckConstraint("amount > 0", name="ck_accounting_payments_amount_positive"),
        CheckConstraint(
            "NOT (invoice_id IS NOT NULL AND bill_id IS NOT NULL)",
            name="ck_accounting_payments_single_reference",
        ),
        CheckConstraint(
            "(direction = 'in' AND bill_id IS NULL) OR (direction = 'out' AND invoice_id IS NULL)",
            name="ck_accounting_payments_direction_reference",
        ),
        Index("ix_accounting_payments_tenant_date", "tenant_id", "payment_date", "id"),
        Index(
            "ix_accounting_payments_tenant_financial_date",
            "tenant_id",
            "financial_account_id",
            "payment_date",
        ),
        Index("ix_accounting_payments_tenant_invoice", "tenant_id", "invoice_id"),
        Index("ix_accounting_payments_tenant_bill", "tenant_id", "bill_id"),
        Index("ix_accounting_payments_tenant_contact", "tenant_id", "contact_id"),
        Index(
            "ix_accounting_payments_tenant_direction_date",
            "tenant_id",
            "direction",
            "payment_date",
        ),
        {"extend_existing": True},
    )


class JournalEntry(BaseModel):
    """One balanced journal entry (header) in the double-entry ledger."""

    __tablename__ = "journal_entries"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_journal_entries_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    entry_number = Column(String(40), nullable=False)
    entry_date = Column(Date, nullable=False, server_default=text("CURRENT_DATE"))
    memo = Column(String(500), nullable=True)
    source_type = Column(String(20), nullable=False, server_default=text("'adjustment'"))
    source_id = Column(UUID(as_uuid=True), nullable=True)
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_journal_entries_created_by", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "entry_number", name="uq_journal_entries_tenant_number"
        ),
        CheckConstraint(
            "length(btrim(entry_number)) > 0",
            name="ck_journal_entries_number_not_blank",
        ),
        Index("ix_journal_entries_tenant_date", "tenant_id", "entry_date", "id"),
        Index(
            "ix_journal_entries_tenant_source", "tenant_id", "source_type", "source_id"
        ),
        {"extend_existing": True},
    )


class JournalLine(BaseModel):
    """One debit or credit line of a journal entry."""

    __tablename__ = "journal_lines"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_journal_lines_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    entry_id = Column(
        UUID(as_uuid=True),
        ForeignKey("journal_entries.id", name="fk_journal_lines_entry_id", ondelete="CASCADE"),
        nullable=False,
    )
    ledger_account_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "ledger_accounts.id",
            name="fk_journal_lines_ledger_account_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    contact_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "accounting_contacts.id",
            name="fk_journal_lines_contact_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    description = Column(String(500), nullable=True)
    debit = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    credit = Column(Numeric(12, 2), nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint("debit >= 0", name="ck_journal_lines_debit_non_negative"),
        CheckConstraint("credit >= 0", name="ck_journal_lines_credit_non_negative"),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="ck_journal_lines_single_sided",
        ),
        Index("ix_journal_lines_tenant_entry", "tenant_id", "entry_id"),
        Index("ix_journal_lines_tenant_account", "tenant_id", "ledger_account_id", "entry_id"),
        Index("ix_journal_lines_tenant_contact", "tenant_id", "contact_id"),
        {"extend_existing": True},
    )
