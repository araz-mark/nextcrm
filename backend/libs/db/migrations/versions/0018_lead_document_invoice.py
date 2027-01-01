"""Link lead documents to invoices so each invoice keeps one PDF copy.

Adds ``lead_documents.invoice_id`` (``SET NULL`` if the invoice is later
deleted) plus a partial unique index so regenerating the PDF for the same
invoice replaces the previous document row instead of appending duplicates.
Non-invoice uploads leave ``invoice_id`` NULL and are unaffected by the unique
index.

Revision ID: 0018_lead_document_invoice
Revises: 0017_invoices
Create Date: 2027-01-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0018_lead_document_invoice"
down_revision = "0017_invoices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lead_documents",
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_lead_documents_invoice_id",
        "lead_documents",
        "invoices",
        ["invoice_id"],
        ["id"],
        ondelete="SET NULL",
    )
    # At most one saved PDF per invoice; partial so NULL invoice_id rows
    # (regular uploads) are not constrained.
    op.create_index(
        "uq_lead_documents_lead_invoice",
        "lead_documents",
        ["tenant_id", "lead_id", "invoice_id"],
        unique=True,
        postgresql_where=sa.text("invoice_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_lead_documents_lead_invoice",
        table_name="lead_documents",
        postgresql_where=sa.text("invoice_id IS NOT NULL"),
    )
    op.drop_constraint(
        "fk_lead_documents_invoice_id",
        "lead_documents",
        type_="foreignkey",
    )
    op.drop_column("lead_documents", "invoice_id")
