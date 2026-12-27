"""Lead attribution capture from ElevenLabs webhook inputs (no network).

ElevenLabs echoes widget ``dynamic_variables`` under
``conversation_initiation_client_data`` and WhatsApp first turns in the
transcript. These tests pin how ``ingestion_service`` filters those inputs and
how ``parse_attribution`` normalises them into ``lead_attributions`` columns.
"""

from backend.services.integrations.src.services.ingestion_service import (
    _build_attribution_input,
    _first_inbound_message,
    _is_attribution_key,
    _normalize_attribution_key,
)
from backend.services.leads.src.services.attribution import parse_attribution

LANDING_URL = (
    "https://example.com/services/tax/?utm_source=google&utm_medium=cpc"
    "&utm_campaign=spring_sale&gclid=gclid_123&fbclid=fbclid_456"
)


def test_widget_dynamic_variables_map_to_attribution_columns() -> None:
    dynamic_variables = {
        "page_url": LANDING_URL,
        "referrer_url": "https://google.com/search?q=tax+services",
    }
    source = _build_attribution_input(
        dynamic_variables=dynamic_variables,
        whatsapp_meta={},
        metadata={},
        first_inbound_message=None,
    )
    parsed = parse_attribution(source)

    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["landing_page_url"] == LANDING_URL
    assert columns["referrer_url"] == "https://google.com/search?q=tax+services"
    assert columns["utm_source"] == "google"
    assert columns["utm_medium"] == "cpc"
    assert columns["utm_campaign"] == "spring_sale"
    assert columns["gclid"] == "gclid_123"
    assert columns["fbclid"] == "fbclid_456"


def test_explicit_widget_variables_override_url_params() -> None:
    source = _build_attribution_input(
        dynamic_variables={
            "page_url": LANDING_URL,
            "utm_campaign": "override_campaign",
        },
        whatsapp_meta={},
        metadata={},
        first_inbound_message=None,
    )
    parsed = parse_attribution(source)

    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["utm_campaign"] == "override_campaign"
    assert columns["gclid"] == "gclid_123"


def test_contact_identity_and_system_variables_are_excluded() -> None:
    dynamic_variables = {
        "name": "Ali Raza",
        "email": "ali@example.com",
        "phone_number": "+923001234567",
        "user_id": "visitor_1",
        "first_name": "Ali",
        "system__caller_id": "+923001234567",
        "secret__api_token": "do-not-store",
        "userName": "Ali Raza",
        "utm_source": "facebook",
    }
    source = _build_attribution_input(
        dynamic_variables=dynamic_variables,
        whatsapp_meta={},
        metadata={},
        first_inbound_message=None,
    )

    assert source == {"utm_source": "facebook"}
    assert _is_attribution_key("system__conversation_id") is False
    assert _is_attribution_key("secret__key") is False
    assert _is_attribution_key("emailAddress") is False
    assert _normalize_attribution_key("utmSource") == "utm_source"


def test_non_tracking_widget_variables_only_yield_no_attribution() -> None:
    source = _build_attribution_input(
        dynamic_variables={
            "name": "Ali Raza",
            "email": "ali@example.com",
            "system__agent_id": "agent_1",
        },
        whatsapp_meta={},
        metadata={},
        first_inbound_message=None,
    )

    assert source == {}
    assert parse_attribution(source) is None


def test_camel_case_widget_variables_are_captured() -> None:
    source = _build_attribution_input(
        dynamic_variables={
            "pageUrl": LANDING_URL,
            "utmCampaign": "camel_campaign",
            "fbclid": "fbclid_camel",
        },
        whatsapp_meta={},
        metadata={},
        first_inbound_message=None,
    )
    parsed = parse_attribution(source)

    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["landing_page_url"] == LANDING_URL
    assert columns["utm_campaign"] == "camel_campaign"
    assert columns["fbclid"] == "fbclid_camel"


def test_whatsapp_prefilled_first_message_is_parsed() -> None:
    transcript = [
        {
            "role": "agent",
            "message": "Hi, how can I help?",
            "time_in_call_secs": 0,
        },
        {
            "role": "user",
            "message": f"Hi, I'm interested in {LANDING_URL}",
            "time_in_call_secs": 2,
        },
        {
            "role": "user",
            "message": "Please call me back",
            "time_in_call_secs": 6,
        },
    ]
    first_message = _first_inbound_message(transcript)
    assert first_message == f"Hi, I'm interested in {LANDING_URL}"

    source = _build_attribution_input(
        dynamic_variables={},
        whatsapp_meta={},
        metadata={},
        first_inbound_message=first_message,
    )
    parsed = parse_attribution(source)

    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["landing_page_url"] == LANDING_URL
    assert columns["utm_source"] == "google"
    assert columns["utm_campaign"] == "spring_sale"
    assert columns["gclid"] == "gclid_123"
    assert columns["fbclid"] == "fbclid_456"


def test_first_inbound_message_returns_none_without_user_turn() -> None:
    transcript = [
        {"role": "agent", "message": "Hello?"},
        {"role": "agent", "message": "Are you there?"},
    ]

    assert _first_inbound_message(transcript) is None
    assert _first_inbound_message([]) is None


def test_plain_whatsapp_message_without_tracking_yields_no_attribution() -> None:
    transcript = [{"role": "user", "message": "Assalam o alaikum, need help"}]
    source = _build_attribution_input(
        dynamic_variables={},
        whatsapp_meta={},
        metadata={},
        first_inbound_message=_first_inbound_message(transcript),
    )

    assert parse_attribution(source) is None


def test_whatsapp_referral_object_is_mapped() -> None:
    referral = {
        "source_url": "https://fb.me/ad-landing?utm_source=meta&utm_campaign=ctwa",
        "source_id": "987654321",
        "source_type": "ad",
        "ctwa_clid": "ctwa_abc",
        "headline": "Book a consultation",
    }
    source = _build_attribution_input(
        dynamic_variables={},
        whatsapp_meta={"referral": referral},
        metadata={},
        first_inbound_message=None,
    )
    parsed = parse_attribution(source)

    assert parsed is not None
    columns = parsed.to_columns()
    assert columns["landing_page_url"] == referral["source_url"]
    assert columns["utm_source"] == "meta"
    assert columns["utm_campaign"] == "ctwa"
    assert columns["ad_id"] == "987654321"
    extra_params = parsed.extra_params
    assert extra_params["ctwa_clid"] == "ctwa_abc"
    assert extra_params["referral_source_id"] == "987654321"
    assert extra_params["referral_source_type"] == "ad"


def test_metadata_referral_is_used_when_whatsapp_meta_has_none() -> None:
    referral = {"source_url": "https://example.com/ad", "ctwa_clid": "ctwa_meta"}
    source = _build_attribution_input(
        dynamic_variables={},
        whatsapp_meta={},
        metadata={"referral": referral},
        first_inbound_message=None,
    )

    assert source == {"referral": referral}
