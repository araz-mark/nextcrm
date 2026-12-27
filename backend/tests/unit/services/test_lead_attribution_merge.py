"""Attribution snapshot merge behaviour (no DB)."""

from backend.services.leads.src.services.attribution import parse_attribution
from backend.services.leads.src.services.lead_service import _merge_attribution


def test_merge_attribution_clears_stale_meta_fields_on_google_click() -> None:
    existing = {
        "landing_page_url": "https://aerosolz.com/?utm_source=facebook&fbclid=old_fb",
        "utm_source": "facebook",
        "utm_medium": "cpc",
        "utm_campaign": "fb_campaign",
        "utm_term": "existing_term",
        "fbclid": "old_fb",
        "gclid": None,
        "campaign_id": "fb_campaign_id",
        "adset_id": "fb_adset_id",
        "ad_id": "fb_ad_id",
        "extra_params": {"ctwa_clid": "ctwa_1", "campaign_note": "keep"},
    }
    incoming = parse_attribution(
        {
            "page_url": (
                "https://aerosolz.com/?utm_source=google&utm_medium=cpc"
                "&utm_campaign=attr_test_2605&gclid=new_gclid"
            )
        }
    )
    assert incoming is not None

    merged = _merge_attribution(existing, incoming)

    assert merged["utm_source"] == "google"
    assert merged["utm_medium"] == "cpc"
    assert merged["utm_campaign"] == "attr_test_2605"
    assert merged["gclid"] == "new_gclid"
    assert merged["fbclid"] is None
    assert merged["campaign_id"] is None
    assert merged["adset_id"] is None
    assert merged["ad_id"] is None
    assert merged["utm_term"] == "existing_term"
    assert "ctwa_clid" not in merged["extra_params"]
    assert merged["extra_params"]["campaign_note"] == "keep"


def test_merge_attribution_clears_stale_google_fields_on_meta_click() -> None:
    existing = {
        "landing_page_url": "https://aerosolz.com/?utm_source=google&gclid=old_g",
        "utm_source": "google",
        "utm_medium": "cpc",
        "gclid": "old_g",
        "gbraid": "old_gbraid",
        "fbclid": None,
        "campaign_id": "google_campaign_id",
        "extra_params": {"gad_source": "1"},
    }
    incoming = parse_attribution(
        {
            "page_url": (
                "https://aerosolz.com/?utm_source=facebook&utm_medium=cpc"
                "&fbclid=new_fb"
            )
        }
    )
    assert incoming is not None

    merged = _merge_attribution(existing, incoming)

    assert merged["utm_source"] == "facebook"
    assert merged["fbclid"] == "new_fb"
    assert merged["gclid"] is None
    assert merged["gbraid"] is None
    assert merged["campaign_id"] is None
    assert merged["extra_params"]["gad_source"] == "1"


def test_merge_attribution_keeps_existing_values_without_platform_signal() -> None:
    existing = {
        "landing_page_url": "https://aerosolz.com/?utm_source=google&fbclid=old_fb",
        "fbclid": "old_fb",
        "gclid": "keep_g",
        "utm_term": "keep_term",
        "extra_params": {"ctwa_clid": "ctwa_1"},
    }
    incoming = parse_attribution({"referrer_url": "https://example.com/blog"})
    assert incoming is not None

    merged = _merge_attribution(existing, incoming)

    assert merged["referrer_url"] == "https://example.com/blog"
    assert merged["fbclid"] == "old_fb"
    assert merged["gclid"] == "keep_g"
    assert merged["utm_term"] == "keep_term"
    assert merged["extra_params"]["ctwa_clid"] == "ctwa_1"
