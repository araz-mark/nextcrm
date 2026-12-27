"""Inbox routes.

Any authenticated tenant member can browse ingested conversations, read
transcripts and play recordings. The inbox is read-only by design (no manual
reply composer).
"""

from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from backend.libs.auth.permissions import get_current_user
from backend.libs.common.exceptions import AuthorizationException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.services.inbox.src.api.schemas import (
    InboxConversationDetailResponse,
    InboxConversationResponse,
    ListConversationsResponse,
    RecordingResponse,
    RecordingSyncResponse,
)
from backend.services.inbox.src.services.inbox_service import get_inbox_service

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/inbox", tags=["Inbox"], redirect_slashes=False)


def _tenant_id(current_user: Dict[str, Any]) -> str:
    """Inbox data belongs to a tenant; the platform superadmin has none."""
    tenant_id = current_user.get("tenant_id")
    if not tenant_id:
        raise AuthorizationException(
            "Inbox is scoped to a tenant account",
            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
        )
    return str(tenant_id)


@router.get(
    "/conversations",
    response_model=ListConversationsResponse,
    summary="List ingested conversations",
)
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    channel: Optional[str] = Query(None, description="'whatsapp' or 'website'"),
    status: Optional[str] = Query(None, description="'open' or 'closed'"),
    lead_id: Optional[UUID] = Query(None, description="Filter by lead id"),
    q: Optional[str] = Query(None, max_length=200, description="Search text"),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ListConversationsResponse:
    """Return the tenant's conversations, most recent first."""
    data = await get_inbox_service().list_conversations(
        tenant_id=_tenant_id(current_user),
        page=page,
        page_size=page_size,
        channel=channel,
        status=status,
        lead_id=str(lead_id) if lead_id else None,
        q=q,
    )
    return ListConversationsResponse(**data)


@router.get(
    "/conversations/{conversation_id}",
    response_model=InboxConversationDetailResponse,
    summary="Get a conversation with its transcript",
)
async def get_conversation(
    conversation_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InboxConversationDetailResponse:
    """Return a conversation, its ordered messages and a recording URL if ready."""
    data = await get_inbox_service().get_conversation(
        str(conversation_id), tenant_id=_tenant_id(current_user)
    )
    return InboxConversationDetailResponse(**data)


@router.get(
    "/conversations/{conversation_id}/recording",
    response_model=RecordingResponse,
    summary="Get a playback URL for a conversation recording",
)
async def get_conversation_recording(
    conversation_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> RecordingResponse:
    """Return a signed playback URL (public URL fallback) for the recording."""
    data = await get_inbox_service().get_recording(
        str(conversation_id), tenant_id=_tenant_id(current_user)
    )
    return RecordingResponse(**data)


@router.post(
    "/conversations/{conversation_id}/recording/sync",
    response_model=RecordingSyncResponse,
    summary="Retry downloading a conversation recording",
)
async def sync_conversation_recording(
    conversation_id: UUID,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> RecordingSyncResponse:
    """Download the recording from ElevenLabs again and store it in Supabase."""
    data = await get_inbox_service().sync_recording(
        str(conversation_id), tenant_id=_tenant_id(current_user)
    )
    return RecordingSyncResponse(**data)
