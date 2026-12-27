"""Facebook Lead Ads configuration + webhook ingestion.

Owns the per-tenant Facebook workspace (encrypted page access token and the
webhook token that doubles as Meta's verify token) and turns Meta leadgen
webhooks / forwarded lead payloads into CRM leads:

* parses ``field_data`` (Graph API or flattened Make/Zapier style) into
  contact fields, custom form answers and attribution (``fbclid``,
  ``campaign_name`` -> ``utm_campaign``, ``campaign_id``, ``adset_id``,
  ``ad_id``, ``form_id`` ...);
* maps the lead to the tenant's "Facebook Form" source (auto-provisioned);
* writes the campaign/ad header and every custom question/answer into the
  lead's initial notes;
* deduplicates deliveries in ``webhook_events`` (provider ``facebook``).
"""

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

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
from backend.libs.contracts.models.integration import FACEBOOK_WORKSPACE_COLUMNS
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.field_crypto import (
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)
from backend.services.integrations.src.adapters.facebook import (
    build_facebook_adapter,
    verify_meta_signature,
)
from backend.services.integrations.src.services.source_resolution import (
    ensure_facebook_form_source,
    find_mapped_source,
    is_unattributed_source,
)
from backend.services.leads.src.services.lead_service import get_lead_service

logger = get_logger(__name__)

_PROVIDER = "facebook"
_EVENT_TYPE = "leadgen"
_PROCESSING_STALE_MINUTES = 10
_MAX_ERROR_LENGTH = 500
_MAX_NOTES_LENGTH = 20000
_SECRET_MAX_LENGTH = 512
_PAGE_ID_MAX_LENGTH = 120

_PLACEHOLDER_LEAD_NAMES = frozenset(
    {"Website Chat Lead", "WhatsApp Lead", "Facebook Form Lead"}
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_NON_DIGIT_RE = re.compile(r"\D")

_CONTAINER_KEYS = frozenset(
    {
        "field_data",
        "fields",
        "form_data",
        "entry",
        "changes",
        "object",
        "attribution",
        "custom_disclaimer_responses",
        "value",
    }
)

_CONTACT_NAME_KEYS = (
    "full_name",
    "fullname",
    "name",
    "contact_name",
    "customer_name",
    "lead_name",
)
_FIRST_NAME_KEYS = ("first_name", "firstname", "given_name")
_LAST_NAME_KEYS = ("last_name", "lastname", "family_name", "surname")
_EMAIL_KEYS = (
    "email",
    "email_address",
    "emailaddress",
    "work_email",
    "e_mail",
    "contact_email",
)
_PHONE_KEYS = (
    "phone_number",
    "phone",
    "phonenumber",
    "mobile",
    "mobile_number",
    "contact_number",
    "whatsapp_number",
    "customer_phone",
    "customer_phone_number",
)
_CITY_KEYS = ("city", "town")
_ADDRESS_KEYS = ("address", "street_address", "full_address", "street")

_ATTRIBUTION_SOURCES: Dict[str, Tuple[str, ...]] = {
    "fbclid": ("fbclid", "fb_click_id"),
    "gclid": ("gclid",),
    "gbraid": ("gbraid",),
    "wbraid": ("wbraid",),
    "msclkid": ("msclkid",),
    "ttclid": ("ttclid",),
    "li_fat_id": ("li_fat_id",),
    "utm_source": ("utm_source",),
    "utm_medium": ("utm_medium",),
    "utm_campaign": ("utm_campaign",),
    "utm_term": ("utm_term",),
    "utm_content": ("utm_content",),
    "utm_id": ("utm_id",),
    "campaign_id": ("campaign_id", "campaignid"),
    "adset_id": ("adset_id", "adgroup_id", "adsetid"),
    "ad_id": ("ad_id", "adid"),
    "landing_page_url": ("landing_page_url",),
    "referrer_url": ("referrer_url",),
}

_TRACKING_KEYS = frozenset(
    {
        "id",
        "fbclid",
        "fb_click_id",
        "gclid",
        "gbraid",
        "wbraid",
        "msclkid",
        "ttclid",
        "li_fat_id",
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "campaign_id",
        "campaignid",
        "campaign_name",
        "campaignname",
        "adset_id",
        "adgroup_id",
        "adsetid",
        "adset_name",
        "adgroup_name",
        "ad_id",
        "adid",
        "ad_name",
        "adname",
        "form_id",
        "formid",
        "form_name",
        "formname",
        "leadgen_id",
        "leadgenid",
        "page_id",
        "pageid",
        "created_time",
        "entry_time",
        "platform",
        "is_organic",
        "entry",
        "object",
    }
)

_CONTACT_KEYS = frozenset(
    set(_CONTACT_NAME_KEYS)
    | set(_FIRST_NAME_KEYS)
    | set(_LAST_NAME_KEYS)
    | set(_EMAIL_KEYS)
    | set(_PHONE_KEYS)
    | set(_CITY_KEYS)
    | set(_ADDRESS_KEYS)
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _clean_text(value: Any, max_length: int = 255) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    text = " ".join(str(value).split())
    if not text:
        return None
    return text[:max_length]


def _norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _stringify(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Mapping):
        return None
    if isinstance(value, (list, tuple)):
        parts = [
            " ".join(str(item).split())
            for item in value
            if isinstance(item, (str, int, float))
            and not isinstance(item, bool)
            and str(item).strip()
        ]
        return ", ".join(parts) if parts else None
    text = " ".join(str(value).split())
    return text or None


def _normalize_email(value: Any) -> Optional[str]:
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


def _first_value(values: Mapping[str, str], keys: Tuple[str, ...]) -> Optional[str]:
    for key in keys:
        value = values.get(key)
        if value:
            return value
    return None


def _parse_datetime(value: Any) -> Optional[datetime]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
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


def _pretty_question(raw_key: str) -> str:
    text = str(raw_key or "").strip()
    if not text:
        return ""
    if " " in text or "?" in text or any(ch.isupper() for ch in text):
        return text
    words = [word for word in text.split("_") if word]
    if not words:
        return text
    return words[0].capitalize() + (
        " " + " ".join(words[1:]) if len(words) > 1 else ""
    )


def _field_pairs(raw: Any) -> List[Tuple[str, Any]]:
    """Flatten Graph API ``field_data`` or forwarded key/value rows."""
    pairs: List[Tuple[str, Any]] = []
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            pairs.append((str(key), value))
        return pairs
    if not isinstance(raw, (list, tuple)):
        return pairs
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        if "name" in item and ("values" in item or "value" in item):
            name = str(item.get("name") or "").strip()
            values = item.get("values") if "values" in item else item.get("value")
            if name:
                pairs.append((name, values))
            continue
        key = (
            item.get("key")
            or item.get("question")
            or item.get("field")
            or item.get("name")
        )
        if not key:
            continue
        value = item.get("value") if "value" in item else item.get("answer")
        pairs.append((str(key), value))
    return pairs


def expand_leadgen_events(payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Return one lead dict per ``leadgen`` change (or a direct payload)."""
    entries = payload.get("entry")
    if isinstance(entries, Mapping):
        entries = [entries]
    if isinstance(entries, (list, tuple)):
        events: List[Dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            page_id = _clean_text(entry.get("id"), 120)
            changes = entry.get("changes")
            if not isinstance(changes, (list, tuple)):
                continue
            for change in changes:
                if not isinstance(change, Mapping):
                    continue
                field = str(change.get("field") or "").strip().lower()
                if field and field != "leadgen":
                    continue
                value = change.get("value")
                if not isinstance(value, Mapping):
                    continue
                if not (
                    value.get("leadgen_id")
                    or value.get("field_data")
                    or value.get("form_id")
                ):
                    continue
                item = dict(value)
                if page_id and not item.get("page_id"):
                    item["page_id"] = page_id
                if entry.get("time") and not item.get("entry_time"):
                    item["entry_time"] = entry.get("time")
                events.append(item)
        return events

    # Direct / forwarded payload (Make.com, Zapier, custom bridge) that carries
    # the lead fields itself instead of Meta's page/entry envelope.
    if payload.get("object") in ("page", "facebook") and not (
        payload.get("field_data") or payload.get("leadgen_id")
    ):
        return []
    return [dict(payload)]


def _event_key(item: Mapping[str, Any]) -> str:
    leadgen_id = _clean_text(item.get("leadgen_id"), 120)
    if leadgen_id:
        return leadgen_id
    digest = hashlib.sha256(
        json.dumps(item, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return digest[:64]


def build_initial_notes(details: Mapping[str, Any]) -> Optional[str]:
    """Compose campaign metadata + custom form answers for initial notes."""
    lines: List[str] = []
    form_name = details.get("form_name")
    lines.append(
        f"Facebook Lead Form: {form_name}" if form_name else "Facebook Lead Form"
    )
    campaign_bits: List[str] = []
    if details.get("campaign_name"):
        campaign_bits.append(str(details["campaign_name"]))
    if details.get("campaign_id"):
        campaign_bits.append(f"ID: {details['campaign_id']}")
    if campaign_bits:
        lines.append("Campaign: " + " ".join(campaign_bits))
    if details.get("ad_name") or details.get("ad_id"):
        ad_text = str(details.get("ad_name") or "")
        if details.get("ad_id"):
            ad_text = f"{ad_text} (ID: {details['ad_id']})".strip()
        lines.append(f"Ad: {ad_text}")
    answers = details.get("answers") or []
    if answers:
        lines.append("Form answers:")
        for item in answers:
            lines.append(f"- {item.get('question')}: {item.get('answer')}")
    text = "\n".join(lines).strip()
    return text[:_MAX_NOTES_LENGTH] if text else None


def extract_facebook_lead(lead_data: Mapping[str, Any]) -> Dict[str, Any]:
    """Map a Graph API lead object / forwarded payload into CRM lead fields."""
    values: Dict[str, str] = {}
    labels: Dict[str, str] = {}

    def _add(raw_key: Any, raw_value: Any) -> None:
        key = _norm_key(raw_key)
        text = _stringify(raw_value)
        if not key or text is None:
            return
        values[key] = text
        labels.setdefault(key, str(raw_key).strip())

    attribution_raw = lead_data.get("attribution")
    if isinstance(attribution_raw, Mapping):
        for raw_key, raw_value in attribution_raw.items():
            _add(raw_key, raw_value)

    for raw_key, raw_value in lead_data.items():
        key = _norm_key(raw_key)
        if not key or key in _CONTAINER_KEYS:
            continue
        if isinstance(raw_value, Mapping):
            continue
        _add(raw_key, raw_value)

    field_pairs = _field_pairs(lead_data.get("field_data"))
    if not field_pairs:
        field_pairs = _field_pairs(lead_data.get("fields"))
    if not field_pairs:
        field_pairs = _field_pairs(lead_data.get("form_data"))
    for raw_key, raw_value in field_pairs:
        _add(raw_key, raw_value)

    name = _first_value(values, _CONTACT_NAME_KEYS)
    if not name:
        first = _first_value(values, _FIRST_NAME_KEYS)
        last = _first_value(values, _LAST_NAME_KEYS)
        if first or last:
            name = " ".join(part for part in (first, last) if part)
    name = _clean_text(name, 200)
    email = _normalize_email(_first_value(values, _EMAIL_KEYS))
    phone = _normalize_phone(_first_value(values, _PHONE_KEYS))
    city = _clean_text(_first_value(values, _CITY_KEYS), 120)
    address = _clean_text(_first_value(values, _ADDRESS_KEYS), 500)

    campaign_id = _clean_text(_first_value(values, ("campaign_id", "campaignid")), 120)
    campaign_name = _clean_text(
        _first_value(values, ("campaign_name", "campaignname")), 255
    )
    adset_id = _clean_text(
        _first_value(values, ("adset_id", "adgroup_id", "adsetid")), 120
    )
    adset_name = _clean_text(
        _first_value(values, ("adset_name", "adgroup_name")), 255
    )
    ad_id = _clean_text(_first_value(values, ("ad_id", "adid")), 120)
    ad_name = _clean_text(_first_value(values, ("ad_name", "adname")), 255)
    form_id = _clean_text(_first_value(values, ("form_id", "formid")), 120)
    form_name = _clean_text(_first_value(values, ("form_name", "formname")), 255)
    leadgen_id = _clean_text(_first_value(values, ("leadgen_id", "leadgenid")), 120)
    if not leadgen_id:
        leadgen_id = _clean_text(lead_data.get("leadgen_id") or lead_data.get("id"), 120)
    page_id = _clean_text(_first_value(values, ("page_id", "pageid")), 120)

    attribution: Dict[str, Any] = {}
    for target, keys in _ATTRIBUTION_SOURCES.items():
        found = _first_value(values, keys)
        if found:
            attribution[target] = found
    if campaign_name:
        if not attribution.get("utm_campaign"):
            attribution["campaign_name"] = campaign_name
        else:
            attribution["fb_campaign_name"] = campaign_name
    for extra_key, extra_value in (
        ("form_id", form_id),
        ("form_name", form_name),
        ("leadgen_id", leadgen_id),
        ("page_id", page_id),
        ("adset_name", adset_name),
        ("ad_name", ad_name),
    ):
        if extra_value and extra_key not in attribution:
            attribution[extra_key] = extra_value

    excluded = _CONTACT_KEYS | _TRACKING_KEYS
    answers: List[Dict[str, str]] = []
    for key, answer in values.items():
        if key in excluded or key.startswith("_"):
            continue
        raw_label = labels.get(key) or key
        question = (
            raw_label
            if (" " in raw_label or "?" in raw_label or any(c.isupper() for c in raw_label))
            else _pretty_question(key)
        )
        answers.append({"question": question, "answer": answer})

    details: Dict[str, Any] = {
        "name": name,
        "email": email,
        "phone": phone,
        "city": city,
        "address": address,
        "answers": answers,
        "attribution": attribution,
        "leadgen_id": leadgen_id,
        "page_id": page_id,
        "form_id": form_id,
        "form_name": form_name,
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "adset_id": adset_id,
        "adset_name": adset_name,
        "ad_id": ad_id,
        "ad_name": ad_name,
    }
    details["initial_notes"] = build_initial_notes(details)
    return details


class FacebookLeadsService:
    """Per-tenant Facebook Lead Ads configuration and webhook ingestion."""

    # ------------------------------------------------------------------
    # Workspace configuration
    # ------------------------------------------------------------------

    async def _ensure_workspace_row(self, cur: Any, tenant_id: str) -> Dict[str, Any]:
        await cur.execute(
            """
            INSERT INTO facebook_workspaces (tenant_id, webhook_token)
            VALUES (%s, %s)
            ON CONFLICT (tenant_id) DO NOTHING
            """,
            (tenant_id, secrets.token_urlsafe(32)),
        )
        await cur.execute(
            f"SELECT {FACEBOOK_WORKSPACE_COLUMNS} FROM facebook_workspaces WHERE tenant_id = %s",
            (tenant_id,),
        )
        row = await cur.fetchone()
        if row is None:  # pragma: no cover - guarded by insert above
            raise BusinessLogicException(
                "Facebook workspace could not be initialized",
                error_code=ErrorCode.INTERNAL_ERROR,
            )
        return row

    @staticmethod
    def _safe_decrypt(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        try:
            return decrypt_secret(value)
        except ConfigurationException:
            logger.warning("Stored Facebook secret could not be decrypted")
            return None

    def _resolve_app_secret(self, workspace: Mapping[str, Any]) -> Optional[str]:
        """Prefer the tenant's own Meta app secret over the global platform one.

        Tenants running their own Meta app sign webhooks with that app's
        secret; the global ``AUTH_FACEBOOK_APP_SECRET`` stays the fallback for
        workspaces without a stored secret.
        """
        settings = workspace.get("settings")
        if isinstance(settings, Mapping):
            tenant_secret = self._safe_decrypt(settings.get("app_secret_enc"))
            if tenant_secret:
                return tenant_secret
        return getattr(get_config().auth, "facebook_app_secret", None)

    def _serialize_summary(
        self, row: Mapping[str, Any], source_row: Optional[Mapping[str, Any]]
    ) -> Dict[str, Any]:
        token_value = self._safe_decrypt(row.get("page_access_token_enc"))
        token = row["webhook_token"]
        settings = row.get("settings") if isinstance(row.get("settings"), Mapping) else {}
        app_secret_value = self._safe_decrypt(settings.get("app_secret_enc"))
        return {
            "configured": bool(row.get("page_access_token_enc")),
            "page_access_token_set": bool(row.get("page_access_token_enc")),
            "page_access_token_hint": mask_secret(token_value),
            "app_secret_set": bool(settings.get("app_secret_enc")),
            "app_secret_hint": mask_secret(app_secret_value),
            "webhook_token": token,
            "verify_token": token,
            "webhook_path": f"/api/v1/webhooks/facebook/{token}",
            "page_id": settings.get("page_id") if settings else None,
            "is_active": bool(row["is_active"]),
            "last_verified_at": row.get("last_verified_at"),
            "lead_source_id": str(source_row["id"]) if source_row else None,
            "lead_source_name": source_row.get("name") if source_row else None,
            "lead_source_slug": source_row.get("slug") if source_row else None,
        }

    async def get_config_summary(self, *, tenant_id: str) -> Dict[str, Any]:
        """Return the workspace summary; provisions the webhook token on first read."""

        async def _query() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    row = await self._ensure_workspace_row(cur, tenant_id)
                await conn.commit()
            return row

        row = await with_connection_retry(_query)
        source_row = await find_mapped_source(tenant_id, "facebook", "form")
        return self._serialize_summary(row, source_row)

    async def update_config(
        self, *, tenant_id: str, updates: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Save page token / page id / app secret / activation. Omitted keys stay unchanged."""
        set_clauses: List[str] = []
        params: List[Any] = []
        settings_patch: Dict[str, Any] = {}

        if "page_access_token" in updates and updates.get("page_access_token") is not None:
            raw_token = str(updates.get("page_access_token") or "").strip()
            if len(raw_token) > _SECRET_MAX_LENGTH:
                raise ValidationException(
                    f"page_access_token must be {_SECRET_MAX_LENGTH} characters or fewer",
                    field="page_access_token",
                )
            set_clauses.append("page_access_token_enc = %s")
            params.append(encrypt_secret(raw_token))
            set_clauses.append("last_verified_at = NULL")
        if "page_id" in updates:
            raw_page_id = updates.get("page_id")
            page_id = str(raw_page_id).strip() if raw_page_id is not None else ""
            if len(page_id) > _PAGE_ID_MAX_LENGTH:
                raise ValidationException(
                    f"page_id must be {_PAGE_ID_MAX_LENGTH} characters or fewer",
                    field="page_id",
                )
            settings_patch["page_id"] = page_id or None
        if "app_secret" in updates:
            raw_secret = str(updates.get("app_secret") or "").strip()
            if len(raw_secret) > _SECRET_MAX_LENGTH:
                raise ValidationException(
                    f"app_secret must be {_SECRET_MAX_LENGTH} characters or fewer",
                    field="app_secret",
                )
            # encrypt_secret returns None for blank input, clearing the secret.
            settings_patch["app_secret_enc"] = encrypt_secret(raw_secret)
        if settings_patch:
            set_clauses.append(
                "settings = COALESCE(settings, '{}'::jsonb) || %s::jsonb"
            )
            params.append(Jsonb(settings_patch))
        if "is_active" in updates and updates.get("is_active") is not None:
            set_clauses.append("is_active = %s")
            params.append(bool(updates.get("is_active")))

        async def _update() -> Mapping[str, Any]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await self._ensure_workspace_row(cur, tenant_id)
                    if set_clauses:
                        await cur.execute(
                            f"""
                            UPDATE facebook_workspaces
                            SET {', '.join(set_clauses)}
                            WHERE tenant_id = %s
                            """,
                            (*params, tenant_id),
                        )
                    await cur.execute(
                        f"SELECT {FACEBOOK_WORKSPACE_COLUMNS} FROM facebook_workspaces WHERE tenant_id = %s",
                        (tenant_id,),
                    )
                    row = await cur.fetchone()
                await conn.commit()
            return row

        row = await with_connection_retry(_update)
        logger.info(
            "Facebook settings updated: tenant_id=%s fields=%s",
            tenant_id,
            ",".join(sorted(updates.keys())) or "none",
        )
        source_row = await find_mapped_source(tenant_id, "facebook", "form")
        return self._serialize_summary(row, source_row)

    async def verify_access_token(self, *, tenant_id: str) -> Dict[str, Any]:
        """Check the stored page access token against Graph API and stamp time."""

        async def _load() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT page_access_token_enc FROM facebook_workspaces WHERE tenant_id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_load)
        if not row or not row.get("page_access_token_enc"):
            raise ValidationException(
                "Save a Facebook page access token in Settings first",
                field="page_access_token",
            )
        try:
            access_token = decrypt_secret(row["page_access_token_enc"])
        except ConfigurationException as exc:
            raise ValidationException(
                "Stored page access token could not be decrypted; re-save it in Settings",
                field="page_access_token",
            ) from exc
        if not access_token:
            raise ValidationException(
                "Save a Facebook page access token in Settings first",
                field="page_access_token",
            )
        valid = await build_facebook_adapter().verify_access_token(
            access_token=access_token
        )
        if not valid:
            raise ValidationException(
                "Facebook rejected this page access token",
                field="page_access_token",
            )

        async def _mark() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "UPDATE facebook_workspaces SET last_verified_at = %s WHERE tenant_id = %s",
                        (_utcnow(), tenant_id),
                    )
                await conn.commit()

        await with_connection_retry(_mark)
        logger.info("Facebook page access token verified: tenant_id=%s", tenant_id)
        return await self.get_config_summary(tenant_id=tenant_id)

    # ------------------------------------------------------------------
    # Webhook verification + ingestion
    # ------------------------------------------------------------------

    async def _load_workspace(self, token: str) -> Optional[Mapping[str, Any]]:
        async def _query() -> Optional[Mapping[str, Any]]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {FACEBOOK_WORKSPACE_COLUMNS} FROM facebook_workspaces WHERE webhook_token = %s",
                        (token,),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def verify_subscription(
        self,
        *,
        webhook_token: str,
        mode: Optional[str],
        verify_token: Optional[str],
        challenge: Optional[str],
    ) -> str:
        """Answer Meta's ``GET`` webhook verification handshake."""
        token = (webhook_token or "").strip()
        workspace = await self._load_workspace(token) if token else None
        if workspace is None:
            raise BusinessLogicException(
                "Unknown Facebook webhook",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                http_status=404,
            )
        if (mode or "").strip().lower() != "subscribe":
            raise ValidationException("Unsupported Facebook webhook mode")
        expected = str(workspace["webhook_token"])
        if not verify_token or not secrets.compare_digest(str(verify_token), expected):
            raise AuthenticationException(
                "Facebook verify token mismatch", http_status=403
            )
        if not challenge:
            raise ValidationException("Missing hub.challenge")
        return str(challenge)

    @staticmethod
    def _parse_payload(raw_body: bytes) -> Dict[str, Any]:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValidationException(
                "Facebook webhook payload is not valid JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise ValidationException(
                "Facebook webhook payload must be a JSON object"
            )
        return payload

    async def _record_ignored(
        self, tenant_id: str, external_event_id: str, payload: Mapping[str, Any]
    ) -> None:
        entries = payload.get("entry")
        compact = {
            "object": payload.get("object"),
            "entry_count": len(entries) if isinstance(entries, (list, tuple)) else 0,
        }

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
                        (
                            tenant_id,
                            _PROVIDER,
                            _EVENT_TYPE,
                            external_event_id,
                            Jsonb(compact),
                        ),
                    )
                await conn.commit()

        await with_connection_retry(_insert)

    async def _claim_event(
        self, tenant_id: str, external_event_id: str, payload: Mapping[str, Any]
    ) -> Optional[str]:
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
                            _EVENT_TYPE,
                            external_event_id[:255],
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
                        (
                            tenant_id,
                            _PROVIDER,
                            _EVENT_TYPE,
                            external_event_id[:255],
                        ),
                    )
                    existing = await cur.fetchone()
                    if existing is None:
                        await conn.commit()
                        return None
                    if existing["status"] in ("processed", "ignored"):
                        await conn.commit()
                        return None
                    stale_before = _utcnow() - timedelta(
                        minutes=_PROCESSING_STALE_MINUTES
                    )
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

    async def _mark_processed(self, event_id: str, lead_id: str) -> None:
        async def _update() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE webhook_events
                        SET status = 'processed', lead_id = %s,
                            error_message = NULL, processed_at = now()
                        WHERE id = %s
                        """,
                        (lead_id, event_id),
                    )
                await conn.commit()

        try:
            await with_connection_retry(_update)
        except Exception as exc:  # noqa: BLE001 - audit failures stay non-fatal
            logger.warning(
                "Could not mark Facebook webhook event processed: event_id=%s error=%s",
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
                "Could not mark Facebook webhook event failed: event_id=%s error=%s",
                event_id,
                exc,
            )

    async def process_webhook(
        self,
        *,
        webhook_token: str,
        raw_body: bytes,
        signature_header: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate, deduplicate and ingest one Facebook Lead Ads delivery."""
        token = (webhook_token or "").strip()
        if not token or len(token) > 96:
            raise BusinessLogicException(
                "Unknown Facebook webhook",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                http_status=404,
            )
        workspace = await self._load_workspace(token)
        if workspace is None:
            raise BusinessLogicException(
                "Unknown Facebook webhook",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
                http_status=404,
            )
        tenant_id = str(workspace["tenant_id"])
        if not workspace["is_active"]:
            raise BusinessLogicException(
                "Facebook integration is disabled for this workspace",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                http_status=403,
            )

        # Meta signs direct deliveries with the app secret (the tenant's own
        # app secret when saved, else the global one); forwarded payloads
        # (Make/Zapier) arrive unsigned. Enforce only when a signature is sent.
        app_secret = self._resolve_app_secret(workspace)
        if signature_header and app_secret:
            if not verify_meta_signature(
                app_secret=app_secret,
                header=signature_header,
                raw_body=raw_body,
            ):
                raise AuthenticationException(
                    "Invalid Facebook webhook signature", http_status=401
                )

        payload = self._parse_payload(raw_body)
        items = expand_leadgen_events(payload)
        if not items:
            await self._record_ignored(tenant_id, _event_key(payload), payload)
            logger.info(
                "Ignored Facebook webhook event: tenant_id=%s object=%s",
                tenant_id,
                payload.get("object"),
            )
            return {"status": "ignored", "event_type": _EVENT_TYPE, "processed": 0}

        access_token = self._safe_decrypt(workspace.get("page_access_token_enc"))
        processed_lead_ids: List[str] = []
        for item in items:
            external_event_id = _event_key(item)
            event_id = await self._claim_event(
                tenant_id, external_event_id, item
            )
            if event_id is None:
                continue
            try:
                lead_id = await self._ingest_lead(
                    tenant_id=tenant_id,
                    item=item,
                    access_token=access_token,
                )
            except HUPlatformException as exc:
                await self._mark_failed(event_id, exc.message)
                raise
            except Exception as exc:  # noqa: BLE001 - 5xx so Meta retries
                logger.exception(
                    "Facebook lead ingestion failed: tenant_id=%s event_id=%s",
                    tenant_id,
                    event_id,
                )
                await self._mark_failed(
                    event_id, "Unexpected server error during Facebook lead ingestion"
                )
                raise InfrastructureException(
                    "Failed to ingest Facebook lead"
                ) from exc
            await self._mark_processed(event_id, lead_id)
            processed_lead_ids.append(lead_id)

        if not processed_lead_ids:
            return {
                "status": "duplicate",
                "event_type": _EVENT_TYPE,
                "processed": 0,
            }
        return {
            "status": "processed",
            "event_type": _EVENT_TYPE,
            "processed": len(processed_lead_ids),
            "lead_id": processed_lead_ids[0],
        }

    async def _ingest_lead(
        self,
        *,
        tenant_id: str,
        item: Mapping[str, Any],
        access_token: Optional[str],
    ) -> str:
        lead_data = dict(item)
        if not lead_data.get("field_data") and not lead_data.get("fields"):
            leadgen_id = _clean_text(lead_data.get("leadgen_id"), 120)
            if not leadgen_id:
                raise ValidationException(
                    "Facebook lead event is missing leadgen_id and field_data"
                )
            if not access_token:
                raise ConfigurationException(
                    "Facebook page access token is not configured",
                    config_key="page_access_token",
                    http_status=503,
                )
            fetched = await build_facebook_adapter().fetch_lead(
                leadgen_id=leadgen_id, access_token=access_token
            )
            merged = dict(lead_data)
            merged.update(fetched)
            for key in ("ad_id", "adset_id", "campaign_id", "form_id", "page_id"):
                if not merged.get(key) and lead_data.get(key):
                    merged[key] = lead_data[key]
            lead_data = merged

        details = extract_facebook_lead(lead_data)
        if not any((details["name"], details["email"], details["phone"])):
            raise ValidationException("Facebook lead contains no contact details")

        occurred_at = _parse_datetime(lead_data.get("created_time")) or _utcnow()
        source_id = await ensure_facebook_form_source(tenant_id)
        attribution = details["attribution"] or None
        lead_id = await self._find_existing_lead(
            tenant_id, email=details["email"], phone=details["phone"]
        )
        created_lead = False
        if lead_id is None:
            payload: Dict[str, Any] = {
                "name": details["name"] or "Facebook Form Lead",
                "source_id": source_id,
            }
            if details["initial_notes"]:
                payload["initial_notes"] = details["initial_notes"]
            if details["email"]:
                payload["email"] = details["email"]
            if details["phone"]:
                payload["phone"] = details["phone"]
            if details["city"]:
                payload["city"] = details["city"]
            if details["address"]:
                payload["address"] = details["address"]
            if attribution:
                payload["attribution"] = attribution
            created = await get_lead_service().create_lead(
                tenant_id=tenant_id,
                created_by=None,
                payload=payload,
                event_source="api",
                actor_id=None,
                occurred_at=occurred_at,
            )
            lead_id = str(created["id"])
            created_lead = True
        else:
            existing = await self._get_lead_row(tenant_id, lead_id)
            updates: Dict[str, Any] = {}
            if details["name"] and (
                not existing.get("name")
                or str(existing["name"]) in _PLACEHOLDER_LEAD_NAMES
            ):
                updates["name"] = details["name"]
            if details["email"] and not existing.get("email"):
                updates["email"] = details["email"]
            if details["phone"] and not existing.get("phone"):
                updates["phone"] = details["phone"]
            if details["city"] and not existing.get("city"):
                updates["city"] = details["city"]
            if details["address"] and not existing.get("address"):
                updates["address"] = details["address"]
            if details["initial_notes"] and not existing.get("initial_notes"):
                updates["initial_notes"] = details["initial_notes"]
            if source_id and (
                not existing.get("source_id")
                or is_unattributed_source(
                    existing.get("source_slug"), existing.get("source_name")
                )
            ):
                updates["source_id"] = source_id
            if attribution:
                updates["attribution"] = attribution
            if updates:
                await get_lead_service().update_lead(
                    lead_id,
                    tenant_id=tenant_id,
                    payload=updates,
                    event_source="api",
                    occurred_at=occurred_at,
                )

        form_name = details.get("form_name")
        await get_lead_service().record_event(
            lead_id,
            tenant_id=tenant_id,
            event_type="facebook.form_submitted",
            event_source="api",
            description=(
                f"Facebook Lead Form submitted ({form_name})"
                if form_name
                else "Facebook Lead Form submitted"
            ),
            payload={
                "leadgen_id": details.get("leadgen_id"),
                "form_id": details.get("form_id"),
                "form_name": form_name,
                "campaign_id": details.get("campaign_id"),
                "campaign_name": details.get("campaign_name"),
                "adset_id": details.get("adset_id"),
                "ad_id": details.get("ad_id"),
                "answers": details.get("answers") or [],
                "created_lead": created_lead,
            },
            external_id=details.get("leadgen_id"),
            occurred_at=occurred_at,
        )
        return lead_id

    async def _find_existing_lead(
        self, tenant_id: str, *, email: Optional[str], phone: Optional[str]
    ) -> Optional[str]:
        digits = _NON_DIGIT_RE.sub("", phone or "")

        async def _query() -> Optional[str]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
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

    async def _get_lead_row(
        self, tenant_id: str, lead_id: str
    ) -> Mapping[str, Any]:
        async def _query() -> Mapping[str, Any]:
            async with get_db_connection(autocommit=True) as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT l.id, l.name, l.email, l.phone, l.city, l.address,
                               l.initial_notes, l.source_id::text AS source_id,
                               s.slug AS source_slug, s.name AS source_name
                        FROM leads l
                        LEFT JOIN lead_sources s ON s.id = l.source_id
                        WHERE l.id = %s AND l.tenant_id = %s
                        """,
                        (lead_id, tenant_id),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)


_facebook_service: Optional[FacebookLeadsService] = None


def get_facebook_service() -> FacebookLeadsService:
    """Return the process-wide Facebook Lead Ads service."""
    global _facebook_service
    if _facebook_service is None:
        _facebook_service = FacebookLeadsService()
    return _facebook_service
