"""Channel detection + contact extraction from ElevenLabs chat payloads (no network).

A widget conversation must be classified as ``website`` (only WhatsApp carries
``data.metadata.whatsapp``), while contact details the customer types into the
chat are pulled into the lead email/phone fields.
"""

from backend.services.integrations.src.services.ingestion_service import (
    _channel_hint_from_dynamic,
    _detect_channel,
    _extract_contact_from_transcript,
    _extract_name_fallback,
    _extract_name_from_summary,
    _extract_name_from_transcript,
    _extract_text_contact,
    _normalize_transcript_phone,
)


def test_widget_chat_without_whatsapp_metadata_is_website() -> None:
    assert _detect_channel({}, "widget") == "website"


def test_whatsapp_metadata_always_means_whatsapp() -> None:
    assert _detect_channel({"phone_number": "923001234567"}, "widget") == "whatsapp"
    assert _detect_channel({"phone_number": "923001234567"}, None) == "whatsapp"


def test_channel_hint_dynamic_variable_can_signal_whatsapp_or_widget() -> None:
    assert _channel_hint_from_dynamic({"system__channel": "whatsapp"}) == "whatsapp"
    assert _channel_hint_from_dynamic({"system_channel": "web_widget"}) == "web_widget"
    assert _channel_hint_from_dynamic({"utm_source": "facebook"}) is None

    assert _detect_channel({}, None, "whatsapp") == "whatsapp"
    assert _detect_channel({}, None, "web_widget") == "website"
    # An explicit WhatsApp hint beats a generic widget initiation source.
    assert _detect_channel({}, "widget", "whatsapp") == "whatsapp"
    assert _detect_channel({}, None, None) is None


def test_normalize_transcript_phone_accepts_common_formats() -> None:
    assert _normalize_transcript_phone("+92 300 1234567") == "+923001234567"
    assert _normalize_transcript_phone("+92 (300) 123-4567") == "+923001234567"
    assert _normalize_transcript_phone("00923001234567") == "+923001234567"
    assert _normalize_transcript_phone("03001234567") == "03001234567"
    assert _normalize_transcript_phone("12345") is None
    assert _normalize_transcript_phone("") is None


def test_extract_contact_from_user_transcript_turns() -> None:
    transcript = [
        {"role": "agent", "message": "Share your email or call +1 555 010 9999 for support."},
        {
            "role": "user",
            "message": "Sure, my email is ali.raza@example.com and my number is +92 300 1234567",
        },
        {"role": "agent", "message": "Thanks, our team will contact you."},
    ]

    email, phone = _extract_contact_from_transcript(transcript)
    assert email == "ali.raza@example.com"
    assert phone == "+923001234567"


def test_extract_contact_ignores_agent_messages() -> None:
    transcript = [
        {"role": "agent", "message": "Email us at support@example.com or call 03001234567"},
        {"role": "user", "message": "I need pricing for AI automation"},
    ]

    assert _extract_contact_from_transcript(transcript) == (None, None)


def test_extract_text_contact_prefers_labelled_number_and_prefers_plus_candidates() -> None:
    assert _extract_text_contact("Email me at Info@Example.com, phone: 0300 1234567") == (
        "info@example.com",
        "03001234567",
    )
    email, phone = _extract_text_contact(
        "My order is 12345678 and you can reach me on +44 20 7946 0958"
    )
    assert email is None
    assert phone == "+442079460958"


def test_extract_contact_from_transcript_collects_across_turns() -> None:
    transcript = [
        {"role": "user", "message": "My email is sara.khan@example.com"},
        {"role": "agent", "message": "Got it, and your phone number?"},
        {"role": "user", "message": "WhatsApp number: 0321 9876543"},
    ]

    assert _extract_contact_from_transcript(transcript) == (
        "sara.khan@example.com",
        "03219876543",
    )


def test_extract_name_from_warshaw_transcript_and_summary() -> None:
    transcript = [
        {"role": "agent", "message": "May I have your name?"},
        {"role": "user", "message": "its Warshaw"},
        {"role": "agent", "message": "What is your contact number?"},
        {"role": "user", "message": "+923010221313"},
    ]
    assert _extract_name_from_transcript(transcript) == "Warshaw"

    summary = (
        "The user, Warshaw, inquired about automation solutions for lead capture. "
        "The AI collected Warshaw's name, contact number (+923010221313), and "
        "preferred meeting time (Monday, 10 AM - 6 PM)."
    )
    assert _extract_name_from_summary(summary) == "Warshaw"
    assert _extract_name_fallback(summary, []) == "Warshaw"
    assert _extract_name_fallback(None, transcript) == "Warshaw"


def test_extract_name_handles_direct_reply_and_self_introduction() -> None:
    assert (
        _extract_name_from_transcript(
            [
                {"role": "agent", "message": "What's your name?"},
                {"role": "user", "message": "Warshaw"},
            ]
        )
        == "Warshaw"
    )
    assert (
        _extract_name_from_transcript(
            [{"role": "user", "message": "Hi, my name is Ali Raza and I need a demo"}]
        )
        == "Ali Raza"
    )


def test_extract_name_ignores_non_name_replies_and_neutral_summaries() -> None:
    transcript = [
        {"role": "agent", "message": "What is your name?"},
        {"role": "user", "message": "I am looking for automation"},
    ]
    assert _extract_name_from_transcript(transcript) is None
    assert _extract_name_from_summary("The user asked about pricing and a demo.") is None
    assert _extract_name_fallback("The user shared +923010221313.", []) is None
