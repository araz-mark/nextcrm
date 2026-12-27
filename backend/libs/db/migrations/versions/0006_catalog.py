"""Products and services catalog per tenant.

Implements the schema specified in ``docs/catalog-products-services.md``
(decision record for the Products/Services feature):

* ``tenants.default_currency`` — char(3), default ``PKR``; allowed set
  PKR/USD/GBP/SAR/AED. New catalog items inherit the tenant currency.
* ``catalog_categories`` — tenant-scoped self-referencing tree (product
  categories, service groups, restaurant menus).
* ``catalog_items`` — one unified row per product or service (``item_type``),
  with industry-specific specs in ``attributes jsonb`` and a generated
  ``search_tsv`` tsvector for keyword/bot search.
* ``catalog_item_options`` — variant option definitions (Size, Color, ...).
* ``catalog_variants`` — SKU rows: prices, compare-at price, cost, stock,
  barcode, ``option_values``. Prices live ONLY here; the item has none.
* ``catalog_item_images`` — item-level and variant-level images (Supabase
  Storage keys + resolved URL).
* ``catalog_modifier_groups`` / ``catalog_modifier_options`` — non-stock
  configuration and price add-ons (restaurant toppings, service add-ons).

Deny-by-default RLS on every table (enable, revoke anon/authenticated, single
``service_role`` policy) and ``set_updated_at()`` triggers on every table,
matching ``0001_baseline``..``0005_lead_tags``.

Nothing is seeded. ``catalog_rag_chunks`` is reserved for ``0007_catalog_rag``
once the chatbot embedding pipeline exists.

Revision ID: 0006_catalog
Revises: 0005_lead_tags
Create Date: 2026-12-23
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_catalog"
down_revision = "0005_lead_tags"
branch_labels = None
depends_on = None

# Bound to the columns below; ``create_type=False`` keeps create_table from
# emitting a second CREATE TYPE. The types are created/dropped explicitly.
_ITEM_TYPE = postgresql.ENUM(
    "product", "service", name="catalogitemtype", create_type=False
)
_ITEM_STATUS = postgresql.ENUM(
    "draft", "active", "archived", name="catalogitemstatus", create_type=False
)
_LOCATION_TYPE = postgresql.ENUM(
    "on_site", "remote", "customer_location",
    name="servicelocationtype",
    create_type=False,
)
_MODIFIER_SELECTION = postgresql.ENUM(
    "single", "multiple", name="modifierseltype", create_type=False
)

_CURRENCY_CHECK = "currency IN ('PKR','USD','GBP','SAR','AED')"

# Generated full-text document for catalog search (name + short description +
# description + tags). ``to_tsvector(regconfig, text)``, ``setweight`` and
# ``coalesce`` are immutable; ``array_to_string`` is STABLE on Postgres and
# therefore not allowed in a generated column, so tags go through the small
# IMMUTABLE wrapper ``catalog_tags_text(text[])`` created in upgrade().
_SEARCH_TSV_EXPR = (
    "setweight(to_tsvector('english'::regconfig, coalesce(name, '')), 'A') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(short_description, '')), 'B') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(description, '')), 'C') || "
    "setweight(to_tsvector('english'::regconfig, coalesce(catalog_tags_text(tags), '')), 'B')"
)

_CATALOG_TABLES = (
    "catalog_categories",
    "catalog_items",
    "catalog_item_options",
    "catalog_variants",
    "catalog_item_images",
    "catalog_modifier_groups",
    "catalog_modifier_options",
)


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
    # Deterministic text[] -> text conversion marked IMMUTABLE so it can be
    # used inside the catalog_items.search_tsv generated column (the built-in
    # ``array_to_string`` is STABLE and Postgres rejects it there).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION catalog_tags_text(tags text[]) RETURNS text
        LANGUAGE sql
        IMMUTABLE
        PARALLEL SAFE
        SET search_path = ''
        AS $$ SELECT pg_catalog.array_to_string(tags, ' ') $$;
        """
    )

    # --- Enums ---------------------------------------------------------------
    _ITEM_TYPE.create(op.get_bind(), checkfirst=True)
    _ITEM_STATUS.create(op.get_bind(), checkfirst=True)
    _LOCATION_TYPE.create(op.get_bind(), checkfirst=True)
    _MODIFIER_SELECTION.create(op.get_bind(), checkfirst=True)

    # --- Tenant default currency --------------------------------------------
    op.add_column(
        "tenants",
        sa.Column(
            "default_currency",
            sa.CHAR(length=3),
            nullable=False,
            server_default=sa.text("'PKR'"),
        ),
    )
    op.create_check_constraint(
        "ck_tenants_default_currency_allowed",
        "tenants",
        "default_currency IN ('PKR','USD','GBP','SAR','AED')",
    )

    # --- catalog_categories --------------------------------------------------
    op.create_table(
        "catalog_categories",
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
                name="fk_catalog_categories_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        # Self-referencing tree; deleting a parent detaches its children
        # (the service refuses to delete a category that still has children).
        sa.Column(
            "parent_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_categories.id",
                name="fk_catalog_categories_parent_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "slug", name="uq_catalog_categories_tenant_slug"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_categories_name_not_blank"
        ),
    )
    op.create_index(
        "ix_catalog_categories_tenant_parent_position",
        "catalog_categories",
        ["tenant_id", "parent_id", "position"],
    )

    # --- catalog_items -------------------------------------------------------
    op.create_table(
        "catalog_items",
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
                "tenants.id", name="fk_catalog_items_tenant_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_categories.id",
                name="fk_catalog_items_category_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("item_type", _ITEM_TYPE, nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=220), nullable=False),
        sa.Column("short_description", sa.String(length=500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("brand", sa.String(length=150), nullable=True),
        sa.Column(
            "status",
            _ITEM_STATUS,
            nullable=False,
            server_default=sa.text("'draft'::catalogitemstatus"),
        ),
        sa.Column(
            "currency",
            sa.CHAR(length=3),
            nullable=False,
            server_default=sa.text("'PKR'"),
        ),
        sa.Column(
            "taxable", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("tax_rate", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column(
            "track_inventory",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "requires_shipping",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "is_digital", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_bookable", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("buffer_minutes", sa.Integer(), nullable=True),
        sa.Column("location_type", _LOCATION_TYPE, nullable=True),
        sa.Column(
            "deposit_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("deposit_amount", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("cancellation_policy", sa.Text(), nullable=True),
        sa.Column(
            "is_featured", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "tags",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "attributes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed(_SEARCH_TSV_EXPR, persisted=True),
            nullable=True,
        ),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_catalog_items_tenant_slug"),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_catalog_items_name_not_blank"
        ),
        sa.CheckConstraint(
            "currency IN ('PKR','USD','GBP','SAR','AED')",
            name="ck_catalog_items_currency_allowed",
        ),
        sa.CheckConstraint(
            "item_type = 'product'::catalogitemtype OR requires_shipping = false",
            name="ck_catalog_items_service_not_shippable",
        ),
        sa.CheckConstraint(
            "tax_rate IS NULL OR (tax_rate >= 0 AND tax_rate <= 1)",
            name="ck_catalog_items_tax_rate_range",
        ),
        sa.CheckConstraint(
            "deposit_amount IS NULL OR deposit_amount >= 0",
            name="ck_catalog_items_deposit_non_negative",
        ),
    )

    # Tenant list/filter/paging: type, status, newest first (backward scan).
    op.create_index(
        "ix_catalog_items_tenant_type_status_created",
        "catalog_items",
        ["tenant_id", "item_type", "status", "created_at", "id"],
    )
    # Items per category.
    op.create_index(
        "ix_catalog_items_tenant_category",
        "catalog_items",
        ["tenant_id", "category_id"],
    )
    # Keyword/tag/attribute filters (GIN).
    op.create_index(
        "ix_catalog_items_tags_gin",
        "catalog_items",
        ["tags"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_catalog_items_attributes_gin",
        "catalog_items",
        ["attributes"],
        postgresql_using="gin",
        postgresql_ops={"attributes": "jsonb_path_ops"},
    )
    op.create_index(
        "ix_catalog_items_search_tsv_gin",
        "catalog_items",
        ["search_tsv"],
        postgresql_using="gin",
    )

    # Name search sends ``name ILIKE '%term%'``; no b-tree serves a leading
    # wildcard, so the column gets a trigram GIN index. ``pg_trgm`` was
    # installed by ``0001_baseline``; its schema is read back instead of
    # assumed (Supabase installs into ``extensions``).
    op.execute(
        """
        DO $$
        DECLARE
            trgm_schema text;
        BEGIN
            SELECT n.nspname INTO trgm_schema
            FROM pg_extension e
            JOIN pg_namespace n ON n.oid = e.extnamespace
            WHERE e.extname = 'pg_trgm';

            IF trgm_schema IS NULL THEN
                RAISE EXCEPTION 'pg_trgm extension is required for catalog search indexes';
            END IF;

            EXECUTE format(
                'CREATE INDEX ix_catalog_items_name_trgm ON catalog_items '
                'USING gin (name %I.gin_trgm_ops)',
                trgm_schema
            );
        END
        $$;
        """
    )

    # --- catalog_item_options -----------------------------------------------
    op.create_table(
        "catalog_item_options",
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
                name="fk_catalog_item_options_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_catalog_item_options_item_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        *_timestamps(),
        sa.UniqueConstraint("item_id", "name", name="uq_catalog_item_options_item_name"),
        sa.CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_catalog_item_options_name_not_blank",
        ),
    )

    # --- catalog_variants ----------------------------------------------------
    op.create_table(
        "catalog_variants",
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
                "tenants.id", name="fk_catalog_variants_tenant_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_catalog_variants_item_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "option_values",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("sku", sa.String(length=100), nullable=True),
        sa.Column("barcode", sa.String(length=64), nullable=True),
        sa.Column("price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("compare_at_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("cost_price", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("stock_quantity", sa.Integer(), nullable=True),
        sa.Column("weight_grams", sa.Integer(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "attributes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        *_timestamps(),
        sa.UniqueConstraint("item_id", "title", name="uq_catalog_variants_item_title"),
        sa.CheckConstraint(
            "price IS NULL OR price >= 0",
            name="ck_catalog_variants_price_non_negative",
        ),
        sa.CheckConstraint(
            "stock_quantity IS NULL OR stock_quantity >= 0",
            name="ck_catalog_variants_stock_non_negative",
        ),
        sa.CheckConstraint(
            "compare_at_price IS NULL OR price IS NULL OR compare_at_price >= price",
            name="ck_catalog_variants_compare_at_ge_price",
        ),
    )
    # SKU is unique per tenant only when present (nulls are "no SKU").
    op.create_index(
        "uq_catalog_variants_tenant_sku",
        "catalog_variants",
        ["tenant_id", "sku"],
        unique=True,
        postgresql_where=sa.text("sku IS NOT NULL"),
    )
    # Exactly one default variant per item.
    op.create_index(
        "uq_catalog_variants_one_default",
        "catalog_variants",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.create_index(
        "ix_catalog_variants_tenant_item_position",
        "catalog_variants",
        ["tenant_id", "item_id", "position"],
    )
    op.create_index(
        "ix_catalog_variants_option_values_gin",
        "catalog_variants",
        ["option_values"],
        postgresql_using="gin",
        postgresql_ops={"option_values": "jsonb_path_ops"},
    )

    # --- catalog_item_images -------------------------------------------------
    op.create_table(
        "catalog_item_images",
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
                name="fk_catalog_item_images_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_catalog_item_images_item_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "variant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_variants.id",
                name="fk_catalog_item_images_variant_id",
                ondelete="CASCADE",
            ),
            nullable=True,
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=True),
        sa.Column("alt_text", sa.String(length=255), nullable=True),
        sa.Column("mime_type", sa.String(length=80), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("checksum_sha256", sa.CHAR(length=64), nullable=True),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        *_timestamps(),
    )
    # One primary image per item, and per variant when the image is
    # variant-scoped.
    op.create_index(
        "uq_catalog_item_images_one_primary",
        "catalog_item_images",
        ["item_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )
    op.create_index(
        "uq_catalog_item_images_one_primary_per_variant",
        "catalog_item_images",
        ["variant_id"],
        unique=True,
        postgresql_where=sa.text("is_primary AND variant_id IS NOT NULL"),
    )
    op.create_index(
        "ix_catalog_item_images_tenant_item_position",
        "catalog_item_images",
        ["tenant_id", "item_id", "position"],
    )

    # --- catalog_modifier_groups ----------------------------------------------
    op.create_table(
        "catalog_modifier_groups",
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
                name="fk_catalog_modifier_groups_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_catalog_modifier_groups_item_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "selection_type",
            _MODIFIER_SELECTION,
            nullable=False,
            server_default=sa.text("'single'::modifierseltype"),
        ),
        sa.Column(
            "is_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "min_select",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("max_select", sa.SmallInteger(), nullable=True),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "item_id", "name", name="uq_catalog_modifier_groups_item_name"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_catalog_modifier_groups_name_not_blank",
        ),
        sa.CheckConstraint(
            "min_select >= 0", name="ck_catalog_modifier_groups_min_non_negative"
        ),
        sa.CheckConstraint(
            "max_select IS NULL OR max_select >= min_select",
            name="ck_catalog_modifier_groups_max_ge_min",
        ),
        sa.CheckConstraint(
            "selection_type = 'multiple'::modifierseltype "
            "OR max_select IS NULL OR max_select <= 1",
            name="ck_catalog_modifier_groups_single_max_one",
        ),
    )

    # --- catalog_modifier_options ---------------------------------------------
    op.create_table(
        "catalog_modifier_options",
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
                name="fk_catalog_modifier_options_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "group_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_modifier_groups.id",
                name="fk_catalog_modifier_options_group_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "price_delta",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "position", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "group_id", "name", name="uq_catalog_modifier_options_group_name"
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0",
            name="ck_catalog_modifier_options_name_not_blank",
        ),
    )

    # --- updated_at triggers ---------------------------------------------------
    for table in _CATALOG_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
            """
        )

    # --- Row level security -----------------------------------------------------
    # Deny-by-default, mirroring 0001_baseline and 0003..0005: the API connects
    # as the table owner and scopes rows by tenant; anon and authenticated are
    # closed, and service_role gets an explicit (documented) policy.
    op.execute(
        """
        DO $$
        DECLARE
            tbl text;
        BEGIN
            FOREACH tbl IN ARRAY ARRAY[
                'catalog_categories',
                'catalog_items',
                'catalog_item_options',
                'catalog_variants',
                'catalog_item_images',
                'catalog_modifier_groups',
                'catalog_modifier_options'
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
    op.drop_table("catalog_modifier_options")
    op.drop_table("catalog_modifier_groups")
    op.drop_table("catalog_item_images")
    op.drop_table("catalog_variants")
    op.drop_table("catalog_item_options")
    op.drop_table("catalog_items")
    op.drop_table("catalog_categories")

    op.drop_constraint("ck_tenants_default_currency_allowed", "tenants", type_="check")
    op.drop_column("tenants", "default_currency")

    op.execute("DROP FUNCTION IF EXISTS catalog_tags_text(text[])")

    _MODIFIER_SELECTION.drop(op.get_bind(), checkfirst=True)
    _LOCATION_TYPE.drop(op.get_bind(), checkfirst=True)
    _ITEM_STATUS.drop(op.get_bind(), checkfirst=True)
    _ITEM_TYPE.drop(op.get_bind(), checkfirst=True)
