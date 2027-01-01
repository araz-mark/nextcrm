"""Accounting routes.

Thin by design: every rule lives in ``AccountingService`` / ``ReportingService``.
Reads and document writes (invoices post automatically, bills and payments are
recorded here) are open to any authenticated tenant member; deleting
documents and managing the chart of accounts, money accounts and contacts are
restricted to tenant admins.
"""

from datetime import date
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.accounting.src.api.schemas import (
    AccountingFormOptionsResponse,
    BalanceSheetResponse,
    ContactResponse,
    CreateContactRequest,
    CreateFinancialAccountRequest,
    CreateLedgerAccountRequest,
    CreatePaymentRequest,
    CreateVendorBillRequest,
    DeleteResponse,
    FinancialAccountResponse,
    LedgerAccountResponse,
    LedgerStatementResponse,
    ListContactsResponse,
    ListFinancialAccountsResponse,
    ListLedgerAccountsResponse,
    ListPayablesResponse,
    ListPaymentsResponse,
    ListReceivablesResponse,
    ListVendorBillsResponse,
    OverviewResponse,
    PaymentResponse,
    ProfitLossResponse,
    UpdateContactRequest,
    UpdateFinancialAccountRequest,
    UpdateLedgerAccountRequest,
    UpdatePaymentRequest,
    UpdateVendorBillRequest,
    VendorBillResponse,
)
from backend.services.accounting.src.services.accounting_service import (
    get_accounting_service,
)
from backend.services.accounting.src.services.reporting_service import (
    get_reporting_service,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/accounting", tags=["Accounting"], redirect_slashes=False)

_ACCOUNTING_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Accounting belongs to a tenant; the platform superadmin has no books."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Accounting is scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


# ---------------------------------------------------------------------------
# Chart of accounts
# ---------------------------------------------------------------------------


@router.get(
    "/ledger-accounts",
    response_model=ListLedgerAccountsResponse,
    summary="List the tenant chart of accounts",
)
async def list_ledger_accounts(
    account_type: Optional[str] = Query(None, description="Filter by account type"),
    include_inactive: bool = Query(False),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListLedgerAccountsResponse:
    """Return ledger accounts with lifetime debit, credit and natural balance."""
    result = await get_accounting_service().list_ledger_accounts(
        tenant_id=_tenant_id(current_user),
        account_type=account_type,
        include_inactive=include_inactive,
    )
    return ListLedgerAccountsResponse(**result)


@router.post(
    "/ledger-accounts",
    response_model=LedgerAccountResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a ledger account",
)
async def create_ledger_account(
    payload: CreateLedgerAccountRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> LedgerAccountResponse:
    """Add a manual account to the tenant's chart of accounts."""
    created = await get_accounting_service().create_ledger_account(
        tenant_id=_tenant_id(current_user), payload=payload.model_dump()
    )
    return LedgerAccountResponse(**created)


@router.patch(
    "/ledger-accounts/{ledger_account_id}",
    response_model=LedgerAccountResponse,
    summary="Update a ledger account",
)
async def update_ledger_account(
    ledger_account_id: UUID,
    payload: UpdateLedgerAccountRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> LedgerAccountResponse:
    """Rename, describe or deactivate a ledger account."""
    updated = await get_accounting_service().update_ledger_account(
        str(ledger_account_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return LedgerAccountResponse(**updated)


# ---------------------------------------------------------------------------
# Money accounts (receiving / payment modes)
# ---------------------------------------------------------------------------


@router.get(
    "/financial-accounts",
    response_model=ListFinancialAccountsResponse,
    summary="List money accounts",
)
async def list_financial_accounts(
    include_inactive: bool = Query(False),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListFinancialAccountsResponse:
    """Bank, cash, mobile wallet and card accounts with their balances."""
    result = await get_accounting_service().list_financial_accounts(
        tenant_id=_tenant_id(current_user), include_inactive=include_inactive
    )
    return ListFinancialAccountsResponse(**result)


@router.post(
    "/financial-accounts",
    response_model=FinancialAccountResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a money account",
)
async def create_financial_account(
    payload: CreateFinancialAccountRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> FinancialAccountResponse:
    """Add a receiving/payment mode such as a bank account or JazzCash wallet."""
    created = await get_accounting_service().create_financial_account(
        tenant_id=_tenant_id(current_user), payload=payload.model_dump()
    )
    return FinancialAccountResponse(**created)


@router.patch(
    "/financial-accounts/{financial_account_id}",
    response_model=FinancialAccountResponse,
    summary="Update a money account",
)
async def update_financial_account(
    financial_account_id: UUID,
    payload: UpdateFinancialAccountRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> FinancialAccountResponse:
    """Rename, edit or (de)activate a money account."""
    updated = await get_accounting_service().update_financial_account(
        str(financial_account_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return FinancialAccountResponse(**updated)


@router.delete(
    "/financial-accounts/{financial_account_id}",
    response_model=DeleteResponse,
    summary="Delete an unused money account",
)
async def delete_financial_account(
    financial_account_id: UUID,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> DeleteResponse:
    """Delete a money account that has no recorded transactions."""
    await get_accounting_service().delete_financial_account(
        str(financial_account_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteResponse(message="Money account deleted", id=str(financial_account_id))


# ---------------------------------------------------------------------------
# Contacts
# ---------------------------------------------------------------------------


@router.get("/contacts", response_model=ListContactsResponse, summary="List contacts")
async def list_contacts(
    contact_type: Optional[str] = Query(None, description="customer, vendor or both"),
    q: Optional[str] = Query(None, max_length=200),
    include_inactive: bool = Query(False),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListContactsResponse:
    """Customers and vendors used on billing documents."""
    result = await get_accounting_service().list_contacts(
        tenant_id=_tenant_id(current_user),
        contact_type=contact_type,
        q=q,
        include_inactive=include_inactive,
    )
    return ListContactsResponse(**result)


@router.post(
    "/contacts",
    response_model=ContactResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a contact",
)
async def create_contact(
    payload: CreateContactRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> ContactResponse:
    """Add a customer or vendor directory entry."""
    created = await get_accounting_service().create_contact(
        tenant_id=_tenant_id(current_user), payload=payload.model_dump()
    )
    return ContactResponse(**created)


@router.patch("/contacts/{contact_id}", response_model=ContactResponse, summary="Update a contact")
async def update_contact(
    contact_id: UUID,
    payload: UpdateContactRequest,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> ContactResponse:
    """Edit or (de)activate a contact."""
    updated = await get_accounting_service().update_contact(
        str(contact_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return ContactResponse(**updated)


@router.delete("/contacts/{contact_id}", response_model=DeleteResponse, summary="Delete a contact")
async def delete_contact(
    contact_id: UUID,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> DeleteResponse:
    """Delete an unused contact."""
    await get_accounting_service().delete_contact(
        str(contact_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteResponse(message="Contact deleted", id=str(contact_id))


# ---------------------------------------------------------------------------
# Vendor bills
# ---------------------------------------------------------------------------


@router.get("/bills", response_model=ListVendorBillsResponse, summary="List vendor bills")
async def list_bills(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(None, max_length=200, description="Match number or vendor"),
    status: Optional[str] = Query(None, description="unpaid, partial, paid or overdue"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListVendorBillsResponse:
    """Paginated vendor bills with paid amount and settlement status."""
    result = await get_accounting_service().list_bills(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        q=q,
        status=status,
    )
    return ListVendorBillsResponse(**result)


@router.post(
    "/bills",
    response_model=VendorBillResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create a vendor bill",
)
async def create_bill(
    payload: CreateVendorBillRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> VendorBillResponse:
    """Record a payable bill and post it to the ledger (inventory/expense/tax/AP)."""
    created = await get_accounting_service().create_bill(
        tenant_id=_tenant_id(current_user),
        created_by=current_user["user_id"],
        payload=payload.model_dump(),
    )
    return VendorBillResponse(**created)


@router.get("/bills/{bill_id}", response_model=VendorBillResponse, summary="Get a vendor bill")
async def get_bill(
    bill_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> VendorBillResponse:
    """Return one vendor bill with its ordered line items."""
    bill = await get_accounting_service().get_bill(
        str(bill_id), tenant_id=_tenant_id(current_user)
    )
    return VendorBillResponse(**bill)


@router.patch("/bills/{bill_id}", response_model=VendorBillResponse, summary="Update a vendor bill")
async def update_bill(
    bill_id: UUID,
    payload: UpdateVendorBillRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> VendorBillResponse:
    """Patch a bill; items replace the existing lines and totals recompute."""
    updated = await get_accounting_service().update_bill(
        str(bill_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return VendorBillResponse(**updated)


@router.delete("/bills/{bill_id}", response_model=DeleteResponse, summary="Delete a vendor bill")
async def delete_bill(
    bill_id: UUID,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> DeleteResponse:
    """Delete a vendor bill that has no payments recorded."""
    await get_accounting_service().delete_bill(
        str(bill_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteResponse(message="Bill deleted", id=str(bill_id))


# ---------------------------------------------------------------------------
# Payments / receipts
# ---------------------------------------------------------------------------


@router.get("/payments", response_model=ListPaymentsResponse, summary="List payments and receipts")
async def list_payments(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    direction: Optional[str] = Query(None, description="in (receipt) or out (payment)"),
    financial_account_id: Optional[UUID] = Query(None),
    contact_id: Optional[UUID] = Query(None),
    invoice_id: Optional[UUID] = Query(None),
    bill_id: Optional[UUID] = Query(None),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    q: Optional[str] = Query(None, max_length=200),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListPaymentsResponse:
    """Paginated receipts/payments with party, document and channel labels."""
    result = await get_accounting_service().list_payments(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        direction=direction,
        financial_account_id=str(financial_account_id) if financial_account_id else None,
        contact_id=str(contact_id) if contact_id else None,
        invoice_id=str(invoice_id) if invoice_id else None,
        bill_id=str(bill_id) if bill_id else None,
        from_date=from_date.isoformat() if from_date else None,
        to_date=to_date.isoformat() if to_date else None,
        q=q,
    )
    return ListPaymentsResponse(**result)


@router.post(
    "/payments",
    response_model=PaymentResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Record a receipt or payment",
)
async def create_payment(
    payload: CreatePaymentRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> PaymentResponse:
    """Record money in (receipt, optionally against an invoice) or money out
    (payment, optionally against a vendor bill) and post it to the ledger."""
    created = await get_accounting_service().create_payment(
        tenant_id=_tenant_id(current_user),
        created_by=current_user["user_id"],
        payload=payload.model_dump(),
    )
    return PaymentResponse(**created)


@router.get("/payments/{payment_id}", response_model=PaymentResponse, summary="Get a payment")
async def get_payment(
    payment_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> PaymentResponse:
    """Return one receipt/payment."""
    payment = await get_accounting_service().get_payment(
        str(payment_id), tenant_id=_tenant_id(current_user)
    )
    return PaymentResponse(**payment)


@router.patch("/payments/{payment_id}", response_model=PaymentResponse, summary="Update a payment")
async def update_payment(
    payment_id: UUID,
    payload: UpdatePaymentRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> PaymentResponse:
    """Patch a receipt/payment and repost its journal entry."""
    updated = await get_accounting_service().update_payment(
        str(payment_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return PaymentResponse(**updated)


@router.delete(
    "/payments/{payment_id}", response_model=DeleteResponse, summary="Delete a payment"
)
async def delete_payment(
    payment_id: UUID,
    current_user: Dict[str, Any] = Depends(_ACCOUNTING_ADMINS),
) -> DeleteResponse:
    """Delete a receipt/payment and remove its journal entry."""
    await get_accounting_service().delete_payment(
        str(payment_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteResponse(message="Payment deleted", id=str(payment_id))


# ---------------------------------------------------------------------------
# Drawer form options
# ---------------------------------------------------------------------------


@router.get(
    "/form-options",
    response_model=AccountingFormOptionsResponse,
    summary="Accounting drawer options",
)
async def get_form_options(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> AccountingFormOptionsResponse:
    """Next numbers plus accounts, contacts, open invoices/bills and catalog items."""
    result = await get_accounting_service().get_form_options(
        tenant_id=_tenant_id(current_user)
    )
    return AccountingFormOptionsResponse(**result)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


@router.get("/ledger", response_model=LedgerStatementResponse, summary="Ledger statement")
async def ledger_statement(
    ledger_account_id: Optional[UUID] = Query(None),
    financial_account_id: Optional[UUID] = Query(None),
    contact_id: Optional[UUID] = Query(None),
    direction: Optional[str] = Query(None, description="in or out"),
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    q: Optional[str] = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> LedgerStatementResponse:
    """Journal lines with running balance, like a bank statement."""
    result = await get_reporting_service().ledger_statement(
        tenant_id=_tenant_id(current_user),
        ledger_account_id=str(ledger_account_id) if ledger_account_id else None,
        financial_account_id=(
            str(financial_account_id) if financial_account_id else None
        ),
        contact_id=str(contact_id) if contact_id else None,
        direction=direction,
        from_date=from_date.isoformat() if from_date else None,
        to_date=to_date.isoformat() if to_date else None,
        q=q,
        page=page,
        page_size=page_size,
    )
    return LedgerStatementResponse(**result)


@router.get("/receivables", response_model=ListReceivablesResponse, summary="Receivables")
async def list_receivables(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(None, max_length=200),
    status: Optional[str] = Query(None, description="unpaid, partial, paid or overdue"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListReceivablesResponse:
    """Invoices with received amounts, balances and overdue flags."""
    result = await get_reporting_service().receivables(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        q=q,
        status=status,
    )
    return ListReceivablesResponse(**result)


@router.get("/payables", response_model=ListPayablesResponse, summary="Payables")
async def list_payables(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(None, max_length=200),
    status: Optional[str] = Query(None, description="unpaid, partial, paid or overdue"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListPayablesResponse:
    """Vendor bills with paid amounts, balances and overdue flags."""
    result = await get_reporting_service().payables(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        q=q,
        status=status,
    )
    return ListPayablesResponse(**result)


@router.get(
    "/reports/profit-loss", response_model=ProfitLossResponse, summary="Profit and loss statement"
)
async def profit_loss(
    from_date: Optional[date] = Query(None),
    to_date: Optional[date] = Query(None),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ProfitLossResponse:
    """Income and expense accounts with gross and net profit."""
    result = await get_reporting_service().profit_loss(
        tenant_id=_tenant_id(current_user),
        from_date=from_date.isoformat() if from_date else None,
        to_date=to_date.isoformat() if to_date else None,
    )
    return ProfitLossResponse(**result)


@router.get(
    "/reports/balance-sheet",
    response_model=BalanceSheetResponse,
    summary="Balance sheet",
)
async def balance_sheet(
    as_of: Optional[date] = Query(None),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> BalanceSheetResponse:
    """Assets, liabilities and equity as of a date."""
    result = await get_reporting_service().balance_sheet(
        tenant_id=_tenant_id(current_user),
        as_of=as_of.isoformat() if as_of else None,
    )
    return BalanceSheetResponse(**result)


@router.get("/overview", response_model=OverviewResponse, summary="Accounting overview")
async def accounting_overview(
    days: int = Query(60, ge=1, le=365, description="Trailing window in days"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> OverviewResponse:
    """Metric cards, daily cashflow and channel breakdown (cached per tenant)."""
    result = await get_reporting_service().overview(
        tenant_id=_tenant_id(current_user), days=days
    )
    return OverviewResponse(**result)
