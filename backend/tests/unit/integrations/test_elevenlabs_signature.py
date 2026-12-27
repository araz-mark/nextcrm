"""ElevenLabs webhook signature verification (no network).

The adapter hashes ``<timestamp>.<raw body>`` with HMAC-SHA256 and checks the
``ElevenLabs-Signature: t=<unix>,v0=<hex>`` header. These tests pin the happy
path plus the rejection cases that protect the public webhook endpoint:
tampered body, wrong secret, stale timestamp and malformed headers.
"""

import hashlib
import hmac

from backend.services.integrations.src.adapters.elevenlabs import (
    verify_webhook_signature,
)

SECRET = "whsec_unit_test_secret"
NOW = 1_760_000_000
BODY = b'{"type":"post_call_transcription","data":{"conversation_id":"conv_123"}}'


def _sign(secret: str, timestamp: int, raw_body: bytes) -> str:
    payload = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v0={digest}"


def test_valid_signature_is_accepted() -> None:
    header = _sign(SECRET, NOW, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is True
    )


def test_tampered_body_is_rejected() -> None:
    header = _sign(SECRET, NOW, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY + b" ", now=NOW
        )
        is False
    )


def test_wrong_secret_is_rejected() -> None:
    header = _sign("some_other_secret", NOW, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is False
    )


def test_stale_timestamp_is_rejected() -> None:
    old_timestamp = NOW - 1801
    header = _sign(SECRET, old_timestamp, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is False
    )


def test_future_timestamp_beyond_tolerance_is_rejected() -> None:
    future_timestamp = NOW + 1801
    header = _sign(SECRET, future_timestamp, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is False
    )


def test_signature_within_custom_tolerance_is_accepted() -> None:
    timestamp = NOW - 120
    header = _sign(SECRET, timestamp, BODY)

    assert (
        verify_webhook_signature(
            secret=SECRET,
            header=header,
            raw_body=BODY,
            tolerance_seconds=300,
            now=NOW,
        )
        is True
    )


def test_header_with_multiple_v0_signatures_accepts_any_match() -> None:
    good = _sign(SECRET, NOW, BODY).split("v0=")[1]
    header = f"t={NOW},v0={'0' * 64},v0={good}"

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is True
    )


def test_uppercase_hex_signature_is_accepted() -> None:
    good = _sign(SECRET, NOW, BODY).split("v0=")[1].upper()
    header = f"t={NOW},v0={good}"

    assert (
        verify_webhook_signature(
            secret=SECRET, header=header, raw_body=BODY, now=NOW
        )
        is True
    )


def test_missing_or_malformed_headers_are_rejected() -> None:
    assert (
        verify_webhook_signature(secret="", header=_sign(SECRET, NOW, BODY), raw_body=BODY, now=NOW)
        is False
    )
    assert (
        verify_webhook_signature(secret=SECRET, header="", raw_body=BODY, now=NOW)
        is False
    )
    assert (
        verify_webhook_signature(secret=SECRET, header="v0=abc", raw_body=BODY, now=NOW)
        is False
    )
    assert (
        verify_webhook_signature(secret=SECRET, header=f"t={NOW}", raw_body=BODY, now=NOW)
        is False
    )
    assert (
        verify_webhook_signature(
            secret=SECRET, header=f"t=notanumber,v0=abc", raw_body=BODY, now=NOW
        )
        is False
    )
