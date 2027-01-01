"""Invoice and invoice-item models for the multi-tenant CRM.

Mirrors ``0017_invoices`` and the invoicing flow built on top of the catalog:

* :class:`Invoice` — one billing document per row with a per-tenant sequential
  number (``INV-0001``), a snapshot of the billed customer (so later lead edits
  never rewrite an issued invoice), issue/due dates, currency, notes and the
  server-computed money columns (subtotal, discount percent, tax percent,
  total). ``lead_id`` links the originating lead; ``created_by`` records the
  issuing member.
* :class:`InvoiceItem` — ordered line items. Catalog item/variant references
  are kept for reporting while ``description`` and ``unit_price`` preserve
  exactly what was billed. ``amount`` is ``quantity * unit_price``.
"""

from typing import Any, Dict, List, Mapping

from sqlalchemy import (
    CHAR,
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

# Allowed ISO-4217 codes; must mirror the CHECK constraint in 0017_invoices.
SUPPORTED_CURRENCIES = ("PKR", "USD", "GBP", "SAR", "AED")
DEFAULT_CURRENCY = "PKR"
_CURRENCY_CHECK = "currency IN ('PKR','USD','GBP','SAR','AED')"

# Columns every API response may expose.
INVOICE_PUBLIC_COLUMNS = (
    "id, tenant_id, lead_id, invoice_number, issue_date, due_date, currency, "
    "customer_name, customer_email, customer_phone, customer_address, notes, "
    "subtotal, discount_percent, tax_percent, total, created_by, "
    "created_at, updated_at"
)

INVOICE_ITEM_PUBLIC_COLUMNS = (
    "id, tenant_id, invoice_id, catalog_item_id, catalog_variant_id, "
    "description, quantity, unit_price, amount, position, created_at, updated_at"
)


def _maybe_str(value: Any) -> Any:
    return str(value) if value is not None else None


def serialize_invoice_item(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map an ``invoice_items`` row to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "invoice_id": str(row["invoice_id"]),
        "catalog_item_id": _maybe_str(row["catalog_item_id"]),
        "catalog_variant_id": _maybe_str(row["catalog_variant_id"]),
        "description": row["description"],
        "quantity": row["quantity"],
        "unit_price": row["unit_price"],
        "amount": row["amount"],
        "position": int(row["position"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_invoice(
    row: Mapping[str, Any], items: List[Mapping[str, Any]]
) -> Dict[str, Any]:
    """Map an ``invoices`` row plus its ordered items to the public API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "lead_id": _maybe_str(row["lead_id"]),
        "invoice_number": row["invoice_number"],
        "issue_date": row["issue_date"],
        "due_date": row["due_date"],
        "currency": row["currency"],
        "customer_name": row["customer_name"],
        "customer_email": row["customer_email"],
        "customer_phone": row["customer_phone"],
        "customer_address": row["customer_address"],
        "notes": row["notes"],
        "subtotal": row["subtotal"],
        "discount_percent": row["discount_percent"],
        "tax_percent": row["tax_percent"],
        "total": row["total"],
        "created_by": _maybe_str(row["created_by"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "items": [serialize_invoice_item(item) for item in items],
    }


class Invoice(BaseModel):
    """One invoice issued by a tenant."""

    __tablename__ = "invoices"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_invoices_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_invoices_lead_id", ondelete="SET NULL"),
        nullable=True,
    )
    invoice_number = Column(String(40), nullable=False)
    issue_date = Column(Date, nullable=False, server_default=text("CURRENT_DATE"))
    due_date = Column(Date, nullable=True)
    currency = Column(
        CHAR(3), nullable=False, server_default=text("'PKR'")
    )
    customer_name = Column(String(200), nullable=False)
    customer_email = Column(String(255), nullable=True)
    customer_phone = Column(String(50), nullable=True)
    customer_address = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    subtotal = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    discount_percent = Column(
        Numeric(5, 2), nullable=False, server_default=text("0")
    )
    tax_percent = Column(Numeric(5, 2), nullable=False, server_default=text("0"))
    total = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_invoices_created_by", ondelete="SET NULL"),
        nullable=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "invoice_number", name="uq_invoices_tenant_number"
        ),
        CheckConstraint(
            "length(btrim(invoice_number)) > 0",
            name="ck_invoices_invoice_number_not_blank",
        ),
        CheckConstraint(
            "length(btrim(customer_name)) > 0",
            name="ck_invoices_customer_name_not_blank",
        ),
        CheckConstraint(_CURRENCY_CHECK, name="ck_invoices_currency_allowed"),
        CheckConstraint("subtotal >= 0", name="ck_invoices_subtotal_non_negative"),
        CheckConstraint(
            "discount_percent >= 0 AND discount_percent <= 100",
            name="ck_invoices_discount_percent_range",
        ),
        CheckConstraint(
            "tax_percent >= 0 AND tax_percent <= 100",
            name="ck_invoices_tax_percent_range",
        ),
        CheckConstraint("total >= 0", name="ck_invoices_total_non_negative"),
        CheckConstraint(
            "due_date IS NULL OR due_date >= issue_date",
            name="ck_invoices_due_date_after_issue",
        ),
        Index("ix_invoices_tenant_created_at_id", "tenant_id", "created_at", "id"),
        Index("ix_invoices_tenant_lead", "tenant_id", "lead_id"),
        Index("ix_invoices_tenant_issue_date", "tenant_id", "issue_date"),
        {"extend_existing": True},
    )


class InvoiceItem(BaseModel):
    """One ordered line item of an invoice."""

    __tablename__ = "invoice_items"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_invoice_items_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    invoice_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "invoices.id", name="fk_invoice_items_invoice_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    catalog_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_items.id",
            name="fk_invoice_items_catalog_item_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    catalog_variant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "catalog_variants.id",
            name="fk_invoice_items_catalog_variant_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    description = Column(String(500), nullable=False)
    quantity = Column(Numeric(12, 2), nullable=False, server_default=text("1"))
    unit_price = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    amount = Column(Numeric(12, 2), nullable=False, server_default=text("0"))
    position = Column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint(
            "length(btrim(description)) > 0",
            name="ck_invoice_items_description_not_blank",
        ),
        CheckConstraint("quantity > 0", name="ck_invoice_items_quantity_positive"),
        CheckConstraint(
            "unit_price >= 0", name="ck_invoice_items_unit_price_non_negative"
        ),
        CheckConstraint("amount >= 0", name="ck_invoice_items_amount_non_negative"),
        CheckConstraint("position >= 0", name="ck_invoice_items_position_non_negative"),
        Index(
            "ix_invoice_items_tenant_invoice_position",
            "tenant_id",
            "invoice_id",
            "position",
        ),
        {"extend_existing": True},
    )
