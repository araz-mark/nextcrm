"""Supabase Storage adapter for ElevenLabs conversation recordings.

Bucket resolution:
    ELEVENLABS_MEDIA_BUCKET -> CATALOG_STORAGE_BUCKET -> SUPABASE_STORAGE_BUCKET
URL / key: SUPABASE_URL + SUPABASE_SECRET_KEY (via get_config()).

Recordings are written under ``elevenlabs/recordings/...``; playback URLs are
signed with a short TTL, falling back to the public URL for public-read
buckets.
"""

import os
from typing import Dict, Optional
from urllib.parse import quote

import httpx

from backend.libs.common.config import Config, get_config
from backend.libs.common.exceptions import (
    ConfigurationException,
    ExternalAPIException,
)
from backend.libs.common.logging import get_logger

logger = get_logger(__name__)

_DEFAULT_TIMEOUT = 30.0
_UPLOAD_TIMEOUT = 120.0


class SupabaseMediaAdapter:
    """Minimal async client for uploading and signing Storage objects."""

    def __init__(self, config: Optional[Config] = None) -> None:
        cfg = config or get_config()
        self._url = (cfg.supabase_storage.url or "").strip().rstrip("/")
        self._key = (cfg.database.effective_supabase_secret_key or "").strip()
        self._signed_expiry = int(cfg.supabase_storage.signed_url_expiry_seconds or 3600)
        bucket = (
            (cfg.elevenlabs.media_bucket or "").strip()
            or os.environ.get("ELEVENLABS_MEDIA_BUCKET", "").strip()
            or os.environ.get("CATALOG_STORAGE_BUCKET", "").strip()
            or (cfg.supabase_storage.storage_bucket or "").strip()
        )
        self._bucket = bucket

    @property
    def is_configured(self) -> bool:
        return bool(self._url and self._key and self._bucket)

    @property
    def bucket(self) -> str:
        return self._bucket

    @property
    def signed_url_expiry_seconds(self) -> int:
        return self._signed_expiry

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

    def public_url(self, path: str) -> str:
        """Resolve the public URL of a stored object."""
        return (
            f"{self._url}/storage/v1/object/public/{self._bucket}/"
            f"{quote(path, safe='/')}"
        )

    def _require_configured(self) -> None:
        if not self.is_configured:
            raise ConfigurationException(
                "Supabase media storage is not configured (set SUPABASE_URL, "
                "SUPABASE_SECRET_KEY and ELEVENLABS_MEDIA_BUCKET / "
                "CATALOG_STORAGE_BUCKET)",
                config_key="ELEVENLABS_MEDIA_BUCKET",
            )

    async def upload(
        self, path: str, data: bytes, content_type: str = "audio/mpeg"
    ) -> str:
        """Upload bytes to ``path`` (overwriting any existing object)."""
        self._require_configured()
        try:
            async with httpx.AsyncClient(timeout=_UPLOAD_TIMEOUT) as client:
                response = await client.post(
                    self._object_url(path),
                    content=data,
                    headers=self._headers(
                        {"Content-Type": content_type, "x-upsert": "true"}
                    ),
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Supabase Storage upload failed",
                service="supabase_storage",
                http_status=502,
            ) from exc

        if response.status_code not in (200, 201):
            raise ExternalAPIException(
                f"Supabase Storage upload failed (status {response.status_code})",
                service="supabase_storage",
                http_status=502,
                details={"bucket": self._bucket},
            )
        logger.info(
            "Integration media uploaded: bucket=%s path=%s size_bytes=%s",
            self._bucket,
            path,
            len(data),
        )
        return self.public_url(path)

    async def create_signed_url(
        self, path: str, *, expires_in: Optional[int] = None
    ) -> str:
        """Create a time-limited signed URL for an object."""
        self._require_configured()
        ttl = int(expires_in or self._signed_expiry)
        url = (
            f"{self._url}/storage/v1/object/sign/{self._bucket}/"
            f"{quote(path, safe='/')}"
        )
        try:
            async with httpx.AsyncClient(timeout=_DEFAULT_TIMEOUT) as client:
                response = await client.post(
                    url,
                    headers=self._headers({"Content-Type": "application/json"}),
                    json={"expiresIn": ttl},
                )
        except httpx.HTTPError as exc:
            raise ExternalAPIException(
                "Supabase signed URL request failed",
                service="supabase_storage",
                http_status=502,
            ) from exc

        if response.status_code not in (200, 201):
            raise ExternalAPIException(
                f"Supabase signed URL request failed (status {response.status_code})",
                service="supabase_storage",
                http_status=502,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ExternalAPIException(
                "Supabase signed URL response was not JSON",
                service="supabase_storage",
                http_status=502,
            ) from exc

        signed = (
            data.get("signedURL")
            or data.get("signedUrl")
            or data.get("signed_url")
            if isinstance(data, dict)
            else None
        )
        if not signed:
            raise ExternalAPIException(
                "Supabase signed URL response was missing signedURL",
                service="supabase_storage",
                http_status=502,
            )
        signed = str(signed)
        if signed.startswith("http://") or signed.startswith("https://"):
            return signed
        if signed.startswith("/"):
            return f"{self._url}/storage/v1{signed}"
        return f"{self._url}/storage/v1/{signed}"

    async def resolve_url(
        self, path: str, *, expires_in: Optional[int] = None
    ) -> str:
        """Signed URL when possible, else the public URL (public-read buckets)."""
        self._require_configured()
        try:
            return await self.create_signed_url(path, expires_in=expires_in)
        except Exception as exc:  # noqa: BLE001 - public-read bucket fallback
            logger.warning(
                "Signed URL failed; falling back to public URL: bucket=%s path=%s error=%s",
                self._bucket,
                path,
                exc,
            )
            return self.public_url(path)


def build_supabase_media_adapter(config: Optional[Config] = None) -> SupabaseMediaAdapter:
    """Construct the media adapter from current configuration."""
    return SupabaseMediaAdapter(config)
