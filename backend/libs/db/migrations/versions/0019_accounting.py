"""Double-entry accounting: chart of accounts, money accounts, bills, payments and journals.

Adds the accounting domain for tenant workspaces:

* ``ledger_accounts`` — per-tenant chart of accounts (asset / liability /
  equity / income / expense) with stable ``system_key`` rows that automatic
  postings resolve (accounts receivable, accounts payable, sales, tax, ...).
* ``financial_accounts`` — the receiving/paying modes a tenant owns (cash,
  bank account, mobile wallet such as JazzCash). Each mode links to its own
  asset ledger account so every movement lands on the balance sheet.
* ``accounting_contacts`` — customers and vendors used to answer "to whom" /
  "from whom".
* ``vendor_bills`` / ``vendor_bill_items`` — payables mirrored after invoices
  (``BILL-0001`` per tenant, snapshot of the vendor, server-computed totals).
* ``accounting_payments`` — receipts (``RCP-0001``) and payments
  (``PMT-0001``). A receipt can be applied to an invoice, a payment to a
  vendor bill; both record the channel (``financial_account_id``), party and
  an optional category ledger account for unapplied entries.
* ``journal_entries`` / ``journal_lines`` — the balanced double-entry ledger
  every invoice, bill and payment posts into (source_type + source_id, one
  entry per source document). Reports (ledger statement, P&L, balance sheet)
  read only these tables.

Money columns are ``NUMERIC(12, 2)`` like invoices/catalog; indexes are
tenant-first for statement and report reads. Deny-by-default RLS and
``set_updated_at()`` triggers match ``0001_baseline``..``0018``.

Nothing is seeded here: a tenant's system chart of accounts is created
lazily by the accounting service the first time it is needed.

Revision ID: 0019_accounting
Revises: 0018_lead_document_invoice
Create Date: 2027-01-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0019_accounting"
down_revision = "0018_lead_document_invoice"
branch_labels = None
depends_on = None

_LEDGER_ACCOUNT_TYPE = postgresql.ENUM(
    "asset",
    "liability",
    "equity",
    "income",
    "expense",
    name="ledgeraccounttype",
    create_type=False,
)
_FINANCIAL_ACCOUNT_KIND = postgresql.ENUM(
    "cash",
    "bank",
    "mobile_wallet",
    "card",
    "other",
    name="financialaccountkind",
    create_type=False,
)
_CONTACT_TYPE = postgresql.ENUM(
    "customer",
    "vendor",
    "both",
    name="contacttype",
    create_type=False,
)
_PAYMENT_DIRECTION = postgresql.ENUM(
    "in",
    "out",
    name="paymentdirection",
    create_type=False,
)
_JOURNAL_SOURCE_TYPE = postgresql.ENUM(
    "invoice",
    "bill",
    "payment",
    "adjustment",
    "opening",
    name="journalsourcetype",
    create_type=False,
)

_ACCOUNTING_TABLES = (
    "ledger_accounts",
    "financial_accounts",
    "accounting_contacts",
    "vendor_bills",
    "vendor_bill_items",
    "accounting_payments",
    "journal_entries",
    "journal_lines",
)

_CURRENCY_CHECK = "currency IN ('PKR','USD','GBP','SAR','AED')"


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


def _pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def _tenant_fk(table: str) -> sa.Column:
    return sa.Column(
        "tenant_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey(
            "tenants.id",
            name=f"fk_{table}_tenant_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )


def _user_fk(table: str) -> sa.Column:
    return sa.Column(
        "created_by",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey(
            "users.id",
            name=f"fk_{table}_created_by",
            ondelete="SET NULL",
        ),
        nullable=True,
    )


def upgrade() -> None:
    # --- Enums ---------------------------------------------------------------
    _LEDGER_ACCOUNT_TYPE.create(op.get_bind(), checkfirst=True)
    _FINANCIAL_ACCOUNT_KIND.create(op.get_bind(), checkfirst=True)
    _CONTACT_TYPE.create(op.get_bind(), checkfirst=True)
    _PAYMENT_DIRECTION.create(op.get_bind(), checkfirst=True)
    _JOURNAL_SOURCE_TYPE.create(op.get_bind(), checkfirst=True)

    # --- ledger_accounts -----------------------------------------------------
    op.create_table(
        "ledger_accounts",
        _pk(),
        _tenant_fk("ledger_accounts"),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "account_type",
            _LEDGER_ACCOUNT_TYPE,
            nullable=False,
        ),
        sa.Column(
            "account_subtype",
            sa.String(length=40),
            nullable=False,
            server_default=sa.text("'general'"),
        ),
        sa.Column("system_key", sa.String(length=40), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_ledger_accounts_tenant_code"),
        sa.UniqueConstraint(
            "tenant_id", "system_key", name="uq_ledger_accounts_tenant_system_key"
        ),
        sa.CheckConstraint(
            "length(btrim(code)) > 0", name="ck_ledger_accounts_code_not_blank"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_ledger_accounts_name_not_blank"
        ),
        sa.CheckConstraint(
            "length(btrim(account_subtype)) > 0",
            name="ck_ledger_accounts_subtype_not_blank",
        ),
    )
    # Chart listing ordered by type then code.
    op.create_index(
        "ix_ledger_accounts_tenant_type",
        "ledger_accounts",
        ["tenant_id", "account_type", "code"],
    )

    # --- financial_accounts --------------------------------------------------
    op.create_table(
        "financial_accounts",
        _pk(),
        _tenant_fk("financial_accounts"),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "kind",
            _FINANCIAL_ACCOUNT_KIND,
            nullable=False,
            server_default=sa.text("'bank'"),
        ),
        sa.Column("provider", sa.String(length=120), nullable=True),
        sa.Column("account_number", sa.String(length=60), nullable=True),
        sa.Column(
            "currency",
            sa.CHAR(length=3),
            nullable=False,
            server_default=sa.text("'PKR'"),
        ),
        sa.Column(
            "ledger_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "ledger_accounts.id",
                name="fk_financial_accounts_ledger_account_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "name", name="uq_financial_accounts_tenant_name"
        ),
        sa.UniqueConstraint(
            "ledger_account_id", name="uq_financial_accounts_ledger_account"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_financial_accounts_name_not_blank"
        ),
        sa.CheckConstraint(_CURRENCY_CHECK, name="ck_financial_accounts_currency_allowed"),
    )
    op.create_index(
        "ix_financial_accounts_tenant_active",
        "financial_accounts",
        ["tenant_id", "is_active", "name"],
    )

    # --- accounting_contacts -------------------------------------------------
    op.create_table(
        "accounting_contacts",
        _pk(),
        _tenant_fk("accounting_contacts"),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "contact_type",
            _CONTACT_TYPE,
            nullable=False,
            server_default=sa.text("'customer'"),
        ),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "name", name="uq_accounting_contacts_tenant_name"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_accounting_contacts_name_not_blank"
        ),
    )
    op.create_index(
        "ix_accounting_contacts_tenant_type",
        "accounting_contacts",
        ["tenant_id", "contact_type", "name"],
    )

    # --- vendor_bills --------------------------------------------------------
    op.create_table(
        "vendor_bills",
        _pk(),
        _tenant_fk("vendor_bills"),
        sa.Column(
            "vendor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "accounting_contacts.id",
                name="fk_vendor_bills_vendor_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("bill_number", sa.String(length=40), nullable=False),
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
        sa.Column("vendor_name", sa.String(length=200), nullable=False),
        sa.Column("vendor_email", sa.String(length=255), nullable=True),
        sa.Column("vendor_phone", sa.String(length=50), nullable=True),
        sa.Column("vendor_address", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "subtotal",
            sa.Numeric(12, 2),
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
        _user_fk("vendor_bills"),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "bill_number", name="uq_vendor_bills_tenant_number"
        ),
        sa.CheckConstraint(
            "length(btrim(bill_number)) > 0", name="ck_vendor_bills_number_not_blank"
        ),
        sa.CheckConstraint(
            "length(btrim(vendor_name)) > 0", name="ck_vendor_bills_vendor_name_not_blank"
        ),
        sa.CheckConstraint(_CURRENCY_CHECK, name="ck_vendor_bills_currency_allowed"),
        sa.CheckConstraint("subtotal >= 0", name="ck_vendor_bills_subtotal_non_negative"),
        sa.CheckConstraint(
            "tax_percent >= 0 AND tax_percent <= 100",
            name="ck_vendor_bills_tax_percent_range",
        ),
        sa.CheckConstraint("total >= 0", name="ck_vendor_bills_total_non_negative"),
        sa.CheckConstraint(
            "due_date IS NULL OR due_date >= issue_date",
            name="ck_vendor_bills_due_date_after_issue",
        ),
    )
    op.create_index(
        "ix_vendor_bills_tenant_created_at",
        "vendor_bills",
        ["tenant_id", "created_at", "id"],
    )
    op.create_index(
        "ix_vendor_bills_tenant_issue_date",
        "vendor_bills",
        ["tenant_id", "issue_date"],
    )
    op.create_index(
        "ix_vendor_bills_tenant_vendor", "vendor_bills", ["tenant_id", "vendor_id"]
    )

    # --- vendor_bill_items ---------------------------------------------------
    op.create_table(
        "vendor_bill_items",
        _pk(),
        _tenant_fk("vendor_bill_items"),
        sa.Column(
            "bill_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "vendor_bills.id",
                name="fk_vendor_bill_items_bill_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "catalog_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_vendor_bill_items_catalog_item_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "catalog_variant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_variants.id",
                name="fk_vendor_bill_items_catalog_variant_id",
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
            "unit_cost",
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
            name="ck_vendor_bill_items_description_not_blank",
        ),
        sa.CheckConstraint(
            "quantity > 0", name="ck_vendor_bill_items_quantity_positive"
        ),
        sa.CheckConstraint(
            "unit_cost >= 0", name="ck_vendor_bill_items_unit_cost_non_negative"
        ),
        sa.CheckConstraint("amount >= 0", name="ck_vendor_bill_items_amount_non_negative"),
        sa.CheckConstraint(
            "position >= 0", name="ck_vendor_bill_items_position_non_negative"
        ),
    )
    op.create_index(
        "ix_vendor_bill_items_tenant_bill_position",
        "vendor_bill_items",
        ["tenant_id", "bill_id", "position"],
    )

    # --- accounting_payments -------------------------------------------------
    op.create_table(
        "accounting_payments",
        _pk(),
        _tenant_fk("accounting_payments"),
        sa.Column("payment_number", sa.String(length=40), nullable=False),
        sa.Column("direction", _PAYMENT_DIRECTION, nullable=False),
        sa.Column(
            "financial_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "financial_accounts.id",
                name="fk_accounting_payments_financial_account_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "accounting_contacts.id",
                name="fk_accounting_payments_contact_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("party_name", sa.String(length=200), nullable=False),
        sa.Column(
            "invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "invoices.id",
                name="fk_accounting_payments_invoice_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "bill_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "vendor_bills.id",
                name="fk_accounting_payments_bill_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "category_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "ledger_accounts.id",
                name="fk_accounting_payments_category_account_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "payment_date",
            sa.Date(),
            nullable=False,
            server_default=sa.text("CURRENT_DATE"),
        ),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        _user_fk("accounting_payments"),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "payment_number", name="uq_accounting_payments_tenant_number"
        ),
        sa.CheckConstraint(
            "length(btrim(payment_number)) > 0",
            name="ck_accounting_payments_number_not_blank",
        ),
        sa.CheckConstraint(
            "length(btrim(party_name)) > 0",
            name="ck_accounting_payments_party_name_not_blank",
        ),
        sa.CheckConstraint("amount > 0", name="ck_accounting_payments_amount_positive"),
        sa.CheckConstraint(
            "NOT (invoice_id IS NOT NULL AND bill_id IS NOT NULL)",
            name="ck_accounting_payments_single_reference",
        ),
        sa.CheckConstraint(
            "(direction = 'in' AND bill_id IS NULL) OR (direction = 'out' AND invoice_id IS NULL)",
            name="ck_accounting_payments_direction_reference",
        ),
    )
    op.create_index(
        "ix_accounting_payments_tenant_date",
        "accounting_payments",
        ["tenant_id", "payment_date", "id"],
    )
    op.create_index(
        "ix_accounting_payments_tenant_financial_date",
        "accounting_payments",
        ["tenant_id", "financial_account_id", "payment_date"],
    )
    op.create_index(
        "ix_accounting_payments_tenant_invoice",
        "accounting_payments",
        ["tenant_id", "invoice_id"],
    )
    op.create_index(
        "ix_accounting_payments_tenant_bill",
        "accounting_payments",
        ["tenant_id", "bill_id"],
    )
    op.create_index(
        "ix_accounting_payments_tenant_contact",
        "accounting_payments",
        ["tenant_id", "contact_id"],
    )
    op.create_index(
        "ix_accounting_payments_tenant_direction_date",
        "accounting_payments",
        ["tenant_id", "direction", "payment_date"],
    )

    # --- journal_entries -----------------------------------------------------
    op.create_table(
        "journal_entries",
        _pk(),
        _tenant_fk("journal_entries"),
        sa.Column("entry_number", sa.String(length=40), nullable=False),
        sa.Column(
            "entry_date",
            sa.Date(),
            nullable=False,
            server_default=sa.text("CURRENT_DATE"),
        ),
        sa.Column("memo", sa.String(length=500), nullable=True),
        sa.Column(
            "source_type",
            _JOURNAL_SOURCE_TYPE,
            nullable=False,
            server_default=sa.text("'adjustment'"),
        ),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        _user_fk("journal_entries"),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "entry_number", name="uq_journal_entries_tenant_number"
        ),
        sa.CheckConstraint(
            "length(btrim(entry_number)) > 0",
            name="ck_journal_entries_number_not_blank",
        ),
    )
    op.create_index(
        "ix_journal_entries_tenant_date",
        "journal_entries",
        ["tenant_id", "entry_date", "id"],
    )
    op.create_index(
        "ix_journal_entries_tenant_source",
        "journal_entries",
        ["tenant_id", "source_type", "source_id"],
    )
    # One journal entry per source document (invoice / bill / payment).
    op.create_index(
        "uq_journal_entries_tenant_source",
        "journal_entries",
        ["tenant_id", "source_type", "source_id"],
        unique=True,
        postgresql_where=sa.text("source_id IS NOT NULL"),
    )

    # --- journal_lines -------------------------------------------------------
    op.create_table(
        "journal_lines",
        _pk(),
        _tenant_fk("journal_lines"),
        sa.Column(
            "entry_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "journal_entries.id",
                name="fk_journal_lines_entry_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "ledger_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "ledger_accounts.id",
                name="fk_journal_lines_ledger_account_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "contact_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "accounting_contacts.id",
                name="fk_journal_lines_contact_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column(
            "debit",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "credit",
            sa.Numeric(12, 2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        *_timestamps(),
        sa.CheckConstraint("debit >= 0", name="ck_journal_lines_debit_non_negative"),
        sa.CheckConstraint("credit >= 0", name="ck_journal_lines_credit_non_negative"),
        sa.CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="ck_journal_lines_single_sided",
        ),
    )
    op.create_index(
        "ix_journal_lines_tenant_entry",
        "journal_lines",
        ["tenant_id", "entry_id"],
    )
    op.create_index(
        "ix_journal_lines_tenant_account",
        "journal_lines",
        ["tenant_id", "ledger_account_id", "entry_id"],
    )
    op.create_index(
        "ix_journal_lines_tenant_contact",
        "journal_lines",
        ["tenant_id", "contact_id"],
    )

    # --- updated_at triggers -------------------------------------------------
    for table in _ACCOUNTING_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
            """
        )

    # --- Row level security --------------------------------------------------
    # Deny-by-default, mirroring 0001_baseline and 0003..0018: the API connects
    # as the table owner and scopes rows by tenant; anon and authenticated are
    # closed, and service_role gets an explicit (documented) policy.
    op.execute(
        """
        DO $$
        DECLARE
            tbl text;
        BEGIN
            FOREACH tbl IN ARRAY ARRAY[
                'ledger_accounts',
                'financial_accounts',
                'accounting_contacts',
                'vendor_bills',
                'vendor_bill_items',
                'accounting_payments',
                'journal_entries',
                'journal_lines'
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
    op.drop_table("journal_lines")
    op.drop_table("journal_entries")
    op.drop_table("accounting_payments")
    op.drop_table("vendor_bill_items")
    op.drop_table("vendor_bills")
    op.drop_table("accounting_contacts")
    op.drop_table("financial_accounts")
    op.drop_table("ledger_accounts")

    _JOURNAL_SOURCE_TYPE.drop(op.get_bind(), checkfirst=True)
    _PAYMENT_DIRECTION.drop(op.get_bind(), checkfirst=True)
    _CONTACT_TYPE.drop(op.get_bind(), checkfirst=True)
    _FINANCIAL_ACCOUNT_KIND.drop(op.get_bind(), checkfirst=True)
    _LEDGER_ACCOUNT_TYPE.drop(op.get_bind(), checkfirst=True)
