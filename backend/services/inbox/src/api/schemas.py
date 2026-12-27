"""Inbox API schemas (conversations, transcript messages, recordings)."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class InboxMessagePreview(BaseModel):
    """Last-message preview embedded in conversation list rows."""

    body: str
    sender: Optional[str] = None
    kind: Optional[str] = None
    sent_at: Optional[datetime] = None


class InboxMessageResponse(BaseModel):
    """One transcript turn inside a conversation."""

    id: UUID
    tenant_id: UUID
    conversation_id: UUID
    direction: str = Field(..., description="'inbound' or 'outbound'")
    sender: str = Field(..., description="'contact', 'agent' or 'system'")
    kind: str = Field(..., description="'text', 'voice' or 'file'")
    body: Optional[str] = None
    sequence: int
    sent_at: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    source_medium: Optional[str] = None
    attachment_metadata: Dict[str, Any] = Field(default_factory=dict)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InboxConversationResponse(BaseModel):
    """Conversation summary returned by list and detail endpoints."""

    id: UUID
    tenant_id: UUID
    lead_id: UUID
    lead_name: Optional[str] = None
    lead_phone: Optional[str] = None
    channel: str = Field(..., description="'whatsapp' or 'website'")
    external_conversation_id: str
    agent_id: Optional[str] = None
    phone_number_id: Optional[str] = None
    external_user_id: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    status: str
    summary: Optional[str] = None
    duration_seconds: Optional[int] = None
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    message_count: int = 0
    audio_status: str = Field("none", description="'none', 'pending', 'ready' or 'failed'")
    audio_mime_type: Optional[str] = None
    audio_size_bytes: Optional[int] = None
    audio_synced_at: Optional[datetime] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    last_message: Optional[InboxMessagePreview] = None
    last_message_at: Optional[datetime] = None
    recording_url: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InboxConversationDetailResponse(InboxConversationResponse):
    """Conversation detail including the ordered transcript."""

    messages: List[InboxMessageResponse] = Field(default_factory=list)


class ConversationListMeta(BaseModel):
    """Pagination metadata for the conversation list."""

    page: int
    page_size: int
    total_items: int
    total_pages: int
    has_next: bool
    has_prev: bool


class ListConversationsResponse(BaseModel):
    """Paginated conversation list."""

    items: List[InboxConversationResponse]
    meta: ConversationListMeta


class RecordingResponse(BaseModel):
    """Signed playback URL for a conversation recording."""

    conversation_id: UUID
    url: str
    expires_in: int
    audio_status: str
    audio_mime_type: Optional[str] = None
    audio_size_bytes: Optional[int] = None
    audio_synced_at: Optional[datetime] = None


class RecordingSyncResponse(BaseModel):
    """Result of a forced recording sync from ElevenLabs."""

    conversation_id: UUID
    audio_status: str
    audio_storage_path: Optional[str] = None
    audio_mime_type: Optional[str] = None
    audio_size_bytes: Optional[int] = None
    audio_synced_at: Optional[datetime] = None
    audio_error: Optional[str] = None
