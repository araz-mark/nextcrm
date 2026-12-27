"""Conversation audio sync service.

Downloads the MP3 recording of an ElevenLabs conversation and stores it in
the Supabase media bucket. Transitions ``conversations.audio_status``:
``pending`` -> ``ready`` | ``failed``. Failures are recorded (sanitised, short)
in ``metadata.audio_error`` and never break webhook ingestion.
"""

from typing import Any, Dict, Mapping, Optional

from backend.libs.common.config import get_config
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ConfigurationException,
    ErrorCode,
    HUPlatformException,
    InfrastructureException,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.field_crypto import decrypt_secret
from backend.services.integrations.src.adapters.elevenlabs import (
    build_elevenlabs_adapter,
)
from backend.services.integrations.src.adapters.supabase_media import (
    build_supabase_media_adapter,
)

logger = get_logger(__name__)

_AUDIO_MIME_TYPE = "audio/mpeg"
_MAX_ERROR_LENGTH = 300
# ElevenLabs returns a tiny silent MP3 (e.g. 44 bytes) for text-only chat
# conversations; anything below 1 KB is not a real recording.
_MIN_AUDIO_BYTES = 1024


def _sanitize_error(message: Any) -> str:
    text = " ".join(str(message or "").split())
    if not text:
        text = "Recording sync failed"
    return text[:_MAX_ERROR_LENGTH]


def _storage_path(tenant_id: str, conversation_id: str) -> str:
    return f"elevenlabs/recordings/{tenant_id}/{conversation_id}.mp3"


class AudioService:
    """Fetch ElevenLabs conversation recordings into Supabase Storage."""

    async def _load_context(
        self, tenant_id: str, conversation_id: str
    ) -> Optional[Mapping[str, Any]]:
        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT c.id, c.tenant_id, c.external_conversation_id,
                               c.channel, c.audio_status, c.audio_storage_path,
                               c.audio_mime_type, c.audio_size_bytes,
                               c.audio_synced_at, c.metadata, w.api_key_enc,
                               EXISTS (
                                   SELECT 1 FROM conversation_messages m
                                   WHERE m.conversation_id = c.id
                                     AND (
                                         m.kind::text = 'voice'
                                         OR lower(COALESCE(m.source_medium, ''))
                                            IN ('audio', 'voice')
                                     )
                               ) AS has_voice_messages
                        FROM conversations c
                        LEFT JOIN elevenlabs_workspaces w
                          ON w.tenant_id = c.tenant_id
                        WHERE c.id = %s AND c.tenant_id = %s
                        """,
                        (conversation_id, tenant_id),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    @staticmethod
    def _summary(row: Mapping[str, Any]) -> Dict[str, Any]:
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        return {
            "conversation_id": str(row["id"]),
            "audio_status": row["audio_status"],
            "audio_storage_path": row["audio_storage_path"],
            "audio_mime_type": row["audio_mime_type"],
            "audio_size_bytes": row["audio_size_bytes"],
            "audio_synced_at": row["audio_synced_at"],
            "audio_error": meta.get("audio_error"),
        }

    async def _set_pending(self, conversation_id: str, tenant_id: str) -> None:
        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE conversations
                        SET audio_status = 'pending',
                            metadata = COALESCE(metadata, '{}'::jsonb) - 'audio_error'
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (conversation_id, tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_update)

    async def _mark_failed(
        self, conversation_id: str, tenant_id: str, message: str
    ) -> None:
        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE conversations
                        SET audio_status = 'failed',
                            metadata = COALESCE(metadata, '{}'::jsonb)
                                || jsonb_build_object('audio_error', %s::text)
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (_sanitize_error(message), conversation_id, tenant_id),
                    )
                await conn.commit()

        try:
            await with_connection_retry(_update)
        except Exception as exc:  # noqa: BLE001 - never mask the original failure
            logger.warning(
                "Could not mark recording sync failed: tenant_id=%s conversation_id=%s error=%s",
                tenant_id,
                conversation_id,
                exc,
            )

    async def _mark_no_audio(
        self, conversation_id: str, tenant_id: str
    ) -> Mapping[str, Any]:
        """Clear the audio columns when the conversation has no real recording."""
        async def _update() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE conversations
                        SET audio_storage_path = NULL,
                            audio_mime_type = NULL,
                            audio_size_bytes = NULL,
                            audio_status = 'none',
                            audio_synced_at = NULL,
                            metadata = COALESCE(metadata, '{}'::jsonb) - 'audio_error'
                        WHERE id = %s AND tenant_id = %s
                        RETURNING id, audio_status, audio_storage_path,
                                  audio_mime_type, audio_size_bytes,
                                  audio_synced_at, metadata
                        """,
                        (conversation_id, tenant_id),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_update)
        if row is None:  # pragma: no cover - conversation deleted mid-sync
            raise BusinessLogicException(
                "Conversation not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return row

    async def _mark_ready(
        self,
        conversation_id: str,
        tenant_id: str,
        storage_path: str,
        size_bytes: int,
    ) -> Mapping[str, Any]:
        async def _update() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE conversations
                        SET audio_storage_path = %s,
                            audio_mime_type = %s,
                            audio_size_bytes = %s,
                            audio_status = 'ready',
                            audio_synced_at = now(),
                            metadata = COALESCE(metadata, '{}'::jsonb) - 'audio_error'
                        WHERE id = %s AND tenant_id = %s
                        RETURNING id, audio_status, audio_storage_path,
                                  audio_mime_type, audio_size_bytes,
                                  audio_synced_at, metadata
                        """,
                        (
                            storage_path,
                            _AUDIO_MIME_TYPE,
                            int(size_bytes),
                            conversation_id,
                            tenant_id,
                        ),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_update)
        if row is None:  # pragma: no cover - conversation deleted mid-sync
            raise BusinessLogicException(
                "Conversation not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return row

    async def sync_conversation_audio(
        self, *, tenant_id: str, conversation_id: str, force: bool = False
    ) -> Dict[str, Any]:
        """Download the recording and upload it to the media bucket."""
        ctx = await self._load_context(tenant_id, conversation_id)
        if ctx is None:
            raise BusinessLogicException(
                "Conversation not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        if ctx["audio_status"] == "ready" and ctx["audio_storage_path"] and not force:
            return self._summary(ctx)

        if not force and not bool(get_config().elevenlabs.audio_sync_enabled):
            return self._summary(ctx)

        api_key_enc = ctx.get("api_key_enc")
        if not api_key_enc:
            message = "ElevenLabs API key is not configured"
            await self._mark_failed(str(ctx["id"]), tenant_id, message)
            raise ValidationException(
                "Save an ElevenLabs API key in Settings before syncing recordings",
                field="api_key",
            )

        try:
            api_key = decrypt_secret(api_key_enc)
        except ConfigurationException as exc:
            await self._mark_failed(str(ctx["id"]), tenant_id, exc.message)
            raise
        if not api_key:
            message = "ElevenLabs API key is not configured"
            await self._mark_failed(str(ctx["id"]), tenant_id, message)
            raise ValidationException(
                "Save an ElevenLabs API key in Settings before syncing recordings",
                field="api_key",
            )

        await self._set_pending(conversation_id, tenant_id)
        try:
            audio_bytes = await build_elevenlabs_adapter().get_conversation_audio(
                api_key=api_key,
                conversation_id=str(ctx["external_conversation_id"]),
            )
            if len(audio_bytes) < _MIN_AUDIO_BYTES:
                logger.info(
                    "Recording is an empty stub; skipping upload: tenant_id=%s "
                    "conversation_id=%s channel=%s size_bytes=%s",
                    tenant_id,
                    conversation_id,
                    ctx.get("channel"),
                    len(audio_bytes),
                )
                row = await self._mark_no_audio(conversation_id, tenant_id)
                return self._summary(row)
            path = _storage_path(tenant_id, conversation_id)
            await build_supabase_media_adapter().upload(
                path, audio_bytes, content_type=_AUDIO_MIME_TYPE
            )
        except BusinessLogicException as exc:
            # A text-only chat has no recording at all; don't surface a failure.
            if (
                exc.error_code == ErrorCode.RESOURCE_NOT_FOUND
                and not bool(ctx.get("has_voice_messages"))
            ):
                logger.info(
                    "No recording for text-only conversation: tenant_id=%s "
                    "conversation_id=%s channel=%s",
                    tenant_id,
                    conversation_id,
                    ctx.get("channel"),
                )
                row = await self._mark_no_audio(conversation_id, tenant_id)
                return self._summary(row)
            await self._mark_failed(conversation_id, tenant_id, exc.message)
            raise
        except HUPlatformException as exc:
            await self._mark_failed(conversation_id, tenant_id, exc.message)
            raise
        except Exception as exc:  # noqa: BLE001 - convert to 5xx so webhook retries
            logger.exception(
                "Recording sync failed unexpectedly: tenant_id=%s conversation_id=%s",
                tenant_id,
                conversation_id,
            )
            await self._mark_failed(
                conversation_id, tenant_id, "Unexpected error while syncing recording"
            )
            raise InfrastructureException(
                "Failed to sync conversation recording"
            ) from exc

        row = await self._mark_ready(
            conversation_id, tenant_id, path, len(audio_bytes)
        )
        logger.info(
            "Recording synced: tenant_id=%s conversation_id=%s size_bytes=%s",
            tenant_id,
            conversation_id,
            len(audio_bytes),
        )
        return self._summary(row)


_audio_service: Optional[AudioService] = None


def get_audio_service() -> AudioService:
    """Return the process-wide recording sync service."""
    global _audio_service
    if _audio_service is None:
        _audio_service = AudioService()
    return _audio_service


async def sync_conversation_audio_safe(tenant_id: str, conversation_id: str) -> None:
    """Background-task wrapper: never raises, only records failure state."""
    try:
        await get_audio_service().sync_conversation_audio(
            tenant_id=tenant_id, conversation_id=conversation_id
        )
    except Exception as exc:  # noqa: BLE001 - background task must not raise
        logger.warning(
            "Background recording sync failed: tenant_id=%s conversation_id=%s error=%s",
            tenant_id,
            conversation_id,
            exc,
        )
