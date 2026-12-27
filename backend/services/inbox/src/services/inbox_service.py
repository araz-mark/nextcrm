"""Inbox read service.

Lists ingested conversations (with lead + last-message preview), returns
conversation detail with its transcript, resolves signed recording URLs from
the media bucket and delegates forced recording syncs to the AudioService.
"""

import math
from typing import Any, Dict, List, Mapping, Optional
from uuid import UUID

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.conversation import (
    CONVERSATION_COLUMNS,
    MESSAGE_COLUMNS,
    serialize_conversation,
    serialize_message,
    serialize_message_preview,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.integrations.src.adapters.supabase_media import (
    build_supabase_media_adapter,
)
from backend.services.integrations.src.services.audio_service import (
    get_audio_service,
)

logger = get_logger(__name__)

_VALID_CHANNELS = ("whatsapp", "website")
_VALID_STATUSES = ("open", "closed")
_MAX_QUERY_LENGTH = 200

_CONVERSATION_FROM = (
    "FROM conversations c "
    "JOIN leads l ON l.id = c.lead_id AND l.tenant_id = c.tenant_id "
)


def _escape_like(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


def _coerce_uuid(value: Any, label: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise ValidationException(f"{label} is invalid", field=label.lower())


class InboxService:
    """Tenant-scoped reads over ingested conversations."""

    async def list_conversations(
        self,
        *,
        tenant_id: str,
        page: int = 1,
        page_size: int = 20,
        channel: Optional[str] = None,
        status: Optional[str] = None,
        lead_id: Optional[str] = None,
        q: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a page of conversations ordered by most recent activity."""
        if page < 1:
            raise ValidationException("Page must be 1 or greater", field="page")
        if page_size < 1 or page_size > 100:
            raise ValidationException(
                "Page size must be between 1 and 100", field="page_size"
            )

        filters: List[str] = ["c.tenant_id = %s"]
        params: List[Any] = [tenant_id]

        if channel:
            normalized_channel = str(channel).strip().lower()
            if normalized_channel not in _VALID_CHANNELS:
                raise ValidationException(
                    "Channel must be 'whatsapp' or 'website'", field="channel"
                )
            filters.append("c.channel = %s::conversationchannel")
            params.append(normalized_channel)

        if status:
            normalized_status = str(status).strip().lower()
            if normalized_status not in _VALID_STATUSES:
                raise ValidationException(
                    "Status must be 'open' or 'closed'", field="status"
                )
            filters.append("c.status = %s::conversationstatus")
            params.append(normalized_status)

        if lead_id:
            filters.append("c.lead_id = %s")
            params.append(_coerce_uuid(lead_id, "lead_id"))

        search = (q or "").strip()
        if search:
            if len(search) > _MAX_QUERY_LENGTH:
                raise ValidationException(
                    f"Search must be {_MAX_QUERY_LENGTH} characters or fewer",
                    field="q",
                )
            pattern = f"%{_escape_like(search)}%"
            filters.append(
                "("
                "l.name ILIKE %s OR c.contact_name ILIKE %s "
                "OR c.contact_phone ILIKE %s OR c.contact_email ILIKE %s "
                "OR c.summary ILIKE %s OR c.external_conversation_id ILIKE %s"
                ")"
            )
            params.extend([pattern] * 6)

        where_sql = " AND ".join(filters)
        offset = (page - 1) * page_size

        async def _query() -> Any:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT count(*) AS total {_CONVERSATION_FROM} WHERE {where_sql}",
                        tuple(params),
                    )
                    count_row = await cur.fetchone()
                    total = int(count_row["total"]) if count_row else 0

                    await cur.execute(
                        f"""
                        SELECT {CONVERSATION_COLUMNS},
                               l.name AS lead_name,
                               l.phone AS lead_phone,
                               lm.body AS last_message_body,
                               lm.sender AS last_message_sender,
                               lm.kind AS last_message_kind,
                               lm.sent_at AS last_message_sent_at
                        {_CONVERSATION_FROM}
                        LEFT JOIN LATERAL (
                            SELECT m.body, m.sender, m.kind, m.sent_at
                            FROM conversation_messages m
                            WHERE m.conversation_id = c.id
                            ORDER BY m.sequence DESC
                            LIMIT 1
                        ) lm ON true
                        WHERE {where_sql}
                        ORDER BY COALESCE(c.ended_at, c.created_at) DESC, c.id DESC
                        LIMIT %s OFFSET %s
                        """,
                        tuple([*params, page_size, offset]),
                    )
                    rows = list(await cur.fetchall())
            return total, rows

        total, rows = await with_connection_retry(_query)
        items = [self._serialize_list_row(row) for row in rows]
        total_pages = math.ceil(total / page_size) if total else 0
        return {
            "items": items,
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page * page_size < total,
                "has_prev": page > 1,
            },
        }

    @staticmethod
    def _serialize_list_row(row: Mapping[str, Any]) -> Dict[str, Any]:
        data = serialize_conversation(row)
        preview = serialize_message_preview(row)
        data["last_message"] = preview
        data["last_message_at"] = preview["sent_at"] if preview else None
        return data

    async def _load_conversation(
        self, conversation_id: str, tenant_id: str
    ) -> Optional[Mapping[str, Any]]:
        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {CONVERSATION_COLUMNS},
                               l.name AS lead_name,
                               l.phone AS lead_phone
                        {_CONVERSATION_FROM}
                        WHERE c.id = %s AND c.tenant_id = %s
                        """,
                        (conversation_id, tenant_id),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def _resolve_recording_url(
        self, audio_status: Any, storage_path: Optional[str]
    ) -> Optional[str]:
        if str(audio_status or "") != "ready" or not storage_path:
            return None
        try:
            return await build_supabase_media_adapter().resolve_url(storage_path)
        except Exception as exc:  # noqa: BLE001 - recording URL is best-effort here
            logger.warning(
                "Could not resolve recording URL: path=%s error=%s", storage_path, exc
            )
            return None

    async def get_conversation(
        self, conversation_id: Any, *, tenant_id: str
    ) -> Dict[str, Any]:
        """Return a conversation with its ordered transcript and recording URL."""
        target_id = _coerce_uuid(conversation_id, "conversation_id")
        row = await self._load_conversation(target_id, tenant_id)
        if row is None:
            raise BusinessLogicException(
                "Conversation not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        async def _messages() -> List[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        SELECT {MESSAGE_COLUMNS}
                        FROM conversation_messages m
                        WHERE m.conversation_id = %s AND m.tenant_id = %s
                        ORDER BY m.sequence ASC
                        """,
                        (target_id, tenant_id),
                    )
                    return list(await cur.fetchall())

        message_rows = await with_connection_retry(_messages)
        data = serialize_conversation(row)
        data["messages"] = [serialize_message(message) for message in message_rows]
        data["recording_url"] = await self._resolve_recording_url(
            data.get("audio_status"), data.get("audio_storage_path")
        )
        return data

    async def get_recording(self, conversation_id: Any, *, tenant_id: str) -> Dict[str, Any]:
        """Return a signed playback URL for a conversation recording."""
        target_id = _coerce_uuid(conversation_id, "conversation_id")

        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, audio_status, audio_storage_path,
                               audio_mime_type, audio_size_bytes, audio_synced_at
                        FROM conversations
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (target_id, tenant_id),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if row is None:
            raise BusinessLogicException(
                "Conversation not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        if str(row["audio_status"] or "") != "ready" or not row["audio_storage_path"]:
            raise BusinessLogicException(
                "Recording is not available for this conversation",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )

        media = build_supabase_media_adapter()
        url = await media.resolve_url(str(row["audio_storage_path"]))
        return {
            "conversation_id": str(row["id"]),
            "url": url,
            "expires_in": media.signed_url_expiry_seconds,
            "audio_status": row["audio_status"],
            "audio_mime_type": row["audio_mime_type"],
            "audio_size_bytes": row["audio_size_bytes"],
            "audio_synced_at": row["audio_synced_at"],
        }

    async def sync_recording(self, conversation_id: Any, *, tenant_id: str) -> Dict[str, Any]:
        """Force a fresh download/upload of the conversation recording."""
        target_id = _coerce_uuid(conversation_id, "conversation_id")
        return await get_audio_service().sync_conversation_audio(
            tenant_id=tenant_id, conversation_id=target_id, force=True
        )


_inbox_service: Optional[InboxService] = None


def get_inbox_service() -> InboxService:
    """Return the process-wide inbox read service."""
    global _inbox_service
    if _inbox_service is None:
        _inbox_service = InboxService()
    return _inbox_service
