"""Tenant company profile service.

Backs the Settings -> Company Profile tab and the company identity printed on
invoices and proposals. Tenant admins edit their own company's details; the
router scopes rows by the caller's JWT tenant_id. Writes commit here —
routers stay thin.
"""

from typing import Any, Dict, Mapping, Optional

from psycopg import errors as psycopg_errors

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

logger = get_logger(__name__)

_ALLOWED_CURRENCIES = frozenset({"PKR", "USD", "GBP", "SAR", "AED"})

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


class TenantProfileService:
    """Read and update the company profile stored on the tenant row."""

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

        logger.info("Tenant company profile updated: tenant_id=%s", tenant_id)
        return serialize_tenant_profile(row)


_tenant_profile_service: Optional[TenantProfileService] = None


def get_tenant_profile_service() -> TenantProfileService:
    """Return the process-wide tenant company profile service."""
    global _tenant_profile_service
    if _tenant_profile_service is None:
        _tenant_profile_service = TenantProfileService()
    return _tenant_profile_service
