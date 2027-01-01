"""Tenant company profile service.

Backs the Settings -> Company Profile tab and the company identity printed on
invoices and proposals. Tenant admins edit their own company's details; the
router scopes rows by the caller's JWT tenant_id. Writes commit here —
routers stay thin.
"""

from typing import Any, Dict, Mapping, Optional
from uuid import uuid4

from psycopg import errors as psycopg_errors

from backend.libs.common.config import get_config
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.common.utils import DataValidator
from backend.libs.contracts.models.tenant import (
    TENANT_PROFILE_COLUMNS,
    serialize_tenant_profile,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.services.tenants.src.adapters.supabase_storage import (
    build_storage_adapter,
)

logger = get_logger(__name__)

_ALLOWED_CURRENCIES = frozenset({"PKR", "USD", "GBP", "SAR", "AED"})
_LOGO_KEY_PREFIX = "tenants"

# Nullable text columns saved from the company profile form.
_OPTIONAL_TEXT_FIELDS = (
    "phone",
    "industry",
    "legal_name",
    "address",
    "website",
    "logo_url",
    "terms_and_conditions",
)


def _clean_optional(value: Optional[str]) -> Optional[str]:
    """Trim and collapse blank strings to NULL."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _detect_image_mime(extension: str, data: bytes) -> Optional[str]:
    if extension in ("jpg", "jpeg"):
        return "image/jpeg" if data.startswith(b"\xff\xd8\xff") else None
    if extension == "png":
        return "image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else None
    if extension == "gif":
        return "image/gif" if data.startswith((b"GIF87a", b"GIF89a")) else None
    if extension == "webp":
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return None
    return None


class TenantProfileService:
    """Read and update the company profile stored on the tenant row."""

    def __init__(self) -> None:
        self._storage = None

    @property
    def storage(self):
        if self._storage is None:
            self._storage = build_storage_adapter()
        return self._storage

    async def get_company_profile(self, tenant_id: str) -> Dict[str, Any]:
        """Return the tenant's company profile."""

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {TENANT_PROFILE_COLUMNS} FROM tenants WHERE id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if not row:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return serialize_tenant_profile(row)

    async def update_company_profile(
        self, tenant_id: str, changes: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Apply the provided profile fields; omitted fields stay untouched."""
        fields: list[str] = []
        values: list[Any] = []

        for key, value in changes.items():
            if key == "name":
                name = (value or "").strip()
                if not name:
                    raise ValidationException("Company name cannot be empty")
                fields.append("name = %s")
                values.append(name)
            elif key == "email":
                email = (value or "").strip().lower()
                validation = DataValidator.validate_email_address(email)
                if not validation.is_valid:
                    raise ValidationException(
                        f"Invalid company email: {', '.join(validation.errors)}",
                        error_code=ErrorCode.VALIDATION_ERROR,
                    )
                fields.append("email = %s")
                values.append(email)
            elif key == "default_currency":
                code = (value or "").strip().upper()
                if code not in _ALLOWED_CURRENCIES:
                    raise ValidationException(
                        "Default currency must be one of PKR, USD, GBP, SAR, AED",
                        error_code=ErrorCode.VALIDATION_ERROR,
                    )
                fields.append("default_currency = %s")
                values.append(code)
            elif key in _OPTIONAL_TEXT_FIELDS:
                fields.append(f"{key} = %s")
                values.append(_clean_optional(value))

        if not fields:
            return await self.get_company_profile(tenant_id)

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT logo_url FROM tenants WHERE id = %s FOR UPDATE",
                        (tenant_id,),
                    )
                    current = await cur.fetchone()
                    if current is None:
                        raise BusinessLogicException(
                            "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    previous_logo = current["logo_url"]
                    await cur.execute(
                        f"UPDATE tenants SET {', '.join(fields)} WHERE id = %s "
                        f"RETURNING {TENANT_PROFILE_COLUMNS}",
                        tuple(values) + (tenant_id,),
                    )
                    row = await cur.fetchone()
                await conn.commit()
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "A tenant with that email already exists",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )

        if not row:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        if "logo_url" in changes and previous_logo != row["logo_url"]:
            await self._delete_stored_logo(previous_logo, tenant_id)

        logger.info("Tenant company profile updated: tenant_id=%s", tenant_id)
        return serialize_tenant_profile(row)

    async def upload_company_logo(
        self,
        tenant_id: str,
        *,
        filename: Optional[str],
        content_type: Optional[str],
        data: bytes,
    ) -> Dict[str, Any]:
        """Validate a logo image, store it and save its URL on the tenant row."""
        if not data:
            raise ValidationException("Logo file is empty")
        cfg = get_config()
        allowed = cfg.media.get_allowed_extensions_list()
        ext = ""
        if filename and "." in filename:
            ext = filename.rsplit(".", 1)[-1].strip().lower()
        if ext not in allowed:
            raise ValidationException(
                f"Unsupported image type; allowed: {', '.join(allowed)}"
            )
        if len(data) > cfg.media.get_max_file_size_bytes():
            raise ValidationException(
                f"Logo exceeds the {cfg.media.max_file_size} MB limit"
            )
        detected_mime = _detect_image_mime(ext, data)
        if detected_mime is None:
            raise ValidationException(
                "File content does not match the declared image type"
            )
        declared = (content_type or "").split(";")[0].strip().lower()
        if declared and declared not in (detected_mime, "application/octet-stream"):
            raise ValidationException(
                "File content does not match the declared content type"
            )

        path = f"{_LOGO_KEY_PREFIX}/{tenant_id}/logo/{uuid4().hex}.{ext}"
        url = await self.storage.upload(path, data, detected_mime)

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT logo_url FROM tenants WHERE id = %s FOR UPDATE",
                        (tenant_id,),
                    )
                    current = await cur.fetchone()
                    if current is None:
                        raise BusinessLogicException(
                            "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                        )
                    previous_logo = current["logo_url"]
                    await cur.execute(
                        f"UPDATE tenants SET logo_url = %s WHERE id = %s "
                        f"RETURNING {TENANT_PROFILE_COLUMNS}",
                        (url, tenant_id),
                    )
                    row = await cur.fetchone()
                await conn.commit()
        except Exception:
            await self._delete_stored_logo(url, tenant_id)
            raise

        if not row:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        if previous_logo and previous_logo != row["logo_url"]:
            await self._delete_stored_logo(previous_logo, tenant_id)

        logger.info("Tenant company logo uploaded: tenant_id=%s", tenant_id)
        return serialize_tenant_profile(row)

    async def _delete_stored_logo(
        self, value: Optional[str], tenant_id: str
    ) -> None:
        """Best-effort cleanup of a logo object this service stored for the tenant."""
        if not value:
            return
        try:
            path = self.storage.object_path_from_url(value)
            prefix = f"{_LOGO_KEY_PREFIX}/{tenant_id}/logo/"
            if not path or not path.startswith(prefix):
                return
            await self.storage.delete(path)
        except Exception as exc:  # noqa: BLE001 - cleanup must never fail the request
            logger.warning(
                "Tenant logo cleanup failed: tenant_id=%s error=%s", tenant_id, exc
            )


_tenant_profile_service: Optional[TenantProfileService] = None


def get_tenant_profile_service() -> TenantProfileService:
    """Return the process-wide tenant company profile service."""
    global _tenant_profile_service
    if _tenant_profile_service is None:
        _tenant_profile_service = TenantProfileService()
    return _tenant_profile_service
