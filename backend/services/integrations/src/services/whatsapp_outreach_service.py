"""WhatsApp auto-outreach for new non-chat leads.

When a lead is created outside the website widget / WhatsApp chat flows
(Facebook form, manual CRM entry, future inbound voice calls), this service
sends the tenant's approved Meta template through ElevenLabs' outbound
endpoint. The agent stays silent until the lead replies, then takes over the
conversation with the dynamic variables set here (including ``crm_lead_id``
so the reply webhook attaches to the same lead).

One attempt per lead, claimed in ``whatsapp_outreach`` before any HTTP call
so webhook retries or duplicate creation paths never double-send. All
failures are logged on the outreach row and never propagate to lead creation.
"""

import asyncio
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

from backend.libs.common.exceptions import BusinessLogicException, ErrorCode
from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.field_crypto import decrypt_secret
from backend.services.integrations.src.adapters.elevenlabs import (
    build_elevenlabs_adapter,
)

logger = get_logger(__name__)

# Lead fields a template parameter may pull from (validated again on save).
OUTREACH_PARAM_FIELDS = ("name", "first_name", "phone", "email", "city", "source")

_NON_DIGIT_RE = re.compile(r"\D+")
_NAME_FALLBACK = "there"
_ERROR_MAX_LENGTH = 2000

# Sources that already started a chat themselves never get outreach, even if
# a lead is entered manually under one of them.
_CHAT_SOURCE_TOKENS = ("whatsapp", "widget")

# Keep strong references to fire-and-forget tasks so they are not GC'd mid-flight.
_background_tasks: set = set()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_whatsapp_user_id(phone: Optional[str]) -> Optional[str]:
    """Meta expects country code + digits only (e.g. 923001234567)."""
    digits = _NON_DIGIT_RE.sub("", phone or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if not 8 <= len(digits) <= 15:
        return None
    return digits


def _lead_param_values(lead: Mapping[str, Any]) -> Dict[str, str]:
    name = str(lead.get("name") or "").strip()
    return {
        "name": name,
        "first_name": name.split(" ")[0] if name else "",
        "phone": str(lead.get("phone") or "").strip(),
        "email": str(lead.get("email") or "").strip(),
        "city": str(lead.get("city") or "").strip(),
        "source": str(lead.get("source_name") or "").strip(),
    }


def build_template_params(
    mapping: Any, lead: Mapping[str, Any]
) -> List[Dict[str, Any]]:
    """Render the ordered parameter mapping into Meta body components.

    ``mapping`` is a list of ``{"field": <lead field>, "parameter_name"?: str}``
    entries; positional templates omit ``parameter_name``. Empty name values
    fall back to a friendly placeholder; any other empty value fails the send.
    """
    if not mapping:
        return []
    if not isinstance(mapping, list):
        raise BusinessLogicException(
            "Stored template parameter mapping is invalid",
            error_code=ErrorCode.INTERNAL_ERROR,
        )
    values = _lead_param_values(lead)
    parameters: List[Dict[str, Any]] = []
    for entry in mapping:
        if not isinstance(entry, Mapping):
            raise BusinessLogicException(
                "Stored template parameter mapping is invalid",
                error_code=ErrorCode.INTERNAL_ERROR,
            )
        field = str(entry.get("field") or "").strip()
        if field not in OUTREACH_PARAM_FIELDS:
            raise BusinessLogicException(
                f"Unknown template parameter field '{field}'",
                error_code=ErrorCode.INTERNAL_ERROR,
            )
        value = values.get(field, "")
        if not value and field in ("name", "first_name"):
            value = _NAME_FALLBACK
        if not value:
            raise BusinessLogicException(
                f"Lead has no {field} value for the template parameter",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
            )
        parameter: Dict[str, Any] = {"type": "text", "text": value}
        parameter_name = str(entry.get("parameter_name") or "").strip()
        if parameter_name:
            parameter["parameter_name"] = parameter_name
        parameters.append(parameter)
    if not parameters:
        return []
    return [{"type": "body", "parameters": parameters}]


def build_dynamic_variables(lead: Mapping[str, Any]) -> Dict[str, Any]:
    """Values the agent needs once the lead replies (template params are NOT
    exposed to the agent, so everything is passed again here)."""
    variables: Dict[str, Any] = {"crm_lead_id": str(lead["lead_id"])}
    name = str(lead.get("name") or "").strip()
    if name:
        variables["customer_name"] = name
    for key, column in (
        ("lead_phone", "phone"),
        ("lead_email", "email"),
        ("lead_source", "source_name"),
    ):
        value = str(lead.get(column) or "").strip()
        if value:
            variables[key] = value
    return variables


def source_allows_outreach(
    source_id: Any,
    source_name: Optional[str],
    source_slug: Optional[str],
    allowed_source_ids: Any,
) -> bool:
    """Per-source outreach rule: empty allowlist = every non-chat source.

    Chat sources (WhatsApp / web widget) are always excluded — those leads
    already opened the conversation themselves.
    """
    label = f"{source_name or ''} {source_slug or ''}".lower()
    if any(token in label for token in _CHAT_SOURCE_TOKENS):
        return False
    if isinstance(allowed_source_ids, list) and allowed_source_ids:
        return str(source_id or "") in {str(entry) for entry in allowed_source_ids}
    return True


class WhatsAppOutreachService:
    """Sends the configured outreach template once per newly created lead."""

    async def _load_context(
        self, tenant_id: str, lead_id: str
    ) -> Optional[Mapping[str, Any]]:
        """Lead + first outreach-enabled WhatsApp channel + workspace key.

        Requires the channel bot to be enabled (a paused bot would leave the
        lead's reply unanswered) and webhook ingestion to be active.
        """

        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT l.id AS lead_id, l.name, l.email, l.phone, l.city,
                               l.source_id,
                               s.name AS source_name, s.slug AS source_slug,
                               c.id AS channel_id, c.agent_id, c.phone_number_id,
                               c.outreach_template_name, c.outreach_template_language,
                               c.outreach_template_params, c.outreach_source_ids,
                               w.api_key_enc
                        FROM leads l
                        LEFT JOIN lead_sources s
                          ON s.id = l.source_id AND s.tenant_id = l.tenant_id
                        JOIN elevenlabs_channels c
                          ON c.tenant_id = l.tenant_id
                         AND c.channel = 'whatsapp'::conversationchannel
                         AND c.is_active = true
                         AND c.outreach_enabled = true
                         AND c.bot_enabled = true
                        JOIN elevenlabs_workspaces w
                          ON w.tenant_id = l.tenant_id AND w.is_active = true
                        WHERE l.id = %s AND l.tenant_id = %s
                        ORDER BY c.created_at ASC
                        LIMIT 1
                        """,
                        (lead_id, tenant_id),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def _claim_attempt(
        self,
        tenant_id: str,
        lead_id: str,
        context: Mapping[str, Any],
        user_id: str,
    ) -> Optional[str]:
        """Insert the pending outreach row; None means already attempted."""

        async def _insert() -> Optional[str]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO whatsapp_outreach (
                            tenant_id, lead_id, channel_id, template_name,
                            template_language, whatsapp_user_id, status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'pending')
                        ON CONFLICT ON CONSTRAINT uq_whatsapp_outreach_lead DO NOTHING
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            lead_id,
                            str(context["channel_id"]),
                            context["outreach_template_name"],
                            context["outreach_template_language"],
                            user_id,
                        ),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return str(row["id"]) if row else None

        return await with_connection_retry(_insert)

    async def _finish_attempt(
        self,
        outreach_id: str,
        *,
        status: str,
        conversation_id: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE whatsapp_outreach
                        SET status = %s,
                            external_conversation_id = %s,
                            error_message = %s,
                            sent_at = %s
                        WHERE id = %s
                        """,
                        (
                            status,
                            conversation_id,
                            error_message[:_ERROR_MAX_LENGTH] if error_message else None,
                            _utcnow() if status == "sent" else None,
                            outreach_id,
                        ),
                    )
                await conn.commit()

        await with_connection_retry(_update)

    async def _record_event_safe(
        self,
        tenant_id: str,
        lead_id: str,
        *,
        event_type: str,
        description: str,
        payload: Dict[str, Any],
    ) -> None:
        """Journey event; never let logging break the outreach flow."""
        try:
            from backend.services.leads.src.services.lead_service import (
                get_lead_service,
            )

            await get_lead_service().record_event(
                lead_id,
                tenant_id=tenant_id,
                event_type=event_type,
                event_source="system",
                actor_id=None,
                description=description,
                payload=payload,
            )
        except Exception:  # noqa: BLE001 - best-effort journaling
            logger.exception(
                "Outreach journey event failed: tenant_id=%s lead_id=%s event=%s",
                tenant_id,
                lead_id,
                event_type,
            )

    async def send_for_new_lead(self, *, tenant_id: str, lead_id: str) -> None:
        """Send the outreach template for a freshly created lead, if eligible."""
        context = await self._load_context(tenant_id, lead_id)
        if context is None:
            return
        if not source_allows_outreach(
            context.get("source_id"),
            context.get("source_name"),
            context.get("source_slug"),
            context.get("outreach_source_ids"),
        ):
            logger.info(
                "Outreach skipped (source rule): tenant_id=%s lead_id=%s source=%s",
                tenant_id,
                lead_id,
                context.get("source_name"),
            )
            return
        if not context["api_key_enc"]:
            logger.info(
                "Outreach skipped (no API key): tenant_id=%s lead_id=%s",
                tenant_id,
                lead_id,
            )
            return
        user_id = normalize_whatsapp_user_id(context.get("phone"))
        if user_id is None:
            logger.info(
                "Outreach skipped (no usable WhatsApp phone): tenant_id=%s lead_id=%s",
                tenant_id,
                lead_id,
            )
            return

        outreach_id = await self._claim_attempt(tenant_id, lead_id, context, user_id)
        if outreach_id is None:
            return  # already attempted for this lead

        template_name = str(context["outreach_template_name"])
        try:
            api_key = decrypt_secret(context["api_key_enc"])
            template_params = build_template_params(
                context["outreach_template_params"], context
            )
            conversation_id = await build_elevenlabs_adapter().send_whatsapp_outbound_message(
                api_key=api_key,
                phone_number_id=str(context["phone_number_id"]),
                user_id=user_id,
                agent_id=str(context["agent_id"]),
                template_name=template_name,
                template_language_code=str(context["outreach_template_language"]),
                template_params=template_params,
                dynamic_variables=build_dynamic_variables(context),
            )
        except Exception as exc:  # noqa: BLE001 - record and swallow, never raise
            logger.warning(
                "WhatsApp outreach failed: tenant_id=%s lead_id=%s error=%s",
                tenant_id,
                lead_id,
                exc,
            )
            await self._finish_attempt(outreach_id, status="failed", error_message=str(exc))
            await self._record_event_safe(
                tenant_id,
                lead_id,
                event_type="whatsapp.outreach_failed",
                description="WhatsApp outreach message failed",
                payload={"template": template_name, "error": str(exc)[:500]},
            )
            return

        await self._finish_attempt(
            outreach_id, status="sent", conversation_id=conversation_id
        )
        await self._record_event_safe(
            tenant_id,
            lead_id,
            event_type="whatsapp.outreach_sent",
            description=f"WhatsApp outreach message sent ({template_name})",
            payload={
                "template": template_name,
                "whatsapp_user_id": user_id,
                "external_conversation_id": conversation_id,
            },
        )
        logger.info(
            "WhatsApp outreach sent: tenant_id=%s lead_id=%s conversation_id=%s",
            tenant_id,
            lead_id,
            conversation_id,
        )

    async def mark_replied(
        self,
        *,
        tenant_id: str,
        lead_id: str,
        external_conversation_id: str,
    ) -> None:
        """Flag the outreach as replied when its conversation comes back in."""

        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE whatsapp_outreach
                        SET status = 'replied', replied_at = %s
                        WHERE tenant_id = %s AND status = 'sent'
                          AND (external_conversation_id = %s OR lead_id = %s::uuid)
                        """,
                        (_utcnow(), tenant_id, external_conversation_id, lead_id),
                    )
                await conn.commit()

        await with_connection_retry(_update)


_whatsapp_outreach_service: Optional[WhatsAppOutreachService] = None


def get_whatsapp_outreach_service() -> WhatsAppOutreachService:
    """Return the process-wide WhatsApp outreach service."""
    global _whatsapp_outreach_service
    if _whatsapp_outreach_service is None:
        _whatsapp_outreach_service = WhatsAppOutreachService()
    return _whatsapp_outreach_service


def schedule_outreach_for_new_lead(tenant_id: str, lead_id: str) -> None:
    """Fire-and-forget outreach so lead creation never waits on ElevenLabs."""

    async def _run() -> None:
        try:
            await get_whatsapp_outreach_service().send_for_new_lead(
                tenant_id=tenant_id, lead_id=lead_id
            )
        except Exception:  # noqa: BLE001 - background task must never crash
            logger.exception(
                "WhatsApp outreach task failed: tenant_id=%s lead_id=%s",
                tenant_id,
                lead_id,
            )

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop (sync scripts / tests): outreach is an online-only path.
        return
    task = loop.create_task(_run())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)