"""Supabase Storage adapter for catalog images.

The only module that talks to Supabase Storage over HTTP (vendor SDKs and
service-role keys stay behind adapters — see backend/.cursor/rules/backend.mdc).

Bucket resolution (docs/catalog-products-services.md §5):
    CATALOG_STORAGE_BUCKET -> SUPABASE_STORAGE_BUCKET (via SupabaseStorageConfig)
URL / key:
    SUPABASE_URL, SUPABASE_SECRET_KEY (via get_config()).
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

_TIMEOUT_SECONDS = 30.0


class SupabaseStorageAdapter:
    """Minimal async client for uploading and deleting Storage objects."""

    def __init__(self, config: Optional[Config] = None) -> None:
        cfg = config or get_config()
        self._url = (cfg.supabase_storage.url or "").strip().rstrip("/")
        self._key = (cfg.database.effective_supabase_secret_key or "").strip()
        bucket = (
            os.environ.get("CATALOG_STORAGE_BUCKET")
            or cfg.supabase_storage.storage_bucket
            or ""
        ).strip()
        self._bucket = bucket

    @property
    def is_configured(self) -> bool:
        return bool(self._url and self._key and self._bucket)

    @property
    def bucket(self) -> str:
        return self._bucket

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

    async def upload(self, path: str, data: bytes, content_type: str) -> str:
        """Upload bytes to ``path`` and return the resolved public URL."""
        if not self.is_configured:
            raise ConfigurationException(
                "Catalog image storage is not configured (set SUPABASE_URL, "
                "SUPABASE_SECRET_KEY and CATALOG_STORAGE_BUCKET)",
                config_key="CATALOG_STORAGE_BUCKET",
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
                f"Supabase Storage upload failed: {exc}",
                service="supabase_storage",
            ) from exc

        if response.status_code not in (200, 201):
            raise ExternalAPIException(
                "Supabase Storage upload failed "
                f"(status {response.status_code})",
                service="supabase_storage",
                details={"bucket": self._bucket},
            )
        logger.info("Catalog image uploaded: bucket=%s path=%s", self._bucket, path)
        return self.public_url(path)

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


def build_storage_adapter(config: Optional[Config] = None) -> SupabaseStorageAdapter:
    """Construct the storage adapter from current configuration."""
    return SupabaseStorageAdapter(config)
