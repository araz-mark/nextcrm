"""Integration configuration models (ElevenLabs workspaces, channels, webhooks).

Mirrors ``0010_elevenlabs_inbox``. A tenant owns at most one
``elevenlabs_workspaces`` row (encrypted credentials + webhook token), any
number of channel mappings, and the idempotency log for inbound webhooks.
Encrypted columns (``*_enc``) are never exposed by serializers.
"""

from typing import Any, Dict, Mapping

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from backend.libs.contracts.models.base import BaseModel
from backend.libs.contracts.models.conversation import ConversationChannel

WORKSPACE_COLUMNS = (
    "id, tenant_id, api_key_enc, webhook_secret_enc, webhook_token, is_active, "
    "settings, last_verified_at, created_at, updated_at"
)

CHANNEL_COLUMNS = (
    "c.id, c.tenant_id, c.channel, c.agent_id, c.phone_number_id, c.label, "
    "c.lead_source_id, s.name AS lead_source_name, s.slug AS lead_source_slug, "
    "c.bot_enabled, c.is_active, c.outreach_enabled, c.outreach_template_name, "
    "c.outreach_template_language, c.outreach_template_params, c.outreach_source_ids, "
    "c.created_at, c.updated_at"
)

WEBHOOK_EVENT_COLUMNS = (
    "id, tenant_id, provider, event_type, external_event_id, status, attempts, "
    "lead_id, conversation_id, error_message, received_at, processed_at, "
    "created_at, updated_at"
)

FACEBOOK_WORKSPACE_COLUMNS = (
    "id, tenant_id, page_access_token_enc, webhook_token, is_active, settings, "
    "last_verified_at, created_at, updated_at"
)


def serialize_channel(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map an ``elevenlabs_channels`` row (joined with its source) to the API shape."""
    channel = row["channel"]
    if hasattr(channel, "value"):
        channel = channel.value
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "channel": channel,
        "agent_id": row["agent_id"],
        "phone_number_id": row["phone_number_id"],
        "label": row["label"],
        "lead_source_id": str(row["lead_source_id"]) if row["lead_source_id"] else None,
        "lead_source_name": row.get("lead_source_name") if hasattr(row, "get") else None,
        "lead_source_slug": row.get("lead_source_slug") if hasattr(row, "get") else None,
        "bot_enabled": bool(row["bot_enabled"]),
        "is_active": bool(row["is_active"]),
        "outreach_enabled": bool(row.get("outreach_enabled")),
        "outreach_template_name": row.get("outreach_template_name"),
        "outreach_template_language": row.get("outreach_template_language"),
        "outreach_template_params": row.get("outreach_template_params") or [],
        "outreach_source_ids": row.get("outreach_source_ids") or [],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


class ElevenLabsWorkspace(BaseModel):
    """A tenant's ElevenLabs credentials and webhook token."""

    __tablename__ = "elevenlabs_workspaces"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_elevenlabs_workspaces_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    api_key_enc = Column(Text, nullable=True)
    webhook_secret_enc = Column(Text, nullable=True)
    webhook_token = Column(String(96), nullable=False)
    is_active = Column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    settings = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    last_verified_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", name="uq_elevenlabs_workspaces_tenant"
        ),
        UniqueConstraint(
            "webhook_token", name="uq_elevenlabs_workspaces_webhook_token"
        ),
        CheckConstraint(
            "length(btrim(webhook_token)) > 0",
            name="ck_elevenlabs_workspaces_token_not_blank",
        ),
        {"extend_existing": True},
    )


class ElevenLabsChannel(BaseModel):
    """Maps an ElevenLabs agent (and WhatsApp number) to a CRM channel."""

    __tablename__ = "elevenlabs_channels"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_elevenlabs_channels_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    channel = Column(
        Enum(
            ConversationChannel,
            values_callable=lambda obj: [e.value for e in obj],
            name="conversationchannel",
            native_enum=True,
        ),
        nullable=False,
    )
    agent_id = Column(String(120), nullable=False)
    phone_number_id = Column(String(120), nullable=True)
    label = Column(String(120), nullable=True)
    lead_source_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "lead_sources.id",
            name="fk_elevenlabs_channels_lead_source_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    bot_enabled = Column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    is_active = Column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    outreach_enabled = Column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    outreach_template_name = Column(String(200), nullable=True)
    outreach_template_language = Column(String(20), nullable=True)
    outreach_template_params = Column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    outreach_source_ids = Column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )

    __table_args__ = (
        CheckConstraint(
            "length(btrim(agent_id)) > 0",
            name="ck_elevenlabs_channels_agent_not_blank",
        ),
        CheckConstraint(
            "channel <> 'whatsapp'::conversationchannel OR "
            "(phone_number_id IS NOT NULL AND length(btrim(phone_number_id)) > 0)",
            name="ck_elevenlabs_channels_whatsapp_phone_required",
        ),
        CheckConstraint(
            "channel = 'whatsapp'::conversationchannel OR outreach_enabled = false",
            name="ck_elevenlabs_channels_outreach_whatsapp_only",
        ),
        CheckConstraint(
            "outreach_enabled = false OR ("
            "outreach_template_name IS NOT NULL AND length(btrim(outreach_template_name)) > 0 AND "
            "outreach_template_language IS NOT NULL AND length(btrim(outreach_template_language)) > 0)",
            name="ck_elevenlabs_channels_outreach_template",
        ),
        Index("ix_elevenlabs_channels_tenant_channel", "tenant_id", "channel"),
        Index("ix_elevenlabs_channels_tenant_source", "tenant_id", "lead_source_id"),
        {"extend_existing": True},
    )


class WhatsAppOutreach(BaseModel):
    """One auto-outreach attempt per lead (approved template sent via ElevenLabs)."""

    __tablename__ = "whatsapp_outreach"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_whatsapp_outreach_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_whatsapp_outreach_lead_id", ondelete="CASCADE"),
        nullable=False,
    )
    channel_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "elevenlabs_channels.id",
            name="fk_whatsapp_outreach_channel_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    template_name = Column(String(200), nullable=False)
    template_language = Column(String(20), nullable=False)
    whatsapp_user_id = Column(String(40), nullable=True)
    external_conversation_id = Column(String(255), nullable=True)
    status = Column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    replied_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "lead_id", name="uq_whatsapp_outreach_lead"),
        CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'replied')",
            name="ck_whatsapp_outreach_status_valid",
        ),
        Index("ix_whatsapp_outreach_tenant_status", "tenant_id", "status"),
        Index("ix_whatsapp_outreach_conversation", "external_conversation_id"),
        {"extend_existing": True},
    )


class FacebookWorkspace(BaseModel):
    """A tenant's Facebook Lead Ads page token and webhook token."""

    __tablename__ = "facebook_workspaces"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "tenants.id", name="fk_facebook_workspaces_tenant_id", ondelete="CASCADE"
        ),
        nullable=False,
    )
    page_access_token_enc = Column(Text, nullable=True)
    webhook_token = Column(String(96), nullable=False)
    is_active = Column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    settings = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    last_verified_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_facebook_workspaces_tenant"),
        UniqueConstraint(
            "webhook_token", name="uq_facebook_workspaces_webhook_token"
        ),
        CheckConstraint(
            "length(btrim(webhook_token)) > 0",
            name="ck_facebook_workspaces_token_not_blank",
        ),
        {"extend_existing": True},
    )


class WebhookEvent(BaseModel):
    """Idempotency + audit log for inbound integration webhooks."""

    __tablename__ = "webhook_events"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_webhook_events_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    provider = Column(
        String(40), nullable=False, default="elevenlabs", server_default=text("'elevenlabs'")
    )
    event_type = Column(String(80), nullable=False)
    external_event_id = Column(String(255), nullable=False)
    status = Column(
        String(20), nullable=False, default="processing", server_default=text("'processing'")
    )
    attempts = Column(Integer, nullable=False, default=1, server_default=text("1"))
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_webhook_events_lead_id", ondelete="SET NULL"),
        nullable=True,
    )
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "conversations.id", name="fk_webhook_events_conversation_id", ondelete="SET NULL"
        ),
        nullable=True,
    )
    error_message = Column(Text, nullable=True)
    payload = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    received_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    processed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "event_type",
            "external_event_id",
            name="uq_webhook_events_dedupe",
        ),
        CheckConstraint(
            "status IN ('processing', 'processed', 'failed', 'ignored')",
            name="ck_webhook_events_status_valid",
        ),
        CheckConstraint("attempts >= 1", name="ck_webhook_events_attempts_positive"),
        Index("ix_webhook_events_tenant_received", "tenant_id", "received_at"),
        {"extend_existing": True},
    )
