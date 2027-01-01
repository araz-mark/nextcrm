"""Accounting API schemas.

Field names are snake_case only; the frontend HTTP layer converts to/from
camelCase. Money columns stay ``Decimal`` (serialised as strings) exactly like
invoices and catalog prices, and every totals/balance rule is recomputed in the
service layer.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

AccountTypeLiteral = Literal["asset", "liability", "equity", "income", "expense"]
FinancialAccountKindLiteral = Literal["cash", "bank", "mobile_wallet", "card", "other"]
ContactTypeLiteral = Literal["customer", "vendor", "both"]
CurrencyLiteral = Literal["PKR", "USD", "GBP", "SAR", "AED"]
DirectionLiteral = Literal["in", "out"]


# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool


class DeleteResponse(BaseModel):
    """Generic delete acknowledgement."""

    message: str
    id: str


# ---------------------------------------------------------------------------
# Ledger accounts (chart of accounts)
# ---------------------------------------------------------------------------


class LedgerAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    code: str
    name: str
    account_type: str
    account_subtype: str
    system_key: Optional[str] = None
    description: Optional[str] = None
    is_active: bool
    debit_total: Decimal = Decimal("0")
    credit_total: Decimal = Decimal("0")
    balance: Decimal = Decimal("0")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListLedgerAccountsResponse(BaseModel):
    items: List[LedgerAccountResponse]


class CreateLedgerAccountRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=1, max_length=120)
    account_type: AccountTypeLiteral
    account_subtype: Optional[str] = Field(None, max_length=40)
    description: Optional[str] = None
    is_active: Optional[bool] = True


class UpdateLedgerAccountRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    account_subtype: Optional[str] = Field(None, max_length=40)
    description: Optional[str] = None
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Money accounts (receiving / payment modes)
# ---------------------------------------------------------------------------


class FinancialAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    kind: str
    provider: Optional[str] = None
    account_number: Optional[str] = None
    currency: str
    ledger_account_id: UUID
    ledger_account_code: Optional[str] = None
    is_active: bool
    notes: Optional[str] = None
    balance: Decimal = Decimal("0")
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListFinancialAccountsResponse(BaseModel):
    items: List[FinancialAccountResponse]


class CreateFinancialAccountRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    kind: FinancialAccountKindLiteral = "bank"
    provider: Optional[str] = Field(None, max_length=120)
    account_number: Optional[str] = Field(None, max_length=60)
    currency: CurrencyLiteral = "PKR"
    notes: Optional[str] = None
    is_active: Optional[bool] = True


class UpdateFinancialAccountRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    kind: Optional[FinancialAccountKindLiteral] = None
    provider: Optional[str] = Field(None, max_length=120)
    account_number: Optional[str] = Field(None, max_length=60)
    currency: Optional[CurrencyLiteral] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Contacts
# ---------------------------------------------------------------------------


class ContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    contact_type: str
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListContactsResponse(BaseModel):
    items: List[ContactResponse]


class CreateContactRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    contact_type: ContactTypeLiteral = "customer"
    email: Optional[str] = Field(None, max_length=255)
    phone: Optional[str] = Field(None, max_length=50)
    address: Optional[str] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = True


class UpdateContactRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    contact_type: Optional[ContactTypeLiteral] = None
    email: Optional[str] = Field(None, max_length=255)
    phone: Optional[str] = Field(None, max_length=50)
    address: Optional[str] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None


# ---------------------------------------------------------------------------
# Vendor bills
# ---------------------------------------------------------------------------


class VendorBillItemInput(BaseModel):
    catalog_item_id: Optional[UUID] = None
    catalog_variant_id: Optional[UUID] = None
    description: str = Field(..., min_length=1, max_length=500)
    quantity: Decimal = Field(..., gt=0)
    unit_cost: Decimal = Field(..., ge=0)


class CreateVendorBillRequest(BaseModel):
    vendor_id: Optional[UUID] = None
    bill_number: Optional[str] = Field(None, max_length=40)
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: CurrencyLiteral = "PKR"
    vendor_name: Optional[str] = Field(None, max_length=200)
    vendor_email: Optional[str] = Field(None, max_length=255)
    vendor_phone: Optional[str] = Field(None, max_length=50)
    vendor_address: Optional[str] = None
    notes: Optional[str] = None
    tax_percent: Decimal = Field(Decimal("0"), ge=0, le=100)
    items: List[VendorBillItemInput] = Field(..., min_length=1)


class UpdateVendorBillRequest(BaseModel):
    vendor_id: Optional[UUID] = None
    bill_number: Optional[str] = Field(None, max_length=40)
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[CurrencyLiteral] = None
    vendor_name: Optional[str] = Field(None, max_length=200)
    vendor_email: Optional[str] = Field(None, max_length=255)
    vendor_phone: Optional[str] = Field(None, max_length=50)
    vendor_address: Optional[str] = None
    notes: Optional[str] = None
    tax_percent: Optional[Decimal] = Field(None, ge=0, le=100)
    items: Optional[List[VendorBillItemInput]] = None


class VendorBillItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    bill_id: UUID
    catalog_item_id: Optional[UUID] = None
    catalog_variant_id: Optional[UUID] = None
    description: str
    quantity: Decimal
    unit_cost: Decimal
    amount: Decimal
    position: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class VendorBillResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    vendor_id: Optional[UUID] = None
    bill_number: str
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    vendor_name: str
    vendor_email: Optional[str] = None
    vendor_phone: Optional[str] = None
    vendor_address: Optional[str] = None
    notes: Optional[str] = None
    subtotal: Decimal
    tax_percent: Decimal
    total: Decimal
    paid_amount: Decimal = Decimal("0")
    balance_due: Decimal = Decimal("0")
    payment_status: str = "unpaid"
    is_overdue: bool = False
    created_by: Optional[UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    items: List[VendorBillItemResponse] = Field(default_factory=list)


class ListVendorBillsResponse(BaseModel):
    items: List[VendorBillResponse]
    meta: PaginationMeta


# ---------------------------------------------------------------------------
# Payments / receipts
# ---------------------------------------------------------------------------


class CreatePaymentRequest(BaseModel):
    direction: DirectionLiteral
    financial_account_id: UUID
    contact_id: Optional[UUID] = None
    party_name: Optional[str] = Field(None, max_length=200)
    invoice_id: Optional[UUID] = None
    bill_id: Optional[UUID] = None
    category_account_id: Optional[UUID] = None
    amount: Decimal = Field(..., gt=0)
    payment_date: Optional[date] = None
    reference: Optional[str] = Field(None, max_length=120)
    notes: Optional[str] = None


class UpdatePaymentRequest(BaseModel):
    direction: Optional[DirectionLiteral] = None
    financial_account_id: Optional[UUID] = None
    contact_id: Optional[UUID] = None
    party_name: Optional[str] = Field(None, max_length=200)
    invoice_id: Optional[UUID] = None
    bill_id: Optional[UUID] = None
    category_account_id: Optional[UUID] = None
    amount: Optional[Decimal] = Field(None, gt=0)
    payment_date: Optional[date] = None
    reference: Optional[str] = Field(None, max_length=120)
    notes: Optional[str] = None


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    payment_number: str
    direction: str
    financial_account_id: UUID
    financial_account_name: Optional[str] = None
    contact_id: Optional[UUID] = None
    contact_name: Optional[str] = None
    party_name: str
    invoice_id: Optional[UUID] = None
    invoice_number: Optional[str] = None
    bill_id: Optional[UUID] = None
    bill_number: Optional[str] = None
    category_account_id: Optional[UUID] = None
    category_account_name: Optional[str] = None
    amount: Decimal
    payment_date: date
    reference: Optional[str] = None
    notes: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ListPaymentsResponse(BaseModel):
    items: List[PaymentResponse]
    meta: PaginationMeta


# ---------------------------------------------------------------------------
# Drawer form options
# ---------------------------------------------------------------------------


class OpenInvoiceOption(BaseModel):
    id: UUID
    invoice_number: str
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    customer_name: str
    total: Decimal
    paid_amount: Decimal
    balance_due: Decimal


class OpenBillOption(BaseModel):
    id: UUID
    bill_number: str
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    vendor_name: str
    total: Decimal
    paid_amount: Decimal
    balance_due: Decimal


class BillCatalogVariantOption(BaseModel):
    id: UUID
    title: str
    price: Optional[Decimal] = None
    cost_price: Optional[Decimal] = None
    is_default: bool = False


class BillCatalogItemOption(BaseModel):
    id: UUID
    name: str
    item_type: str
    currency: str
    variants: List[BillCatalogVariantOption] = Field(default_factory=list)


class AccountingFormOptionsResponse(BaseModel):
    next_bill_number: str
    next_payment_number: str
    financial_accounts: List[FinancialAccountResponse] = Field(default_factory=list)
    contacts: List[ContactResponse] = Field(default_factory=list)
    ledger_accounts: List[LedgerAccountResponse] = Field(default_factory=list)
    open_invoices: List[OpenInvoiceOption] = Field(default_factory=list)
    open_bills: List[OpenBillOption] = Field(default_factory=list)
    catalog_items: List[BillCatalogItemOption] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


class LedgerAccountBrief(BaseModel):
    id: UUID
    code: str
    name: str
    account_type: str
    financial_account_id: Optional[UUID] = None
    financial_account_name: Optional[str] = None


class LedgerStatementLine(BaseModel):
    id: UUID
    entry_id: UUID
    entry_number: str
    entry_date: date
    source_type: str
    memo: Optional[str] = None
    description: Optional[str] = None
    ledger_account_id: UUID
    account_code: str
    account_name: str
    account_type: str
    contact_id: Optional[UUID] = None
    contact_name: Optional[str] = None
    debit: Decimal
    credit: Decimal
    amount: Decimal
    running_balance: Decimal
    payment_direction: Optional[str] = None
    payment_number: Optional[str] = None
    party_name: Optional[str] = None
    reference: Optional[str] = None
    financial_account_id: Optional[UUID] = None
    channel_name: Optional[str] = None
    channel_kind: Optional[str] = None
    invoice_number: Optional[str] = None
    bill_number: Optional[str] = None
    document_number: Optional[str] = None


class LedgerStatementResponse(BaseModel):
    account: Optional[LedgerAccountBrief] = None
    opening_balance: Decimal = Decimal("0")
    closing_balance: Decimal = Decimal("0")
    period_debit: Decimal = Decimal("0")
    period_credit: Decimal = Decimal("0")
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    items: List[LedgerStatementLine] = Field(default_factory=list)
    meta: PaginationMeta


class ReceivableItemResponse(BaseModel):
    id: UUID
    invoice_number: str
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    customer_name: str
    customer_email: Optional[str] = None
    total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    payment_status: str
    is_overdue: bool = False


class ReceivablesSummaryResponse(BaseModel):
    total_documents: int
    total_invoiced: Decimal
    total_paid: Decimal
    total_outstanding: Decimal


class ListReceivablesResponse(BaseModel):
    items: List[ReceivableItemResponse]
    summary: ReceivablesSummaryResponse
    meta: PaginationMeta


class PayableItemResponse(BaseModel):
    id: UUID
    bill_number: str
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    vendor_name: str
    total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    payment_status: str
    is_overdue: bool = False


class PayablesSummaryResponse(BaseModel):
    total_documents: int
    total_billed: Decimal
    total_paid: Decimal
    total_outstanding: Decimal


class ListPayablesResponse(BaseModel):
    items: List[PayableItemResponse]
    summary: PayablesSummaryResponse
    meta: PaginationMeta


class ProfitLossAccountLine(BaseModel):
    id: str
    code: str
    name: str
    account_subtype: str
    amount: Decimal


class ProfitLossResponse(BaseModel):
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    income: List[ProfitLossAccountLine] = Field(default_factory=list)
    expenses: List[ProfitLossAccountLine] = Field(default_factory=list)
    total_income: Decimal
    total_expense: Decimal
    cogs: Decimal
    gross_profit: Decimal
    net_profit: Decimal


class BalanceSheetAccountLine(BaseModel):
    id: str
    code: str
    name: str
    account_subtype: str
    balance: Decimal


class BalanceSheetResponse(BaseModel):
    as_of: date
    assets: List[BalanceSheetAccountLine] = Field(default_factory=list)
    liabilities: List[BalanceSheetAccountLine] = Field(default_factory=list)
    equity: List[BalanceSheetAccountLine] = Field(default_factory=list)
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    retained_earnings: Decimal
    is_balanced: bool


class OverviewWindow(BaseModel):
    days: int
    start_date: date
    end_date: date


class OverviewMetrics(BaseModel):
    amount_received: Decimal
    amount_paid: Decimal
    net_cash_flow: Decimal
    total_income: Decimal
    total_expense: Decimal
    gross_profit: Decimal
    profit_loss: Decimal
    receivables_outstanding: Decimal
    payables_outstanding: Decimal
    money_balance: Decimal


class DailyCashflowPoint(BaseModel):
    date: date
    received: Decimal
    paid: Decimal
    net: Decimal


class ChannelSummary(BaseModel):
    id: UUID
    name: str
    kind: str
    provider: Optional[str] = None
    currency: str
    is_active: bool
    received: Decimal
    paid: Decimal
    balance: Decimal


class OverviewResponse(BaseModel):
    window: OverviewWindow
    metrics: OverviewMetrics
    daily_series: List[DailyCashflowPoint] = Field(default_factory=list)
    channels: List[ChannelSummary] = Field(default_factory=list)
    recent_payments: List[PaymentResponse] = Field(default_factory=list)
