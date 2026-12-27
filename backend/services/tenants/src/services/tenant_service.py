"""Tenant management service.

Superadmin-only: creating a tenant also provisions its first administrator in
the same database transaction, using the initial (temporary) password chosen
in the creation form. Writes commit here — routers stay thin.
"""

import math
from datetime import datetime
from typing import Any, Dict, Optional

from psycopg import errors as psycopg_errors

from backend.libs.auth.email_verification import issue_and_send_verification
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.common.utils import DataValidator, SecurityUtils
from backend.libs.contracts.models.tenant import (
    TENANT_PUBLIC_COLUMNS,
    SubscriptionPlan,
    SubscriptionType,
    TenantStatus,
    serialize_tenant,
)
from backend.libs.contracts.models.user import (
    USER_PUBLIC_COLUMNS,
    UserRole,
    UserStatus,
    serialize_user,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)


def _validate_email(email: str, label: str) -> None:
    validation = DataValidator.validate_email_address(email)
    if not validation.is_valid:
        raise ValidationException(
            f"Invalid {label}: {', '.join(validation.errors)}",
            error_code=ErrorCode.VALIDATION_ERROR,
        )


def _validate_password(password: str) -> None:
    strength = DataValidator.validate_password_strength(password)
    if not strength.is_valid:
        raise ValidationException(
            f"Weak password: {', '.join(strength.errors)}",
            error_code=ErrorCode.VALIDATION_ERROR,
        )


def _raise_unique_violation(exc: psycopg_errors.UniqueViolation) -> None:
    """Translate the unique constraints touched by tenant creation."""
    constraint = getattr(exc.diag, "constraint_name", None)
    if constraint == "uq_users_email":
        raise BusinessLogicException(
            "An admin account with that email already exists",
            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
        )
    raise BusinessLogicException(
        "A tenant with that email already exists",
        error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
    )


class TenantService:
    """CRUD for customer tenants and their initial administrator."""

    async def list_tenants(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        search: Optional[str] = None,
        subscription_type: Optional[SubscriptionType] = None,
        subscription_plan: Optional[SubscriptionPlan] = None,
        status: Optional[TenantStatus] = None,
    ) -> Dict[str, Any]:
        """Return a page of tenants, newest first."""
        where: list[str] = []
        values: list[Any] = []

        if search:
            where.append("(name ILIKE %s OR email ILIKE %s)")
            pattern = f"%{search.strip()}%"
            values.extend([pattern, pattern])
        if subscription_type is not None:
            where.append("subscription_type = %s")
            values.append(subscription_type.value)
        if subscription_plan is not None:
            where.append("subscription_plan = %s")
            values.append(subscription_plan.value)
        if status is not None:
            where.append("status = %s")
            values.append(status.value)

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""

        async def _query() -> tuple[int, list[Dict[str, Any]]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT count(*) AS total FROM tenants {where_sql}",
                        tuple(values),
                    )
                    total_row = await cur.fetchone()
                    total = int(total_row["total"]) if total_row else 0

                    await cur.execute(
                        f"""
                        SELECT {TENANT_PUBLIC_COLUMNS}
                        FROM tenants
                        {where_sql}
                        ORDER BY created_at DESC, id DESC
                        LIMIT %s OFFSET %s
                        """,
                        tuple(values) + (page_size, (page - 1) * page_size),
                    )
                    rows = await cur.fetchall()
            return total, rows

        total, rows = await with_connection_retry(_query)

        total_pages = math.ceil(total / page_size) if page_size else 0
        return {
            "items": [serialize_tenant(row) for row in rows],
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def get_tenant(self, tenant_id: str) -> Dict[str, Any]:
        """Return one tenant."""

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {TENANT_PUBLIC_COLUMNS} FROM tenants WHERE id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        row = await with_connection_retry(_query)
        if not row:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )
        return serialize_tenant(row)

    async def create_tenant(
        self,
        *,
        name: str,
        email: str,
        phone: Optional[str] = None,
        industry: Optional[str] = None,
        subscription_type: SubscriptionType = SubscriptionType.MONTHLY,
        subscription_plan: SubscriptionPlan = SubscriptionPlan.BASIC,
        subscription_started_at: Optional[datetime] = None,
        subscription_expires_at: Optional[datetime] = None,
        admin_email: Optional[str] = None,
        admin_name: Optional[str] = None,
        admin_password: str,
    ) -> Dict[str, Any]:
        """Create a tenant and its first administrator atomically.

        ``admin_email`` defaults to the tenant contact email when omitted, so a
        minimal payload (name, email, password) still yields a usable login.
        """
        if not name or not name.strip():
            raise ValidationException("Tenant name is required")
        _validate_email(email, "tenant email")

        admin_login = (admin_email or email).strip().lower()
        _validate_email(admin_login, "admin email")
        _validate_password(admin_password)

        if (
            subscription_started_at is not None
            and subscription_expires_at is not None
            and subscription_expires_at <= subscription_started_at
        ):
            raise ValidationException("Subscription expiry must be after the start date")

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        INSERT INTO tenants (
                            name, email, phone, industry,
                            subscription_type, subscription_plan, status,
                            subscription_started_at, subscription_expires_at
                        )
                        VALUES (
                            %s, %s, %s, %s,
                            %s, %s, %s,
                            COALESCE(%s, now()), %s
                        )
                        RETURNING {TENANT_PUBLIC_COLUMNS}
                        """,
                        (
                            name.strip(),
                            email.strip().lower(),
                            phone.strip() if phone and phone.strip() else None,
                            industry.strip() if industry and industry.strip() else None,
                            subscription_type.value,
                            subscription_plan.value,
                            TenantStatus.ACTIVE.value,
                            subscription_started_at,
                            subscription_expires_at,
                        ),
                    )
                    tenant_row = await cur.fetchone()

                    await cur.execute(
                        f"""
                        INSERT INTO users (tenant_id, email, password_hash, name, role, status)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING {USER_PUBLIC_COLUMNS}
                        """,
                        (
                            tenant_row["id"],
                            admin_login,
                            SecurityUtils.hash_password(admin_password),
                            admin_name.strip() if admin_name and admin_name.strip() else None,
                            UserRole.ADMIN.value,
                            UserStatus.ACTIVE.value,
                        ),
                    )
                    admin_row = await cur.fetchone()

                    # Seed the built-in lead pipeline stages in the same transaction.
                    await cur.execute(
                        """
                        INSERT INTO lead_stages (tenant_id, name, slug, position, is_builtin)
                        VALUES (%s, 'New', 'new', 1, true), (%s, 'Won', 'won', 2, true)
                        """,
                        (tenant_row["id"], tenant_row["id"]),
                    )
                await conn.commit()
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)
        except psycopg_errors.CheckViolation:
            raise ValidationException("Tenant and admin account data are inconsistent")

        logger.info(
            "Tenant created: tenant_id=%s plan=%s admin_email=%s",
            tenant_row["id"],
            tenant_row["subscription_plan"],
            admin_row["email"],
        )
        # Best-effort: a Mailtrap outage must never fail tenant creation.
        await issue_and_send_verification(
            user_id=str(admin_row["id"]),
            email=admin_row["email"],
            name=admin_row["name"],
            tenant_name=tenant_row["name"],
            is_admin=True,
        )
        return {
            "tenant": serialize_tenant(tenant_row),
            "admin": serialize_user(admin_row),
        }

    async def update_tenant(
        self,
        tenant_id: str,
        *,
        name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        industry: Optional[str] = None,
        subscription_type: Optional[SubscriptionType] = None,
        subscription_plan: Optional[SubscriptionPlan] = None,
        status: Optional[TenantStatus] = None,
        subscription_expires_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Edit a tenant's profile, subscription or status."""
        fields: list[str] = []
        values: list[Any] = []

        if name is not None:
            if not name.strip():
                raise ValidationException("Tenant name cannot be empty")
            fields.append("name = %s")
            values.append(name.strip())

        if email is not None:
            _validate_email(email, "tenant email")
            fields.append("email = %s")
            values.append(email.strip().lower())

        if phone is not None:
            fields.append("phone = %s")
            values.append(phone.strip() or None)

        if industry is not None:
            fields.append("industry = %s")
            values.append(industry.strip() or None)

        if subscription_type is not None:
            fields.append("subscription_type = %s")
            values.append(subscription_type.value)

        if subscription_plan is not None:
            fields.append("subscription_plan = %s")
            values.append(subscription_plan.value)

        if status is not None:
            fields.append("status = %s")
            values.append(status.value)

        if subscription_expires_at is not None:
            fields.append("subscription_expires_at = %s")
            values.append(subscription_expires_at)

        if not fields:
            return await self.get_tenant(tenant_id)

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"UPDATE tenants SET {', '.join(fields)} WHERE id = %s "
                        f"RETURNING {TENANT_PUBLIC_COLUMNS}",
                        tuple(values) + (tenant_id,),
                    )
                    row = await cur.fetchone()
                await conn.commit()
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)

        if not row:
            raise BusinessLogicException(
                "Tenant not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
            )

        logger.info("Tenant updated: tenant_id=%s", tenant_id)
        return serialize_tenant(row)


_tenant_service: Optional[TenantService] = None


def get_tenant_service() -> TenantService:
    """Return the process-wide tenant service."""
    global _tenant_service
    if _tenant_service is None:
        _tenant_service = TenantService()
    return _tenant_service
