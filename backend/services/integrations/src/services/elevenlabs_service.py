"""ElevenLabs workspace configuration service.

Owns the per-tenant ElevenLabs settings (API key, webhook signing secret,
webhook token) and the agent/phone-number channel mappings. Secrets are
encrypted with ``field_crypto`` before they reach ``*_enc`` columns and are
never returned by any method — callers only see presence flags and masked
hints. Writes commit here; routers stay thin.
"""

import re
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional
from uuid import UUID

from psycopg import errors as psycopg_errors
from psycopg.types.json import Jsonb

from backend.libs.common.exceptions import (
    BusinessLogicException,
    ConfigurationException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.conversation import ConversationChannel
from backend.libs.contracts.models.integration import (
    CHANNEL_COLUMNS,
    WORKSPACE_COLUMNS,
    serialize_channel,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.field_crypto import (
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)
from backend.services.integrations.src.adapters.elevenlabs import (
    build_elevenlabs_adapter,
)
from backend.services.integrations.src.adapters.facebook import (
    build_facebook_adapter,
)
from backend.services.integrations.src.services.whatsapp_outreach_service import (
    OUTREACH_PARAM_FIELDS,
)

logger = get_logger(__name__)

_VALID_CHANNELS = {
    ConversationChannel.WHATSAPP.value,
    ConversationChannel.WEBSITE.value,
}
_SECRET_MAX_LENGTH = 512
_AGENT_ID_MAX_LENGTH = 120
_PHONE_ID_MAX_LENGTH = 120
_LABEL_MAX_LENGTH = 120
_TEMPLATE_NAME_MAX_LENGTH = 200
_TEMPLATE_LANGUAGE_MAX_LENGTH = 20
_TEMPLATE_PARAM_NAME_MAX_LENGTH = 120
_TEMPLATE_PARAMS_MAX_COUNT = 20
_WABA_ID_MAX_LENGTH = 120
_SOURCE_IDS_MAX_COUNT = 50

_PLACEHOLDER_RE = re.compile(r"\{\{([^{}]+)\}\}")

_CHANNEL_FROM_JOIN = (
    "FROM elevenlabs_channels c "
    "LEFT JOIN lead_sources s "
    "ON s.id = c.lead_source_id AND s.tenant_id = c.tenant_id "
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _enum_text(value: Any) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value or "")


def _normalize_channel(value: Any) -> str:
    channel = str(value or "").strip().lower()
    if channel not in _VALID_CHANNELS:
        raise ValidationException("Channel must be 'whatsapp' or 'website'", field="channel")
    return channel


def _normalize_agent_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValidationException("Agent ID is required", field="agent_id")
    if len(text) > _AGENT_ID_MAX_LENGTH:
        raise ValidationException(
            f"Agent ID must be {_AGENT_ID_MAX_LENGTH} characters or fewer",
            field="agent_id",
        )
    return text


def _normalize_phone_number_id(value: Any, channel: str) -> Optional[str]:
    if channel != ConversationChannel.WHATSAPP.value:
        return None
    text = str(value or "").strip()
    if not text:
        raise ValidationException(
            "Phone number ID is required for WhatsApp channels",
            field="phone_number_id",
        )
    if len(text) > _PHONE_ID_MAX_LENGTH:
        raise ValidationException(
            f"Phone number ID must be {_PHONE_ID_MAX_LENGTH} characters or fewer",
            field="phone_number_id",
        )
    return text


def _normalize_label(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = " ".join(str(value).split())
    if not text:
        return None
    if len(text) > _LABEL_MAX_LENGTH:
        raise ValidationException(
            f"Label must be {_LABEL_MAX_LENGTH} characters or fewer", field="label"
        )
    return text


def _normalize_secret(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if len(text) > _SECRET_MAX_LENGTH:
        raise ValidationException(
            f"{field} must be {_SECRET_MAX_LENGTH} characters or fewer", field=field
        )
    return text


def _coerce_channel_id(channel_id: Any) -> str:
    try:
        return str(UUID(str(channel_id)))
    except (ValueError, AttributeError, TypeError):
        raise BusinessLogicException(
            "Channel not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
        )


def _normalize_outreach_params(value: Any) -> List[Dict[str, str]]:
    """Validate the ordered template parameter mapping (lead-field allowlist)."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationException(
            "Template parameters must be a list", field="outreach_template_params"
        )
    if len(value) > _TEMPLATE_PARAMS_MAX_COUNT:
        raise ValidationException(
            f"At most {_TEMPLATE_PARAMS_MAX_COUNT} template parameters are supported",
            field="outreach_template_params",
        )
    normalized: List[Dict[str, str]] = []
    for entry in value:
        if not isinstance(entry, Mapping):
            raise ValidationException(
                "Each template parameter must be an object",
                field="outreach_template_params",
            )
        field = str(entry.get("field") or "").strip().lower()
        if field not in OUTREACH_PARAM_FIELDS:
            raise ValidationException(
                "Template parameter field must be one of: "
                + ", ".join(OUTREACH_PARAM_FIELDS),
                field="outreach_template_params",
            )
        parameter_name = str(entry.get("parameter_name") or "").strip()
        if len(parameter_name) > _TEMPLATE_PARAM_NAME_MAX_LENGTH:
            raise ValidationException(
                "Template parameter name must be "
                f"{_TEMPLATE_PARAM_NAME_MAX_LENGTH} characters or fewer",
                field="outreach_template_params",
            )
        item: Dict[str, str] = {"field": field}
        if parameter_name:
            item["parameter_name"] = parameter_name
        normalized.append(item)
    return normalized


def _normalize_outreach_source_ids(value: Any) -> List[str]:
    """Normalize the outreach source allowlist (empty = every non-chat source)."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationException(
            "Outreach sources must be a list of lead source ids",
            field="outreach_source_ids",
        )
    if len(value) > _SOURCE_IDS_MAX_COUNT:
        raise ValidationException(
            f"At most {_SOURCE_IDS_MAX_COUNT} outreach sources are supported",
            field="outreach_source_ids",
        )
    normalized: List[str] = []
    for entry in value:
        try:
            source_id = str(UUID(str(entry)))
        except (ValueError, AttributeError, TypeError):
            raise ValidationException(
                "Outreach source ids must be valid UUIDs", field="outreach_source_ids"
            )
        if source_id not in normalized:
            normalized.append(source_id)
    return normalized


def _normalize_whatsapp_template(item: Mapping[str, Any]) -> Dict[str, Any]:
    """Reduce a Graph API template object to the picker's shape.

    Parses the BODY component's ``{{...}}`` placeholders: all-numeric means a
    positional template (count = highest index); anything else is treated as
    named parameters in order of appearance.
    """
    body_text = ""
    components = item.get("components")
    if isinstance(components, list):
        for component in components:
            if (
                isinstance(component, Mapping)
                and str(component.get("type") or "").upper() == "BODY"
            ):
                body_text = str(component.get("text") or "")
                break
    placeholders = [match.strip() for match in _PLACEHOLDER_RE.findall(body_text)]
    named = [p for p in placeholders if not p.isdigit()]
    positional_count = max(
        (int(p) for p in placeholders if p.isdigit()), default=0
    )
    return {
        "name": str(item.get("name") or ""),
        "language": str(item.get("language") or ""),
        "category": str(item.get("category") or "") or None,
        "body_text": body_text,
        "parameter_names": named,
        "parameter_count": len(named) if named else positional_count,
    }


def _resolve_outreach_fields(
    channel: str, base: Mapping[str, Any], updates: Mapping[str, Any]
) -> Dict[str, Any]:
    """Merge outreach config from stored values + requested changes and validate."""

    def pick(key: str, default: Any = None) -> Any:
        return updates[key] if key in updates else base.get(key, default)

    enabled = bool(pick("outreach_enabled", False))
    if enabled and channel != ConversationChannel.WHATSAPP.value:
        raise ValidationException(
            "Auto outreach is only available for WhatsApp channels",
            field="outreach_enabled",
        )
    name = str(pick("outreach_template_name") or "").strip() or None
    language = str(pick("outreach_template_language") or "").strip() or None
    if name and len(name) > _TEMPLATE_NAME_MAX_LENGTH:
        raise ValidationException(
            f"Template name must be {_TEMPLATE_NAME_MAX_LENGTH} characters or fewer",
            field="outreach_template_name",
        )
    if language and len(language) > _TEMPLATE_LANGUAGE_MAX_LENGTH:
        raise ValidationException(
            f"Template language must be {_TEMPLATE_LANGUAGE_MAX_LENGTH} characters or fewer",
            field="outreach_template_language",
        )
    params = _normalize_outreach_params(pick("outreach_template_params", []))
    source_ids = _normalize_outreach_source_ids(pick("outreach_source_ids", []))
    if enabled and (not name or not language):
        raise ValidationException(
            "Set the approved template name and language before enabling outreach",
            field="outreach_template_name",
        )
    return {
        "outreach_enabled": enabled,
        "outreach_template_name": name,
        "outreach_template_language": language,
        "outreach_template_params": params,
        "outreach_source_ids": source_ids,
    }


class ElevenLabsService:
    """Per-tenant ElevenLabs configuration and channel mappings."""

    # ------------------------------------------------------------------
    # Workspace settings
    # ------------------------------------------------------------------

    async def _ensure_workspace_row(self, cur: Any, tenant_id: str) -> Dict[str, Any]:
        await cur.execute(
            """
            INSERT INTO elevenlabs_workspaces (tenant_id, webhook_token)
            VALUES (%s, %s)
            ON CONFLICT (tenant_id) DO NOTHING
            """,
            (tenant_id, secrets.token_urlsafe(32)),
        )
        await cur.execute(
            f"SELECT {WORKSPACE_COLUMNS} FROM elevenlabs_workspaces WHERE tenant_id = %s",
            (tenant_id,),
        )
        row = await cur.fetchone()
        if row is None:  # pragma: no cover - guarded by insert above
            raise BusinessLogicException(
                "ElevenLabs workspace could not be initialized",
                error_code=ErrorCode.INTERNAL_ERROR,
            )
        return row

    async def _list_channel_rows(self, cur: Any, tenant_id: str) -> List[Dict[str, Any]]:
        await cur.execute(
            f"""
            SELECT {CHANNEL_COLUMNS}
            {_CHANNEL_FROM_JOIN}
            WHERE c.tenant_id = %s
            ORDER BY c.channel ASC, lower(COALESCE(c.label, c.agent_id)) ASC,
                     c.created_at ASC
            """,
            (tenant_id,),
        )
        return list(await cur.fetchall())

    @staticmethod
    def _safe_decrypt(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        try:
            return decrypt_secret(value)
        except ConfigurationException:
            logger.warning("Stored ElevenLabs secret could not be decrypted")
            return None

    def _serialize_summary(
        self, row: Mapping[str, Any], channels: List[Mapping[str, Any]]
    ) -> Dict[str, Any]:
        api_key = self._safe_decrypt(row.get("api_key_enc"))
        webhook_secret = self._safe_decrypt(row.get("webhook_secret_enc"))
        token = row["webhook_token"]
        settings = row.get("settings") if isinstance(row.get("settings"), Mapping) else {}
        meta_token = self._safe_decrypt(settings.get("meta_access_token_enc"))
        return {
            "configured": bool(api_key and webhook_secret),
            "api_key_set": bool(row.get("api_key_enc")),
            "api_key_hint": mask_secret(api_key),
            "webhook_secret_set": bool(row.get("webhook_secret_enc")),
            "webhook_secret_hint": mask_secret(webhook_secret),
            "webhook_token": token,
            "webhook_path": f"/api/v1/webhooks/elevenlabs/{token}",
            "is_active": bool(row["is_active"]),
            "last_verified_at": row["last_verified_at"],
            "meta_waba_id": settings.get("meta_waba_id") or None,
            "meta_token_set": bool(settings.get("meta_access_token_enc")),
            "meta_token_hint": mask_secret(meta_token),
            "channels": [serialize_channel(channel) for channel in channels],
        }

    async def get_config_summary(self, *, tenant_id: str) -> Dict[str, Any]:
        """Return the workspace summary; provisions the webhook token on first read."""

        async def _query() -> Any:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    row = await self._ensure_workspace_row(cur, tenant_id)
                    channels = await self._list_channel_rows(cur, tenant_id)
                await conn.commit()
            return row, channels

        row, channels = await with_connection_retry(_query)
        return self._serialize_summary(row, channels)

    async def update_config(
        self, *, tenant_id: str, updates: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Save credentials / activation. Omitted keys stay unchanged; empty clears."""
        set_clauses: List[str] = []
        params: List[Any] = []
        settings_patch: Dict[str, Any] = {}

        if "api_key" in updates and updates.get("api_key") is not None:
            text = _normalize_secret(updates.get("api_key"), "api_key")
            set_clauses.append("api_key_enc = %s")
            params.append(encrypt_secret(text))
            set_clauses.append("last_verified_at = NULL")
        if "webhook_secret" in updates and updates.get("webhook_secret") is not None:
            text = _normalize_secret(updates.get("webhook_secret"), "webhook_secret")
            set_clauses.append("webhook_secret_enc = %s")
            params.append(encrypt_secret(text))
        if "is_active" in updates and updates.get("is_active") is not None:
            set_clauses.append("is_active = %s")
            params.append(bool(updates.get("is_active")))
        if "meta_waba_id" in updates:
            raw_waba_id = updates.get("meta_waba_id")
            waba_id = str(raw_waba_id).strip() if raw_waba_id is not None else ""
            if len(waba_id) > _WABA_ID_MAX_LENGTH:
                raise ValidationException(
                    f"meta_waba_id must be {_WABA_ID_MAX_LENGTH} characters or fewer",
                    field="meta_waba_id",
                )
            settings_patch["meta_waba_id"] = waba_id or None
        if "meta_access_token" in updates:
            raw_token = _normalize_secret(updates.get("meta_access_token"), "meta_access_token")
            # encrypt_secret returns None for blank input, clearing the secret.
            settings_patch["meta_access_token_enc"] = encrypt_secret(raw_token)
        if settings_patch:
            set_clauses.append(
                "settings = COALESCE(settings, '{}'::jsonb) || %s::jsonb"
            )
            params.append(Jsonb(settings_patch))

        async def _update() -> Any:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await self._ensure_workspace_row(cur, tenant_id)
                    if set_clauses:
                        await cur.execute(
                            f"""
                            UPDATE elevenlabs_workspaces
                            SET {', '.join(set_clauses)}
                            WHERE tenant_id = %s
                            """,
                            (*params, tenant_id),
                        )
                    await cur.execute(
                        f"SELECT {WORKSPACE_COLUMNS} FROM elevenlabs_workspaces WHERE tenant_id = %s",
                        (tenant_id,),
                    )
                    row = await cur.fetchone()
                    channels = await self._list_channel_rows(cur, tenant_id)
                await conn.commit()
            return row, channels

        row, channels = await with_connection_retry(_update)
        logger.info(
            "ElevenLabs settings updated: tenant_id=%s fields=%s",
            tenant_id,
            ",".join(sorted(updates.keys())) or "none",
        )
        return self._serialize_summary(row, channels)

    async def _require_api_key(self, tenant_id: str) -> str:
        """Load and decrypt the tenant API key or raise a validation error."""

        async def _load() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT api_key_enc FROM elevenlabs_workspaces WHERE tenant_id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_load)
        if not row or not row["api_key_enc"]:
            raise ValidationException(
                "Save an ElevenLabs API key in Settings first", field="api_key"
            )
        try:
            api_key = decrypt_secret(row["api_key_enc"])
        except ConfigurationException as exc:
            raise ValidationException(
                "Stored API key could not be decrypted; re-save it in Settings",
                field="api_key",
            ) from exc
        if not api_key:
            raise ValidationException(
                "Save an ElevenLabs API key in Settings first", field="api_key"
            )
        return api_key

    async def verify_api_key(self, *, tenant_id: str) -> Dict[str, Any]:
        """Check the stored API key against ElevenLabs and stamp ``last_verified_at``."""
        api_key = await self._require_api_key(tenant_id)
        valid = await build_elevenlabs_adapter().check_api_key(api_key=api_key)
        if not valid:
            raise ValidationException(
                "ElevenLabs rejected this API key", field="api_key"
            )

        async def _mark() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await self._ensure_workspace_row(cur, tenant_id)
                    await cur.execute(
                        "UPDATE elevenlabs_workspaces SET last_verified_at = %s WHERE tenant_id = %s",
                        (_utcnow(), tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_mark)
        logger.info("ElevenLabs API key verified: tenant_id=%s", tenant_id)
        return await self.get_config_summary(tenant_id=tenant_id)

    async def list_whatsapp_templates(self, *, tenant_id: str) -> List[Dict[str, Any]]:
        """Approved Meta templates for the outreach picker, via the Graph API.

        Uses the WABA id + Meta access token stored in the workspace settings
        (the token needs ``whatsapp_business_management`` on the tenant's own
        WABA — the Facebook Leads page token does not qualify).
        """

        async def _load() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT settings FROM elevenlabs_workspaces WHERE tenant_id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_load)
        settings = (
            row.get("settings")
            if row and isinstance(row.get("settings"), Mapping)
            else {}
        )
        waba_id = str(settings.get("meta_waba_id") or "").strip()
        if not waba_id:
            raise ValidationException(
                "Save the WhatsApp Business Account (WABA) ID first",
                field="meta_waba_id",
            )
        token = self._safe_decrypt(settings.get("meta_access_token_enc"))
        if not token:
            raise ValidationException(
                "Save a Meta access token with WhatsApp management access first",
                field="meta_access_token",
            )

        raw_templates = await build_facebook_adapter().list_whatsapp_templates(
            waba_id=waba_id, access_token=token
        )
        templates = [
            _normalize_whatsapp_template(item)
            for item in raw_templates
            if str(item.get("status") or "").upper() == "APPROVED"
        ]
        templates.sort(key=lambda t: (t["name"], t["language"]))
        logger.info(
            "WhatsApp templates listed: tenant_id=%s approved=%s total=%s",
            tenant_id,
            len(templates),
            len(raw_templates),
        )
        return templates

    # ------------------------------------------------------------------
    # Channel mappings
    # ------------------------------------------------------------------

    async def _get_channel_row(
        self, cur: Any, tenant_id: str, channel_id: str
    ) -> Dict[str, Any]:
        await cur.execute(
            f"""
            SELECT {CHANNEL_COLUMNS}
            {_CHANNEL_FROM_JOIN}
            WHERE c.id = %s AND c.tenant_id = %s
            """,
            (channel_id, tenant_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise BusinessLogicException(
                "Channel not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return row

    @staticmethod
    async def _validate_lead_source(
        cur: Any, tenant_id: str, value: Any
    ) -> Optional[str]:
        if value is None or str(value).strip() == "":
            return None
        try:
            source_id = str(UUID(str(value)))
        except (ValueError, AttributeError, TypeError):
            raise ValidationException(
                "Selected lead source is invalid", field="lead_source_id"
            )
        await cur.execute(
            "SELECT 1 FROM lead_sources WHERE id = %s AND tenant_id = %s",
            (source_id, tenant_id),
        )
        if await cur.fetchone() is None:
            raise ValidationException(
                "Selected lead source was not found for this tenant",
                field="lead_source_id",
            )
        return source_id

    @staticmethod
    async def _validate_outreach_source_ids(
        cur: Any, tenant_id: str, source_ids: List[str]
    ) -> None:
        """Every allowlisted outreach source must belong to this tenant."""
        if not source_ids:
            return
        await cur.execute(
            "SELECT id FROM lead_sources WHERE tenant_id = %s AND id = ANY(%s::uuid[])",
            (tenant_id, source_ids),
        )
        found = {str(row["id"]) for row in await cur.fetchall()}
        missing = [source_id for source_id in source_ids if source_id not in found]
        if missing:
            raise ValidationException(
                "An outreach source was not found for this tenant",
                field="outreach_source_ids",
            )

    async def create_channel(
        self, *, tenant_id: str, payload: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Add a channel mapping. Website channels are stored with the bot switch off."""
        channel = _normalize_channel(payload.get("channel"))
        agent_id = _normalize_agent_id(payload.get("agent_id"))
        phone_number_id = _normalize_phone_number_id(
            payload.get("phone_number_id"), channel
        )
        label = _normalize_label(payload.get("label"))
        bot_enabled = (
            bool(payload.get("bot_enabled", True))
            if channel == ConversationChannel.WHATSAPP.value
            else False
        )
        is_active = bool(payload.get("is_active", True))
        lead_source_raw = payload.get("lead_source_id")
        outreach = _resolve_outreach_fields(channel, {}, payload)

        async def _create() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    lead_source_id = await self._validate_lead_source(
                        cur, tenant_id, lead_source_raw
                    )
                    await self._validate_outreach_source_ids(
                        cur, tenant_id, outreach["outreach_source_ids"]
                    )
                    await cur.execute(
                        """
                        INSERT INTO elevenlabs_channels (
                            tenant_id, channel, agent_id, phone_number_id, label,
                            lead_source_id, bot_enabled, is_active,
                            outreach_enabled, outreach_template_name,
                            outreach_template_language, outreach_template_params,
                            outreach_source_ids
                        )
                        VALUES (%s, %s::conversationchannel, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            channel,
                            agent_id,
                            phone_number_id,
                            label,
                            lead_source_id,
                            bot_enabled,
                            is_active,
                            outreach["outreach_enabled"],
                            outreach["outreach_template_name"],
                            outreach["outreach_template_language"],
                            Jsonb(outreach["outreach_template_params"]),
                            Jsonb(outreach["outreach_source_ids"]),
                        ),
                    )
                    created = await cur.fetchone()
                    row = await self._get_channel_row(cur, tenant_id, str(created["id"]))
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_create)
        except psycopg_errors.UniqueViolation as exc:
            raise BusinessLogicException(
                "A channel mapping for this agent and number already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            ) from exc

        logger.info(
            "ElevenLabs channel created: tenant_id=%s channel_id=%s channel=%s",
            tenant_id,
            row["id"],
            channel,
        )
        return serialize_channel(row)

    async def update_channel(
        self, channel_id: Any, *, tenant_id: str, updates: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Edit a mapping; toggling the WhatsApp bot calls ElevenLabs first."""
        target_id = _coerce_channel_id(channel_id)

        async def _load() -> Dict[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    return await self._get_channel_row(cur, tenant_id, target_id)

        existing = await with_connection_retry(_load)
        channel = _enum_text(existing["channel"])

        new_agent_id = existing["agent_id"]
        if "agent_id" in updates:
            new_agent_id = _normalize_agent_id(updates.get("agent_id"))

        new_phone_number_id = existing["phone_number_id"]
        if "phone_number_id" in updates:
            new_phone_number_id = _normalize_phone_number_id(
                updates.get("phone_number_id"), channel
            )

        new_label = existing["label"]
        if "label" in updates:
            new_label = _normalize_label(updates.get("label"))

        new_is_active = bool(existing["is_active"])
        if "is_active" in updates and updates.get("is_active") is not None:
            new_is_active = bool(updates.get("is_active"))

        new_bot_enabled = bool(existing["bot_enabled"])
        bot_changed = False
        if "bot_enabled" in updates and updates.get("bot_enabled") is not None:
            requested = bool(updates.get("bot_enabled"))
            bot_changed = requested != bool(existing["bot_enabled"])
            if bot_changed and channel != ConversationChannel.WHATSAPP.value:
                raise ValidationException(
                    "Website widget replies are controlled in ElevenLabs; "
                    "the CRM cannot toggle them",
                    field="bot_enabled",
                )
            new_bot_enabled = requested

        if bot_changed:
            api_key = await self._require_api_key(tenant_id)
            await build_elevenlabs_adapter().update_whatsapp_messaging(
                api_key=api_key,
                phone_number_id=str(new_phone_number_id),
                enabled=new_bot_enabled,
            )

        outreach = _resolve_outreach_fields(channel, existing, updates)

        async def _update() -> Dict[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    lead_source_id = existing["lead_source_id"]
                    if "lead_source_id" in updates:
                        lead_source_id = await self._validate_lead_source(
                            cur, tenant_id, updates.get("lead_source_id")
                        )
                    await self._validate_outreach_source_ids(
                        cur, tenant_id, outreach["outreach_source_ids"]
                    )
                    await cur.execute(
                        """
                        UPDATE elevenlabs_channels
                        SET agent_id = %s,
                            phone_number_id = %s,
                            label = %s,
                            lead_source_id = %s,
                            bot_enabled = %s,
                            is_active = %s,
                            outreach_enabled = %s,
                            outreach_template_name = %s,
                            outreach_template_language = %s,
                            outreach_template_params = %s,
                            outreach_source_ids = %s
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (
                            new_agent_id,
                            new_phone_number_id,
                            new_label,
                            lead_source_id,
                            new_bot_enabled,
                            new_is_active,
                            outreach["outreach_enabled"],
                            outreach["outreach_template_name"],
                            outreach["outreach_template_language"],
                            Jsonb(outreach["outreach_template_params"]),
                            Jsonb(outreach["outreach_source_ids"]),
                            target_id,
                            tenant_id,
                        ),
                    )
                    row = await self._get_channel_row(cur, tenant_id, target_id)
                await conn.commit()
            return row

        try:
            row = await with_connection_retry(_update)
        except psycopg_errors.UniqueViolation as exc:
            raise BusinessLogicException(
                "A channel mapping for this agent and number already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            ) from exc

        logger.info(
            "ElevenLabs channel updated: tenant_id=%s channel_id=%s bot_changed=%s",
            tenant_id,
            target_id,
            bot_changed,
        )
        return serialize_channel(row)

    async def delete_channel(self, channel_id: Any, *, tenant_id: str) -> None:
        """Remove a channel mapping; ingested conversations are kept."""
        target_id = _coerce_channel_id(channel_id)

        async def _delete() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "DELETE FROM elevenlabs_channels WHERE id = %s AND tenant_id = %s",
                        (target_id, tenant_id),
                    )
                    if cur.rowcount == 0:
                        raise BusinessLogicException(
                            "Channel not found",
                            error_code=ErrorCode.RESOURCE_NOT_FOUND,
                        )
                await conn.commit()

        await with_connection_retry(_delete)
        logger.info(
            "ElevenLabs channel deleted: tenant_id=%s channel_id=%s",
            tenant_id,
            target_id,
        )


_elevenlabs_service: Optional[ElevenLabsService] = None


def get_elevenlabs_service() -> ElevenLabsService:
    """Return the process-wide ElevenLabs configuration service."""
    global _elevenlabs_service
    if _elevenlabs_service is None:
        _elevenlabs_service = ElevenLabsService()
    return _elevenlabs_service
