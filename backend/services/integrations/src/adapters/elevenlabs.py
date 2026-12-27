"""ElevenLabs REST adapter.

The only module that talks to the ElevenLabs API. It covers:

* webhook signature verification (HMAC-SHA256 over ``<timestamp>.<raw body>``)
* conversation audio download (MP3)
* WhatsApp account bot toggle (``enable_messaging``)
* WhatsApp outbound template message (starts a conversation the agent
  takes over once the user replies)
* API key validation

Per-tenant credentials are passed in by the service layer; nothing here
reads tenant rows or logs secrets.
"""

import hashlib
import hmac
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from backend.libs.common.config import Config, get_config
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ExternalAPIException,
)
from backend.libs.common.logging import get_logger

logger = get_logger(__name__)

SIGNATURE_HEADER = "elevenlabs-signature"


def _parse_signature_header(header: str) -> Tuple[Optional[int], List[str]]:
    """Parse ``t=<unix>,v0=<hex>`` into (timestamp, signatures)."""
    timestamp: Optional[int] = None
    signatures: List[str] = []
    if not header:
        return None, []

    for part in header.split(","):
        key, separator, value = part.strip().partition("=")
        if not separator:
            continue
        key = key.strip().lower()
        value = value.strip()
        if not value:
            continue
        if key == "t":
            try:
                timestamp = int(value)
            except ValueError:
                return None, []
        elif key == "v0":
            signatures.append(value)
    return timestamp, signatures


def verify_webhook_signature(
    *,
    secret: str,
    header: str,
    raw_body: bytes,
    tolerance_seconds: int = 1800,
    now: Optional[int] = None,
) -> bool:
    """Return True when the signature matches and the timestamp is fresh."""
    if not secret or not header:
        return False
    timestamp, signatures = _parse_signature_header(header)
    if timestamp is None or not signatures:
        return False

    current = int(now if now is not None else time.time())
    if abs(current - timestamp) > tolerance_seconds:
        return False

    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    expected = hmac.new(
        secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()
    return any(hmac.compare_digest(expected, sig.lower()) for sig in signatures)


class ElevenLabsAdapter:
    """Async HTTP client for the ElevenLabs REST API."""

    def __init__(self, config: Optional[Config] = None) -> None:
        cfg = config or get_config()
        self._base_url = (
            cfg.elevenlabs.api_base_url or "https://api.elevenlabs.io"
        ).strip().rstrip("/")
        self._timeout = float(cfg.elevenlabs.http_timeout_seconds or 30.0)
        self._tolerance = int(cfg.elevenlabs.webhook_timestamp_tolerance_seconds or 1800)

    @property
    def tolerance_seconds(self) -> int:
        return self._tolerance

    def verify_signature(self, *, secret: str, header: Optional[str], raw_body: bytes) -> bool:
        """Verify the ``ElevenLabs-Signature`` header against the raw request body."""
        return verify_webhook_signature(
            secret=secret,
            header=header or "",
            raw_body=raw_body,
            tolerance_seconds=self._tolerance,
        )

    @staticmethod
    def _headers(api_key: str, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {"xi-api-key": api_key, "Accept": "application/json"}
        if extra:
            headers.update(extra)
        return headers

    async def check_api_key(self, *, api_key: str) -> bool:
        """Return True when ElevenLabs accepts the key, False on 401/403."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.get(
                    f"{self._base_url}/v1/user", headers=self._headers(api_key)
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach ElevenLabs to verify the API key",
                service="elevenlabs",
                http_status=502,
            ) from exc

        if response.status_code in (401, 403):
            return False
        if response.status_code >= 400:
            raise ExternalAPIException(
                f"ElevenLabs verification failed (status {response.status_code})",
                service="elevenlabs",
                http_status=502,
            )
        return True

    async def get_conversation_audio(
        self, *, api_key: str, conversation_id: str
    ) -> bytes:
        """Download the full conversation recording (MP3 bytes)."""
        encoded_id = quote(conversation_id, safe="")
        url = f"{self._base_url}/v1/convai/conversations/{encoded_id}/audio"
        headers = {"xi-api-key": api_key, "Accept": "audio/mpeg"}
        try:
            async with httpx.AsyncClient(timeout=max(self._timeout, 60.0)) as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach ElevenLabs for the conversation recording",
                service="elevenlabs",
                http_status=502,
            ) from exc

        if response.status_code == 404:
            raise BusinessLogicException(
                "Recording is not available in ElevenLabs "
                "(it may have been deleted or retention expired)",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )
        if response.status_code in (401, 403):
            raise BusinessLogicException(
                "ElevenLabs rejected the API key for this conversation",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                http_status=400,
            )
        if response.status_code >= 400:
            raise ExternalAPIException(
                f"ElevenLabs audio download failed (status {response.status_code})",
                service="elevenlabs",
                http_status=502,
            )

        content = response.content
        if not content:
            raise BusinessLogicException(
                "ElevenLabs returned an empty recording",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )
        return content

    async def update_whatsapp_messaging(
        self, *, api_key: str, phone_number_id: str, enabled: bool
    ) -> None:
        """Turn the ElevenLabs WhatsApp bot replies on or off for a phone number."""
        encoded_id = quote(phone_number_id, safe="")
        url = f"{self._base_url}/v1/convai/whatsapp-accounts/{encoded_id}"
        headers = self._headers(api_key, {"Content-Type": "application/json"})
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.patch(
                    url, headers=headers, json={"enable_messaging": bool(enabled)}
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach ElevenLabs to update the WhatsApp bot setting",
                service="elevenlabs",
                http_status=502,
            ) from exc

        if response.status_code in (401, 403):
            raise BusinessLogicException(
                "ElevenLabs rejected the API key; check its permissions",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                http_status=400,
            )
        if response.status_code == 404:
            raise BusinessLogicException(
                "ElevenLabs did not find that WhatsApp phone number id",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )
        if response.status_code >= 400:
            raise ExternalAPIException(
                f"ElevenLabs WhatsApp update failed (status {response.status_code})",
                service="elevenlabs",
                http_status=502,
            )

    async def send_whatsapp_outbound_message(
        self,
        *,
        api_key: str,
        phone_number_id: str,
        user_id: str,
        agent_id: str,
        template_name: str,
        template_language_code: str,
        template_params: Optional[List[Dict[str, Any]]] = None,
        dynamic_variables: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Send an approved template; returns the new ElevenLabs conversation id.

        The agent stays silent until the recipient replies, then resumes with
        the ``dynamic_variables`` persisted for the whole conversation.
        """
        url = f"{self._base_url}/v1/convai/whatsapp/outbound-message"
        headers = self._headers(api_key, {"Content-Type": "application/json"})
        payload: Dict[str, Any] = {
            "whatsapp_phone_number_id": phone_number_id,
            "whatsapp_user_id": user_id,
            "agent_id": agent_id,
            "template_name": template_name,
            "template_language_code": template_language_code,
            "template_params": template_params or [],
        }
        if dynamic_variables:
            payload["conversation_initiation_client_data"] = {
                "dynamic_variables": dynamic_variables
            }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach ElevenLabs to send the WhatsApp message",
                service="elevenlabs",
                http_status=502,
            ) from exc

        if response.status_code in (401, 403):
            raise BusinessLogicException(
                "ElevenLabs rejected the API key; check its permissions",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                http_status=400,
            )
        if response.status_code >= 400:
            raise ExternalAPIException(
                "ElevenLabs WhatsApp send failed "
                f"(status {response.status_code}): {_error_detail(response)}",
                service="elevenlabs",
                http_status=502,
            )

        try:
            conversation_id = str(response.json()["conversation_id"])
        except (ValueError, KeyError, TypeError) as exc:
            raise ExternalAPIException(
                "ElevenLabs did not return a conversation id for the outbound message",
                service="elevenlabs",
                http_status=502,
            ) from exc
        if not conversation_id:
            raise ExternalAPIException(
                "ElevenLabs returned an empty conversation id for the outbound message",
                service="elevenlabs",
                http_status=502,
            )
        return conversation_id


def _error_detail(response: httpx.Response) -> str:
    """Best-effort human-readable error text from an ElevenLabs error body."""
    try:
        body = response.json()
    except ValueError:
        return (response.text or "no error body")[:300]
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()[:300]
        if detail is not None:
            return str(detail)[:300]
    return str(body)[:300]


def build_elevenlabs_adapter(config: Optional[Config] = None) -> ElevenLabsAdapter:
    """Construct the ElevenLabs adapter from current configuration."""
    return ElevenLabsAdapter(config)
