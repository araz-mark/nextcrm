"""ElevenLabs conversational AI inbox per tenant.

Adds the tables behind the ElevenLabs -> CRM integration:

* ``elevenlabs_workspaces`` — one row per tenant with encrypted API key and
  webhook signing secret, the unguessable webhook token used in the public
  webhook URL, an active flag and a settings JSONB blob.
* ``elevenlabs_channels`` — maps an ElevenLabs agent (and WhatsApp phone number
  id) to a CRM channel (``whatsapp`` / ``website``), optional lead source
  override and the per-channel bot reply switch.
* ``conversations`` — one row per ingested ElevenLabs conversation, attached
  to a lead, carrying contact details, summary, duration, audio object
  metadata and a metadata JSONB blob.
* ``conversation_messages`` — ordered transcript turns (text / voice / file).
* ``lead_channel_identities`` — stable external channel user id -> lead map
  used to attach repeat conversations to the same lead.
* ``webhook_events`` — inbound webhook idempotency/audit log keyed by
  ``(tenant_id, provider, event_type, external_event_id)``.

Deny-by-default RLS on every table (enable, revoke anon/authenticated, single
``service_role`` policy) and ``set_updated_at()`` triggers on every table,
matching ``0001_baseline``..``0009``.

Revision ID: 0010_elevenlabs_inbox
Revises: 0009_lead_assignment_owner
Create Date: 2026-12-24
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010_elevenlabs_inbox"
down_revision = "0009_lead_assignment_owner"
branch_labels = None
depends_on = None

# Bound to the columns below; ``create_type=False`` keeps create_table from
# emitting a second CREATE TYPE. The types are created/dropped explicitly.
_CONVERSATION_CHANNEL = postgresql.ENUM(
    "whatsapp", "website", name="conversationchannel", create_type=False
)
_CONVERSATION_STATUS = postgresql.ENUM(
    "open", "closed", name="conversationstatus", create_type=False
)
_MESSAGE_DIRECTION = postgresql.ENUM(
    "inbound", "outbound", name="messagedirection", create_type=False
)
_MESSAGE_SENDER = postgresql.ENUM(
    "contact", "agent", "system", name="messagesender", create_type=False
)
_MESSAGE_KIND = postgresql.ENUM(
    "text", "voice", "file", name="messagekind", create_type=False
)

_NEW_TABLES = (
    "elevenlabs_workspaces",
    "elevenlabs_channels",
    "conversations",
    "conversation_messages",
    "lead_channel_identities",
    "webhook_events",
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


def _pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    )


def upgrade() -> None:
    # --- Enums ---------------------------------------------------------------
    _CONVERSATION_CHANNEL.create(op.get_bind(), checkfirst=True)
    _CONVERSATION_STATUS.create(op.get_bind(), checkfirst=True)
    _MESSAGE_DIRECTION.create(op.get_bind(), checkfirst=True)
    _MESSAGE_SENDER.create(op.get_bind(), checkfirst=True)
    _MESSAGE_KIND.create(op.get_bind(), checkfirst=True)

    # --- elevenlabs_workspaces ----------------------------------------------
    op.create_table(
        "elevenlabs_workspaces",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_elevenlabs_workspaces_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("api_key_enc", sa.Text(), nullable=True),
        sa.Column("webhook_secret_enc", sa.Text(), nullable=True),
        sa.Column("webhook_token", sa.String(length=96), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("tenant_id", name="uq_elevenlabs_workspaces_tenant"),
        sa.UniqueConstraint(
            "webhook_token", name="uq_elevenlabs_workspaces_webhook_token"
        ),
        sa.CheckConstraint(
            "length(btrim(webhook_token)) > 0",
            name="ck_elevenlabs_workspaces_token_not_blank",
        ),
    )

    # --- elevenlabs_channels -------------------------------------------------
    op.create_table(
        "elevenlabs_channels",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_elevenlabs_channels_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("channel", _CONVERSATION_CHANNEL, nullable=False),
        sa.Column("agent_id", sa.String(length=120), nullable=False),
        sa.Column("phone_number_id", sa.String(length=120), nullable=True),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column(
            "lead_source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "lead_sources.id",
                name="fk_elevenlabs_channels_lead_source_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column(
            "bot_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "length(btrim(agent_id)) > 0",
            name="ck_elevenlabs_channels_agent_not_blank",
        ),
        sa.CheckConstraint(
            "channel <> 'whatsapp'::conversationchannel OR "
            "(phone_number_id IS NOT NULL AND length(btrim(phone_number_id)) > 0)",
            name="ck_elevenlabs_channels_whatsapp_phone_required",
        ),
    )
    op.create_index(
        "ix_elevenlabs_channels_tenant_channel",
        "elevenlabs_channels",
        ["tenant_id", "channel"],
    )
    op.create_index(
        "ix_elevenlabs_channels_tenant_source",
        "elevenlabs_channels",
        ["tenant_id", "lead_source_id"],
    )
    # Website channels have no phone number; COALESCE keeps one row per agent
    # while still allowing one row per WhatsApp number for the same agent.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_elevenlabs_channels_identity
        ON elevenlabs_channels (tenant_id, channel, agent_id, COALESCE(phone_number_id, ''))
        """
    )

    # --- conversations -------------------------------------------------------
    op.create_table(
        "conversations",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", name="fk_conversations_tenant_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id", name="fk_conversations_lead_id", ondelete="CASCADE"
            ),
            nullable=False,
        ),
        sa.Column("channel", _CONVERSATION_CHANNEL, nullable=False),
        sa.Column(
            "external_conversation_id", sa.String(length=255), nullable=False
        ),
        sa.Column("agent_id", sa.String(length=120), nullable=True),
        sa.Column("phone_number_id", sa.String(length=120), nullable=True),
        sa.Column("external_user_id", sa.String(length=255), nullable=True),
        sa.Column("contact_name", sa.String(length=200), nullable=True),
        sa.Column("contact_phone", sa.String(length=50), nullable=True),
        sa.Column("contact_email", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            _CONVERSATION_STATUS,
            nullable=False,
            server_default=sa.text("'closed'::conversationstatus"),
        ),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "message_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("audio_storage_path", sa.Text(), nullable=True),
        sa.Column("audio_mime_type", sa.String(length=120), nullable=True),
        sa.Column("audio_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column(
            "audio_status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'none'"),
        ),
        sa.Column("audio_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id",
            "external_conversation_id",
            name="uq_conversations_tenant_external",
        ),
        sa.CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_conversations_duration_non_negative",
        ),
        sa.CheckConstraint(
            "message_count >= 0", name="ck_conversations_message_count_non_negative"
        ),
        sa.CheckConstraint(
            "audio_status IN ('none', 'pending', 'ready', 'failed')",
            name="ck_conversations_audio_status_valid",
        ),
    )
    op.create_index(
        "ix_conversations_tenant_lead_ended",
        "conversations",
        ["tenant_id", "lead_id", "ended_at"],
    )
    op.create_index(
        "ix_conversations_tenant_channel_ended",
        "conversations",
        ["tenant_id", "channel", "ended_at"],
    )
    op.create_index(
        "ix_conversations_tenant_ended_id",
        "conversations",
        ["tenant_id", "ended_at", "id"],
    )

    # --- conversation_messages ----------------------------------------------
    op.create_table(
        "conversation_messages",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_conversation_messages_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "conversations.id",
                name="fk_conversation_messages_conversation_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("direction", _MESSAGE_DIRECTION, nullable=False),
        sa.Column("sender", _MESSAGE_SENDER, nullable=False),
        sa.Column(
            "kind",
            _MESSAGE_KIND,
            nullable=False,
            server_default=sa.text("'text'::messagekind"),
        ),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "sent_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("source_medium", sa.String(length=30), nullable=True),
        sa.Column(
            "attachment_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "conversation_id",
            "sequence",
            name="uq_conversation_messages_conversation_sequence",
        ),
        sa.CheckConstraint(
            "sequence >= 0", name="ck_conversation_messages_sequence_non_negative"
        ),
        sa.CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_conversation_messages_duration_non_negative",
        ),
    )
    op.create_index(
        "ix_conversation_messages_tenant_conversation_sequence",
        "conversation_messages",
        ["tenant_id", "conversation_id", "sequence"],
    )

    # --- lead_channel_identities --------------------------------------------
    op.create_table(
        "lead_channel_identities",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_lead_channel_identities_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id",
                name="fk_lead_channel_identities_lead_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column("channel", _CONVERSATION_CHANNEL, nullable=False),
        sa.Column("external_user_id", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id",
            "channel",
            "external_user_id",
            name="uq_lead_channel_identities_identity",
        ),
    )
    op.create_index(
        "ix_lead_channel_identities_tenant_lead",
        "lead_channel_identities",
        ["tenant_id", "lead_id"],
    )

    # --- webhook_events ------------------------------------------------------
    op.create_table(
        "webhook_events",
        _pk(),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                name="fk_webhook_events_tenant_id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "provider",
            sa.String(length=40),
            nullable=False,
            server_default=sa.text("'elevenlabs'"),
        ),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("external_event_id", sa.String(length=255), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'processing'"),
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "lead_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "leads.id", name="fk_webhook_events_lead_id", ondelete="SET NULL"
            ),
            nullable=True,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "conversations.id",
                name="fk_webhook_events_conversation_id",
                ondelete="SET NULL",
            ),
            nullable=True,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            "event_type",
            "external_event_id",
            name="uq_webhook_events_dedupe",
        ),
        sa.CheckConstraint(
            "status IN ('processing', 'processed', 'failed', 'ignored')",
            name="ck_webhook_events_status_valid",
        ),
        sa.CheckConstraint("attempts >= 1", name="ck_webhook_events_attempts_positive"),
    )
    op.create_index(
        "ix_webhook_events_tenant_received",
        "webhook_events",
        ["tenant_id", "received_at"],
    )

    # --- updated_at triggers -------------------------------------------------
    for table in _NEW_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER {table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION set_updated_at();
            """
        )

    # --- Row level security --------------------------------------------------
    op.execute(
        """
        DO $$
        DECLARE
            tbl text;
        BEGIN
            FOREACH tbl IN ARRAY ARRAY[
                'elevenlabs_workspaces',
                'elevenlabs_channels',
                'conversations',
                'conversation_messages',
                'lead_channel_identities',
                'webhook_events'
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
    op.drop_table("webhook_events")
    op.drop_table("lead_channel_identities")
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
    op.drop_table("elevenlabs_channels")
    op.drop_table("elevenlabs_workspaces")

    _MESSAGE_KIND.drop(op.get_bind(), checkfirst=True)
    _MESSAGE_SENDER.drop(op.get_bind(), checkfirst=True)
    _MESSAGE_DIRECTION.drop(op.get_bind(), checkfirst=True)
    _CONVERSATION_STATUS.drop(op.get_bind(), checkfirst=True)
    _CONVERSATION_CHANNEL.drop(op.get_bind(), checkfirst=True)
