"""User management service.

Accounts are created by an administrator with an explicit initial password;
there is no public signup. New accounts receive a verification email so the
user confirms ownership of the address. Writes commit here — routers stay
thin and never touch the database directly.
"""

import math
from typing import Any, Dict, Optional

from psycopg import errors as psycopg_errors

from backend.libs.auth.email_verification import (
    invalidate_tokens,
    issue_and_send_verification,
)
from backend.libs.common.exceptions import (
    AuthorizationException,
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.common.utils import DataValidator, SecurityUtils
from backend.libs.contracts.models.user import (
    USER_PUBLIC_COLUMNS,
    UserRole,
    UserStatus,
    serialize_user,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

# A write that would leave a tenant without a usable administrator is
# rejected — only the platform superadmin can recover a tenant.
_LAST_ADMIN_MESSAGE = "The tenant must keep at least one active administrator"
_SUPERADMIN_DEMOTE_MESSAGE = "The superadmin account cannot be demoted or deactivated"
_SINGLE_SUPERADMIN_MESSAGE = "Only one superadmin account is allowed"


def _validate_role_tenant(role: UserRole, tenant_id: Optional[str]) -> None:
    """Superadmin owns the platform and has no tenant; every other role has one."""
    if role is UserRole.SUPERADMIN:
        if tenant_id is not None:
            raise ValidationException("The superadmin account cannot belong to a tenant")
    elif tenant_id is None:
        raise ValidationException(f"tenant_id is required for the {role.value} role")


def _raise_unique_violation(exc: psycopg_errors.UniqueViolation) -> None:
    """Translate the two unique constraints on ``users`` into domain errors."""
    constraint = getattr(exc.diag, "constraint_name", None)
    if constraint == "uq_users_single_superadmin":
        raise BusinessLogicException(
            _SINGLE_SUPERADMIN_MESSAGE,
            error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
        )
    raise BusinessLogicException(
        "An account with that email already exists",
        error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
    )


class UserService:
    """CRUD for staff accounts."""

    async def _count_active_admins(
        self, conn: Any, tenant_id: Optional[str], exclude_user_id: Optional[str] = None
    ) -> int:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT count(*) AS total
                FROM users
                WHERE role = %s AND status = %s AND tenant_id = %s
                  AND id <> COALESCE(%s::uuid, '00000000-0000-0000-0000-000000000000'::uuid)
                """,
                (
                    UserRole.ADMIN.value,
                    UserStatus.ACTIVE.value,
                    tenant_id,
                    exclude_user_id,
                ),
            )
            row = await cur.fetchone()
        return int(row["total"]) if row else 0

    async def list_users(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        search: Optional[str] = None,
        role: Optional[UserRole] = None,
        status: Optional[UserStatus] = None,
        scope_tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a page of the staff roster.

        ``scope_tenant_id`` pins the query to one tenant (tenant admins and
        managers); ``None`` is the unscoped platform view for the superadmin,
        which also keeps the superadmin row out of tenant-scoped results
        because that row has no tenant.
        """
        where: list[str] = []
        values: list[Any] = []

        if scope_tenant_id is not None:
            where.append("tenant_id = %s")
            values.append(scope_tenant_id)
        if search:
            where.append("(email ILIKE %s OR name ILIKE %s)")
            pattern = f"%{search.strip()}%"
            values.extend([pattern, pattern])
        if role is not None:
            where.append("role = %s")
            values.append(role.value)
        if status is not None:
            where.append("status = %s")
            values.append(status.value)

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""

        async def _query() -> tuple[int, list[Dict[str, Any]]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(f"SELECT count(*) AS total FROM users {where_sql}", tuple(values))
                    total_row = await cur.fetchone()
                    total = int(total_row["total"]) if total_row else 0

                    await cur.execute(
                        f"""
                        SELECT {USER_PUBLIC_COLUMNS}
                        FROM users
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
            "items": [serialize_user(row) for row in rows],
            "meta": {
                "page": page,
                "page_size": page_size,
                "total_items": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1,
            },
        }

    async def create_user(
        self,
        *,
        email: str,
        password: str,
        name: Optional[str],
        role: UserRole,
        tenant_id: Optional[str] = None,
        scope_tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a staff account with an administrator-chosen password."""
        email_validation = DataValidator.validate_email_address(email)
        if not email_validation.is_valid:
            raise ValidationException(
                f"Invalid email: {', '.join(email_validation.errors)}",
                error_code=ErrorCode.VALIDATION_ERROR,
            )
        strength = DataValidator.validate_password_strength(password)
        if not strength.is_valid:
            raise ValidationException(
                f"Weak password: {', '.join(strength.errors)}",
                error_code=ErrorCode.VALIDATION_ERROR,
            )
        if scope_tenant_id is not None:
            if role is UserRole.SUPERADMIN:
                raise AuthorizationException(
                    "Only the platform superadmin can create a superadmin account",
                    error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
                )
            if tenant_id is not None and str(tenant_id) != scope_tenant_id:
                raise AuthorizationException(
                    "You can only create accounts for your own tenant",
                    error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
                )
            tenant_id = scope_tenant_id
        _validate_role_tenant(role, tenant_id)

        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"""
                        INSERT INTO users (tenant_id, email, password_hash, name, role, status)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING {USER_PUBLIC_COLUMNS}
                        """,
                        (
                            tenant_id,
                            email.strip().lower(),
                            SecurityUtils.hash_password(password),
                            name.strip() if name else None,
                            role.value,
                            UserStatus.ACTIVE.value,
                        ),
                    )
                    row = await cur.fetchone()
                    tenant_name: Optional[str] = None
                    if tenant_id is not None:
                        await cur.execute(
                            "SELECT name FROM tenants WHERE id = %s", (tenant_id,)
                        )
                        tenant_row = await cur.fetchone()
                        tenant_name = tenant_row["name"] if tenant_row else None
                await conn.commit()
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)
        except psycopg_errors.ForeignKeyViolation:
            raise BusinessLogicException(
                "Tenant not found",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )

        logger.info(
            "User created: email=%s role=%s tenant_id=%s",
            row["email"],
            row["role"],
            tenant_id,
        )
        # Best-effort: a Mailtrap outage must never fail account creation.
        await issue_and_send_verification(
            user_id=str(row["id"]),
            email=row["email"],
            name=row["name"],
            tenant_name=tenant_name,
            is_admin=role is UserRole.ADMIN,
        )
        return serialize_user(row)

    async def update_user(
        self,
        user_id: str,
        *,
        name: Optional[str] = None,
        email: Optional[str] = None,
        role: Optional[UserRole] = None,
        status: Optional[UserStatus] = None,
        tenant_id: Optional[str] = None,
        scope_tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Edit an account's profile, role, tenant or status."""
        fields: list[str] = []
        values: list[Any] = []

        if name is not None:
            if not name.strip():
                raise ValidationException("Name cannot be empty")
            fields.append("name = %s")
            values.append(name.strip())

        if email is not None:
            email_validation = DataValidator.validate_email_address(email)
            if not email_validation.is_valid:
                raise ValidationException(
                    f"Invalid email: {', '.join(email_validation.errors)}",
                    error_code=ErrorCode.VALIDATION_ERROR,
                )
            fields.append("email = %s")
            values.append(email.strip().lower())

        if role is None and status is None and tenant_id is None and not fields:
            return await self.get_user(user_id, scope_tenant_id=scope_tenant_id)

        email_changed = False
        tenant_name: Optional[str] = None
        try:
            async with get_db_connection() as conn:
                select_sql = f"SELECT {USER_PUBLIC_COLUMNS} FROM users WHERE id = %s"
                select_params: tuple[Any, ...] = (user_id,)
                if scope_tenant_id is not None:
                    select_sql += " AND tenant_id = %s"
                    select_params += (scope_tenant_id,)
                async with conn.cursor() as cur:
                    await cur.execute(select_sql, select_params)
                    current = await cur.fetchone()
                if not current:
                    raise BusinessLogicException(
                        "User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                    )

                current_role = UserRole(str(current["role"]))
                current_status = str(current["status"])
                current_tenant = (
                    str(current["tenant_id"]) if current["tenant_id"] is not None else None
                )

                email_changed = (
                    email is not None and email.strip().lower() != str(current["email"])
                )
                if email_changed:
                    # A new address must prove ownership again; pending tokens
                    # for the old address are wiped after commit.
                    fields.append("email_verified = false")
                    fields.append("email_verified_at = NULL")

                if scope_tenant_id is not None:
                    if role is UserRole.SUPERADMIN:
                        raise AuthorizationException(
                            "Only the platform superadmin can grant the superadmin role",
                            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
                        )
                    if tenant_id is not None and str(tenant_id) != scope_tenant_id:
                        raise AuthorizationException(
                            "You cannot move accounts to another tenant",
                            error_code=ErrorCode.INSUFFICIENT_PERMISSIONS,
                        )

                final_role = role if role is not None else current_role
                if final_role is UserRole.SUPERADMIN:
                    # Promoting to superadmin clears tenant membership; ignoring
                    # a tenant supplied alongside the role keeps the CHECK valid.
                    final_tenant = None
                else:
                    final_tenant = tenant_id if tenant_id is not None else current_tenant
                _validate_role_tenant(final_role, final_tenant)

                if current_role is UserRole.SUPERADMIN:
                    if final_role is not UserRole.SUPERADMIN:
                        raise BusinessLogicException(
                            _SUPERADMIN_DEMOTE_MESSAGE,
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )
                    if status is not None and status is not UserStatus.ACTIVE:
                        raise BusinessLogicException(
                            _SUPERADMIN_DEMOTE_MESSAGE,
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )

                leaving_admin = current_role is UserRole.ADMIN and (
                    final_role is not UserRole.ADMIN or final_tenant != current_tenant
                )
                deactivating = (
                    current_status == UserStatus.ACTIVE.value
                    and status is not None
                    and status is not UserStatus.ACTIVE
                )
                if leaving_admin or deactivating:
                    if (
                        await self._count_active_admins(
                            conn, current_tenant, exclude_user_id=user_id
                        )
                        == 0
                    ):
                        raise BusinessLogicException(
                            _LAST_ADMIN_MESSAGE,
                            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                        )

                if role is not None:
                    fields.append("role = %s")
                    values.append(role.value)
                if final_tenant != current_tenant:
                    fields.append("tenant_id = %s")
                    values.append(final_tenant)
                if status is not None:
                    fields.append("status = %s")
                    values.append(status.value)

                if not fields:
                    return serialize_user(current)

                async with conn.cursor() as cur:
                    await cur.execute(
                        f"UPDATE users SET {', '.join(fields)} WHERE id = %s RETURNING {USER_PUBLIC_COLUMNS}",
                        tuple(values) + (user_id,),
                    )
                    row = await cur.fetchone()
                    if email_changed and final_tenant is not None:
                        await cur.execute(
                            "SELECT name FROM tenants WHERE id = %s", (final_tenant,)
                        )
                        tenant_row = await cur.fetchone()
                        tenant_name = tenant_row["name"] if tenant_row else None
                await conn.commit()
        except psycopg_errors.UniqueViolation as exc:
            _raise_unique_violation(exc)
        except psycopg_errors.ForeignKeyViolation:
            raise BusinessLogicException(
                "Tenant not found",
                error_code=ErrorCode.RESOURCE_NOT_FOUND,
            )
        except psycopg_errors.CheckViolation:
            raise ValidationException("Role and tenant assignment are inconsistent")

        if not row:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)

        logger.info("User updated: id=%s", user_id)
        if email_changed:
            await invalidate_tokens(user_id)
            await issue_and_send_verification(
                user_id=str(row["id"]),
                email=row["email"],
                name=row["name"],
                tenant_name=tenant_name,
                is_admin=str(row["role"]) == UserRole.ADMIN.value,
            )
        return serialize_user(row)

    async def set_password(
        self,
        user_id: str,
        new_password: str,
        *,
        scope_tenant_id: Optional[str] = None,
    ) -> None:
        """Administrator override of a user's password."""
        strength = DataValidator.validate_password_strength(new_password)
        if not strength.is_valid:
            raise ValidationException(
                f"Weak password: {', '.join(strength.errors)}",
                error_code=ErrorCode.VALIDATION_ERROR,
            )

        async def _update() -> int:
            sql = "UPDATE users SET password_hash = %s WHERE id = %s"
            params: tuple[Any, ...] = (SecurityUtils.hash_password(new_password), user_id)
            if scope_tenant_id is not None:
                sql += " AND tenant_id = %s"
                params += (scope_tenant_id,)
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(sql, params)
                    count = cur.rowcount
                await conn.commit()
            return count

        updated = await with_connection_retry(_update)

        if not updated:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)

        logger.info("Password set by administrator: id=%s", user_id)

    async def deactivate_user(
        self,
        user_id: str,
        *,
        actor_id: str,
        scope_tenant_id: Optional[str] = None,
    ) -> None:
        """Deactivate an account instead of deleting it (audit rows survive)."""
        if user_id == actor_id:
            raise BusinessLogicException(
                "You cannot deactivate your own account",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
            )

        async with get_db_connection() as conn:
            select_sql = "SELECT role, tenant_id FROM users WHERE id = %s"
            select_params: tuple[Any, ...] = (user_id,)
            if scope_tenant_id is not None:
                select_sql += " AND tenant_id = %s"
                select_params += (scope_tenant_id,)
            async with conn.cursor() as cur:
                await cur.execute(select_sql, select_params)
                target = await cur.fetchone()
            if not target:
                raise BusinessLogicException(
                    "User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                )

            target_role = UserRole(str(target["role"]))
            if target_role is UserRole.SUPERADMIN:
                raise BusinessLogicException(
                    _SUPERADMIN_DEMOTE_MESSAGE,
                    error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                )
            if target_role is UserRole.ADMIN:
                tenant_id = (
                    str(target["tenant_id"]) if target["tenant_id"] is not None else None
                )
                if (
                    await self._count_active_admins(
                        conn, tenant_id, exclude_user_id=user_id
                    )
                    == 0
                ):
                    raise BusinessLogicException(
                        _LAST_ADMIN_MESSAGE,
                        error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                    )

            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE users SET status = %s WHERE id = %s",
                    (UserStatus.INACTIVE.value, user_id),
                )
                updated = cur.rowcount
            await conn.commit()

        if not updated:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)

        logger.info("User deactivated: id=%s", user_id)

    async def get_user(
        self, user_id: str, *, scope_tenant_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Return one account, scoped to the actor's tenant when provided."""

        async def _query() -> Optional[Dict[str, Any]]:
            sql = f"SELECT {USER_PUBLIC_COLUMNS} FROM users WHERE id = %s"
            params: tuple[Any, ...] = (user_id,)
            if scope_tenant_id is not None:
                sql += " AND tenant_id = %s"
                params += (scope_tenant_id,)
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(sql, params)
                    return await cur.fetchone()

        row = await with_connection_retry(_query)

        if not row:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)
        return serialize_user(row)


_user_service: Optional[UserService] = None


def get_user_service() -> UserService:
    """Return the process-wide user service."""
    global _user_service
    if _user_service is None:
        _user_service = UserService()
    return _user_service
