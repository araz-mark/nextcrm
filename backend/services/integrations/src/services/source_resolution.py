"""Resolve the tenant lead source for an ingested lead.

Lead intake carries two independent dimensions:

* **channel** — where the conversation happened: website chat widget or
  WhatsApp (``channel`` = ``website`` / ``whatsapp``);
* **platform** — where the visit originated: Facebook, Instagram, Google
  organic or Google Ads (``detect_attribution_platform``).

Tenants maintain sources such as ``Facebook - Web Widget``,
``Google Ads - WhatsApp``, ``Instagram - Form`` or a generic ``SEO`` source.
This module maps ``platform + channel form`` onto the tenant's own
``lead_sources`` row, preferring exact slug candidates and then matching by
normalised name tokens. When a tenant has no matching source it is
auto-provisioned with the canonical name/slug so ingestion never fails.
"""

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from backend.libs.common.logging import get_logger
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.leads.src.services.attribution import (
    detect_attribution_platform,
)

logger = get_logger(__name__)

_PLATFORM_LABELS: Dict[str, str] = {
    "facebook": "Facebook",
    "instagram": "Instagram",
    "google": "Google",
    "google_ads": "Google Ads",
}
_FORM_LABELS: Dict[str, str] = {
    "widget": "Web Widget",
    "whatsapp": "WhatsApp",
    "form": "Form",
}
_FORM_SLUGS: Dict[str, str] = {
    "widget": "web_widget",
    "whatsapp": "whatsapp",
    "form": "form",
}
# Preferred existing slugs per platform + channel form. Tenants often created
# their sources before the naming convention settled (e.g. ``facebook`` for
# "Facebook - Whatsapp"), so the token matcher is the real fallback.
_SLUG_CANDIDATES: Dict[Tuple[str, str], Tuple[str, ...]] = {
    ("google", "widget"): ("google_web_widget", "google_widget"),
    ("google", "whatsapp"): ("google_whatsapp",),
    ("google", "form"): ("google_form", "google_forms"),
    ("google_ads", "widget"): ("google_ads_web_widget", "google_ads_widget"),
    ("google_ads", "whatsapp"): ("google_ads_whatsapp",),
    ("google_ads", "form"): ("google_ads_form", "google_ads_forms"),
    ("facebook", "widget"): ("facebook_web_widget", "facebook_widget"),
    ("facebook", "whatsapp"): ("facebook_whatsapp",),
    ("facebook", "form"): ("facebook_form", "facebook_forms"),
    ("instagram", "widget"): ("instagram_web_widget", "instagram_widget"),
    ("instagram", "whatsapp"): ("instagram_whatsapp",),
    ("instagram", "form"): ("instagram_form", "instagram_forms"),
}

# Legacy auto-provisioned sources that mean "no source was known yet". An
# existing lead attached to one of these may be re-labelled once attribution
# identifies the real platform/channel.
_DEFAULT_SOURCE_SLUGS = frozenset({"website", "whatsapp"})
_DEFAULT_SOURCE_NAMES = frozenset({"website", "whatsapp", "website whatsapp"})

_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_COMPACT_RE = re.compile(r"[^a-z0-9]+")


def _tokens(value: Any) -> set:
    return {token for token in _TOKEN_SPLIT_RE.split(str(value or "").lower()) if token}


def _compact(value: Any) -> str:
    return _COMPACT_RE.sub("", str(value or "").lower())


def describe_source(source: Mapping[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """Classify a tenant source row into ``(platform, form)``.

    ``platform`` is one of facebook / instagram / google / google_ads (or
    ``None`` for channel-only sources such as "Website form"), and ``form`` is
    one of widget / whatsapp / form (or ``None``).
    """
    name = str(source.get("name") or "")
    slug = str(source.get("slug") or "")
    text = f"{name} {slug}"
    tokens = _tokens(text)
    compact = _compact(text)

    platform: Optional[str] = None
    if "instagram" in compact or tokens & {"instagram", "ig", "insta"}:
        platform = "instagram"
    elif "facebook" in compact or tokens & {"facebook", "fb", "meta"}:
        platform = "facebook"
    elif "google" in compact or tokens & {"adwords", "gads"}:
        is_ads = bool(
            tokens & {"ads", "adwords", "gads"}
            or "googleads" in compact
            or "google_ad" in compact
        )
        platform = "google_ads" if is_ads else "google"

    form: Optional[str] = None
    if "whatsapp" in compact or "whatsapp" in tokens:
        form = "whatsapp"
    elif (
        tokens & {"widget", "webchat", "chatwidget"}
        or "webwidget" in compact
        or "webchat" in compact
        or "chatwidget" in compact
    ):
        form = "widget"
    elif tokens & {"form", "forms"} or "leadform" in compact or "leadforms" in compact:
        form = "form"

    return platform, form


def match_source(
    sources: Sequence[Mapping[str, Any]],
    platform: Optional[str],
    form: Optional[str],
) -> Optional[Mapping[str, Any]]:
    """Find the tenant source matching ``platform`` + ``form`` (no DB access)."""
    if not platform:
        return None
    by_slug = {
        str(source.get("slug") or "").strip().lower(): source
        for source in sources
        if source.get("slug")
    }
    for slug in _SLUG_CANDIDATES.get((platform, form or ""), ()):
        if slug in by_slug:
            return by_slug[slug]
    for source in sources:
        source_platform, source_form = describe_source(source)
        if source_platform == platform and form and source_form == form:
            return source
    return None


def canonical_source_name(platform: str, form: str) -> str:
    label = _PLATFORM_LABELS[platform]
    if form == "form":
        return f"{label} Form"
    return f"{label} - {_FORM_LABELS[form]}"


def canonical_source_slug(platform: str, form: str) -> str:
    return f"{platform}_{_FORM_SLUGS[form]}"


def is_unattributed_source(slug: Any, name: Any) -> bool:
    """True when a source is a legacy generic default, not a chosen one."""
    slug_text = str(slug or "").strip().lower()
    name_text = " ".join(str(name or "").split()).lower()
    return slug_text in _DEFAULT_SOURCE_SLUGS or name_text in _DEFAULT_SOURCE_NAMES


async def _list_sources(tenant_id: str) -> List[Mapping[str, Any]]:
    async def _query() -> List[Mapping[str, Any]]:
        async with get_db_connection(autocommit=True) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id::text AS id, name, slug
                    FROM lead_sources
                    WHERE tenant_id = %s
                    ORDER BY created_at ASC
                    """,
                    (tenant_id,),
                )
                return list(await cur.fetchall())

    return await with_connection_retry(_query)


async def _ensure_mapped_source(
    tenant_id: str, platform: str, form: str
) -> str:
    sources = await _list_sources(tenant_id)
    matched = match_source(sources, platform, form)
    if matched is not None:
        return str(matched["id"])

    name = canonical_source_name(platform, form)
    slug = canonical_source_slug(platform, form)

    async def _insert() -> Mapping[str, Any]:
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO lead_sources (tenant_id, name, slug)
                    VALUES (%s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (tenant_id, name, slug),
                )
                await cur.execute(
                    """
                    SELECT id::text AS id, name, slug
                    FROM lead_sources
                    WHERE tenant_id = %s
                      AND (slug = %s OR lower(name) = lower(%s))
                    ORDER BY (slug = %s) DESC, created_at ASC
                    LIMIT 1
                    """,
                    (tenant_id, slug, name, slug),
                )
                row = await cur.fetchone()
            await conn.commit()
        if row is None:  # pragma: no cover - guarded by insert above
            from backend.libs.common.exceptions import InfrastructureException

            raise InfrastructureException("Could not provision the mapped lead source")
        return row

    row = await with_connection_retry(_insert)
    logger.info(
        "Provisioned lead source for attribution: tenant_id=%s name=%s slug=%s",
        tenant_id,
        row.get("name"),
        row.get("slug"),
    )
    return str(row["id"])


async def find_mapped_source(
    tenant_id: str, platform: str, form: str
) -> Optional[Mapping[str, Any]]:
    """Return the tenant source matching ``platform`` + ``form`` without provisioning."""
    sources = await _list_sources(tenant_id)
    return match_source(sources, platform, form)


async def resolve_attribution_source(
    tenant_id: str,
    *,
    channel: str,
    attribution: Optional[Any],
    override_source_id: Optional[str] = None,
) -> Optional[str]:
    """Return the source id for a lead's platform + channel, or None.

    An explicit per-channel override always wins. Without any attribution
    platform signal ``None`` is returned so the caller can fall back to the
    channel's default source.
    """
    if override_source_id:
        return str(override_source_id)
    if not attribution:
        return None
    platform = detect_attribution_platform(attribution)
    if not platform:
        return None
    form = "whatsapp" if channel == "whatsapp" else "widget"
    return await _ensure_mapped_source(tenant_id, platform, form)


async def ensure_facebook_form_source(tenant_id: str) -> str:
    """Return (or provision) the tenant's "Facebook Form" lead source."""
    return await _ensure_mapped_source(tenant_id, "facebook", "form")


async def _find_or_create_exact_source(tenant_id: str, name: str, slug: str) -> str:
    sources = await _list_sources(tenant_id)
    for source in sources:
        if str(source.get("slug") or "").strip().lower() == slug:
            return str(source["id"])
    for source in sources:
        if str(source.get("name") or "").strip().lower() == name.lower():
            return str(source["id"])

    async def _insert() -> Mapping[str, Any]:
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO lead_sources (tenant_id, name, slug)
                    VALUES (%s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (tenant_id, name, slug),
                )
                await cur.execute(
                    """
                    SELECT id::text AS id, name, slug FROM lead_sources
                    WHERE tenant_id = %s AND (slug = %s OR lower(name) = lower(%s))
                    ORDER BY (slug = %s) DESC, created_at ASC
                    LIMIT 1
                    """,
                    (tenant_id, slug, name, slug),
                )
                row = await cur.fetchone()
            await conn.commit()
        if row is None:  # pragma: no cover - guarded by insert above
            from backend.libs.common.exceptions import InfrastructureException

            raise InfrastructureException(
                "Could not provision the automatic lead source"
            )
        return row

    row = await with_connection_retry(_insert)
    return str(row["id"])


async def ensure_default_channel_source(tenant_id: str, channel: str) -> str:
    """Fallback source used when a conversation carries no attribution."""
    if channel == "whatsapp":
        return await _find_or_create_exact_source(tenant_id, "WhatsApp", "whatsapp")

    # Website widget fallback: skip legacy generic sources that are actually
    # labelled for another channel (e.g. slug "website" named "Website WhatsApp").
    sources = await _list_sources(tenant_id)
    for source in sources:
        slug = str(source.get("slug") or "").strip().lower()
        name = " ".join(str(source.get("name") or "").split()).lower()
        if slug == "website" and "whatsapp" not in name:
            return str(source["id"])
    for source in sources:
        name = " ".join(str(source.get("name") or "").split()).lower()
        platform, form = describe_source(source)
        if platform is None and form == "widget" and "whatsapp" not in name:
            return str(source["id"])
    for source in sources:
        name = " ".join(str(source.get("name") or "").split()).lower()
        if name in ("website", "web widget", "website chat", "website - web widget"):
            return str(source["id"])
    if not any(
        str(source.get("slug") or "").strip().lower() == "website"
        for source in sources
    ):
        return await _find_or_create_exact_source(tenant_id, "Website", "website")
    return await _find_or_create_exact_source(
        tenant_id, "Website - Web Widget", "website_widget"
    )
