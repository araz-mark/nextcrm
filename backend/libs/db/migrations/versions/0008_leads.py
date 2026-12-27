"""Leads and their full journey per tenant.

Adds the lead domain tables:

* ``leads`` — one row per lead with contact details (name, email, phone, city,
  address), tenant-scoped source/stage references, priority, follow-up time,
  initial notes, open/closed status, and ``won_at`` / ``closed_at`` stamps.
* ``lead_assignments`` — many-to-many between leads and the tenant's active
  users (a lead can be owned by several staff members).
* ``lead_tag_assignments`` — joins leads to ``lead_tags``.
* ``lead_catalog_items`` — links a lead to the tenant's products/services
  (``catalog_items``) and, optionally, one of their variants.
* ``lead_notes`` — internal notes written by staff.
* ``lead_documents`` — uploaded documents and invoices (Supabase Storage keys).
* ``lead_events`` — append-only journey log: creation, field changes,
  WhatsApp conversations, calls (with duration), status transitions, ...
* ``lead_attributions`` — UTM / click-id capture (fbclid, gclid, campaign and
  ad ids, ...) used to share conversions back with Google, Meta and ChatGPT.

Indexes are shaped around the reporting queries the CRM runs: leads created /
won / closed over a period, active leads per assignee, leads assigned to users
in a time window, source-wise volume and conversion ratio, stage funnel, and
follow-up scheduling.

Deny-by-default RLS on every table (enable, revoke anon/authenticated, single
``service_role`` policy) and ``set_updated_at()`` triggers on every table,
matching ``0001_baseline``..``0007``.

Nothing is seeded: tenants start empty.

Revision ID: 0008_leads
Revises: 0007_catalog_image_primary_scope
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_leads"
down_revision = "0007_catalog_image_primary_scope"
branch_labels = None
depends_on = None

# Bound to the columns below; ``create_type=False`` keeps create_table from
# emitting a second CREATE TYPE. The types are created/dropped explicitly.
_LEAD_PRIORITY = postgresql.ENUM(
    "low", "medium", "high", name="leadpriority", create_type=False
)
_LEAD_STATUS = postgresql.ENUM(
    "open", "closed", name="leadstatus", create_type=False
)
_LEAD_DOCUMENT_TYPE = postgresql.ENUM(
    "document",
    "invoice",
    "quotation",
    "contract",
    "receipt",
    "other",
    name="leaddocumenttype",
    create_type=False,
)
_LEAD_EVENT_SOURCE = postgresql.ENUM(
    "crm", "whatsapp", "api", "system", "import",
    name="leadeventsource",
    create_type=False,
)

_LEAD_TABLES = (
    "leads",
    "lead_assignments",
    "lead_tag_assignments",
    "lead_catalog_items",
    "lead_notes",
    "lead_documents",
    "lead_events",
    "lead_attributions",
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
    # --- Enums ---------------------------------------------------------------
    _LEAD_PRIORITY.create(op.get_bind(), checkfirst=True)
    _LEAD_STATUS.create(op.get_bind(), checkfirst=True)
    _LEAD_DOCUMENT_TYPE.create(op.get_bind(), checkfirst=True)
    _LEAD_EVENT_SOURCE.create(op.get_bind(), checkfirst=True)

    # --- leads ---------------------------------------------------------------
    op.create_table(
        "leads",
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
                name="fk_leads_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "lead_sources.id",
                name="fk_leads_source_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "stage_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "lead_stages.id",
                name="fk_leads_stage_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "priority",
            _LEAD_PRIORITY,
            nullable=False,
            server_default=sa.text("'medium'::leadpriority"),
        ),
        sa.Column("followup_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("initial_notes", sa.Text(), nullable=True),
        sa.Column(
            "active_status",
            _LEAD_STATUS,
            nullable=False,
            server_default=sa.text("'open'::leadstatus"),
        ),
        sa.Column("won_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_leads_created_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "length(btrim(name)) > 0", name="ck_leads_name_not_blank"
        ),
        # A closed timestamp belongs to a closed lead and vice versa.
        sa.CheckConstraint(
            "(active_status = 'closed'::leadstatus) = (closed_at IS NOT NULL)",
            name="ck_leads_closed_at_matches_status",
        ),
    )

    # Default newest-first tenant listing and "leads created in period".
    op.create_index(
        "ix_leads_tenant_created_at_id",
        "leads",
        ["tenant_id", "created_at", "id"],
    )
    # Active-leads listing and "active leads per user" reports.
    op.create_index(
        "ix_leads_tenant_active_status_created_at",
        "leads",
        ["tenant_id", "active_status", "created_at", "id"],
    )
    # Stage funnel counts in a period.
    op.create_index(
        "ix_leads_tenant_stage_created_at",
        "leads",
        ["tenant_id", "stage_id", "created_at"],
    )
    # Source-wise volume and conversion ratio in a period.
    op.create_index(
        "ix_leads_tenant_source_created_at",
        "leads",
        ["tenant_id", "source_id", "created_at"],
    )
    # Priority filter on the tenant listing.
    op.create_index(
        "ix_leads_tenant_priority_created_at",
        "leads",
        ["tenant_id", "priority", "created_at"],
    )
    # "Leads won in period" and "leads closed in period" reports.
    op.create_index(
        "ix_leads_tenant_won_at",
        "leads",
        ["tenant_id", "won_at"],
        postgresql_where=sa.text("won_at IS NOT NULL"),
    )
    op.create_index(
        "ix_leads_tenant_closed_at",
        "leads",
        ["tenant_id", "closed_at"],
        postgresql_where=sa.text("closed_at IS NOT NULL"),
    )
    # Follow-up agenda: due / upcoming follow-ups per tenant.
    op.create_index(
        "ix_leads_tenant_followup_at",
        "leads",
        ["tenant_id", "followup_at"],
        postgresql_where=sa.text("followup_at IS NOT NULL"),
    )

    # Name / email / phone search sends ``ILIKE '%term%'``; no b-tree serves a
    # leading wildcard, so each column gets a trigram GIN index. ``pg_trgm``
    # was installed by ``0001_baseline``; its schema is read back instead of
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
                RAISE EXCEPTION 'pg_trgm extension is required for lead search indexes';
            END IF;

            EXECUTE format(
                'CREATE INDEX ix_leads_name_trgm ON leads '
                'USING gin (name %I.gin_trgm_ops)',
                trgm_schema
            );
            EXECUTE format(
                'CREATE INDEX ix_leads_email_trgm ON leads '
                'USING gin (email %I.gin_trgm_ops)',
                trgm_schema
            );
            EXECUTE format(
                'CREATE INDEX ix_leads_phone_trgm ON leads '
                'USING gin (phone %I.gin_trgm_ops)',
                trgm_schema
            );
        END
        $$;
        """
    )

    # --- lead_assignments ----------------------------------------------------
    # A lead may be assigned to several active users of its tenant.
    op.create_table(
        "lead_assignments",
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
                name="fk_lead_assignments_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_assignments_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_lead_assignments_user_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "lead_id", "user_id", name="uq_lead_assignments_lead_user"
        ),
    )
    # Assignees of one lead, and leads owned by one user over time.
    op.create_index(
        "ix_lead_assignments_tenant_lead",
        "lead_assignments",
        ["tenant_id", "lead_id", "user_id"],
    )
    op.create_index(
        "ix_lead_assignments_tenant_user_assigned_at",
        "lead_assignments",
        ["tenant_id", "user_id", "assigned_at"],
    )

    # --- lead_tag_assignments ------------------------------------------------
    op.create_table(
        "lead_tag_assignments",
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
                name="fk_lead_tag_assignments_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_tag_assignments_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "lead_tags.id",
                name="fk_lead_tag_assignments_tag_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "lead_id", "tag_id", name="uq_lead_tag_assignments_lead_tag"
        ),
    )
    op.create_index(
        "ix_lead_tag_assignments_tenant_lead",
        "lead_tag_assignments",
        ["tenant_id", "lead_id"],
    )
    op.create_index(
        "ix_lead_tag_assignments_tenant_tag",
        "lead_tag_assignments",
        ["tenant_id", "tag_id"],
    )

    # --- lead_catalog_items --------------------------------------------------
    # Products/services attached to a lead; ``variant_id`` narrows the link to
    # one SKU variant when the item has variants.
    op.create_table(
        "lead_catalog_items",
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
                name="fk_lead_catalog_items_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_catalog_items_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_items.id",
                name="fk_lead_catalog_items_item_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "variant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "catalog_variants.id",
                name="fk_lead_catalog_items_variant_id",
                ondelete="CASCADE",
            ),
            nullable=True,
        ),
        *_timestamps(),
    )
    # One link per (lead, item) without a variant, and per (lead, item, variant)
    # when a variant is chosen.
    op.create_index(
        "uq_lead_catalog_items_lead_item",
        "lead_catalog_items",
        ["lead_id", "item_id"],
        unique=True,
        postgresql_where=sa.text("variant_id IS NULL"),
    )
    op.create_index(
        "uq_lead_catalog_items_lead_variant",
        "lead_catalog_items",
        ["lead_id", "item_id", "variant_id"],
        unique=True,
        postgresql_where=sa.text("variant_id IS NOT NULL"),
    )
    op.create_index(
        "ix_lead_catalog_items_tenant_lead",
        "lead_catalog_items",
        ["tenant_id", "lead_id"],
    )
    # Which leads asked about a product/service.
    op.create_index(
        "ix_lead_catalog_items_tenant_item",
        "lead_catalog_items",
        ["tenant_id", "item_id"],
    )

    # --- lead_notes ----------------------------------------------------------
    op.create_table(
        "lead_notes",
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
                name="fk_lead_notes_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_notes_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_lead_notes_created_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_lead_notes_updated_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "length(btrim(body)) > 0", name="ck_lead_notes_body_not_blank"
        ),
    )
    # Newest-first notes timeline for one lead.
    op.create_index(
        "ix_lead_notes_tenant_lead_created",
        "lead_notes",
        ["tenant_id", "lead_id", "created_at", "id"],
    )

    # --- lead_documents ------------------------------------------------------
    # Metadata for files kept in Supabase Storage (documents, invoices, ...).
    op.create_table(
        "lead_documents",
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
                name="fk_lead_documents_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_documents_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "document_type",
            _LEAD_DOCUMENT_TYPE,
            nullable=False,
            server_default=sa.text("'document'::leaddocumenttype"),
        ),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column(
            "uploaded_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_lead_documents_uploaded_by",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id", "storage_path", name="uq_lead_documents_tenant_storage_path"
        ),
        sa.CheckConstraint(
            "length(btrim(file_name)) > 0",
            name="ck_lead_documents_file_name_not_blank",
        ),
        sa.CheckConstraint(
            "length(btrim(storage_path)) > 0",
            name="ck_lead_documents_storage_path_not_blank",
        ),
        sa.CheckConstraint(
            "size_bytes IS NULL OR size_bytes > 0",
            name="ck_lead_documents_size_positive",
        ),
    )
    # Newest-first documents timeline for one lead.
    op.create_index(
        "ix_lead_documents_tenant_lead_created",
        "lead_documents",
        ["tenant_id", "lead_id", "created_at", "id"],
    )
    op.create_index(
        "ix_lead_documents_tenant_type",
        "lead_documents",
        ["tenant_id", "document_type"],
    )

    # --- lead_events ---------------------------------------------------------
    # Append-only journey log: who did what, to which field, and when. Provider
    # callbacks (WhatsApp conversations/messages, WhatsApp Calling API calls)
    # land here too; ``external_id`` correlates to the provider object and
    # ``duration_seconds`` records call length. The changed-values detail lives
    # in ``payload`` as structured JSON (e.g. {"changes": [{"field", "from", "to"}]}).
    op.create_table(
        "lead_events",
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
                name="fk_lead_events_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_events_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        # Free-form taxonomy (lead.created, lead.updated, stage.changed,
        # whatsapp.conversation_started, call.completed, ...) so new event
        # kinds do not require an enum migration.
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column(
            "event_source",
            _LEAD_EVENT_SOURCE,
            nullable=False,
            server_default=sa.text("'crm'::leadeventsource"),
        ),
        sa.Column(
            "actor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                name="fk_lead_events_actor_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        # When the event happened (provider timestamp or now); ``created_at``
        # is when the row was stored.
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "length(btrim(event_type)) > 0",
            name="ck_lead_events_event_type_not_blank",
        ),
        sa.CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_lead_events_duration_non_negative",
        ),
    )
    # Full journey timeline for one lead, newest first.
    op.create_index(
        "ix_lead_events_tenant_lead_occurred",
        "lead_events",
        ["tenant_id", "lead_id", "occurred_at", "id"],
    )
    # Event-volume / activity reports by event type over time.
    op.create_index(
        "ix_lead_events_tenant_type_occurred",
        "lead_events",
        ["tenant_id", "event_type", "occurred_at"],
    )
    op.create_index(
        "ix_lead_events_tenant_source_occurred",
        "lead_events",
        ["tenant_id", "event_source", "occurred_at"],
    )
    # Per-user activity reports.
    op.create_index(
        "ix_lead_events_tenant_actor_occurred",
        "lead_events",
        ["tenant_id", "actor_id", "occurred_at"],
        postgresql_where=sa.text("actor_id IS NOT NULL"),
    )
    # Webhook correlation / duplicate delivery lookups (WhatsApp message, call
    # or conversation ids).
    op.create_index(
        "ix_lead_events_tenant_external",
        "lead_events",
        ["tenant_id", "external_id"],
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    # --- lead_attributions ---------------------------------------------------
    # One attribution snapshot per lead: UTM parameters, ad-platform click ids
    # and campaign/ad ids needed for offline conversion uploads back to Google
    # (gclid/gbraid/wbraid), Meta (fbclid), TikTok, Microsoft, LinkedIn and
    # ChatGPT/OpenAI referrals (utm_source + ``extra_params`` for any provider
    # specific ids).
    op.create_table(
        "lead_attributions",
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
                name="fk_lead_attributions_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_attributions_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("landing_page_url", sa.Text(), nullable=True),
        sa.Column("referrer_url", sa.Text(), nullable=True),
        # Standard UTM parameters.
        sa.Column("utm_source", sa.String(length=255), nullable=True),
        sa.Column("utm_medium", sa.String(length=255), nullable=True),
        sa.Column("utm_campaign", sa.String(length=255), nullable=True),
        sa.Column("utm_term", sa.String(length=255), nullable=True),
        sa.Column("utm_content", sa.String(length=255), nullable=True),
        sa.Column("utm_id", sa.String(length=255), nullable=True),
        # Click ids used by ad platforms for offline conversions.
        sa.Column("gclid", sa.String(length=255), nullable=True),
        sa.Column("gbraid", sa.String(length=255), nullable=True),
        sa.Column("wbraid", sa.String(length=255), nullable=True),
        sa.Column("fbclid", sa.String(length=255), nullable=True),
        sa.Column("msclkid", sa.String(length=255), nullable=True),
        sa.Column("ttclid", sa.String(length=255), nullable=True),
        sa.Column("li_fat_id", sa.String(length=255), nullable=True),
        # Campaign / adset / ad identifiers (Meta, Google, TikTok, ...).
        sa.Column("campaign_id", sa.String(length=255), nullable=True),
        sa.Column("adset_id", sa.String(length=255), nullable=True),
        sa.Column("ad_id", sa.String(length=255), nullable=True),
        # Anything provider-specific (ChatGPT/OpenAI ids, custom params, ...).
        sa.Column(
            "extra_params",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        *_timestamps(),
        sa.UniqueConstraint("lead_id", name="uq_lead_attributions_lead_id"),
    )
    # Campaign / source reporting.
    op.create_index(
        "ix_lead_attributions_tenant_source_campaign",
        "lead_attributions",
        ["tenant_id", "utm_source", "utm_campaign"],
    )
    # Attribution captured in a period.
    op.create_index(
        "ix_lead_attributions_tenant_captured_at",
        "lead_attributions",
        ["tenant_id", "captured_at"],
    )
    # Offline conversion lookups by click id (Google, Meta).
    op.create_index(
        "ix_lead_attributions_tenant_gclid",
        "lead_attributions",
        ["tenant_id", "gclid"],
        postgresql_where=sa.text("gclid IS NOT NULL"),
    )
    op.create_index(
        "ix_lead_attributions_tenant_fbclid",
        "lead_attributions",
        ["tenant_id", "fbclid"],
        postgresql_where=sa.text("fbclid IS NOT NULL"),
    )
    op.create_index(
        "ix_lead_attributions_extra_params_gin",
        "lead_attributions",
        ["extra_params"],
        postgresql_using="gin",
        postgresql_ops={"extra_params": "jsonb_path_ops"},
    )

    # --- updated_at triggers -------------------------------------------------
    for table in _LEAD_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
            """
        )

    # --- Row level security --------------------------------------------------
    # Deny-by-default, mirroring 0001_baseline and 0003..0007: the API connects
    # as the table owner and scopes rows by tenant; anon and authenticated are
    # closed, and service_role gets an explicit (documented) policy.
    op.execute(
        """
        DO $$
        DECLARE
            tbl text;
        BEGIN
            FOREACH tbl IN ARRAY ARRAY[
                'leads',
                'lead_assignments',
                'lead_tag_assignments',
                'lead_catalog_items',
                'lead_notes',
                'lead_documents',
                'lead_events',
                'lead_attributions'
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
    op.drop_table("lead_attributions")
    op.drop_table("lead_events")
    op.drop_table("lead_documents")
    op.drop_table("lead_notes")
    op.drop_table("lead_catalog_items")
    op.drop_table("lead_tag_assignments")
    op.drop_table("lead_assignments")
    op.drop_table("leads")

    _LEAD_EVENT_SOURCE.drop(op.get_bind(), checkfirst=True)
    _LEAD_DOCUMENT_TYPE.drop(op.get_bind(), checkfirst=True)
    _LEAD_STATUS.drop(op.get_bind(), checkfirst=True)
    _LEAD_PRIORITY.drop(op.get_bind(), checkfirst=True)
