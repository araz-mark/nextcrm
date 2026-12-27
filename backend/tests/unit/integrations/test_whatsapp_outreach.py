"""WhatsApp auto-outreach helpers (no network, no database).

Covers the recipient phone normalization, template parameter rendering, the
dynamic variables handed to the agent, the per-source outreach rules, the
Meta template normalization for the picker, and the channel-level outreach
config validation used by the admin API.
"""

import pytest

from backend.libs.common.exceptions import BusinessLogicException, ValidationException
from backend.services.integrations.src.services.elevenlabs_service import (
    _normalize_outreach_params,
    _normalize_outreach_source_ids,
    _normalize_whatsapp_template,
    _resolve_outreach_fields,
)
from backend.services.integrations.src.services.whatsapp_outreach_service import (
    build_dynamic_variables,
    build_template_params,
    normalize_whatsapp_user_id,
    source_allows_outreach,
)


def test_normalize_whatsapp_user_id_accepts_common_formats() -> None:
    assert normalize_whatsapp_user_id("+92 300 1234567") == "923001234567"
    assert normalize_whatsapp_user_id("+92 (300) 123-4567") == "923001234567"
    assert normalize_whatsapp_user_id("00923001234567") == "923001234567"
    assert normalize_whatsapp_user_id("923001234567") == "923001234567"


def test_normalize_whatsapp_user_id_rejects_unusable_numbers() -> None:
    assert normalize_whatsapp_user_id(None) is None
    assert normalize_whatsapp_user_id("") is None
    assert normalize_whatsapp_user_id("12345") is None
    assert normalize_whatsapp_user_id("1" * 16) is None


def test_build_template_params_positional_and_named() -> None:
    lead = {"name": "Ali Raza", "phone": "+923001234567", "source_name": "Facebook Form"}

    positional = build_template_params([{"field": "first_name"}], lead)
    assert positional == [
        {"type": "body", "parameters": [{"type": "text", "text": "Ali"}]}
    ]

    named = build_template_params(
        [
            {"field": "name", "parameter_name": "customer_name"},
            {"field": "source", "parameter_name": "lead_source"},
        ],
        lead,
    )
    assert named == [
        {
            "type": "body",
            "parameters": [
                {"type": "text", "text": "Ali Raza", "parameter_name": "customer_name"},
                {"type": "text", "text": "Facebook Form", "parameter_name": "lead_source"},
            ],
        }
    ]


def test_build_template_params_empty_mapping_sends_no_components() -> None:
    assert build_template_params([], {"name": "Ali"}) == []
    assert build_template_params(None, {"name": "Ali"}) == []


def test_build_template_params_name_falls_back_but_other_fields_fail() -> None:
    fallback = build_template_params([{"field": "name"}], {"name": None})
    assert fallback[0]["parameters"][0]["text"] == "there"

    with pytest.raises(BusinessLogicException):
        build_template_params([{"field": "email"}], {"name": "Ali", "email": None})


def test_build_template_params_rejects_unknown_field() -> None:
    with pytest.raises(BusinessLogicException):
        build_template_params([{"field": "birthday"}], {"name": "Ali"})


def test_build_dynamic_variables_always_carries_crm_lead_id() -> None:
    lead = {
        "lead_id": "11111111-1111-1111-1111-111111111111",
        "name": "Ali Raza",
        "phone": "+923001234567",
        "email": None,
        "source_name": "Facebook Form",
    }
    variables = build_dynamic_variables(lead)
    assert variables == {
        "crm_lead_id": "11111111-1111-1111-1111-111111111111",
        "customer_name": "Ali Raza",
        "lead_phone": "+923001234567",
        "lead_source": "Facebook Form",
    }


def test_resolve_outreach_fields_requires_whatsapp_channel() -> None:
    with pytest.raises(ValidationException):
        _resolve_outreach_fields(
            "website",
            {},
            {
                "outreach_enabled": True,
                "outreach_template_name": "lead_welcome",
                "outreach_template_language": "en",
            },
        )


def test_resolve_outreach_fields_requires_template_when_enabled() -> None:
    with pytest.raises(ValidationException):
        _resolve_outreach_fields("whatsapp", {}, {"outreach_enabled": True})


def test_resolve_outreach_fields_normalizes_valid_config() -> None:
    resolved = _resolve_outreach_fields(
        "whatsapp",
        {},
        {
            "outreach_enabled": True,
            "outreach_template_name": " lead_welcome ",
            "outreach_template_language": " en ",
            "outreach_template_params": [
                {"field": "NAME", "parameter_name": " customer_name "},
                {"field": "phone"},
            ],
        },
    )
    assert resolved == {
        "outreach_enabled": True,
        "outreach_template_name": "lead_welcome",
        "outreach_template_language": "en",
        "outreach_template_params": [
            {"field": "name", "parameter_name": "customer_name"},
            {"field": "phone"},
        ],
        "outreach_source_ids": [],
    }


def test_resolve_outreach_fields_update_keeps_stored_values() -> None:
    existing = {
        "outreach_enabled": True,
        "outreach_template_name": "lead_welcome",
        "outreach_template_language": "en",
        "outreach_template_params": [{"field": "name"}],
    }
    resolved = _resolve_outreach_fields("whatsapp", existing, {"outreach_enabled": False})
    assert resolved["outreach_enabled"] is False
    assert resolved["outreach_template_name"] == "lead_welcome"
    assert resolved["outreach_template_params"] == [{"field": "name"}]


def test_normalize_outreach_params_rejects_bad_shapes() -> None:
    with pytest.raises(ValidationException):
        _normalize_outreach_params({"field": "name"})
    with pytest.raises(ValidationException):
        _normalize_outreach_params(["name"])
    with pytest.raises(ValidationException):
        _normalize_outreach_params([{"field": "unknown"}])
    with pytest.raises(ValidationException):
        _normalize_outreach_params([{"field": "name"}] * 21)


# --- per-source outreach rules ----------------------------------------------

_SOURCE_A = "11111111-1111-1111-1111-111111111111"
_SOURCE_B = "22222222-2222-2222-2222-222222222222"


def test_source_allows_outreach_empty_allowlist_means_all_non_chat() -> None:
    assert source_allows_outreach(_SOURCE_A, "Facebook Form", "facebook-form", [])
    assert source_allows_outreach(_SOURCE_A, "Website Form", "website-form", None)
    assert source_allows_outreach(None, None, None, [])


def test_source_allows_outreach_chat_sources_always_excluded() -> None:
    assert not source_allows_outreach(_SOURCE_A, "Facebook - WhatsApp", "facebook", [])
    # Legacy source whose slug is 'website' but whose name says WhatsApp.
    assert not source_allows_outreach(_SOURCE_A, "Website WhatsApp", "website", [])
    assert not source_allows_outreach(_SOURCE_A, "Google - Web Widget", "google", [])
    # Even an explicit allowlist entry cannot re-enable a chat source.
    assert not source_allows_outreach(
        _SOURCE_A, "WhatsApp", "whatsapp", [_SOURCE_A]
    )


def test_source_allows_outreach_allowlist_restricts_to_listed_sources() -> None:
    assert source_allows_outreach(_SOURCE_A, "Facebook Form", "facebook-form", [_SOURCE_A])
    assert not source_allows_outreach(
        _SOURCE_B, "Website Form", "website-form", [_SOURCE_A]
    )
    assert not source_allows_outreach(None, "Manual", None, [_SOURCE_A])


def test_normalize_outreach_source_ids_dedupes_and_validates() -> None:
    assert _normalize_outreach_source_ids(None) == []
    assert _normalize_outreach_source_ids([_SOURCE_A, _SOURCE_A]) == [_SOURCE_A]
    with pytest.raises(ValidationException):
        _normalize_outreach_source_ids(["not-a-uuid"])
    with pytest.raises(ValidationException):
        _normalize_outreach_source_ids({"id": _SOURCE_A})
    with pytest.raises(ValidationException):
        _normalize_outreach_source_ids([_SOURCE_A] * 51)


def test_resolve_outreach_fields_keeps_and_normalizes_source_ids() -> None:
    resolved = _resolve_outreach_fields(
        "whatsapp",
        {"outreach_source_ids": [_SOURCE_A]},
        {"outreach_enabled": False},
    )
    assert resolved["outreach_source_ids"] == [_SOURCE_A]

    cleared = _resolve_outreach_fields(
        "whatsapp", {"outreach_source_ids": [_SOURCE_A]}, {"outreach_source_ids": []}
    )
    assert cleared["outreach_source_ids"] == []


# --- Meta template normalization ---------------------------------------------


def test_normalize_whatsapp_template_positional() -> None:
    item = {
        "name": "lead_welcome",
        "language": "en",
        "status": "APPROVED",
        "category": "MARKETING",
        "components": [
            {"type": "HEADER", "format": "TEXT", "text": "Hello"},
            {"type": "BODY", "text": "Hi {{1}}, thanks for contacting {{2}}."},
        ],
    }
    normalized = _normalize_whatsapp_template(item)
    assert normalized == {
        "name": "lead_welcome",
        "language": "en",
        "category": "MARKETING",
        "body_text": "Hi {{1}}, thanks for contacting {{2}}.",
        "parameter_names": [],
        "parameter_count": 2,
    }


def test_normalize_whatsapp_template_named() -> None:
    item = {
        "name": "lead_welcome_named",
        "language": "en_US",
        "status": "APPROVED",
        "components": [
            {"type": "BODY", "text": "Hi {{customer_name}}, from {{lead_source}}."},
        ],
    }
    normalized = _normalize_whatsapp_template(item)
    assert normalized["parameter_names"] == ["customer_name", "lead_source"]
    assert normalized["parameter_count"] == 2


def test_normalize_whatsapp_template_without_body_or_params() -> None:
    normalized = _normalize_whatsapp_template(
        {"name": "ping", "language": "en", "components": [{"type": "FOOTER", "text": "Bye"}]}
    )
    assert normalized["body_text"] == ""
    assert normalized["parameter_names"] == []
    assert normalized["parameter_count"] == 0
    assert normalized["category"] is None

    assert _normalize_whatsapp_template({"name": "bare", "language": "en"})[
        "parameter_count"
    ] == 0