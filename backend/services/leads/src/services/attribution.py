"""Tracking attribution parsing and normalisation.

Leads reach the CRM through several channels that each carry tracking data
differently:

* **CRM / landing pages** — UTMs, ``gclid``/``gbraid``/``wbraid`` (Google Ads),
  ``fbclid`` (Meta), campaign/adset/ad ids, the landing page and the referrer.
* **WhatsApp chats** — the lead is created from a conversation; the first
  message may contain a prefilled landing URL with UTMs, or the WhatsApp
  webhook carries a Meta click-to-WhatsApp ``referral`` object
  (``source_url`` + ``ctwa_clid`` + ``source_id``).
* **Facebook lead forms** — structured payloads carrying ``fbclid``,
  ``campaign_id``, ``adset_id``, ``ad_id``, ...
* **Google Ads → landing page WhatsApp button** — the button forwards the
  landing page URL / query string inside the prefilled WhatsApp message.

``parse_attribution`` accepts any mix of those shapes and returns normalised
``lead_attributions`` columns (or ``None`` when nothing meaningful was sent).
Unknown query params (``ctwa_clid``, ``gad_source``, ...) are kept in
``extra_params`` for reporting.
"""

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import parse_qsl, unquote_plus, urlparse

from backend.libs.contracts.models.lead import ATTRIBUTION_VALUE_COLUMNS

_SCALAR_COLUMNS = tuple(
    column for column in ATTRIBUTION_VALUE_COLUMNS if column != "extra_params"
)

_MAX_ATTRIBUTION_LENGTH = 255
_MAX_URL_LENGTH = 4000

# Field aliases (normalised keys → ``lead_attributions`` column). Column names
# map to themselves; the rest cover provider / human spellings.
_ALIASES: Dict[str, str] = {column: column for column in _SCALAR_COLUMNS}
_ALIASES.update(
    {
        # Landing / source page.
        "landing_url": "landing_page_url",
        "landing_page": "landing_page_url",
        "source_page": "landing_page_url",
        "source_url": "landing_page_url",
        "page_url": "landing_page_url",
        "url": "landing_page_url",
        "destination_url": "landing_page_url",
        # Referral / referrer page.
        "referrer": "referrer_url",
        "referer": "referrer_url",
        "referral_page": "referrer_url",
        "referrer_page": "referrer_url",
        "referral_url": "referrer_url",
        "ref_url": "referrer_url",
        # Ad-platform click ids.
        "fb_click_id": "fbclid",
        "facebook_click_id": "fbclid",
        "google_click_id": "gclid",
        "google_gclid": "gclid",
        "microsoft_click_id": "msclkid",
        "bing_click_id": "msclkid",
        "tiktok_click_id": "ttclid",
        "linkedin_click_id": "li_fat_id",
        # Campaign / adset / ad identifiers.
        "campaign_name": "utm_campaign",
        "campaign": "utm_campaign",
        "fb_campaign_id": "campaign_id",
        "meta_campaign_id": "campaign_id",
        "google_campaign_id": "campaign_id",
        "ad_campaign_id": "campaign_id",
        "ad_set_id": "adset_id",
        "fb_adset_id": "adset_id",
        "meta_adset_id": "adset_id",
        "fb_ad_id": "ad_id",
        "meta_ad_id": "ad_id",
        "google_ad_id": "ad_id",
    }
)

_LANDING_KEYS = frozenset(
    {
        "landing_page_url",
        "landing_url",
        "landing_page",
        "source_page",
        "source_url",
        "page_url",
        "url",
        "destination_url",
    }
)
_REFERRER_KEYS = frozenset(
    {
        "referrer_url",
        "referrer",
        "referer",
        "referral_page",
        "referrer_page",
        "referral_url",
        "ref_url",
    }
)
_REFERRAL_CONTAINER_KEYS = frozenset(
    {"whatsapp_referral", "meta_referral", "referral_context", "ctwa_referral"}
)
_MESSAGE_KEYS = frozenset(
    {"message", "text", "whatsapp_message", "message_text", "first_message"}
)
_EXTRA_CONTAINER_KEYS = frozenset({"extra_params", "extras", "extra", "metadata"})

_URL_RE = re.compile(r"https?://[^\s<>\"']+")
_KV_RE = re.compile(r"(?<![\w&])([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*([^\s&;,]+)")
_CAMEL_BOUNDARY = re.compile(r"([a-z0-9])([A-Z])")
_MULTI_UNDERSCORE = re.compile(r"_+")


def _normalize_key(key: Any) -> str:
    """Normalise a payload key: camelCase → snake_case, lower-case, underscores."""
    text = _CAMEL_BOUNDARY.sub(r"\1_\2", str(key).strip())
    text = re.sub(r"[\s\-]+", "_", text).lower()
    return _MULTI_UNDERSCORE.sub("_", text).strip("_")


def _clean_scalar(value: Any) -> Optional[str]:
    """Trim a scalar tracking value and clamp it to the varchar(255) limit."""
    if value is None or isinstance(value, (Mapping, list, tuple, set)):
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:_MAX_ATTRIBUTION_LENGTH]


def _clean_url(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:_MAX_URL_LENGTH]


def _extra_value(value: Any) -> Any:
    """Coerce a leftover param to something JSON-serialisable and non-empty."""
    if value is None:
        return None
    if isinstance(value, Mapping):
        return {str(k): _extra_value(v) for k, v in value.items() if _extra_value(v) not in (None, "")}
    if isinstance(value, (list, tuple, set)):
        items = [_extra_value(item) for item in value]
        return [item for item in items if item not in (None, "")]
    if isinstance(value, (bool, int, float)):
        return value
    text = str(value).strip()
    return text or None


def _params_from_text(text: str) -> Dict[str, str]:
    """Extract normalised query / key=value params from a URL or message blob."""
    params: Dict[str, str] = {}
    if not text:
        return params

    # Full URLs anywhere in the text (landing links, prefilled WhatsApp text).
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,);'\"")
        parsed = urlparse(url)
        for key, value in parse_qsl(parsed.query, keep_blank_values=False):
            normalised = _normalize_key(key)
            cleaned = _clean_scalar(value)
            if normalised and cleaned is not None:
                params.setdefault(normalised, cleaned)

    # Relative landing URLs such as ``/services/tax/?utm_source=...``.
    stripped = text.strip()
    if stripped.startswith("/") or ("?" in stripped and not _URL_RE.match(stripped)):
        parsed = urlparse(stripped)
        for key, value in parse_qsl(parsed.query, keep_blank_values=False):
            normalised = _normalize_key(key)
            cleaned = _clean_scalar(value)
            if normalised and cleaned is not None:
                params.setdefault(normalised, cleaned)

    # Bare ``key=value`` pairs outside URLs (WhatsApp prefilled messages).
    without_urls = _URL_RE.sub(" ", text)
    for match in _KV_RE.finditer(without_urls):
        normalised = _normalize_key(match.group(1))
        cleaned = _clean_scalar(unquote_plus(match.group(2)))
        if normalised and cleaned is not None:
            params.setdefault(normalised, cleaned)
    return params


def _first_url(text: str) -> Optional[str]:
    match = _URL_RE.search(text or "")
    if not match:
        return None
    return match.group(0).rstrip(".,);'\"")


@dataclass(frozen=True)
class AttributionData:
    """Normalised ``lead_attributions`` column values."""

    values: Dict[str, Any]

    @property
    def extra_params(self) -> Dict[str, Any]:
        return dict(self.values.get("extra_params") or {})

    @property
    def is_empty(self) -> bool:
        scalar = any(
            self.values.get(column) not in (None, "")
            for column in _SCALAR_COLUMNS
        )
        return not scalar and not self.extra_params

    def to_columns(self) -> Dict[str, Any]:
        """Plain dict keyed by every ``ATTRIBUTION_VALUE_COLUMNS`` column."""
        return {column: self.values.get(column) for column in ATTRIBUTION_VALUE_COLUMNS}


def _parse_referral(
    referral: Mapping[str, Any],
    url_params: Dict[str, str],
) -> Dict[str, Any]:
    """Translate a Meta click-to-WhatsApp / Facebook referral object.

    ``source_url`` is parsed for its query params (and used as the landing
    page); ``ctwa_clid`` and the remaining referral metadata land in
    ``extra_params``; ``source_id`` becomes ``ad_id`` when the referral points
    at an ad.
    """
    normalised: Dict[str, Any] = {}
    for key, value in referral.items():
        if value is None:
            continue
        normalised[_normalize_key(key)] = value

    extras: Dict[str, Any] = {}
    source_url = normalised.get("source_url") or normalised.get("landing_page_url")
    if isinstance(source_url, str) and source_url.strip():
        for key, value in _params_from_text(source_url).items():
            url_params.setdefault(key, value)

    source_type = _clean_scalar(normalised.get("source_type"))
    source_id = _clean_scalar(normalised.get("source_id"))
    if source_id:
        extras["referral_source_id"] = source_id
        if source_type is None or source_type == "ad":
            url_params.setdefault("ad_id", source_id)
    if source_type:
        extras["referral_source_type"] = source_type

    for field in (
        "ctwa_clid",
        "headline",
        "body",
        "media_type",
        "image_url",
        "video_url",
        "thumbnail_url",
        "ref",
    ):
        value = _clean_scalar(normalised.get(field))
        if not value:
            continue
        extra_key = "ctwa_clid" if field == "ctwa_clid" else f"referral_{field}"
        extras[extra_key] = value

    for key, value in normalised.items():
        if key in {
            "source_url",
            "landing_page_url",
            "source_id",
            "source_type",
            "ctwa_clid",
            "headline",
            "body",
            "media_type",
            "image_url",
            "video_url",
            "thumbnail_url",
            "ref",
        }:
            continue
        cleaned = _extra_value(value)
        if cleaned not in (None, ""):
            extras[f"referral_{key}"] = cleaned

    return extras


def parse_attribution(
    data: Optional[Mapping[str, Any]],
) -> Optional[AttributionData]:
    """Normalise tracking data from any supported intake channel.

    Accepts a mapping (Pydantic model dumps, webhook payloads, form bodies) and
    returns ``None`` when no usable tracking data was present.
    """
    if data is None:
        return None
    if hasattr(data, "model_dump"):
        data = data.model_dump()
    if not isinstance(data, Mapping) or not data:
        return None

    url_params: Dict[str, str] = {}
    explicit_params: Dict[str, Any] = {}
    extra_source: Dict[str, Any] = {}
    referral_obj: Optional[Mapping[str, Any]] = None
    message_texts: List[str] = []
    landing_text: Optional[str] = None
    referrer_text: Optional[str] = None

    for raw_key, raw_value in data.items():
        key = _normalize_key(raw_key)
        if raw_value is None:
            continue

        if key in _REFERRAL_CONTAINER_KEYS:
            if isinstance(raw_value, Mapping):
                referral_obj = raw_value
            continue

        if key == "referral":
            if isinstance(raw_value, Mapping):
                referral_obj = raw_value
            elif isinstance(raw_value, str):
                cleaned = _clean_url(raw_value)
                if cleaned and referrer_text is None:
                    referrer_text = cleaned
            continue

        if key in _MESSAGE_KEYS:
            if isinstance(raw_value, str) and raw_value.strip():
                message_texts.append(raw_value)
            continue

        if key in _EXTRA_CONTAINER_KEYS:
            if isinstance(raw_value, Mapping):
                for extra_key, extra_value in raw_value.items():
                    extra_source[_normalize_key(extra_key)] = extra_value
            continue

        if key in _LANDING_KEYS:
            if isinstance(raw_value, str) and landing_text is None:
                cleaned = _clean_url(raw_value)
                if cleaned:
                    landing_text = cleaned
            continue

        if key in _REFERRER_KEYS:
            if isinstance(raw_value, str) and referrer_text is None:
                cleaned = _clean_url(raw_value)
                if cleaned:
                    referrer_text = cleaned
            continue

        if isinstance(raw_value, Mapping):
            extra_source[key] = dict(raw_value)
            continue
        if isinstance(raw_value, (list, tuple, set)):
            extra_source[key] = [str(item) for item in raw_value]
            continue

        cleaned = _clean_scalar(raw_value)
        if cleaned is not None:
            explicit_params[key] = cleaned

    # URL params: landing first (wins), then referrer, then message text and
    # referral source_url as lower-priority fallbacks.
    for url in (landing_text, referrer_text):
        if url:
            for key, value in _params_from_text(url).items():
                url_params.setdefault(key, value)

    for text in message_texts:
        candidate = _first_url(text)
        if candidate and landing_text is None:
            landing_text = candidate
        for key, value in _params_from_text(text).items():
            url_params.setdefault(key, value)

    # Extra payloads may also contain standard tracking keys; keep them as
    # low-priority input so anything unknown still lands in extra_params.
    for key, value in extra_source.items():
        if isinstance(value, (Mapping, list, tuple, set)):
            continue
        cleaned = _clean_scalar(value)
        if cleaned is not None:
            url_params.setdefault(key, cleaned)

    referral_extras: Dict[str, Any] = {}
    if referral_obj:
        if landing_text is None:
            for raw_key, raw_value in referral_obj.items():
                if _normalize_key(raw_key) in ("source_url", "landing_page_url"):
                    if isinstance(raw_value, str):
                        landing_text = _clean_url(raw_value)
                    break
        referral_extras = _parse_referral(referral_obj, url_params)

    merged: Dict[str, Any] = {}
    merged.update(url_params)
    merged.update(explicit_params)  # explicit payload fields override URLs

    values: Dict[str, Any] = {column: None for column in _SCALAR_COLUMNS}
    values["landing_page_url"] = _clean_url(landing_text)
    values["referrer_url"] = _clean_url(referrer_text)

    leftovers: Dict[str, Any] = {}
    # Non-scalar extras stay as-is unless they are recognised tracking keys.
    for key, value in extra_source.items():
        if isinstance(value, (Mapping, list, tuple, set)):
            leftovers[key] = _extra_value(value)

    for key, raw_value in merged.items():
        column = _ALIASES.get(key)
        if column is None:
            extra_value = _extra_value(raw_value)
            if extra_value not in (None, ""):
                leftovers[key] = extra_value
            continue

        if column in ("landing_page_url", "referrer_url"):
            cleaned_url = _clean_url(raw_value)
            if cleaned_url and values[column] is None:
                values[column] = cleaned_url
            continue

        cleaned = _clean_scalar(raw_value)
        if cleaned is not None:
            values[column] = cleaned

    extra_params: Dict[str, Any] = {}
    for key, value in leftovers.items():
        cleanup = _extra_value(value)
        if cleanup not in (None, ""):
            extra_params[key] = cleanup
    for key, value in referral_extras.items():
        cleanup = _extra_value(value)
        if cleanup not in (None, ""):
            extra_params[key] = cleanup
    values["extra_params"] = extra_params

    result = AttributionData(values=values)
    if result.is_empty:
        return None
    return result


def _compact_token(value: Any) -> str:
    """Lower-case alphanumerics only, so ``facebook_ads`` == ``facebookads``."""
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _platform_from_source(value: Any) -> Optional[str]:
    """Recognise the ad platform encoded in a ``utm_source`` value."""
    compact = _compact_token(value)
    if not compact:
        return None
    if "instagram" in compact or compact in {"ig", "insta"}:
        return "instagram"
    if (
        "facebook" in compact
        or compact in {"fb", "meta"}
        or compact.startswith(("fbads", "metaads"))
    ):
        return "facebook"
    if "google" in compact or compact in {"adwords", "gads"}:
        return "google"
    return None


def _platform_from_referrer(value: Any) -> Optional[str]:
    """Fallback platform hint from a referrer / landing host."""
    if not value:
        return None
    try:
        host = (urlparse(str(value)).hostname or "").lower()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return None
    if host.endswith("instagram.com") or host == "instagr.am":
        return "instagram"
    if (
        host in {"facebook.com", "fb.com", "m.facebook.com", "l.facebook.com", "lm.facebook.com", "meta.com"}
        or host.endswith(".facebook.com")
    ):
        return "facebook"
    if "googleadservices" in host or host.startswith("ads.google"):
        return "google_ads"
    if host == "google.com" or host.startswith("google.") or ".google." in host:
        return "google"
    return None


def detect_attribution_platform(
    data: Optional[Any],
) -> Optional[str]:
    """Return the advertising platform behind a lead's tracking data.

    Possible values are ``facebook``, ``instagram``, ``google`` (organic /
    unknown Google traffic) and ``google_ads`` (paid Google clicks). ``None``
    means the attribution carries no platform signal. Explicit ``utm_source``
    wins over click ids, which win over referrers.
    """
    parsed = data if isinstance(data, AttributionData) else parse_attribution(data)
    if parsed is None:
        return None
    values = parsed.values
    utm_source = values.get("utm_source")
    compact_source = _compact_token(utm_source)
    compact_medium = _compact_token(values.get("utm_medium"))
    google_paid = (
        bool(values.get("gclid") or values.get("gbraid") or values.get("wbraid"))
        or any(
            token in compact_medium
            for token in ("cpc", "ppc", "paid", "cpm", "display", "costperclick")
        )
        or any(
            token in compact_source for token in ("googleads", "adwords", "gads")
        )
    )

    source_platform = _platform_from_source(utm_source)
    if source_platform == "google":
        return "google_ads" if google_paid else "google"
    if source_platform in ("facebook", "instagram"):
        return source_platform

    extras = parsed.extra_params
    has_ctwa = bool(
        extras.get("ctwa_clid")
        or extras.get("referral_source_id")
        or extras.get("referral_source_type")
        or extras.get("referral")
    )
    if google_paid:
        return "google_ads"
    if values.get("fbclid") or has_ctwa:
        return "facebook"

    for url_key in ("referrer_url", "landing_page_url"):
        platform = _platform_from_referrer(values.get(url_key))
        if platform == "google" and google_paid:
            return "google_ads"
        if platform:
            return platform
    return None
