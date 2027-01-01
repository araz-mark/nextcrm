"""Invoices and their line items per tenant.

Adds the invoicing documents created from a lead or the Invoices page:

* ``invoices`` — one row per invoice with a per-tenant sequential number
  (``INV-0001``), a snapshot of the billed customer (name, email, phone,
  address), issue/due dates, currency, notes and the server-computed money
  columns (subtotal, discount percent, tax percent, total). ``lead_id`` links
  back to the originating lead (``SET NULL`` if the lead is later deleted);
  ``created_by`` records the issuing member (``SET NULL`` when removed).
* ``invoice_items`` — ordered line items. Catalog item/variant references are
  kept for reporting (``SET NULL`` if the catalog row is removed) while
  ``description`` and ``unit_price`` preserve exactly what was billed.

Money columns are ``NUMERIC(12, 2)`` like the catalog prices (``0006_catalog``);
percentages are ``NUMERIC(5, 2)`` limited to 0..100. Deny-by-default RLS and
``set_updated_at()`` triggers match ``0001_baseline``..``0016``.

Nothing is seeded: tenants start with no invoices.

Revision ID: 0017_invoices
Revises: 0016_tenant_company_profile
Create Date: 2027-01-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0017_invoices"
down_revision = "0016_tenant_company_profile"
branch_labels = None
depends_on = None

_INVOICE_TABLES = ("invoices", "invoice_items")


def _timestamps() -> tuple:
    """The shared created_at / updated_at column pair."""
    return (
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )


def upgrade() -> None:
    # --- invoices -------------------------------------------------------------
    op.create_table(
        "invoices",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_invoices_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_invoices_lead_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        # Per-tenant sequential number: INV-0001, INV-0002, ...
        sa.Column("invoice_number", sa.String(length=40), nullable=False),
        sa.Column(
            "issue_date",
            sa.Date(),
            nullable=False,
            server_default=sa.text("CURRENT_DATE"),
        ),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column(
            "currency",
            sa.CHAR(length=3),
            nullable=False,
            server_default=sa.text("'PKR'"),
        ),
        sa.Column("customer_name", sa.String(length=200), nullable=False),
        sa.Column("customer_email", sa.String(length=255), nullable=True),
        sa.Column("customer_phone", sa.String(length=50), nullable=True),
        sa.Column("customer_address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "subtotal",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "discount_percent",
            sa.Numeric(5, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "tax_percent",
            sa.Numeric(5, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "total",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_invoices_created_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "invoice_number", name="uq_invoices_tenant_number"
        ),
        sa.CheckConstraint(
            "length(btrim(invoice_number)) > 0",
            name="ck_invoices_invoice_number_not_blank",
        ),
        sa.CheckConstraint(
            "length(btrim(customer_name)) > 0",
            name="ck_invoices_customer_name_not_blank",
        ),
        sa.CheckConstraint(
            "currency IN ('PKR','USD','GBP','SAR','AED')",
            name="ck_invoices_currency_allowed",
        ),
        sa.CheckConstraint(
            "subtotal >= 0", name="ck_invoices_subtotal_non_negative"
        ),
        sa.CheckConstraint(
            "discount_percent >= 0 AND discount_percent <= 100",
            name="ck_invoices_discount_percent_range",
        ),
        sa.CheckConstraint(
            "tax_percent >= 0 AND tax_percent <= 100",
            name="ck_invoices_tax_percent_range",
        ),
        sa.CheckConstraint("total >= 0", name="ck_invoices_total_non_negative"),
        sa.CheckConstraint(
            "due_date IS NULL OR due_date >= issue_date",
            name="ck_invoices_due_date_after_issue",
        ),
    )
    # Newest-first listing per tenant.
    op.create_index(
        "ix_invoices_tenant_created_at_id",
        "invoices",
        ["tenant_id", "created_at", "id"],
    )
    # Invoices raised for one lead.
    op.create_index(
        "ix_invoices_tenant_lead", "invoices", ["tenant_id", "lead_id"]
    )
    # Reporting by issue date.
    op.create_index(
        "ix_invoices_tenant_issue_date", "invoices", ["tenant_id", "issue_date"]
    )

    # --- invoice_items --------------------------------------------------------
    op.create_table(
        "invoice_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_invoice_items_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "invoices.id",
                name="fk_invoice_items_invoice_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "catalog_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_invoice_items_catalog_item_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "catalog_variant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_variants.id",
                name="fk_invoice_items_catalog_variant_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column(
            "quantity",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "unit_price",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "amount",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "length(btrim(description)) > 0",
            name="ck_invoice_items_description_not_blank",
        ),
        sa.CheckConstraint(
            "quantity > 0", name="ck_invoice_items_quantity_positive"
        ),
        sa.CheckConstraint(
            "unit_price >= 0", name="ck_invoice_items_unit_price_non_negative"
        ),
        sa.CheckConstraint(
            "amount >= 0", name="ck_invoice_items_amount_non_negative"
        ),
        sa.CheckConstraint(
            "position >= 0", name="ck_invoice_items_position_non_negative"
        ),
    )
    # Line items fetched in order for one invoice.
    op.create_index(
        "ix_invoice_items_tenant_invoice_position",
        "invoice_items",
        ["tenant_id", "invoice_id", "position"],
    )

    # --- updated_at triggers -------------------------------------------------
    for table in _INVOICE_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
            """
        )

    # --- Row level security --------------------------------------------------
    # Deny-by-default, mirroring 0001_baseline and 0003..0016: the API connects
    # as the table owner and scopes rows by tenant; anon and authenticated are
    # closed, and service_role gets an explicit (documented) policy.
    op.execute(
        """
        DO $$
        DECLARE
            tbl text;
        BEGIN
            FOREACH tbl IN ARRAY ARRAY[
                'invoices',
                'invoice_items'
            ] LOOP
                EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', tbl);
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                    EXECUTE format('REVOKE ALL ON TABLE %I FROM anon', tbl);
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    EXECUTE format('REVOKE ALL ON TABLE %I FROM authenticated', tbl);
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                    EXECUTE format(
                        'CREATE POLICY %I ON %I '
                        'FOR ALL TO service_role USING (true) WITH CHECK (true)',
                        tbl || '_service_role_all', tbl
                    );
                END IF;
            END LOOP;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Children first so the FK graph unwinds cleanly; dropping a table removes
    # its indexes, constraints, triggers and policies.
    op.drop_table("invoice_items")
    op.drop_table("invoices")
