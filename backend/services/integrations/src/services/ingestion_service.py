"""ElevenLabs webhook ingestion.

Verifies the HMAC signature over the raw request body, claims the event in
``webhook_events`` for idempotency, resolves the channel + contact, finds or
creates the lead (capturing tracking attribution from widget dynamic variables
and WhatsApp prefilled first messages), persists the conversation and
transcript, records a lead journey event and reports whether audio should be
synced in the background. Routers stay thin; all writes commit here.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional
from uuid import UUID

from psycopg.types.json import Jsonb

from backend.libs.common.config import get_config
from backend.libs.common.exceptions import (
    AuthenticationException,
    BusinessLogicException,
    ConfigurationException,
    ErrorCode,
    HUPlatformException,
    InfrastructureException,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.integration import WORKSPACE_COLUMNS
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.field_crypto import decrypt_secret
from backend.services.integrations.src.adapters.elevenlabs import (
    build_elevenlabs_adapter,
)
from backend.services.integrations.src.services.source_resolution import (
    describe_source,
    ensure_default_channel_source,
    is_unattributed_source,
    resolve_attribution_source,
)
from backend.services.leads.src.services.attribution import parse_attribution
from backend.services.leads.src.services.lead_service import get_lead_service

logger = get_logger(__name__)

_PROVIDER = "elevenlabs"
_TRANSCRIPTION_EVENT = "post_call_transcription"
_PROCESSING_STALE_MINUTES = 10
_MAX_ERROR_LENGTH = 500
_MAX_SUMMARY_LENGTH = 20000
_MAX_BODY_LENGTH = 20000
_MAX_PAYLOAD_STRING = 255

_CHANNEL_SELECT = (
    "SELECT id, channel, agent_id, phone_number_id, label, lead_source_id, "
    "bot_enabled, is_active FROM elevenlabs_channels"
)

_NAME_KEYS = (
    "name",
    "full_name",
    "customer_name",
    "contact_name",
    "user_name",
    "client_name",
    "lead_name",
)
_EMAIL_KEYS = (
    "email",
    "email_address",
    "customer_email",
    "e_mail",
    "contact_email",
    "user_email",
)
_PHONE_KEYS = (
    "phone",
    "phone_number",
    "customer_phone",
    "customer_phone_number",
    "mobile",
    "mobile_number",
    "contact_phone",
    "whatsapp_number",
)
_EXTERNAL_ID_KEYS = (
    "external_user_id",
    "visitor_id",
    "user_id",
    "contact_id",
    "customer_id",
)
_CRM_LEAD_ID_KEYS = ("crm_lead_id", "lead_id", "crm_id")
_WIDGET_SOURCE_TOKENS = ("widget", "website", "web", "embed", "chat")
# Widget dynamic variables are echoed into the webhook. Drop contact/identity
# variables (handled separately) and ElevenLabs' built-in system__/secret__
# variables before handing the rest to the attribution parser.
_ATTRIBUTION_SKIP_KEYS = frozenset(
    _NAME_KEYS
    + _EMAIL_KEYS
    + _PHONE_KEYS
    + _EXTERNAL_ID_KEYS
    + _CRM_LEAD_ID_KEYS
    + ("first_name", "last_name", "given_name", "family_name", "surname")
)
_ATTRIBUTION_SKIP_PREFIXES = ("system__", "secret__")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_NON_DIGIT_RE = re.compile(r"\D")
_FIND_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_LABEL_RE = re.compile(
    r"(?:phone|mobile|number|whatsapp|contact|cell|call me|\u0631\u0642\u0645|\u0641\u0648\u0646|\u0646\u0645\u0628\u0631)"
    r"[\s:=\-]*(?:number|no\.?|#)?[\s:=\-]*"
    r"((?:\+|00)?\(?\d[\d\s\-().]{7,18}\d)",
    re.IGNORECASE,
)
_PHONE_CANDIDATE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\+|00)?\(?\d[\d\s\-().]{7,18}\d(?![A-Za-z0-9])"
)
_NAME_TOKEN_RE = re.compile(r"^[^\W\d_][\w'\u2019.\-]*$", re.UNICODE)
_NAME_QUESTION_RE = re.compile(
    r"(?:\bwhat(?:'s| is)\s+your\s+(?:full\s+)?name\b"
    r"|\bmay\s+i\s+(?:have|know|ask)\s+your\s+name\b"
    r"|\b(?:can|could)\s+i\s+(?:get|have|know)\s+your\s+name\b"
    r"|\byour\s+(?:full\s+)?name\b"
    r"|\bname\s+please\b"
    r"|\bwhat\s+should\s+i\s+call\s+you\b)",
    re.IGNORECASE,
)
_NAME_MENTION_RE = re.compile(
    r"\b(?:my\s+name(?:'s| is)|name(?:'s| is)|i'?m|i\s+am|this\s+is|that'?s|it'?s|its"
    r"|you\s+can\s+call\s+me|call\s+me)\s+"
    r"([^\W\d_][\w'\u2019.\-]*(?:\s+[^\W\d_][\w'\u2019.\-]*){0,3})",
    re.IGNORECASE,
)
_NAME_REPLY_PREFIX_RE = re.compile(
    r"^(?:(?:yes|yeah|yep|sure|ok|okay|alright|right|well|hi|hello|hey)[\s,]+)*"
    r"(?:(?:my\s+name(?:'s| is)|name(?:'s| is)|i'?m|i\s+am|this\s+is|that'?s|it'?s|its"
    r"|you\s+can\s+call\s+me|call\s+me)\s+)?",
    re.IGNORECASE,
)
_SUMMARY_NAME_PATTERNS = (
    re.compile(r"\bthe\s+user,\s*([^,.;:()\n]{1,60}?)\s*[,.;:\n]", re.IGNORECASE),
    re.compile(r"\bcollected\s+([^,.;:()\n]{1,60}?)['\u2019]s\s+name\b", re.IGNORECASE),
    re.compile(
        r"\b(?:the\s+)?(?:user|customer|visitor|caller|lead)['\u2019]s\s+name\s+is\s+([^,.;:()\n]{1,60})",
        re.IGNORECASE,
    ),
    re.compile(r"\bcollected\s+(?:the\s+)?name\s+([^,.;:()\n]{1,60})", re.IGNORECASE),
    re.compile(r"\bname\s*[:=]\s*([^,.;:()\n]{1,60})", re.IGNORECASE),
)
_NAME_STOPWORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "so", "yes", "yeah", "yep",
        "no", "nope", "ok", "okay", "hi", "hello", "hey", "thanks", "thank",
        "you", "your", "yours", "i", "im", "am", "is", "are", "was", "were",
        "it", "its", "this", "that", "these", "those", "my", "me", "we", "our",
        "us", "they", "them", "their", "he", "she", "his", "her", "name",
        "names", "calling", "called", "looking", "interested", "need", "needs",
        "want", "wants", "just", "here", "there", "what", "when", "where",
        "which", "who", "how", "why", "can", "could", "would", "should", "do",
        "does", "did", "have", "has", "had", "not", "very", "really", "please",
        "from", "for", "with", "about", "speaking", "based", "using", "trying",
        "planning", "considering", "contact", "number", "phone", "email", "time",
        "meeting", "schedule", "demo", "pricing", "price", "automation", "lead",
        "leads", "assistant", "agent", "user", "customer", "sure", "fine", "good",
        "great", "alright", "right", "well", "um", "uh", "hmm", "sir", "madam",
        "mr", "mrs", "ms", "dr", "of", "in", "on", "to", "at", "by", "as", "if",
        "then", "than", "also",
    }
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _enum_text(value: Any) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value or "")


def _clean_text(value: Any, max_length: int = 255) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    text = " ".join(str(value).split())
    if not text:
        return None
    return text[:max_length]


def _clean_multiline(value: Any, max_length: int) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:max_length]


def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_datetime(value: Any) -> Optional[datetime]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            if float(value) > 0:
                return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            ts = float(text)
            if ts > 0:
                return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            pass
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _non_negative_int(value: Any) -> Optional[int]:
    number = _to_float(value)
    if number is None or number < 0:
        return None
    return int(round(number))


def _valid_uuid(value: Any) -> Optional[str]:
    if value is None:
        return None
    try:
        return str(UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def _norm_key(key: Any) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", str(key or "").strip().lower())
    return text.strip("_")


def _scalarize(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip()
        return text[:2000] if text else None
    if isinstance(value, (list, tuple)):
        parts = [
            str(item).strip()
            for item in value
            if isinstance(item, (str, int, float)) and not isinstance(item, bool) and str(item).strip()
        ]
        return ", ".join(parts)[:2000] if parts else None
    return None


def _unwrap_collected(results: Any) -> Dict[str, Any]:
    """Normalise ``data_collection_results`` into ``{snake_key: scalar}``."""
    collected: Dict[str, Any] = {}
    if not isinstance(results, dict):
        return collected
    for raw_key, raw_value in results.items():
        value = raw_value.get("value") if isinstance(raw_value, dict) and "value" in raw_value else raw_value
        scalar = _scalarize(value)
        key = _norm_key(raw_key)
        if key and scalar is not None:
            collected[key] = scalar
    return collected


def _unwrap_dynamic(variables: Any) -> Dict[str, Any]:
    """Normalise widget dynamic variables into ``{snake_key: scalar}``."""
    dynamic: Dict[str, Any] = {}
    if not isinstance(variables, dict):
        return dynamic
    for raw_key, raw_value in variables.items():
        scalar = _scalarize(raw_value)
        key = _norm_key(raw_key)
        if key and scalar is not None:
            dynamic[key] = scalar
    return dynamic


def _first_value(mapping: Mapping[str, Any], keys: tuple) -> Optional[str]:
    for key in keys:
        value = mapping.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _normalize_name(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = " ".join(str(value).split())
    return text[:200] if text else None


def _normalize_email(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = str(value).strip().lower()
    if not text or len(text) > 255 or not _EMAIL_RE.match(text):
        return None
    return text


def _normalize_phone(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).strip()
    if not raw:
        return None
    digits = _NON_DIGIT_RE.sub("", raw)
    if len(digits) < 5:
        return None
    cleaned = f"+{digits}" if raw.startswith("+") else digits
    return cleaned[:50]


def _sanitize_files(files: List[Any]) -> List[Any]:
    sanitized: List[Any] = []
    for item in files[:10]:
        if isinstance(item, str):
            text = item.strip()
            if text:
                sanitized.append(text[:500])
            continue
        if not isinstance(item, dict):
            continue
        entry: Dict[str, Any] = {}
        for key in (
            "file_id",
            "id",
            "name",
            "file_name",
            "mime_type",
            "content_type",
            "size_bytes",
            "size",
            "url",
        ):
            val = item.get(key)
            if isinstance(val, str):
                trimmed = val.strip()
                if trimmed:
                    entry[key] = trimmed[:500]
            elif isinstance(val, (int, float, bool)):
                entry[key] = val
        if entry:
            sanitized.append(entry)
    return sanitized


def _compact_payload(
    payload: Mapping[str, Any], event_type: str, data: Mapping[str, Any]
) -> Dict[str, Any]:
    """Keep only scalar identifiers for ignored events (skip base64 audio etc.)."""
    summary_data: Dict[str, Any] = {}
    for key in ("conversation_id", "agent_id", "status"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            summary_data[key] = value.strip()[:_MAX_PAYLOAD_STRING]
    event_ts = payload.get("event_timestamp")
    if isinstance(event_ts, str):
        event_ts = event_ts[:64]
    elif not isinstance(event_ts, (int, float)):
        event_ts = None
    return {"type": event_type, "event_timestamp": event_ts, "data": summary_data}


def _detect_channel(
    whatsapp_meta: Mapping[str, Any],
    initiation_source: Optional[str],
    channel_hint: Optional[str] = None,
) -> Optional[str]:
    if whatsapp_meta:
        return "whatsapp"
    candidates = [(initiation_source or "").lower(), (channel_hint or "").lower()]
    for source in candidates:
        if "whatsapp" in source:
            return "whatsapp"
    for source in candidates:
        if any(token in source for token in _WIDGET_SOURCE_TOKENS):
            return "website"
    return None


def _channel_hint_from_dynamic(variables: Mapping[str, Any]) -> Optional[str]:
    for key, value in variables.items():
        if _norm_key(key) != "system_channel":
            continue
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _normalize_transcript_phone(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).strip()
    if not raw:
        return None
    digits = _NON_DIGIT_RE.sub("", raw)
    if raw.startswith("00"):
        digits = digits[2:]
        if len(digits) < 10 or len(digits) > 15:
            return None
        return f"+{digits}"
    if len(digits) < 10 or len(digits) > 15:
        return None
    return f"+{digits}" if raw.startswith("+") else digits


def _extract_text_contact(text: str) -> tuple:
    """Pull an email and/or phone number out of free-form user text."""
    email = None
    match = _FIND_EMAIL_RE.search(text)
    if match:
        email = _normalize_email(match.group(0))
    scrubbed = _FIND_EMAIL_RE.sub(" ", text)
    phone = None
    for label_match in _PHONE_LABEL_RE.finditer(scrubbed):
        phone = _normalize_transcript_phone(label_match.group(1))
        if phone:
            break
    if not phone:
        fallback = None
        for candidate in _PHONE_CANDIDATE_RE.finditer(scrubbed):
            raw = candidate.group(0)
            normalized = _normalize_transcript_phone(raw)
            if not normalized:
                continue
            if raw.strip().startswith(("+", "00")):
                phone = normalized
                break
            if fallback is None:
                fallback = normalized
        if phone is None:
            phone = fallback
    return email, phone


def _extract_contact_from_transcript(transcript: List[Any]) -> tuple:
    """Extract email/phone the customer shared during the conversation."""
    email = None
    phone = None
    for turn in transcript:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip().lower()
        if role not in ("user", "human", "customer"):
            continue
        message = turn.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        found_email, found_phone = _extract_text_contact(message)
        if not email and found_email:
            email = found_email
        if not phone and found_phone:
            phone = found_phone
        if email and phone:
            break
    return email, phone


def _clean_name_candidate(raw: Any) -> Optional[str]:
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip().strip("\"'")
    if not text or '@' in text or any(ch.isdigit() for ch in text):
        return None
    tokens: List[str] = []
    for piece in text.split():
        token = piece.strip("\"'.,!?;:()[]*")
        if not token:
            continue
        lower = token.lower()
        if lower.endswith(("'s", "\u2019s")):
            token = token[:-2]
            lower = token.lower()
        if not token or lower in _NAME_STOPWORDS:
            break
        if not _NAME_TOKEN_RE.match(token):
            break
        tokens.append(token)
        if len(tokens) >= 4:
            break
    if not tokens:
        return None
    name = " ".join(tokens)
    return name[:200] if name else None


def _extract_name_from_mention(message: str) -> Optional[str]:
    for match in _NAME_MENTION_RE.finditer(message):
        candidate = _clean_name_candidate(match.group(1))
        if candidate:
            return candidate
    return None


def _extract_name_from_transcript(transcript: List[Any]) -> Optional[str]:
    if not isinstance(transcript, list):
        return None
    agent_asked_name = False
    for turn in transcript:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip().lower()
        message = turn.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        if role in ("agent", "assistant", "ai"):
            agent_asked_name = bool(_NAME_QUESTION_RE.search(message))
            continue
        if role not in ("user", "human", "customer"):
            continue
        found = _extract_name_from_mention(message)
        if not found and agent_asked_name:
            stripped = _NAME_REPLY_PREFIX_RE.sub("", message, count=1).strip()
            if stripped:
                found = _clean_name_candidate(stripped)
        if found:
            return found
        agent_asked_name = False
    return None


def _extract_name_from_summary(summary: Optional[str]) -> Optional[str]:
    if not summary:
        return None
    for pattern in _SUMMARY_NAME_PATTERNS:
        for match in pattern.finditer(summary):
            candidate = _clean_name_candidate(match.group(1))
            if candidate:
                return candidate
    return None


def _extract_name_fallback(
    summary: Optional[str], transcript: List[Any]
) -> Optional[str]:
    """Find the visitor's name from the chat summary or transcript."""
    return _extract_name_from_transcript(transcript) or _extract_name_from_summary(summary)


def _can_relabel_source(
    *,
    current_slug: Optional[str],
    current_name: Optional[str],
    new_slug: Optional[str],
    new_name: Optional[str],
    channel: str,
) -> bool:
    """Whether an existing lead's source may follow new attribution.

    Legacy generic defaults are always replaceable. Auto-mapped platform
    sources (e.g. ``Facebook - Web Widget``) may switch to another mapped
    platform source for the same channel form; custom sources such as ``SEO``
    or form sources are left untouched.
    """
    if is_unattributed_source(current_slug, current_name):
        return True
    channel_form = "whatsapp" if channel == "whatsapp" else "widget"
    current_platform, current_form = describe_source(
        {"slug": current_slug, "name": current_name}
    )
    new_platform, new_form = describe_source({"slug": new_slug, "name": new_name})
    return bool(
        current_platform
        and current_form == channel_form
        and new_platform
        and new_form == channel_form
    )


def _normalize_attribution_key(key: Any) -> str:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key or "").strip())
    return _norm_key(text)


def _is_attribution_key(key: Any) -> bool:
    raw = str(key or "").strip().lower()
    if not raw or raw.startswith(_ATTRIBUTION_SKIP_PREFIXES):
        return False
    return _normalize_attribution_key(key) not in _ATTRIBUTION_SKIP_KEYS


def _first_inbound_message(transcript: List[Any]) -> Optional[str]:
    """Return the first user turn text (prefilled wa.me link ends up here)."""
    for turn in transcript:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip().lower()
        if role not in ("user", "human", "customer"):
            continue
        message = turn.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:_MAX_BODY_LENGTH]
    return None


def _build_attribution_input(
    *,
    dynamic_variables: Mapping[str, Any],
    whatsapp_meta: Mapping[str, Any],
    metadata: Mapping[str, Any],
    first_inbound_message: Optional[str],
) -> Dict[str, Any]:
    """Collect raw tracking inputs that ElevenLabs echoes in the webhook."""
    source: Dict[str, Any] = {}
    for key, value in dynamic_variables.items():
        if value is None or not _is_attribution_key(key):
            continue
        source[str(key)] = value
    for container in (whatsapp_meta, metadata):
        if not isinstance(container, Mapping):
            continue
        referral = container.get("referral") or container.get("whatsapp_referral")
        if isinstance(referral, Mapping):
            source["referral"] = dict(referral)
            break
    if first_inbound_message:
        source["message"] = first_inbound_message
    return source


def _voice_duration(
    parsed: List[Mapping[str, Any]],
    index: int,
    time_val: Optional[float],
    total_duration: Optional[int],
) -> int:
    if time_val is None:
        return 0
    for nxt in parsed[index + 1:]:
        next_time = nxt["time"]
        if next_time is not None and next_time >= time_val:
            return max(0, int(round(next_time - time_val)))
    if total_duration is not None:
        return max(0, int(round(total_duration - time_val)))
    return 0


def _build_messages(
    transcript: List[Any],
    *,
    started_at: datetime,
    ended_at: Optional[datetime],
    duration: Optional[int],
) -> List[Dict[str, Any]]:
    parsed: List[Dict[str, Any]] = []
    for raw in transcript:
        if not isinstance(raw, dict):
            continue
        role = str(raw.get("role") or "").strip().lower()
        raw_message = raw.get("message")
        body_text = str(raw_message).strip() if raw_message is not None else ""
        if len(body_text) > _MAX_BODY_LENGTH:
            body_text = body_text[:_MAX_BODY_LENGTH]
        time_val = _to_float(raw.get("time_in_call_secs"))
        if time_val is not None and time_val < 0:
            time_val = 0.0
        source_medium = _clean_text(raw.get("source_medium"), 30)
        if source_medium:
            source_medium = source_medium.lower()
        file_inputs = raw.get("file_inputs") if isinstance(raw.get("file_inputs"), list) else []
        tool_calls = raw.get("tool_calls") if isinstance(raw.get("tool_calls"), list) else []
        parsed.append(
            {
                "role": role,
                "body": body_text or None,
                "time": time_val,
                "source_medium": source_medium,
                "files": _sanitize_files(file_inputs),
                "tool_call_count": len(tool_calls),
            }
        )

    messages: List[Dict[str, Any]] = []
    for index, turn in enumerate(parsed):
        role = turn["role"]
        if role in ("user", "human", "customer"):
            direction, sender = "inbound", "contact"
        elif role in ("agent", "assistant", "ai"):
            direction, sender = "outbound", "agent"
        else:
            direction, sender = "outbound", "system"

        body = turn["body"]
        source_medium = turn["source_medium"]
        files = turn["files"]
        if (
            not body
            and not files
            and role not in ("user", "human", "customer", "agent", "assistant", "ai")
        ):
            continue  # drop empty tool/system noise

        if source_medium in ("audio", "voice"):
            kind = "voice"
        elif files and not body:
            kind = "file"
        else:
            kind = "text"

        time_val = turn["time"]
        if time_val is not None:
            sent_at = started_at + timedelta(seconds=float(time_val))
        else:
            sent_at = ended_at or started_at

        msg_duration = None
        if kind == "voice":
            msg_duration = _voice_duration(parsed, index, time_val, duration)

        attachment_metadata = {"files": files} if files else {}
        meta: Dict[str, Any] = {}
        if time_val is not None:
            meta["time_in_call_secs"] = round(float(time_val), 3)
        if turn["tool_call_count"]:
            meta["tool_call_count"] = turn["tool_call_count"]

        messages.append(
            {
                "direction": direction,
                "sender": sender,
                "kind": kind,
                "body": body,
                "sequence": len(messages),
                "sent_at": sent_at,
                "duration_seconds": msg_duration,
                "source_medium": source_medium,
                "attachment_metadata": attachment_metadata,
                "metadata": meta,
            }
        )
    return messages


class IngestionService:
    """Verify, deduplicate and persist ElevenLabs conversation webhooks."""

    # ------------------------------------------------------------------
    # Webhook event bookkeeping
    # ------------------------------------------------------------------

    async def _load_workspace(self, token: str) -> Optional[Mapping[str, Any]]:
        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {WORKSPACE_COLUMNS} FROM elevenlabs_workspaces WHERE webhook_token = %s",
                        (token,),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    @staticmethod
    def _parse_payload(raw_body: bytes) -> Dict[str, Any]:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValidationException("Webhook payload is not valid JSON") from exc
        if not isinstance(payload, dict):
            raise ValidationException("Webhook payload must be a JSON object")
        return payload

    async def _record_ignored(
        self,
        tenant_id: str,
        event_type: str,
        external_event_id: str,
        payload: Mapping[str, Any],
    ) -> None:
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        compact = _compact_payload(payload, event_type, data)

        async def _insert() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO webhook_events (
                            tenant_id, provider, event_type, external_event_id,
                            status, attempts, payload, processed_at
                        )
                        VALUES (%s, %s, %s, %s, 'ignored', 1, %s, now())
                        ON CONFLICT (tenant_id, provider, event_type, external_event_id)
                        DO NOTHING
                        """,
                        (tenant_id, _PROVIDER, event_type, external_event_id, Jsonb(compact)),
                    )
                await conn.commit()

        await with_connection_retry(_insert)

    async def _claim_event(
        self,
        tenant_id: str,
        event_type: str,
        external_event_id: str,
        payload: Mapping[str, Any],
    ) -> Optional[str]:
        """Return the event id to process, or None when it is a duplicate."""

        async def _claim() -> Optional[str]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO webhook_events (
                            tenant_id, provider, event_type, external_event_id,
                            status, attempts, payload
                        )
                        VALUES (%s, %s, %s, %s, 'processing', 1, %s)
                        ON CONFLICT (tenant_id, provider, event_type, external_event_id)
                        DO NOTHING
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            _PROVIDER,
                            event_type,
                            external_event_id,
                            Jsonb(payload),
                        ),
                    )
                    inserted = await cur.fetchone()
                    if inserted is not None:
                        await conn.commit()
                        return str(inserted["id"])

                    await cur.execute(
                        """
                        SELECT id, status, updated_at
                        FROM webhook_events
                        WHERE tenant_id = %s AND provider = %s
                          AND event_type = %s AND external_event_id = %s
                        FOR UPDATE
                        """,
                        (tenant_id, _PROVIDER, event_type, external_event_id),
                    )
                    existing = await cur.fetchone()
                    if existing is None:
                        await conn.commit()
                        return None
                    if existing["status"] in ("processed", "ignored"):
                        await conn.commit()
                        return None
                    stale_before = _utcnow() - timedelta(minutes=_PROCESSING_STALE_MINUTES)
                    updated_at = existing["updated_at"]
                    if (
                        existing["status"] == "processing"
                        and updated_at is not None
                        and updated_at > stale_before
                    ):
                        await conn.commit()
                        return None
                    await cur.execute(
                        """
                        UPDATE webhook_events
                        SET status = 'processing',
                            attempts = attempts + 1,
                            error_message = NULL,
                            processed_at = NULL,
                            payload = %s
                        WHERE id = %s
                        RETURNING id
                        """,
                        (Jsonb(payload), existing["id"]),
                    )
                    claimed = await cur.fetchone()
                await conn.commit()
            return str(claimed["id"]) if claimed else None

        return await with_connection_retry(_claim)

    async def _mark_processed(
        self, event_id: str, lead_id: str, conversation_id: str
    ) -> None:
        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE webhook_events
                        SET status = 'processed', lead_id = %s, conversation_id = %s,
                            error_message = NULL, processed_at = now()
                        WHERE id = %s
                        """,
                        (lead_id, conversation_id, event_id),
                    )
                await conn.commit()

        try:
            await with_connection_retry(_update)
        except Exception as exc:  # noqa: BLE001 - audit failures stay non-fatal
            logger.warning(
                "Could not mark webhook event processed: event_id=%s error=%s",
                event_id,
                exc,
            )

    async def _mark_failed(self, event_id: str, message: str) -> None:
        text = " ".join(str(message or "").split())[:_MAX_ERROR_LENGTH] or "Ingestion failed"

        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE webhook_events
                        SET status = 'failed', error_message = %s, processed_at = NULL
                        WHERE id = %s
                        """,
                        (text, event_id),
                    )
                await conn.commit()

        try:
            await with_connection_retry(_update)
        except Exception as exc:  # noqa: BLE001 - never mask the original failure
            logger.warning(
                "Could not mark webhook event failed: event_id=%s error=%s",
                event_id,
                exc,
            )

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    async def process_webhook(
        self,
        *,
        webhook_token: str,
        raw_body: bytes,
        signature_header: Optional[str],
    ) -> Dict[str, Any]:
        """Signature-verify, deduplicate and ingest one ElevenLabs webhook."""
        token = (webhook_token or "").strip()
        if not token or len(token) > 96:
            raise BusinessLogicException(
                "Unknown ElevenLabs webhook", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        workspace = await self._load_workspace(token)
        if workspace is None:
            raise BusinessLogicException(
                "Unknown ElevenLabs webhook", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        tenant_id = str(workspace["tenant_id"])
        if not workspace["is_active"]:
            raise BusinessLogicException(
                "ElevenLabs integration is disabled for this workspace",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                http_status=403,
            )
        if not workspace["webhook_secret_enc"]:
            raise ConfigurationException(
                "ElevenLabs webhook signing secret is not configured",
                config_key="webhook_secret",
                http_status=503,
            )
        try:
            secret = decrypt_secret(workspace["webhook_secret_enc"])
        except ConfigurationException as exc:
            raise ConfigurationException(
                "ElevenLabs webhook signing secret could not be decrypted; re-save it",
                config_key="webhook_secret",
                http_status=503,
            ) from exc
        if not secret:
            raise ConfigurationException(
                "ElevenLabs webhook signing secret is not configured",
                config_key="webhook_secret",
                http_status=503,
            )

        adapter = build_elevenlabs_adapter()
        if not adapter.verify_signature(
            secret=secret, header=signature_header, raw_body=raw_body
        ):
            logger.warning(
                "Rejected ElevenLabs webhook with invalid signature: tenant_id=%s",
                tenant_id,
            )
            raise AuthenticationException(
                "Invalid ElevenLabs webhook signature", http_status=401
            )

        payload = self._parse_payload(raw_body)
        event_type = _clean_text(payload.get("type"), 80)
        if not event_type:
            raise ValidationException("Webhook payload is missing the event type")
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        external_conversation_id = _clean_text(data.get("conversation_id"), 255)

        if event_type != _TRANSCRIPTION_EVENT:
            external_event_id = external_conversation_id or _clean_text(
                f"{event_type}:{payload.get('event_timestamp') or ''}", 255
            ) or f"{event_type}:unknown"
            await self._record_ignored(
                tenant_id, event_type, external_event_id, payload
            )
            logger.info(
                "Ignored ElevenLabs webhook event: tenant_id=%s event_type=%s",
                tenant_id,
                event_type,
            )
            return {"status": "ignored", "event_type": event_type}

        if not external_conversation_id:
            raise ValidationException(
                "Transcription webhook is missing data.conversation_id"
            )

        event_id = await self._claim_event(
            tenant_id, event_type, external_conversation_id, payload
        )
        if event_id is None:
            logger.info(
                "Duplicate ElevenLabs webhook ignored: tenant_id=%s conversation=%s",
                tenant_id,
                external_conversation_id,
            )
            return {"status": "duplicate", "event_type": event_type}

        try:
            result = await self._ingest_transcription(
                tenant_id=tenant_id,
                workspace=workspace,
                payload=payload,
                data=data,
                external_conversation_id=external_conversation_id,
                audio_key_present=bool(workspace["api_key_enc"]),
            )
        except HUPlatformException as exc:
            await self._mark_failed(event_id, exc.message)
            raise
        except Exception as exc:  # noqa: BLE001 - convert to 5xx so ElevenLabs retries
            logger.exception(
                "ElevenLabs webhook ingestion failed: tenant_id=%s event_id=%s",
                tenant_id,
                event_id,
            )
            await self._mark_failed(event_id, "Unexpected server error during ingestion")
            raise InfrastructureException(
                "Failed to ingest ElevenLabs conversation"
            ) from exc

        await self._mark_processed(
            event_id, result["lead_id"], result["conversation_id"]
        )
        logger.info(
            "ElevenLabs conversation ingested: tenant_id=%s conversation_id=%s "
            "lead_id=%s channel=%s messages=%s",
            tenant_id,
            result["conversation_id"],
            result["lead_id"],
            result["channel"],
            result["message_count"],
        )
        return {
            "status": "processed",
            "event_type": event_type,
            "tenant_id": tenant_id,
            "conversation_id": result["conversation_id"],
            "external_conversation_id": external_conversation_id,
            "lead_id": result["lead_id"],
            "channel": result["channel"],
            "audio_pending": result["audio_pending"],
        }

    # ------------------------------------------------------------------
    # Transcription ingest
    # ------------------------------------------------------------------

    async def _ingest_transcription(
        self,
        *,
        tenant_id: str,
        workspace: Mapping[str, Any],
        payload: Mapping[str, Any],
        data: Mapping[str, Any],
        external_conversation_id: str,
        audio_key_present: bool,
    ) -> Dict[str, Any]:
        metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        analysis = data.get("analysis") if isinstance(data.get("analysis"), dict) else {}
        initiation = (
            data.get("conversation_initiation_client_data")
            if isinstance(data.get("conversation_initiation_client_data"), dict)
            else {}
        )
        whatsapp_meta = (
            metadata.get("whatsapp") if isinstance(metadata.get("whatsapp"), dict) else {}
        )
        dynamic_variables = (
            initiation.get("dynamic_variables")
            if isinstance(initiation.get("dynamic_variables"), dict)
            else {}
        )
        transcript = data.get("transcript") if isinstance(data.get("transcript"), list) else []

        agent_id = _clean_text(data.get("agent_id"), 120)
        initiation_source = _clean_text(metadata.get("conversation_initiation_source"), 80)

        # ---- timing -----------------------------------------------------
        now = _utcnow()
        last_turn_secs: Optional[float] = None
        for turn in transcript:
            if not isinstance(turn, dict):
                continue
            turn_time = _to_float(turn.get("time_in_call_secs"))
            if turn_time is not None and turn_time >= 0:
                if last_turn_secs is None or turn_time > last_turn_secs:
                    last_turn_secs = turn_time

        started_at = _to_datetime(metadata.get("start_time_unix_secs"))
        duration = _non_negative_int(metadata.get("call_duration_secs"))
        if duration is None and last_turn_secs is not None:
            duration = int(round(last_turn_secs))
        if started_at is None:
            started_at = now
        if duration is not None:
            ended_at = started_at + timedelta(seconds=duration)
        elif last_turn_secs is not None:
            ended_at = started_at + timedelta(seconds=float(last_turn_secs))
        else:
            ended_at = started_at

        summary = _clean_multiline(
            analysis.get("transcript_summary"), _MAX_SUMMARY_LENGTH
        )

        # ---- channel resolution ----------------------------------------
        channel_hint = _channel_hint_from_dynamic(dynamic_variables)
        detected = _detect_channel(whatsapp_meta, initiation_source, channel_hint)
        whatsapp_phone_id = (
            _clean_text(whatsapp_meta.get("whatsapp_phone_number_id"), 120)
            if whatsapp_meta
            else None
        )
        channel, channel_row = await self._resolve_channel(
            tenant_id=tenant_id,
            agent_id=agent_id,
            phone_number_id=whatsapp_phone_id,
            detected_channel=detected,
        )

        # ---- contact extraction ----------------------------------------
        collected = _unwrap_collected(analysis.get("data_collection_results"))
        dynamic_norm = _unwrap_dynamic(dynamic_variables)
        contacts: Dict[str, Any] = {**dynamic_norm, **collected}

        name_value = _first_value(contacts, _NAME_KEYS)
        if not name_value:
            first = _first_value(contacts, ("first_name", "given_name"))
            last = _first_value(contacts, ("last_name", "family_name", "surname"))
            if first or last:
                name_value = " ".join(part for part in (first, last) if part)
        contact_name = _normalize_name(name_value)

        contact_email = _normalize_email(_first_value(contacts, _EMAIL_KEYS))
        phone_value = _first_value(contacts, _PHONE_KEYS)
        if not phone_value and whatsapp_meta:
            phone_value = whatsapp_meta.get("customer_phone_number")
        contact_phone = _normalize_phone(phone_value)
        if not contact_email or not contact_phone:
            transcript_email, transcript_phone = _extract_contact_from_transcript(transcript)
            if not contact_email:
                contact_email = transcript_email
            if not contact_phone:
                contact_phone = transcript_phone
        if not contact_name:
            contact_name = _extract_name_fallback(summary, transcript)

        if channel == "whatsapp":
            external_user_id = _clean_text(whatsapp_meta.get("whatsapp_user_id"), 255)
            if not external_user_id:
                external_user_id = _clean_text(
                    whatsapp_meta.get("customer_phone_number"), 255
                )
            if not external_user_id:
                external_user_id = contact_phone
        else:
            raw_external = _first_value(contacts, _EXTERNAL_ID_KEYS) or initiation.get(
                "user_id"
            )
            external_user_id = _clean_text(raw_external, 255)

        crm_lead_id = _valid_uuid(_first_value(contacts, _CRM_LEAD_ID_KEYS))

        # ---- tracking attribution -------------------------------------
        attribution_input = _build_attribution_input(
            dynamic_variables=dynamic_variables,
            whatsapp_meta=whatsapp_meta,
            metadata=metadata,
            first_inbound_message=(
                _first_inbound_message(transcript) if channel == "whatsapp" else None
            ),
        )
        attribution = (
            attribution_input
            if attribution_input and parse_attribution(attribution_input) is not None
            else None
        )
        override_source_id = (
            str(channel_row["lead_source_id"])
            if channel_row is not None and channel_row.get("lead_source_id")
            else None
        )
        resolved_source_id = await resolve_attribution_source(
            tenant_id,
            channel=channel,
            attribution=attribution,
            override_source_id=override_source_id,
        )

        # ---- lead match / create ---------------------------------------
        lead_id = await self._find_existing_lead(
            tenant_id=tenant_id,
            crm_lead_id=crm_lead_id,
            channel=channel,
            external_user_id=external_user_id,
            phone=contact_phone,
            email=contact_email,
        )
        is_new_lead = False
        if lead_id is None:
            lead_id = await self._create_lead(
                tenant_id=tenant_id,
                channel=channel,
                channel_row=channel_row,
                name=contact_name,
                email=contact_email,
                phone=contact_phone,
                ended_at=ended_at,
                attribution=attribution,
                source_id=resolved_source_id,
                initial_notes=summary,
            )
            is_new_lead = True
        else:
            await self._fill_missing_lead_contact(
                tenant_id,
                lead_id,
                name=contact_name,
                email=contact_email,
                phone=contact_phone,
                initial_notes=summary,
            )
            if resolved_source_id:
                await self._maybe_relabel_lead_source(
                    tenant_id=tenant_id,
                    lead_id=lead_id,
                    source_id=resolved_source_id,
                    channel=channel,
                    occurred_at=ended_at,
                )
            if attribution:
                await self._merge_lead_attribution(
                    tenant_id=tenant_id,
                    lead_id=lead_id,
                    attribution=attribution,
                    channel=channel,
                    occurred_at=ended_at,
                )

        await self._upsert_identity(
            tenant_id=tenant_id,
            lead_id=lead_id,
            channel=channel,
            external_user_id=external_user_id,
            display_name=contact_name,
        )

        # ---- conversation + transcript ---------------------------------
        messages = _build_messages(
            transcript,
            started_at=started_at,
            ended_at=ended_at,
            duration=duration,
        )
        conversation_metadata: Dict[str, Any] = {}
        if initiation_source:
            conversation_metadata["initiation_source"] = initiation_source
        termination_reason = _clean_text(metadata.get("termination_reason"), 120)
        if termination_reason:
            conversation_metadata["termination_reason"] = termination_reason
        call_successful = analysis.get("call_successful")
        if isinstance(call_successful, (str, bool)) and str(call_successful).strip():
            conversation_metadata["call_successful"] = (
                call_successful if isinstance(call_successful, bool) else call_successful.strip()[:40]
            )
        whatsapp_direction = (
            _clean_text(whatsapp_meta.get("direction"), 30) if whatsapp_meta else None
        )
        if whatsapp_direction:
            conversation_metadata["whatsapp_direction"] = whatsapp_direction
        if collected:
            conversation_metadata["collected"] = collected

        audio_enabled = bool(get_config().elevenlabs.audio_sync_enabled)
        initial_audio_status = (
            "pending" if (audio_enabled and audio_key_present) else "none"
        )
        phone_number_id = (
            whatsapp_phone_id
            or (_clean_text(channel_row.get("phone_number_id"), 120) if channel_row else None)
        )

        conversation_id, message_count, final_audio_status = await self._persist_conversation(
            tenant_id=tenant_id,
            lead_id=lead_id,
            channel=channel,
            external_conversation_id=external_conversation_id,
            agent_id=agent_id,
            phone_number_id=phone_number_id,
            external_user_id=external_user_id,
            contact_name=contact_name,
            contact_phone=contact_phone,
            contact_email=contact_email,
            summary=summary,
            duration_seconds=duration,
            started_at=started_at,
            ended_at=ended_at,
            audio_status=initial_audio_status,
            metadata=conversation_metadata,
            messages=messages,
        )

        # ---- outreach reply flag ---------------------------------------
        if channel == "whatsapp":
            try:
                from backend.services.integrations.src.services.whatsapp_outreach_service import (
                    get_whatsapp_outreach_service,
                )

                await get_whatsapp_outreach_service().mark_replied(
                    tenant_id=tenant_id,
                    lead_id=lead_id,
                    external_conversation_id=external_conversation_id,
                )
            except Exception:  # noqa: BLE001 - flagging must never break ingestion
                logger.exception(
                    "Failed to mark outreach replied: tenant_id=%s lead_id=%s",
                    tenant_id,
                    lead_id,
                )

        # ---- lead journey event ----------------------------------------
        event_type = (
            "whatsapp.conversation_completed"
            if channel == "whatsapp"
            else "webchat.conversation_completed"
        )
        event_source = "whatsapp" if channel == "whatsapp" else "api"
        base_description = (
            "WhatsApp conversation completed"
            if channel == "whatsapp"
            else "Website chat completed"
        )
        description = (
            f"{base_description} ({message_count} messages)"
            if message_count
            else base_description
        )
        event_payload: Dict[str, Any] = {
            "conversation_id": conversation_id,
            "external_conversation_id": external_conversation_id,
            "channel": channel,
            "message_count": message_count,
            "duration_seconds": duration,
            "summary": summary[:500] if summary else None,
        }
        if is_new_lead:
            event_payload["created_lead"] = True
        await self._record_lead_event(
            lead_id=lead_id,
            tenant_id=tenant_id,
            event_type=event_type,
            event_source=event_source,
            description=description,
            payload=event_payload,
            external_id=external_conversation_id,
            duration_seconds=duration,
            occurred_at=ended_at,
        )

        return {
            "lead_id": lead_id,
            "conversation_id": conversation_id,
            "channel": channel,
            "message_count": message_count,
            "audio_pending": final_audio_status == "pending",
        }

    # ------------------------------------------------------------------
    # Channel resolution
    # ------------------------------------------------------------------

    async def _select_channels_by_agent(
        self, tenant_id: str, agent_id: str
    ) -> List[Mapping[str, Any]]:
        async def _query() -> List[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        {_CHANNEL_SELECT}
                        WHERE tenant_id = %s AND agent_id = %s
                        ORDER BY created_at ASC
                        """,
                        (tenant_id, agent_id),
                    )
                    return list(await cur.fetchall())

        return await with_connection_retry(_query)

    async def _select_channel_row(
        self,
        tenant_id: str,
        channel: str,
        agent_id: str,
        *,
        phone_number_id: Optional[str] = None,
    ) -> Optional[Mapping[str, Any]]:
        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    sql = (
                        f"{_CHANNEL_SELECT} "
                        "WHERE tenant_id = %s AND channel = %s::conversationchannel "
                        "AND agent_id = %s "
                    )
                    params: List[Any] = [tenant_id, channel, agent_id]
                    if phone_number_id is not None:
                        sql += "AND phone_number_id = %s "
                        params.append(phone_number_id)
                    sql += (
                        "ORDER BY (phone_number_id IS NOT NULL) DESC, created_at ASC "
                        "LIMIT 1"
                    )
                    await cur.execute(sql, tuple(params))
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def _ensure_channel_row(
        self,
        tenant_id: str,
        *,
        channel: str,
        agent_id: str,
        phone_number_id: Optional[str],
    ) -> Optional[Mapping[str, Any]]:
        """Auto-register an unknown agent/number so it shows in settings."""

        async def _ensure() -> Optional[Mapping[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO elevenlabs_channels (
                            tenant_id, channel, agent_id, phone_number_id,
                            bot_enabled, is_active
                        )
                        VALUES (%s, %s::conversationchannel, %s, %s, %s, true)
                        ON CONFLICT DO NOTHING
                        """,
                        (
                            tenant_id,
                            channel,
                            agent_id,
                            phone_number_id,
                            channel == "whatsapp",
                        ),
                    )
                    await cur.execute(
                        f"""
                        {_CHANNEL_SELECT}
                        WHERE tenant_id = %s AND channel = %s::conversationchannel
                          AND agent_id = %s
                          AND (%s::text IS NULL OR phone_number_id = %s)
                        ORDER BY (phone_number_id IS NOT NULL) DESC, created_at ASC
                        LIMIT 1
                        """,
                        (
                            tenant_id,
                            channel,
                            agent_id,
                            phone_number_id,
                            phone_number_id,
                        ),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        return await with_connection_retry(_ensure)

    async def _resolve_channel(
        self,
        *,
        tenant_id: str,
        agent_id: Optional[str],
        phone_number_id: Optional[str],
        detected_channel: Optional[str],
    ) -> tuple:
        channel = detected_channel
        if channel is None and agent_id:
            rows = await self._select_channels_by_agent(tenant_id, agent_id)
            distinct = {_enum_text(row["channel"]) for row in rows}
            if len(distinct) == 1:
                channel = next(iter(distinct))
        channel = channel or "website"

        row: Optional[Mapping[str, Any]] = None
        if agent_id:
            if channel == "whatsapp" and phone_number_id:
                row = await self._select_channel_row(
                    tenant_id,
                    channel,
                    agent_id,
                    phone_number_id=phone_number_id,
                )
            if row is None:
                row = await self._select_channel_row(tenant_id, channel, agent_id)
            if row is None and (channel != "whatsapp" or phone_number_id):
                row = await self._ensure_channel_row(
                    tenant_id,
                    channel=channel,
                    agent_id=agent_id,
                    phone_number_id=phone_number_id if channel == "whatsapp" else None,
                )
        return channel, row

    # ------------------------------------------------------------------
    # Lead matching / creation
    # ------------------------------------------------------------------

    async def _find_existing_lead(
        self,
        *,
        tenant_id: str,
        crm_lead_id: Optional[str],
        channel: str,
        external_user_id: Optional[str],
        phone: Optional[str],
        email: Optional[str],
    ) -> Optional[str]:
        digits = _NON_DIGIT_RE.sub("", phone or "")

        async def _query() -> Optional[str]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    if crm_lead_id:
                        await cur.execute(
                            "SELECT id FROM leads WHERE id = %s AND tenant_id = %s",
                            (crm_lead_id, tenant_id),
                        )
                        row = await cur.fetchone()
                        if row is not None:
                            return str(row["id"])

                    if external_user_id:
                        await cur.execute(
                            """
                            SELECT lead_id FROM lead_channel_identities
                            WHERE tenant_id = %s AND channel = %s::conversationchannel
                              AND external_user_id = %s
                            """,
                            (tenant_id, channel, external_user_id),
                        )
                        row = await cur.fetchone()
                        if row is not None:
                            return str(row["lead_id"])

                    if len(digits) >= 7:
                        await cur.execute(
                            """
                            SELECT id FROM leads
                            WHERE tenant_id = %s
                              AND phone IS NOT NULL AND btrim(phone) <> ''
                              AND (
                                regexp_replace(phone, '\\D', '', 'g') = %s
                                OR (
                                  length(%s) >= 10
                                  AND right(regexp_replace(phone, '\\D', '', 'g'), 10)
                                      = right(%s, 10)
                                )
                              )
                            ORDER BY created_at ASC
                            LIMIT 1
                            """,
                            (tenant_id, digits, digits, digits),
                        )
                        row = await cur.fetchone()
                        if row is not None:
                            return str(row["id"])

                    if email:
                        await cur.execute(
                            """
                            SELECT id FROM leads
                            WHERE tenant_id = %s AND lower(email) = lower(%s)
                            ORDER BY created_at ASC
                            LIMIT 1
                            """,
                            (tenant_id, email),
                        )
                        row = await cur.fetchone()
                        if row is not None:
                            return str(row["id"])
                    return None

        return await with_connection_retry(_query)

    async def _ensure_lead_source(self, tenant_id: str, channel: str) -> str:
        return await ensure_default_channel_source(tenant_id, channel)

    async def _create_lead(
        self,
        *,
        tenant_id: str,
        channel: str,
        channel_row: Optional[Mapping[str, Any]],
        name: Optional[str],
        email: Optional[str],
        phone: Optional[str],
        ended_at: datetime,
        attribution: Optional[Mapping[str, Any]] = None,
        source_id: Optional[str] = None,
        initial_notes: Optional[str] = None,
    ) -> str:
        resolved_source_id = source_id
        if not resolved_source_id and channel_row is not None and channel_row.get("lead_source_id"):
            resolved_source_id = str(channel_row["lead_source_id"])
        if not resolved_source_id:
            resolved_source_id = await self._ensure_lead_source(tenant_id, channel)

        default_name = "WhatsApp Lead" if channel == "whatsapp" else "Website Chat Lead"
        payload: Dict[str, Any] = {
            "name": name or default_name,
            "source_id": resolved_source_id,
        }
        if email:
            payload["email"] = email
        if phone:
            payload["phone"] = phone
        if initial_notes:
            payload["initial_notes"] = initial_notes
        if attribution:
            payload["attribution"] = dict(attribution)

        created = await get_lead_service().create_lead(
            tenant_id=tenant_id,
            created_by=None,
            payload=payload,
            event_source="whatsapp" if channel == "whatsapp" else "api",
            actor_id=None,
            occurred_at=ended_at,
            auto_outreach=False,
        )
        return str(created["id"])

    async def _merge_lead_attribution(
        self,
        *,
        tenant_id: str,
        lead_id: str,
        attribution: Mapping[str, Any],
        channel: str,
        occurred_at: datetime,
    ) -> None:
        """Merge tracking data into an existing lead's attribution snapshot."""
        await get_lead_service().update_lead(
            lead_id,
            tenant_id=tenant_id,
            payload={"attribution": dict(attribution)},
            event_source="whatsapp" if channel == "whatsapp" else "api",
            occurred_at=occurred_at,
        )

    async def _fill_missing_lead_contact(
        self,
        tenant_id: str,
        lead_id: str,
        *,
        email: Optional[str],
        phone: Optional[str],
        name: Optional[str] = None,
        initial_notes: Optional[str] = None,
    ) -> None:
        if not any((email, phone, name, initial_notes)):
            return

        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE leads
                        SET email = CASE
                                WHEN (email IS NULL OR btrim(email) = '')
                                     AND %s::text IS NOT NULL
                                THEN %s ELSE email END,
                            phone = CASE
                                WHEN (phone IS NULL OR btrim(phone) = '')
                                     AND %s::text IS NOT NULL
                                THEN %s ELSE phone END,
                            name = CASE
                                WHEN %s::text IS NOT NULL
                                     AND (
                                         name IS NULL OR btrim(name) = ''
                                         OR name IN ('Website Chat Lead', 'WhatsApp Lead')
                                     )
                                THEN %s ELSE name END,
                            initial_notes = CASE
                                WHEN (initial_notes IS NULL OR btrim(initial_notes) = '')
                                     AND %s::text IS NOT NULL
                                THEN %s ELSE initial_notes END
                        WHERE id = %s AND tenant_id = %s
                        """,
                        (
                            email,
                            email,
                            phone,
                            phone,
                            name,
                            name,
                            initial_notes,
                            initial_notes,
                            lead_id,
                            tenant_id,
                        ),
                    )
                await conn.commit()

        await with_connection_retry(_update)

    async def _maybe_relabel_lead_source(
        self,
        *,
        tenant_id: str,
        lead_id: str,
        source_id: str,
        channel: str,
        occurred_at: datetime,
    ) -> None:
        """Re-map a lead still on a generic source once attribution is known."""

        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT l.source_id::text AS source_id, s.slug, s.name,
                               ns.slug AS new_slug, ns.name AS new_name
                        FROM leads l
                        LEFT JOIN lead_sources s ON s.id = l.source_id
                        LEFT JOIN lead_sources ns
                            ON ns.id = %s AND ns.tenant_id = l.tenant_id
                        WHERE l.id = %s AND l.tenant_id = %s
                        """,
                        (source_id, lead_id, tenant_id),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if row is None:
            return
        current_source_id = str(row["source_id"]) if row.get("source_id") else None
        if current_source_id == str(source_id):
            return
        if current_source_id is not None and not _can_relabel_source(
            current_slug=row.get("slug"),
            current_name=row.get("name"),
            new_slug=row.get("new_slug"),
            new_name=row.get("new_name"),
            channel=channel,
        ):
            return
        await get_lead_service().update_lead(
            lead_id,
            tenant_id=tenant_id,
            payload={"source_id": str(source_id)},
            event_source="whatsapp" if channel == "whatsapp" else "api",
            occurred_at=occurred_at,
        )

    async def _upsert_identity(
        self,
        *,
        tenant_id: str,
        lead_id: str,
        channel: str,
        external_user_id: Optional[str],
        display_name: Optional[str],
    ) -> None:
        if not external_user_id:
            return

        async def _upsert() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO lead_channel_identities (
                            tenant_id, lead_id, channel, external_user_id,
                            display_name, metadata
                        )
                        VALUES (%s, %s, %s::conversationchannel, %s, %s, %s)
                        ON CONFLICT (tenant_id, channel, external_user_id)
                        DO UPDATE SET
                            display_name = COALESCE(
                                lead_channel_identities.display_name,
                                EXCLUDED.display_name
                            ),
                            metadata = lead_channel_identities.metadata
                                || EXCLUDED.metadata
                        """,
                        (
                            tenant_id,
                            lead_id,
                            channel,
                            external_user_id,
                            display_name,
                            Jsonb({"source": _PROVIDER}),
                        ),
                    )
                await conn.commit()

        await with_connection_retry(_upsert)

    # ------------------------------------------------------------------
    # Conversation + transcript persistence
    # ------------------------------------------------------------------

    async def _persist_conversation(
        self,
        *,
        tenant_id: str,
        lead_id: str,
        channel: str,
        external_conversation_id: str,
        agent_id: Optional[str],
        phone_number_id: Optional[str],
        external_user_id: Optional[str],
        contact_name: Optional[str],
        contact_phone: Optional[str],
        contact_email: Optional[str],
        summary: Optional[str],
        duration_seconds: Optional[int],
        started_at: datetime,
        ended_at: datetime,
        audio_status: str,
        metadata: Dict[str, Any],
        messages: List[Dict[str, Any]],
    ) -> tuple:
        async def _persist() -> tuple:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO conversations (
                            tenant_id, lead_id, channel, external_conversation_id,
                            agent_id, phone_number_id, external_user_id,
                            contact_name, contact_phone, contact_email,
                            status, summary, duration_seconds, started_at,
                            ended_at, message_count, audio_status, metadata
                        )
                        VALUES (
                            %s, %s, %s::conversationchannel, %s,
                            %s, %s, %s,
                            %s, %s, %s,
                            'closed'::conversationstatus, %s, %s, %s,
                            %s, 0, %s, %s
                        )
                        ON CONFLICT (tenant_id, external_conversation_id) DO UPDATE SET
                            lead_id = EXCLUDED.lead_id,
                            agent_id = COALESCE(EXCLUDED.agent_id, conversations.agent_id),
                            phone_number_id = COALESCE(
                                EXCLUDED.phone_number_id, conversations.phone_number_id
                            ),
                            external_user_id = COALESCE(
                                EXCLUDED.external_user_id, conversations.external_user_id
                            ),
                            contact_name = COALESCE(
                                conversations.contact_name, EXCLUDED.contact_name
                            ),
                            contact_phone = COALESCE(
                                conversations.contact_phone, EXCLUDED.contact_phone
                            ),
                            contact_email = COALESCE(
                                conversations.contact_email, EXCLUDED.contact_email
                            ),
                            status = EXCLUDED.status,
                            summary = COALESCE(EXCLUDED.summary, conversations.summary),
                            duration_seconds = COALESCE(
                                EXCLUDED.duration_seconds, conversations.duration_seconds
                            ),
                            started_at = COALESCE(
                                conversations.started_at, EXCLUDED.started_at
                            ),
                            ended_at = COALESCE(EXCLUDED.ended_at, conversations.ended_at),
                            metadata = conversations.metadata || EXCLUDED.metadata
                        RETURNING id
                        """,
                        (
                            tenant_id,
                            lead_id,
                            channel,
                            external_conversation_id,
                            agent_id,
                            phone_number_id,
                            external_user_id,
                            contact_name,
                            contact_phone,
                            contact_email,
                            summary,
                            duration_seconds,
                            started_at,
                            ended_at,
                            audio_status,
                            Jsonb(metadata),
                        ),
                    )
                    conv_row = await cur.fetchone()
                    conversation_id = str(conv_row["id"])

                    if messages:
                        await cur.executemany(
                            """
                            INSERT INTO conversation_messages (
                                tenant_id, conversation_id, direction, sender,
                                kind, body, sequence, sent_at, duration_seconds,
                                source_medium, attachment_metadata, metadata
                            )
                            VALUES (
                                %s, %s, %s::messagedirection, %s::messagesender,
                                %s::messagekind, %s, %s, %s, %s,
                                %s, %s, %s
                            )
                            ON CONFLICT (conversation_id, sequence) DO NOTHING
                            """,
                            [
                                (
                                    tenant_id,
                                    conversation_id,
                                    msg["direction"],
                                    msg["sender"],
                                    msg["kind"],
                                    msg["body"],
                                    msg["sequence"],
                                    msg["sent_at"],
                                    msg["duration_seconds"],
                                    msg["source_medium"],
                                    Jsonb(msg["attachment_metadata"]),
                                    Jsonb(msg["metadata"]),
                                )
                                for msg in messages
                            ],
                        )

                    await cur.execute(
                        """
                        UPDATE conversations
                        SET message_count = (
                            SELECT count(*) FROM conversation_messages
                            WHERE conversation_id = %s
                        )
                        WHERE id = %s AND tenant_id = %s
                        RETURNING message_count, audio_status
                        """,
                        (conversation_id, conversation_id, tenant_id),
                    )
                    final_row = await cur.fetchone()
                await conn.commit()
            return (
                conversation_id,
                int(final_row["message_count"]),
                str(final_row["audio_status"]),
            )

        return await with_connection_retry(_persist)

    # ------------------------------------------------------------------
    # Lead journey event
    # ------------------------------------------------------------------

    async def _record_lead_event(
        self,
        *,
        lead_id: str,
        tenant_id: str,
        event_type: str,
        event_source: str,
        description: str,
        payload: Dict[str, Any],
        external_id: str,
        duration_seconds: Optional[int],
        occurred_at: datetime,
    ) -> None:
        async def _exists() -> bool:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT 1 FROM lead_events
                        WHERE lead_id = %s AND tenant_id = %s
                          AND event_type = %s AND external_id = %s
                        LIMIT 1
                        """,
                        (lead_id, tenant_id, event_type, external_id),
                    )
                    return await cur.fetchone() is not None

        if await with_connection_retry(_exists):
            return
        await get_lead_service().record_event(
            lead_id,
            tenant_id=tenant_id,
            event_type=event_type,
            event_source=event_source,
            actor_id=None,
            description=description,
            payload=payload,
            external_id=external_id,
            duration_seconds=duration_seconds,
            occurred_at=occurred_at,
        )


_ingestion_service: Optional[IngestionService] = None


def get_ingestion_service() -> IngestionService:
    """Return the process-wide webhook ingestion service."""
    global _ingestion_service
    if _ingestion_service is None:
        _ingestion_service = IngestionService()
    return _ingestion_service
