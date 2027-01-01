"""Invoice routes.

Thin by design: reads and writes (create/update) are open to any authenticated
member of a tenant; deleting an invoice is restricted to tenant admins. Every
validation, numbering and totals rule lives in ``InvoiceService``.
"""

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi import status as http_status

from backend.libs.auth.permissions import UserRole, get_current_user, require_role
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.invoices.src.api.schemas import (
    CreateInvoiceRequest,
    DeleteInvoiceResponse,
    InvoiceFormOptionsResponse,
    InvoiceResponse,
    ListInvoicesResponse,
    UpdateInvoiceRequest,
)
from backend.services.invoices.src.services.invoice_service import get_invoice_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/invoices", tags=["Invoices"], redirect_slashes=False)

_INVOICE_ADMINS = require_role(UserRole.ADMIN)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Invoices belong to a tenant; the platform superadmin has no invoices."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Invoices are scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get("", response_model=ListInvoicesResponse, summary="List tenant invoices")
async def list_invoices(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: Optional[str] = Query(
        None, max_length=200, description="Match invoice number, customer name or email"
    ),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListInvoicesResponse:
    """Return a newest-first page of the caller's tenant invoices."""
    result = await get_invoice_service().list_invoices(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        q=q,
    )
    return ListInvoicesResponse(**result)


@router.get(
    "/form-options",
    response_model=InvoiceFormOptionsResponse,
    summary="List invoice drawer options",
)
async def get_invoice_form_options(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InvoiceFormOptionsResponse:
    """Next invoice number plus catalog products/services with active variant prices."""
    result = await get_invoice_service().get_form_options(
        tenant_id=_tenant_id(current_user)
    )
    return InvoiceFormOptionsResponse(**result)


@router.post(
    "",
    response_model=InvoiceResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create an invoice",
)
async def create_invoice(
    payload: CreateInvoiceRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InvoiceResponse:
    """Issue a new invoice with the next per-tenant number (``INV-0001``, ...)."""
    created = await get_invoice_service().create_invoice(
        tenant_id=_tenant_id(current_user),
        created_by=current_user["user_id"],
        payload=payload.model_dump(),
    )
    return InvoiceResponse(**created)


@router.get("/{invoice_id}", response_model=InvoiceResponse, summary="Get an invoice")
async def get_invoice(
    invoice_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InvoiceResponse:
    """Return a single invoice with its ordered line items."""
    invoice = await get_invoice_service().get_invoice(
        str(invoice_id), tenant_id=_tenant_id(current_user)
    )
    return InvoiceResponse(**invoice)


@router.patch("/{invoice_id}", response_model=InvoiceResponse, summary="Update an invoice")
async def update_invoice(
    invoice_id: UUID,
    payload: UpdateInvoiceRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InvoiceResponse:
    """Patch an invoice; ``items`` replaces line items and totals are recomputed."""
    updated = await get_invoice_service().update_invoice(
        str(invoice_id),
        tenant_id=_tenant_id(current_user),
        payload=payload.model_dump(exclude_unset=True),
    )
    return InvoiceResponse(**updated)


@router.delete(
    "/{invoice_id}",
    response_model=DeleteInvoiceResponse,
    summary="Delete an invoice",
)
async def delete_invoice(
    invoice_id: UUID,
    current_user: Dict[str, Any] = Depends(_INVOICE_ADMINS),
) -> DeleteInvoiceResponse:
    """Remove an invoice and its line items from the tenant."""
    await get_invoice_service().delete_invoice(
        str(invoice_id), tenant_id=_tenant_id(current_user)
    )
    return DeleteInvoiceResponse(message="Invoice deleted", invoice_id=str(invoice_id))
