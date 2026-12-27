"""Facebook (Meta) Lead Ads Graph API adapter.

The only module that talks to the Meta Graph API. Per-tenant page access
tokens are passed in by the service layer; nothing here reads tenant rows or
logs secrets. Also hosts the optional ``X-Hub-Signature-256`` verifier used
when Meta posts directly to the webhook.
"""

import hashlib
import hmac
import os
from typing import Any, Dict, Optional

import httpx

from backend.libs.common.exceptions import ExternalAPIException
from backend.libs.common.logging import get_logger

logger = get_logger(__name__)

SIGNATURE_HEADER = "x-hub-signature-256"
DEFAULT_GRAPH_API_VERSION = "v21.0"

_LEAD_FIELDS = (
    "id,created_time,ad_id,ad_name,adset_id,adset_name,campaign_id,"
    "campaign_name,form_id,form_name,platform,is_organic,field_data"
)

_TEMPLATE_FIELDS = "name,status,language,category,components"
_TEMPLATE_PAGE_LIMIT = 100
_TEMPLATE_MAX_PAGES = 5


def graph_api_version() -> str:
    """Graph API version, overridable via ``FACEBOOK_GRAPH_API_VERSION``."""
    return (
        os.getenv("FACEBOOK_GRAPH_API_VERSION") or DEFAULT_GRAPH_API_VERSION
    ).strip()


def verify_meta_signature(
    *, app_secret: str, header: Optional[str], raw_body: bytes
) -> bool:
    """Verify ``X-Hub-Signature-256`` (``sha256=<hex>`` HMAC over raw body)."""
    if not app_secret or not header:
        return False
    signature = header.strip()
    if signature.lower().startswith("sha256="):
        signature = signature[len("sha256="):]
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature.lower())


class FacebookAdapter:
    """Async HTTP client for the Meta Graph API lead endpoints."""

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        version: Optional[str] = None,
    ) -> None:
        self._timeout = timeout
        self._version = (version or graph_api_version()).strip() or DEFAULT_GRAPH_API_VERSION

    def _url(self, path: str) -> str:
        return f"https://graph.facebook.com/{self._version}/{path.lstrip('/')}"

    async def fetch_lead(
        self, *, leadgen_id: str, access_token: str
    ) -> Dict[str, Any]:
        """Fetch one lead's field_data and campaign/ad metadata."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.get(
                    self._url(str(leadgen_id)),
                    params={
                        "access_token": access_token,
                        "fields": _LEAD_FIELDS,
                    },
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach the Facebook Graph API",
                service="facebook",
                http_status=502,
            ) from exc

        if response.status_code >= 400:
            logger.warning(
                "Facebook lead fetch failed: leadgen_id=%s status=%s body=%s",
                leadgen_id,
                response.status_code,
                response.text[:300],
            )
            raise ExternalAPIException(
                "Facebook rejected the lead lookup; check the page access token",
                service="facebook",
                http_status=502,
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise ExternalAPIException(
                "Facebook Graph API returned invalid JSON",
                service="facebook",
                http_status=502,
            ) from exc
        if not isinstance(body, dict):
            raise ExternalAPIException(
                "Facebook Graph API returned an unexpected payload",
                service="facebook",
                http_status=502,
            )
        return body

    async def list_whatsapp_templates(
        self, *, waba_id: str, access_token: str
    ) -> list:
        """List the WABA's message templates (all statuses), following paging.

        Requires a token with ``whatsapp_business_management`` on the WABA.
        Returns the raw Graph API template objects; the service layer filters
        and normalizes them.
        """
        templates: list = []
        url = self._url(f"{waba_id}/message_templates")
        params: Optional[Dict[str, Any]] = {
            "access_token": access_token,
            "fields": _TEMPLATE_FIELDS,
            "limit": _TEMPLATE_PAGE_LIMIT,
        }
        for _page in range(_TEMPLATE_MAX_PAGES):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.get(url, params=params)
            except httpx.HTTPError as exc:
                raise ExternalAPIException(
                    "Could not reach the Facebook Graph API",
                    service="facebook",
                    http_status=502,
                ) from exc

            if response.status_code >= 400:
                logger.warning(
                    "WhatsApp template list failed: waba_id=%s status=%s body=%s",
                    waba_id,
                    response.status_code,
                    response.text[:300],
                )
                raise ExternalAPIException(
                    "Meta rejected the template lookup; check the WABA ID and "
                    "that the token has WhatsApp management access",
                    service="facebook",
                    http_status=502,
                )
            try:
                body = response.json()
            except ValueError as exc:
                raise ExternalAPIException(
                    "Facebook Graph API returned invalid JSON",
                    service="facebook",
                    http_status=502,
                ) from exc
            if not isinstance(body, dict):
                raise ExternalAPIException(
                    "Facebook Graph API returned an unexpected payload",
                    service="facebook",
                    http_status=502,
                )
            data = body.get("data")
            if isinstance(data, list):
                templates.extend(item for item in data if isinstance(item, dict))
            next_url = (body.get("paging") or {}).get("next")
            if not next_url:
                break
            url = str(next_url)
            params = None  # paging.next already carries the query string
        return templates

    async def verify_access_token(self, *, access_token: str) -> bool:
        """Return True when the Graph API accepts the page access token."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.get(
                    self._url("me"),
                    params={"access_token": access_token, "fields": "id,name"},
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Could not reach the Facebook Graph API",
                service="facebook",
                http_status=502,
            ) from exc

        if response.status_code in (401, 403):
            return False
        if response.status_code >= 400:
            logger.warning(
                "Facebook token check failed: status=%s body=%s",
                response.status_code,
                response.text[:300],
            )
            return False
        return True


def build_facebook_adapter() -> FacebookAdapter:
    return FacebookAdapter()
