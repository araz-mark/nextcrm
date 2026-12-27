"""WhatsApp auto-outreach for non-chat leads.

Extends ``elevenlabs_channels`` with the per-channel outreach configuration
(approved Meta template name/language plus an ordered parameter mapping) and
adds ``whatsapp_outreach`` — one attempt per lead, storing the ElevenLabs
conversation id returned by the outbound send so the reply webhook can mark
the outreach as replied.

Deny-by-default RLS and ``set_updated_at()`` trigger, matching earlier
migrations.

Revision ID: 0012_whatsapp_outreach
Revises: 0011_facebook_leads
Create Date: 2026-12-27
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0012_whatsapp_outreach"
down_revision = "0011_facebook_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- outreach configuration on channel mappings --------------------------
    op.add_column(
        "elevenlabs_channels",
        sa.Column(
            "outreach_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "elevenlabs_channels",
        sa.Column("outreach_template_name", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "elevenlabs_channels",
        sa.Column("outreach_template_language", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "elevenlabs_channels",
        sa.Column(
            "outreach_template_params",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_check_constraint(
        "ck_elevenlabs_channels_outreach_whatsapp_only",
        "elevenlabs_channels",
        "channel = 'whatsapp'::conversationchannel OR outreach_enabled = false",
    )
    op.create_check_constraint(
        "ck_elevenlabs_channels_outreach_template",
        "elevenlabs_channels",
        "outreach_enabled = false OR ("
        "outreach_template_name IS NOT NULL AND length(btrim(outreach_template_name)) > 0 AND "
        "outreach_template_language IS NOT NULL AND length(btrim(outreach_template_language)) > 0)",
    )

    # --- one outreach attempt per lead ---------------------------------------
    op.create_table(
        "whatsapp_outreach",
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
                name="fk_whatsapp_outreach_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id", name="fk_whatsapp_outreach_lead_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "channel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "elevenlabs_channels.id",
                name="fk_whatsapp_outreach_channel_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("template_name", sa.String(length=200), nullable=False),
        sa.Column("template_language", sa.String(length=20), nullable=False),
        sa.Column("whatsapp_user_id", sa.String(length=40), nullable=True),
        sa.Column("external_conversation_id", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replied_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("tenant_id", "lead_id", name="uq_whatsapp_outreach_lead"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'replied')",
            name="ck_whatsapp_outreach_status_valid",
        ),
    )
    op.create_index(
        "ix_whatsapp_outreach_tenant_status",
        "whatsapp_outreach",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_whatsapp_outreach_conversation",
        "whatsapp_outreach",
        ["external_conversation_id"],
    )

    op.execute(
        """
        CREATE TRIGGER whatsapp_outreach_set_updated_at
        BEFORE UPDATE ON whatsapp_outreach
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE whatsapp_outreach ENABLE ROW LEVEL SECURITY;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE whatsapp_outreach FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON TABLE whatsapp_outreach FROM authenticated;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE POLICY whatsapp_outreach_service_role_all ON whatsapp_outreach
                    FOR ALL TO service_role USING (true) WITH CHECK (true);
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("whatsapp_outreach")
    op.drop_constraint(
        "ck_elevenlabs_channels_outreach_template", "elevenlabs_channels", type_="check"
    )
    op.drop_constraint(
        "ck_elevenlabs_channels_outreach_whatsapp_only",
        "elevenlabs_channels",
        type_="check",
    )
    op.drop_column("elevenlabs_channels", "outreach_template_params")
    op.drop_column("elevenlabs_channels", "outreach_template_language")
    op.drop_column("elevenlabs_channels", "outreach_template_name")
    op.drop_column("elevenlabs_channels", "outreach_enabled")