"""Supabase Storage adapter for lead documents.

The only module in the leads service that talks to Supabase Storage over HTTP
(vendor SDKs and service-role keys stay behind adapters — see
backend/.cursor/rules/backend.mdc).

Bucket resolution:
    SUPABASE_STORAGE_BUCKET (via SupabaseStorageConfig, default client-documents)
URL / key:
    SUPABASE_URL, SUPABASE_SECRET_KEY (via get_config()).
"""

from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx

from backend.libs.common.config import Config, get_config
from backend.libs.common.exceptions import (
    ConfigurationException,
    ExternalAPIException,
)
from backend.libs.common.logging import get_logger

logger = get_logger(__name__)

_TIMEOUT_SECONDS = 30.0


class SupabaseDocumentStorageAdapter:
    """Minimal async client for private lead documents and signed share links."""

    def __init__(self, config: Optional[Config] = None) -> None:
        cfg = config or get_config()
        self._url = (cfg.supabase_storage.url or "").strip().rstrip("/")
        self._key = (cfg.database.effective_supabase_secret_key or "").strip()
        self._bucket = (cfg.supabase_storage.storage_bucket or "").strip()
        self._expiry_seconds = int(cfg.supabase_storage.signed_url_expiry_seconds)

    @property
    def is_configured(self) -> bool:
        return bool(self._url and self._key and self._bucket)

    @property
    def bucket(self) -> str:
        return self._bucket

    @property
    def default_expiry_seconds(self) -> int:
        return self._expiry_seconds

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._key}",
            "apikey": self._key,
        }
        if extra:
            headers.update(extra)
        return headers

    def _object_url(self, path: str) -> str:
        return f"{self._url}/storage/v1/object/{self._bucket}/{quote(path, safe='/')}"

    def _sign_url(self, path: str) -> str:
        return (
            f"{self._url}/storage/v1/object/sign/{self._bucket}/"
            f"{quote(path, safe='/')}"
        )

    async def upload(self, path: str, data: bytes, content_type: str) -> str:
        """Upload bytes to ``path`` (private bucket) and return the object path."""
        if not self.is_configured:
            raise ConfigurationException(
                "Document storage is not configured (set SUPABASE_URL, "
                "SUPABASE_SECRET_KEY and SUPABASE_STORAGE_BUCKET)",
                config_key="SUPABASE_STORAGE_BUCKET",
            )
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    self._object_url(path),
                    content=data,
                    headers=self._headers(
                        {"Content-Type": content_type, "x-upsert": "false"}
                    ),
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                f"Document upload failed: {exc}",
                service="supabase_storage",
            ) from exc

        if response.status_code not in (200, 201):
            logger.warning(
                "Supabase Storage upload failed: status=%s bucket=%s path=%s body=%s",
                response.status_code,
                self._bucket,
                path,
                response.text[:400],
            )
            raise ExternalAPIException(
                "Document upload failed "
                f"(status {response.status_code})",
                service="supabase_storage",
                details={"bucket": self._bucket},
            )
        logger.info("Lead document uploaded: bucket=%s path=%s", self._bucket, path)
        return path

    async def delete(self, path: str) -> bool:
        """Best-effort delete; logs and returns False instead of raising."""
        if not path or not self.is_configured:
            return False
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                response = await client.delete(
                    self._object_url(path), headers=self._headers()
                )
            if response.status_code in (200, 204, 404):
                return True
            logger.warning(
                "Supabase Storage delete returned %s: bucket=%s path=%s",
                response.status_code,
                self._bucket,
                path,
            )
        except Exception as exc:  # noqa: BLE001 - cleanup must never fail the request
            logger.warning(
                "Supabase Storage delete failed: bucket=%s path=%s error=%s",
                self._bucket,
                path,
                exc,
            )
        return False

    async def create_signed_url(
        self, path: str, expires_in: Optional[int] = None
    ) -> str:
        """Return a time-limited URL a client can open (e.g. shared on WhatsApp)."""
        if not self.is_configured:
            raise ConfigurationException(
                "Document storage is not configured (set SUPABASE_URL, "
                "SUPABASE_SECRET_KEY and SUPABASE_STORAGE_BUCKET)",
                config_key="SUPABASE_STORAGE_BUCKET",
            )
        ttl = int(expires_in or self._expiry_seconds)
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    self._sign_url(path),
                    json={"expiresIn": ttl},
                    headers=self._headers({"Content-Type": "application/json"}),
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                f"Could not create a document share link: {exc}",
                service="supabase_storage",
            ) from exc

        if response.status_code not in (200, 201):
            raise ExternalAPIException(
                "Could not create a document share link "
                f"(status {response.status_code})",
                service="supabase_storage",
                details={"bucket": self._bucket},
            )
        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise ExternalAPIException(
                "Document share link response was not valid JSON",
                service="supabase_storage",
            ) from exc

        signed = (
            (payload.get("signedURL") or payload.get("signedUrl"))
            if isinstance(payload, dict)
            else None
        )
        if not signed:
            raise ExternalAPIException(
                "Document share link response was empty",
                service="supabase_storage",
                details={"bucket": self._bucket},
            )
        if signed.startswith("http://") or signed.startswith("https://"):
            return signed
        prefix = f"{self._url}/storage/v1"
        return f"{prefix}{signed}" if signed.startswith("/") else f"{prefix}/{signed}"


def build_document_storage_adapter(
    config: Optional[Config] = None,
) -> SupabaseDocumentStorageAdapter:
    """Construct the document storage adapter from current configuration."""
    return SupabaseDocumentStorageAdapter(config)
