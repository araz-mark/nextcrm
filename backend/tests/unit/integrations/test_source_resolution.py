"""Platform + channel lead-source mapping (no DB).

Pins the tenant-source matcher against the platform/channel source names the
CRM operators actually create, so a Facebook web-widget chat never lands on a
WhatsApp-labelled legacy source and WhatsApp chats use the WhatsApp variant.
"""

import asyncio
from typing import Any, Dict, List

from backend.services.integrations.src.services import source_resolution
from backend.services.integrations.src.services.ingestion_service import (
    _can_relabel_source,
)
from backend.services.integrations.src.services.source_resolution import (
    canonical_source_name,
    canonical_source_slug,
    describe_source,
    ensure_default_channel_source,
    is_unattributed_source,
    match_source,
)
from backend.services.leads.src.services.attribution import (
    detect_attribution_platform,
)

TENANT_SOURCES: List[Dict[str, str]] = [
    {"id": "s-website", "name": "Website WhatsApp", "slug": "website"},
    {"id": "s-website-form", "name": "Website form", "slug": "website_form"},
    {"id": "s-fb-widget", "name": "Facebook - Web Widget", "slug": "facebook_web_widget"},
    {"id": "s-fb-wa", "name": "Facebook - Whatsapp", "slug": "facebook"},
    {"id": "s-fb-form", "name": "Facebook Form", "slug": "facebook_form"},
    {"id": "s-ig-widget", "name": "Instagram - Web Widget", "slug": "instagram_web_widget"},
    {"id": "s-ig-wa", "name": "Instagram - WhatsApp", "slug": "instagram_whatsapp"},
    {"id": "s-ig-form", "name": "Instagram - Form", "slug": "instagram_form"},
    {"id": "s-g-widget", "name": "Google - Web Widget", "slug": "google_web_widget"},
    {"id": "s-g-wa", "name": "Google - WhatsApp", "slug": "google_whatsapp"},
    {"id": "s-gads-widget", "name": "Google Ads - Web Widget", "slug": "google_ads"},
    {"id": "s-gads-wa", "name": "Google Ads - WhatsApp", "slug": "google_ads_whatsapp"},
    {"id": "s-seo", "name": "SEO", "slug": "seo"},
]


def test_describe_source_classifies_platform_and_form() -> None:
    assert describe_source(TENANT_SOURCES[0]) == (None, "whatsapp")
    assert describe_source(TENANT_SOURCES[2]) == ("facebook", "widget")
    # "Facebook - Whatsapp" has slug "facebook": the form must come from the name.
    assert describe_source(TENANT_SOURCES[3]) == ("facebook", "whatsapp")
    assert describe_source(TENANT_SOURCES[4]) == ("facebook", "form")
    assert describe_source(TENANT_SOURCES[7]) == ("instagram", "form")
    assert describe_source(TENANT_SOURCES[8]) == ("google", "widget")
    assert describe_source(TENANT_SOURCES[10]) == ("google_ads", "widget")
    assert describe_source(TENANT_SOURCES[11]) == ("google_ads", "whatsapp")
    assert describe_source(TENANT_SOURCES[12]) == (None, None)


def test_match_source_maps_each_platform_and_form_to_the_tenant_source() -> None:
    expected = {
        ("facebook", "widget"): "s-fb-widget",
        ("facebook", "whatsapp"): "s-fb-wa",
        ("facebook", "form"): "s-fb-form",
        ("instagram", "widget"): "s-ig-widget",
        ("instagram", "whatsapp"): "s-ig-wa",
        ("instagram", "form"): "s-ig-form",
        ("google", "widget"): "s-g-widget",
        ("google", "whatsapp"): "s-g-wa",
        ("google_ads", "widget"): "s-gads-widget",
        ("google_ads", "whatsapp"): "s-gads-wa",
    }
    for (platform, form), source_id in expected.items():
        matched = match_source(TENANT_SOURCES, platform, form)
        assert matched is not None, (platform, form)
        assert matched["id"] == source_id, (platform, form, matched)


def test_match_source_never_picks_legacy_website_whatsapp_for_widget_leads() -> None:
    for platform in ("facebook", "instagram", "google", "google_ads"):
        matched = match_source(TENANT_SOURCES, platform, "widget")
        assert matched is not None
        assert matched["id"] != "s-website"
        assert "whatsapp" not in matched["name"].lower()


def test_match_source_requires_a_platform() -> None:
    assert match_source(TENANT_SOURCES, None, "widget") is None
    assert match_source(TENANT_SOURCES, "google", "form") is None


def test_canonical_names_and_slugs() -> None:
    assert canonical_source_name("facebook", "form") == "Facebook Form"
    assert canonical_source_name("google_ads", "widget") == "Google Ads - Web Widget"
    assert canonical_source_name("google", "whatsapp") == "Google - WhatsApp"
    assert canonical_source_slug("facebook", "widget") == "facebook_web_widget"
    assert canonical_source_slug("google_ads", "form") == "google_ads_form"


def test_is_unattributed_source_flags_only_legacy_defaults() -> None:
    assert is_unattributed_source("website", "Website WhatsApp") is True
    assert is_unattributed_source("whatsapp", "WhatsApp") is True
    assert is_unattributed_source("facebook_web_widget", "Facebook - Web Widget") is False
    assert is_unattributed_source("seo", "SEO") is False


def test_detect_attribution_platform_signals() -> None:
    assert detect_attribution_platform({"fbclid": "fb_1"}) == "facebook"
    assert detect_attribution_platform({"utm_source": "facebook"}) == "facebook"
    assert detect_attribution_platform({"utm_source": "meta", "utm_medium": "paid_social"}) == "facebook"
    assert detect_attribution_platform({"utm_source": "instagram"}) == "instagram"
    assert detect_attribution_platform({"gclid": "gclid_1"}) == "google_ads"
    assert detect_attribution_platform({"utm_source": "google", "utm_medium": "cpc"}) == "google_ads"
    assert detect_attribution_platform({"utm_source": "google"}) == "google"
    assert (
        detect_attribution_platform({"referrer_url": "https://www.google.com/search?q=ai"})
        == "google"
    )
    assert (
        detect_attribution_platform({"referrer_url": "https://ads.google.com/aw/overview"})
        == "google_ads"
    )
    assert (
        detect_attribution_platform({"referrer_url": "https://m.facebook.com/ads"})
        == "facebook"
    )
    assert detect_attribution_platform({"page_url": "https://example.com/"}) is None


def test_resolve_attribution_source_uses_channel_form(monkeypatch) -> None:
    calls: List[Any] = []

    async def fake_ensure(tenant_id: str, platform: str, form: str) -> str:
        calls.append((tenant_id, platform, form))
        return f"{platform}_{form}_source"

    monkeypatch.setattr(source_resolution, "_ensure_mapped_source", fake_ensure)

    widget_source = asyncio.run(
        source_resolution.resolve_attribution_source(
            "tenant_1",
            channel="website",
            attribution={"fbclid": "fb_click"},
            override_source_id=None,
        )
    )
    whatsapp_source = asyncio.run(
        source_resolution.resolve_attribution_source(
            "tenant_1",
            channel="whatsapp",
            attribution={"fbclid": "fb_click"},
            override_source_id=None,
        )
    )

    assert widget_source == "facebook_widget_source"
    assert whatsapp_source == "facebook_whatsapp_source"
    assert calls == [
        ("tenant_1", "facebook", "widget"),
        ("tenant_1", "facebook", "whatsapp"),
    ]


def test_resolve_attribution_source_prefers_override_and_skips_unknown(monkeypatch) -> None:
    calls: List[Any] = []

    async def fake_ensure(tenant_id: str, platform: str, form: str) -> str:
        calls.append((tenant_id, platform, form))
        return "unexpected"

    monkeypatch.setattr(source_resolution, "_ensure_mapped_source", fake_ensure)

    assert (
        asyncio.run(
            source_resolution.resolve_attribution_source(
                "tenant_1",
                channel="website",
                attribution={"fbclid": "fb_click"},
                override_source_id="override_source",
            )
        )
        == "override_source"
    )
    assert (
        asyncio.run(
            source_resolution.resolve_attribution_source(
                "tenant_1",
                channel="website",
                attribution={"page_url": "https://example.com/"},
                override_source_id=None,
            )
        )
        is None
    )
    assert calls == []


def test_website_fallback_avoids_legacy_website_whatsapp_source(monkeypatch) -> None:
    created: List[Any] = []

    async def fake_list(tenant_id: str) -> List[Dict[str, str]]:
        return TENANT_SOURCES

    async def fake_find_or_create(tenant_id: str, name: str, slug: str) -> str:
        created.append((tenant_id, name, slug))
        return "s-new-widget"

    monkeypatch.setattr(source_resolution, "_list_sources", fake_list)
    monkeypatch.setattr(source_resolution, "_find_or_create_exact_source", fake_find_or_create)

    source_id = asyncio.run(ensure_default_channel_source("tenant_1", "website"))

    assert source_id == "s-new-widget"
    assert created == [("tenant_1", "Website - Web Widget", "website_widget")]


def test_can_relabel_source_follows_new_platform_for_channel_sources() -> None:
    # Auto-mapped widget source may switch platform when a new click arrives.
    assert _can_relabel_source(
        current_slug="facebook_web_widget",
        current_name="Facebook - Web Widget",
        new_slug="google_ads",
        new_name="Google Ads - Web Widget",
        channel="website",
    )
    # Legacy generic defaults stay replaceable as before.
    assert _can_relabel_source(
        current_slug="website",
        current_name="Website WhatsApp",
        new_slug="google_ads",
        new_name="Google Ads - Web Widget",
        channel="website",
    )
    # Custom sources (SEO) and form sources are preserved.
    assert not _can_relabel_source(
        current_slug="seo",
        current_name="SEO",
        new_slug="google_ads",
        new_name="Google Ads - Web Widget",
        channel="website",
    )
    assert not _can_relabel_source(
        current_slug="facebook_form",
        current_name="Facebook Form",
        new_slug="google_ads",
        new_name="Google Ads - Web Widget",
        channel="website",
    )
    # Cross-channel sources (whatsapp vs widget) are not auto-relabelled.
    assert not _can_relabel_source(
        current_slug="facebook",
        current_name="Facebook - Whatsapp",
        new_slug="google_ads",
        new_name="Google Ads - Web Widget",
        channel="website",
    )


def test_website_fallback_returns_non_whatsapp_website_source(monkeypatch) -> None:
    sources = [
        {"id": "s-ww", "name": "Website WhatsApp", "slug": "website"},
        {"id": "s-web", "name": "Website", "slug": "website_2"},
    ]

    async def fake_list(tenant_id: str) -> List[Dict[str, str]]:
        return sources

    async def fake_find_or_create(tenant_id: str, name: str, slug: str) -> str:
        raise AssertionError("should reuse existing source")

    monkeypatch.setattr(source_resolution, "_list_sources", fake_list)
    monkeypatch.setattr(source_resolution, "_find_or_create_exact_source", fake_find_or_create)

    assert asyncio.run(ensure_default_channel_source("tenant_1", "website")) == "s-web"
