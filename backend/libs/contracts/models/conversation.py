"""Conversation, transcript and channel-identity models.

Mirrors ``0010_elevenlabs_inbox``: conversations ingested from external chat
channels (ElevenLabs WhatsApp agents and website widget), their transcript
turns, and the channel identity map that links external users to leads.
Raw-SQL services read through the column constants and serializers defined
here so every API response stays in lockstep with the ORM metadata.
"""

from enum import Enum as PyEnum
from typing import Any, Dict, Mapping, Optional

from sqlalchemy import (
    BigInteger,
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

CONVERSATION_COLUMNS = (
    "c.id, c.tenant_id, c.lead_id, c.channel, c.external_conversation_id, "
    "c.agent_id, c.phone_number_id, c.external_user_id, c.contact_name, "
    "c.contact_phone, c.contact_email, c.status, c.summary, c.duration_seconds, "
    "c.started_at, c.ended_at, c.message_count, c.audio_storage_path, "
    "c.audio_mime_type, c.audio_size_bytes, c.audio_status, c.audio_synced_at, "
    "c.metadata, c.created_at, c.updated_at"
)

MESSAGE_COLUMNS = (
    "m.id, m.tenant_id, m.conversation_id, m.direction, m.sender, m.kind, "
    "m.body, m.sequence, m.sent_at, m.duration_seconds, m.source_medium, "
    "m.attachment_metadata, m.metadata, m.created_at, m.updated_at"
)


class ConversationChannel(PyEnum):
    """Channel a conversation happened on."""

    WHATSAPP = "whatsapp"
    WEBSITE = "website"


class ConversationStatus(PyEnum):
    """Whether a conversation is still in progress or finished."""

    OPEN = "open"
    CLOSED = "closed"


class MessageDirection(PyEnum):
    """Message flow relative to the CRM."""

    INBOUND = "inbound"
    OUTBOUND = "outbound"


class MessageSender(PyEnum):
    """Who produced a transcript turn."""

    CONTACT = "contact"
    AGENT = "agent"
    SYSTEM = "system"


class MessageKind(PyEnum):
    """Payload type of a transcript turn."""

    TEXT = "text"
    VOICE = "voice"
    FILE = "file"


def _enum_value(value: Any) -> Any:
    if isinstance(value, PyEnum):
        return value.value
    return value


def _maybe_str(value: Any) -> Optional[str]:
    return str(value) if value is not None else None


def serialize_conversation(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``conversations`` row (with optional joined extras) to the API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "lead_id": str(row["lead_id"]),
        "lead_name": row.get("lead_name") if hasattr(row, "get") else None,
        "lead_phone": row.get("lead_phone") if hasattr(row, "get") else None,
        "channel": _enum_value(row["channel"]),
        "external_conversation_id": row["external_conversation_id"],
        "agent_id": row["agent_id"],
        "phone_number_id": row["phone_number_id"],
        "external_user_id": row["external_user_id"],
        "contact_name": row["contact_name"],
        "contact_phone": row["contact_phone"],
        "contact_email": row["contact_email"],
        "status": _enum_value(row["status"]),
        "summary": row["summary"],
        "duration_seconds": row["duration_seconds"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "message_count": row["message_count"],
        "audio_storage_path": row["audio_storage_path"],
        "audio_mime_type": row["audio_mime_type"],
        "audio_size_bytes": row["audio_size_bytes"],
        "audio_status": row["audio_status"],
        "audio_synced_at": row["audio_synced_at"],
        "metadata": row["metadata"] or {},
        "last_message": row.get("last_message") if hasattr(row, "get") else None,
        "last_message_at": row.get("last_message_at") if hasattr(row, "get") else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_message(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a ``conversation_messages`` row to the API shape."""
    return {
        "id": str(row["id"]),
        "tenant_id": str(row["tenant_id"]),
        "conversation_id": str(row["conversation_id"]),
        "direction": _enum_value(row["direction"]),
        "sender": _enum_value(row["sender"]),
        "kind": _enum_value(row["kind"]),
        "body": row["body"],
        "sequence": row["sequence"],
        "sent_at": row["sent_at"],
        "duration_seconds": row["duration_seconds"],
        "source_medium": row["source_medium"],
        "attachment_metadata": row["attachment_metadata"] or {},
        "metadata": row["metadata"] or {},
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_message_preview(row: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    """Compact last-message preview embedded in conversation list rows."""
    body = row.get("last_message_body") if hasattr(row, "get") else None
    if body is None and not row.get("last_message_kind"):
        return None
    text_body = (body or "").strip()
    preview = text_body[:160] if text_body else f"[{row.get('last_message_kind') or 'message'}]"
    return {
        "body": preview,
        "sender": _enum_value(row.get("last_message_sender")),
        "kind": _enum_value(row.get("last_message_kind")),
        "sent_at": row.get("last_message_sent_at"),
    }


class Conversation(BaseModel):
    """One ingested conversation attached to a lead."""

    __tablename__ = "conversations"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_conversations_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", name="fk_conversations_lead_id", ondelete="CASCADE"),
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
    external_conversation_id = Column(String(255), nullable=False)
    agent_id = Column(String(120), nullable=True)
    phone_number_id = Column(String(120), nullable=True)
    external_user_id = Column(String(255), nullable=True)
    contact_name = Column(String(200), nullable=True)
    contact_phone = Column(String(50), nullable=True)
    contact_email = Column(String(255), nullable=True)
    status = Column(
        Enum(
            ConversationStatus,
            values_callable=lambda obj: [e.value for e in obj],
            name="conversationstatus",
            native_enum=True,
        ),
        nullable=False,
        default=ConversationStatus.CLOSED,
        server_default=text("'closed'::conversationstatus"),
    )
    summary = Column(Text, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    message_count = Column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    audio_storage_path = Column(Text, nullable=True)
    audio_mime_type = Column(String(120), nullable=True)
    audio_size_bytes = Column(BigInteger, nullable=True)
    audio_status = Column(
        String(20), nullable=False, default="none", server_default=text("'none'")
    )
    audio_synced_at = Column(DateTime(timezone=True), nullable=True)
    # ``metadata`` is reserved on declarative classes, so expose it under a
    # different attribute while keeping the database column name.
    meta = Column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "external_conversation_id",
            name="uq_conversations_tenant_external",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_conversations_duration_non_negative",
        ),
        CheckConstraint(
            "message_count >= 0", name="ck_conversations_message_count_non_negative"
        ),
        CheckConstraint(
            "audio_status IN ('none', 'pending', 'ready', 'failed')",
            name="ck_conversations_audio_status_valid",
        ),
        Index(
            "ix_conversations_tenant_lead_ended",
            "tenant_id",
            "lead_id",
            "ended_at",
        ),
        Index(
            "ix_conversations_tenant_channel_ended",
            "tenant_id",
            "channel",
            "ended_at",
        ),
        Index("ix_conversations_tenant_ended_id", "tenant_id", "ended_at", "id"),
        {"extend_existing": True},
    )


class ConversationMessage(BaseModel):
    """One transcript turn inside a conversation."""

    __tablename__ = "conversation_messages"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_conversation_messages_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "conversations.id",
            name="fk_conversation_messages_conversation_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    direction = Column(
        Enum(
            MessageDirection,
            values_callable=lambda obj: [e.value for e in obj],
            name="messagedirection",
            native_enum=True,
        ),
        nullable=False,
    )
    sender = Column(
        Enum(
            MessageSender,
            values_callable=lambda obj: [e.value for e in obj],
            name="messagesender",
            native_enum=True,
        ),
        nullable=False,
    )
    kind = Column(
        Enum(
            MessageKind,
            values_callable=lambda obj: [e.value for e in obj],
            name="messagekind",
            native_enum=True,
        ),
        nullable=False,
        default=MessageKind.TEXT,
        server_default=text("'text'::messagekind"),
    )
    body = Column(Text, nullable=True)
    sequence = Column(Integer, nullable=False)
    sent_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    duration_seconds = Column(Integer, nullable=True)
    source_medium = Column(String(30), nullable=True)
    attachment_metadata = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    meta = Column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence",
            name="uq_conversation_messages_conversation_sequence",
        ),
        CheckConstraint("sequence >= 0", name="ck_conversation_messages_sequence_non_negative"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_conversation_messages_duration_non_negative",
        ),
        Index(
            "ix_conversation_messages_tenant_conversation_sequence",
            "tenant_id",
            "conversation_id",
            "sequence",
        ),
        {"extend_existing": True},
    )


class LeadChannelIdentity(BaseModel):
    """Stable mapping from an external channel user id to a lead."""

    __tablename__ = "lead_channel_identities"

    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", name="fk_lead_channel_identities_tenant_id", ondelete="CASCADE"),
        nullable=False,
    )
    lead_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "leads.id", name="fk_lead_channel_identities_lead_id", ondelete="CASCADE"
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
    external_user_id = Column(String(255), nullable=False)
    display_name = Column(String(200), nullable=True)
    meta = Column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "channel",
            "external_user_id",
            name="uq_lead_channel_identities_identity",
        ),
        Index("ix_lead_channel_identities_tenant_lead", "tenant_id", "lead_id"),
        {"extend_existing": True},
    )
