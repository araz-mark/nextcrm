"""Facebook Lead Ads payload parsing + initial notes (no network).

Covers Meta's ``page/entry/changes`` webhook envelope, Graph API ``field_data``
leads and flattened Make/Zapier style forwards: contacts, custom form answers,
campaign metadata and the attribution dictionary handed to ``parse_attribution``.
"""

import hashlib
import hmac
from types import SimpleNamespace

from backend.services.integrations.src.adapters.facebook import verify_meta_signature
from backend.services.integrations.src.services import facebook_leads_service as fb_module
from backend.services.integrations.src.services.facebook_leads_service import (
    FacebookLeadsService,
    _event_key,
    build_initial_notes,
    expand_leadgen_events,
    extract_facebook_lead,
)
from backend.services.leads.src.services.attribution import parse_attribution


def test_expand_leadgen_events_unwraps_meta_envelope() -> None:
    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page_1",
                "time": 1_700_000_000,
                "changes": [
                    {"field": "feed", "value": {"item": "status", "verb": "add"}},
                    {
                        "field": "leadgen",
                        "value": {
                            "leadgen_id": "lg_1",
                            "page_id": "page_1",
                            "form_id": "form_1",
                            "ad_id": "ad_1",
                            "adgroup_id": "adset_1",
                            "campaign_id": "cmp_1",
                        },
                    },
                ],
            }
        ],
    }

    events = expand_leadgen_events(payload)

    assert len(events) == 1
    assert events[0]["leadgen_id"] == "lg_1"
    assert events[0]["form_id"] == "form_1"
    assert events[0]["entry_time"] == 1_700_000_000
    assert events[0]["page_id"] == "page_1"


def test_expand_leadgen_events_rejects_empty_page_notifications() -> None:
    assert expand_leadgen_events({"object": "page", "entry": []}) == []
    assert expand_leadgen_events({"object": "page"}) == []


def test_expand_leadgen_events_passes_through_forwarded_payload() -> None:
    forwarded = {
        "leadgen_id": "lg_forwarded",
        "field_data": [{"key": "full_name", "value": "Ali Raza"}],
    }

    events = expand_leadgen_events(forwarded)

    assert events == [forwarded]


def test_extract_graph_lead_maps_contacts_attribution_and_custom_answers() -> None:
    lead = {
        "id": "lg_1",
        "created_time": "2026-12-20T10:00:00+0000",
        "form_id": "form_1",
        "form_name": "AI Services Inquiry",
        "campaign_id": "cmp_123",
        "campaign_name": "AI Automation Q4",
        "adset_id": "adset_1",
        "adset_name": "Pakistan - 25-45",
        "ad_id": "ad_1",
        "ad_name": "AI Receptionist",
        "field_data": [
            {"name": "full_name", "values": ["Ali Raza"]},
            {"name": "email", "values": ["Ali@Example.com"]},
            {"name": "phone_number", "values": ["+92 300 1234567"]},
            {"name": "whatsapp_interest", "values": ["AI Receptionist"]},
            {"name": "fbclid", "values": ["fb_click_789"]},
        ],
    }

    details = extract_facebook_lead(lead)

    assert details["name"] == "Ali Raza"
    assert details["email"] == "ali@example.com"
    assert details["phone"] == "+923001234567"
    assert details["campaign_id"] == "cmp_123"
    assert details["campaign_name"] == "AI Automation Q4"
    assert details["adset_id"] == "adset_1"
    assert details["adset_name"] == "Pakistan - 25-45"
    assert details["ad_id"] == "ad_1"
    assert details["leadgen_id"] == "lg_1"
    assert details["form_id"] == "form_1"
    assert details["form_name"] == "AI Services Inquiry"

    attribution = details["attribution"]
    assert attribution["fbclid"] == "fb_click_789"
    assert attribution["campaign_name"] == "AI Automation Q4"
    assert attribution["campaign_id"] == "cmp_123"
    assert attribution["adset_id"] == "adset_1"
    assert attribution["ad_id"] == "ad_1"

    parsed = parse_attribution(attribution)
    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["fbclid"] == "fb_click_789"
    assert columns["utm_campaign"] == "AI Automation Q4"
    assert columns["campaign_id"] == "cmp_123"
    assert columns["adset_id"] == "adset_1"
    assert columns["ad_id"] == "ad_1"

    answers = {item["question"]: item["answer"] for item in details["answers"]}
    assert answers == {"Whatsapp interest": "AI Receptionist"}

    notes = details["initial_notes"]
    assert notes is not None
    assert "Facebook Lead Form: AI Services Inquiry" in notes
    assert "Campaign: AI Automation Q4 ID: cmp_123" in notes
    assert "Ad: AI Receptionist (ID: ad_1)" in notes
    assert "Form answers:" in notes
    assert "- Whatsapp interest: AI Receptionist" in notes
    # Contact + tracking fields must not leak into the answers list.
    assert "full_name" not in answers
    assert "fbclid" not in answers


def test_extract_forwarded_flat_lead_with_custom_questions() -> None:
    forwarded = {
        "leadgen_id": "lg_2",
        "full_name": "Sara Khan",
        "phone": "03001234567",
        "email": "Sara@example.com",
        "campaign_name": "Ramzan Offer",
        "campaign_id": "cmp_9",
        "fbclid": "fb_2",
        "field_data": [
            {"key": "Do you need a demo?", "value": "Yes"},
            {"key": "Budget", "answer": "50k"},
        ],
    }

    details = extract_facebook_lead(forwarded)

    assert details["name"] == "Sara Khan"
    assert details["email"] == "sara@example.com"
    assert details["phone"] == "03001234567"
    assert details["leadgen_id"] == "lg_2"
    assert details["attribution"]["fbclid"] == "fb_2"
    assert details["attribution"]["campaign_name"] == "Ramzan Offer"
    assert details["attribution"]["campaign_id"] == "cmp_9"

    answers = {item["question"]: item["answer"] for item in details["answers"]}
    assert answers["Do you need a demo?"] == "Yes"
    assert answers["Budget"] == "50k"

    notes = details["initial_notes"]
    assert notes is not None
    assert "Facebook Lead Form" in notes
    assert "Campaign: Ramzan Offer ID: cmp_9" in notes
    assert "- Do you need a demo?: Yes" in notes
    assert "- Budget: 50k" in notes


def test_extract_first_and_last_name_and_utm_campaign_precedence() -> None:
    lead = {
        "leadgen_id": "lg_3",
        "first_name": "Hamza",
        "last_name": "Tariq",
        "utm_campaign": "organic_campaign",
        "campaign_name": "Meta Campaign",
        "field_data": [{"name": "email", "values": ["hamza@example.com"]}],
    }

    details = extract_facebook_lead(lead)

    assert details["name"] == "Hamza Tariq"
    assert details["attribution"]["utm_campaign"] == "organic_campaign"
    assert details["attribution"]["fb_campaign_name"] == "Meta Campaign"


def test_build_initial_notes_handles_minimal_details() -> None:
    notes = build_initial_notes(
        {"form_name": "Test Form", "answers": [{"question": "Q", "answer": "A"}]}
    )

    assert notes is not None
    assert notes.splitlines() == [
        "Facebook Lead Form: Test Form",
        "Form answers:",
        "- Q: A",
    ]


def test_event_key_prefers_leadgen_id_and_is_stable() -> None:
    assert _event_key({"leadgen_id": "lg_1", "form_id": "a"}) == "lg_1"
    first = _event_key({"form_id": "a", "field_data": []})
    second = _event_key({"field_data": [], "form_id": "a"})
    third = _event_key({"form_id": "b", "field_data": []})
    assert first == second
    assert first != third
    assert len(first) == 64


def test_verify_meta_signature() -> None:
    secret = "app_secret_unit"
    body = b'{"object":"page","entry":[]}'
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    assert verify_meta_signature(app_secret=secret, header=f"sha256={digest}", raw_body=body)
    assert not verify_meta_signature(
        app_secret=secret, header=f"sha256={digest}", raw_body=body + b" "
    )
    assert not verify_meta_signature(
        app_secret=secret, header="sha256=deadbeef", raw_body=body
    )
    assert not verify_meta_signature(app_secret="", header=f"sha256={digest}", raw_body=body)
    assert not verify_meta_signature(app_secret=secret, header=None, raw_body=body)


def _patch_global_secret(monkeypatch, value) -> None:
    monkeypatch.setattr(
        fb_module,
        "get_config",
        lambda: SimpleNamespace(auth=SimpleNamespace(facebook_app_secret=value)),
    )


def test_resolve_app_secret_prefers_tenant_secret(monkeypatch) -> None:
    _patch_global_secret(monkeypatch, "global_secret")
    service = FacebookLeadsService()
    # Values without the enc:v1: prefix pass through decrypt_secret as-is.
    workspace = {"settings": {"app_secret_enc": "tenant_app_secret"}}

    assert service._resolve_app_secret(workspace) == "tenant_app_secret"


def test_resolve_app_secret_falls_back_to_global(monkeypatch) -> None:
    _patch_global_secret(monkeypatch, "global_secret")
    service = FacebookLeadsService()

    assert service._resolve_app_secret({"settings": {}}) == "global_secret"
    assert service._resolve_app_secret({"settings": None}) == "global_secret"
    assert service._resolve_app_secret({}) == "global_secret"
    # A cleared tenant secret (null) must fall back too.
    workspace = {"settings": {"app_secret_enc": None}}
    assert service._resolve_app_secret(workspace) == "global_secret"


def test_resolve_app_secret_none_when_nothing_configured(monkeypatch) -> None:
    _patch_global_secret(monkeypatch, None)
    service = FacebookLeadsService()

    assert service._resolve_app_secret({"settings": {}}) is None
