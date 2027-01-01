"""Invoice schemas.

Invoices belong to one tenant and snapshot the billed customer plus ordered
line items. Money columns are Decimal like the catalog prices; the service
recomputes subtotal, discount, tax and total server-side on every write so the
stored document always matches its line items.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, condecimal

InvoiceCurrencyLiteral = Literal["PKR", "USD", "GBP", "SAR", "AED"]

Money = condecimal(max_digits=12, decimal_places=2, ge=0)
Quantity = condecimal(max_digits=12, decimal_places=2, gt=0)
Percent = condecimal(max_digits=5, decimal_places=2, ge=0, le=100)


class InvoiceItemInput(BaseModel):
    """One line item of a create/update invoice payload."""

    catalog_item_id: Optional[UUID] = Field(
        None, description="catalog_items.id in the caller's tenant"
    )
    catalog_variant_id: Optional[UUID] = Field(
        None, description="catalog_variants.id belonging to the item"
    )
    description: str = Field(
        ..., min_length=1, max_length=500, description="What is billed on this line"
    )
    quantity: Quantity = Field(..., description="Quantity (> 0)")
    unit_price: Money = Field(..., description="Price per unit (>= 0)")


class CreateInvoiceRequest(BaseModel):
    """Payload to issue a new invoice; the number is allocated server-side."""

    lead_id: Optional[UUID] = Field(
        None, description="Originating lead (must belong to the caller's tenant)"
    )
    issue_date: Optional[date] = Field(
        None, description="Issue date (YYYY-MM-DD); defaults to today"
    )
    due_date: Optional[date] = Field(
        None, description="Payment due date; must not precede the issue date"
    )
    currency: InvoiceCurrencyLiteral = Field("PKR", description="ISO-4217 code")
    customer_name: str = Field(..., min_length=1, max_length=200)
    customer_email: Optional[str] = Field(None, max_length=255)
    customer_phone: Optional[str] = Field(None, max_length=50)
    customer_address: Optional[str] = None
    notes: Optional[str] = None
    discount_percent: Percent = Field(0, description="Discount applied to the subtotal")
    tax_percent: Percent = Field(0, description="Tax/GST applied after discount")
    items: List[InvoiceItemInput] = Field(
        ..., min_length=1, description="Ordered line items"
    )


class UpdateInvoiceRequest(BaseModel):
    """Partial invoice patch; explicit nulls clear nullable fields.

    ``items``, when present, replaces the invoice's line items as a whole.
    Totals are always recomputed from the effective line items and percents.
    """

    lead_id: Optional[UUID] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[InvoiceCurrencyLiteral] = None
    customer_name: Optional[str] = Field(None, min_length=1, max_length=200)
    customer_email: Optional[str] = Field(None, max_length=255)
    customer_phone: Optional[str] = Field(None, max_length=50)
    customer_address: Optional[str] = None
    notes: Optional[str] = None
    discount_percent: Optional[Percent] = None
    tax_percent: Optional[Percent] = None
    items: Optional[List[InvoiceItemInput]] = Field(
        None, description="Replaces the invoice's line items when present"
    )


class InvoiceItemResponse(BaseModel):
    """One line item of an invoice."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    invoice_id: UUID
    catalog_item_id: Optional[UUID] = None
    catalog_variant_id: Optional[UUID] = None
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    position: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InvoiceResponse(BaseModel):
    """A tenant invoice with its ordered line items."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="Invoice id")
    tenant_id: UUID = Field(..., description="Owning tenant id")
    lead_id: Optional[UUID] = None
    invoice_number: str = Field(..., description="Per-tenant sequential number, e.g. INV-0001")
    issue_date: date
    due_date: Optional[date] = None
    currency: str
    customer_name: str
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_address: Optional[str] = None
    notes: Optional[str] = None
    subtotal: Decimal
    discount_percent: Decimal
    tax_percent: Decimal
    total: Decimal
    created_by: Optional[UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    items: List[InvoiceItemResponse] = Field(default_factory=list)


class InvoicePaginationMeta(BaseModel):
    """Page metadata for paginated invoice lists."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool


class ListInvoicesResponse(BaseModel):
    """Paginated invoice list."""

    items: List[InvoiceResponse]
    meta: InvoicePaginationMeta


class InvoiceCatalogVariantOption(BaseModel):
    """An active catalog variant with its price, for the invoice line picker."""

    id: UUID
    title: str
    price: Optional[Decimal] = None
    is_default: bool = False


class InvoiceCatalogItemOption(BaseModel):
    """A non-archived catalog item with its active variants and tax defaults."""

    id: UUID
    name: str
    item_type: str
    currency: str
    taxable: bool = True
    tax_rate: Optional[Decimal] = None
    variants: List[InvoiceCatalogVariantOption] = Field(default_factory=list)


class InvoiceFormOptionsResponse(BaseModel):
    """Data the invoice drawer needs: next number plus priced catalog options."""

    next_number: str = Field(..., description="Invoice number the next save will receive")
    catalog_items: List[InvoiceCatalogItemOption] = Field(default_factory=list)


class DeleteInvoiceResponse(BaseModel):
    """Result of deleting an invoice."""

    message: str
    invoice_id: str
