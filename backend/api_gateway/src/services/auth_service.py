"""Authentication service for the multi-tenant CRM API.

Multi-tenant (one platform owner, tenant-scoped staff), no public signup:

* an administrator creates accounts and sets the first password
  (see ``services/users``); new accounts receive a verification email;
* staff sign in here and may change their own password;
* changing the profile email resets verification and sends a new link;
* deactivated accounts cannot authenticate.

Transaction boundaries live in this service — every write commits before the
method returns.
"""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from psycopg import errors as psycopg_errors

from backend.libs.auth.email_verification import (
    invalidate_tokens,
    issue_and_send_verification,
)
from backend.libs.auth.jwt_handler import create_token_pair, decode_token
from backend.libs.auth.tenant_access import ensure_tenant_access, tenant_access_error
from backend.libs.common.exceptions import (
    AuthenticationException,
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.common.utils import DataValidator, SecurityUtils
from backend.libs.contracts.models.user import (
    USER_PUBLIC_COLUMNS,
    UserStatus,
    serialize_user,
)
from backend.libs.db.connection import get_db_connection, with_connection_retry
from backend.libs.security.account_lockout import get_account_lockout_manager

logger = get_logger(__name__)


def _minutes_until(moment: datetime) -> int:
    """Whole minutes left until ``moment``; naive values are read as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(1, int((moment - datetime.now(timezone.utc)).total_seconds() / 60))


class AuthService:
    """Sign-in, token refresh and self-service password change."""

    async def _load_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {USER_PUBLIC_COLUMNS}, token_version FROM users WHERE id = %s",
                        (user_id,),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def _load_tenant(self, tenant_id: Any) -> Optional[Dict[str, Any]]:
        """Read the columns the subscription gate needs; None for superadmin."""
        if tenant_id is None:
            return None

        async def _query() -> Optional[Dict[str, Any]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT status, subscription_expires_at FROM tenants WHERE id = %s",
                        (tenant_id,),
                    )
                    return await cur.fetchone()

        return await with_connection_retry(_query)

    async def login_user(self, email: str, password: str) -> Dict[str, Any]:
        """Authenticate a staff user; return tokens plus the public profile."""
        email_validation = DataValidator.validate_email_address(email)
        if not email_validation.is_valid:
            raise ValidationException(
                f"Invalid email: {', '.join(email_validation.errors)}",
                error_code=ErrorCode.VALIDATION_ERROR,
            )
        email = email.strip().lower()

        lockout = get_account_lockout_manager()
        is_locked, lockout_until = await lockout.check_lockout(email)
        if is_locked and lockout_until is not None:
            logger.warning("Login blocked: locked account email=%s", email)
            raise AuthenticationException(
                "Account is temporarily locked after repeated failed attempts. "
                f"Try again in {_minutes_until(lockout_until)} minutes."
            )

        # One connection: read the credential row, then stamp ``last_login`` only
        # when the password, status and tenant subscription all check out. The
        # rejection is raised after the block so a wrong password never travels
        # through the pool's exception path, where it would be logged as a
        # database failure. Wrapped in a connection retry because Supabase's
        # pooler can close an idle socket right as the first query runs.
        async def _attempt_login() -> tuple[bool, Optional[Dict[str, Any]], Optional[tuple]]:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"SELECT {USER_PUBLIC_COLUMNS}, password_hash, token_version FROM users WHERE email = %s",
                        (email,),
                    )
                    row = await cur.fetchone()
                    password_ok = bool(row) and SecurityUtils.verify_password(
                        password, row["password_hash"]
                    )
                    authenticated_row: Optional[Dict[str, Any]] = None
                    access_error: Optional[tuple] = None
                    if password_ok and str(row["status"]) == UserStatus.ACTIVE.value:
                        if row["tenant_id"] is not None:
                            await cur.execute(
                                "SELECT status, subscription_expires_at FROM tenants WHERE id = %s",
                                (row["tenant_id"],),
                            )
                            access_error = tenant_access_error(await cur.fetchone())
                        if access_error is None:
                            await cur.execute(
                                f"UPDATE users SET last_login = %s WHERE id = %s "
                                f"RETURNING {USER_PUBLIC_COLUMNS}, token_version",
                                (datetime.now(timezone.utc), row["id"]),
                            )
                            authenticated_row = await cur.fetchone()
                if authenticated_row is not None:
                    await conn.commit()
            return password_ok, authenticated_row, access_error

        password_ok, authenticated_row, access_error = await with_connection_retry(_attempt_login)

        if not password_ok:
            await lockout.record_failed_attempt(email)
            raise AuthenticationException("Invalid email or password")

        if access_error is not None:
            message, error_code = access_error
            logger.info("Login blocked by tenant gate: email=%s code=%s", email, error_code)
            raise AuthenticationException(message, error_code=error_code)

        if authenticated_row is None:
            raise AuthenticationException("Account is deactivated. Contact an administrator.")

        await lockout.record_successful_attempt(email)

        tokens = create_token_pair(
            {
                "user_id": str(authenticated_row["id"]),
                "email": authenticated_row["email"],
                "role": str(authenticated_row["role"]),
                "tenant_id": (
                    str(authenticated_row["tenant_id"])
                    if authenticated_row["tenant_id"] is not None
                    else None
                ),
                "token_version": authenticated_row["token_version"],
            }
        )
        logger.info(
            "Login succeeded: user=%s role=%s",
            authenticated_row["id"],
            authenticated_row["role"],
        )
        return {"tokens": tokens, "user": serialize_user(authenticated_row)}

    async def refresh_tokens(self, refresh_token: str) -> Dict[str, Any]:
        """Issue a new token pair from a refresh token still backed by an active account."""
        payload = decode_token(refresh_token)
        if payload.get("type") != "refresh":
            raise AuthenticationException("Only refresh tokens can be exchanged")

        user_id = str(payload.get("user_id") or "").strip()
        if not user_id:
            raise AuthenticationException("Token is missing the user id")

        row = await self._load_user(user_id)
        if not row:
            raise AuthenticationException("Account no longer exists")
        if str(row["status"]) != UserStatus.ACTIVE.value:
            raise AuthenticationException("Account is deactivated")
        if int(payload.get("ver") or 0) != int(row["token_version"]):
            raise AuthenticationException("Session is no longer valid. Please sign in again.")

        # An expired subscription must also stop the silent cookie restore, or
        # an open tab would keep minting fresh access tokens forever.
        ensure_tenant_access(await self._load_tenant(row["tenant_id"]))

        tokens = create_token_pair(
            {
                "user_id": str(row["id"]),
                "email": row["email"],
                "role": str(row["role"]),
                "tenant_id": (
                    str(row["tenant_id"]) if row["tenant_id"] is not None else None
                ),
                "token_version": row["token_version"],
            }
        )
        # The profile rides along so the browser can restore a session from the
        # refresh cookie alone, without an extra ``GET /auth/me`` hop.
        return {"tokens": tokens, "user": serialize_user(row)}

    async def logout_user(self, user_id: str) -> None:
        """Revoke every issued token pair by bumping the revocation counter.

        Clearing the cookie alone would leave a copied refresh token usable
        until its natural expiry; the bump kills it on the next request.
        """
        async def _bump() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "UPDATE users SET token_version = token_version + 1 WHERE id = %s",
                        (user_id,),
                    )
                await conn.commit()

        await with_connection_retry(_bump)

    async def get_user(self, user_id: str) -> Dict[str, Any]:
        """Return the public profile of one account."""
        row = await self._load_user(user_id)
        if not row:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)
        return serialize_user(row)

    async def update_profile(
        self,
        user_id: str,
        *,
        name: Optional[str] = None,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update the caller's own name/email."""
        fields: list[str] = []
        values: list[Any] = []

        if name is not None:
            name = name.strip()
            if not name:
                raise ValidationException("Name cannot be empty")
            fields.append("name = %s")
            values.append(name)

        if email is not None:
            email_validation = DataValidator.validate_email_address(email)
            if not email_validation.is_valid:
                raise ValidationException(
                    f"Invalid email: {', '.join(email_validation.errors)}",
                    error_code=ErrorCode.VALIDATION_ERROR,
                )
            fields.append("email = %s")
            values.append(email.strip().lower())

        if not fields:
            return await self.get_user(user_id)

        email_changed = False
        tenant_name: Optional[str] = None
        if email is not None:
            current = await self._load_user(user_id)
            if not current:
                raise BusinessLogicException(
                    "User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND
                )
            email_changed = email.strip().lower() != str(current["email"])
            if email_changed:
                # The new address must prove ownership again.
                fields.append("email_verified = false")
                fields.append("email_verified_at = NULL")

        values.append(user_id)
        try:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        f"UPDATE users SET {', '.join(fields)} WHERE id = %s RETURNING {USER_PUBLIC_COLUMNS}",
                        tuple(values),
                    )
                    row = await cur.fetchone()
                    if email_changed and row and row["tenant_id"] is not None:
                        await cur.execute(
                            "SELECT name FROM tenants WHERE id = %s",
                            (row["tenant_id"],),
                        )
                        tenant_row = await cur.fetchone()
                        tenant_name = tenant_row["name"] if tenant_row else None
                await conn.commit()
        except psycopg_errors.UniqueViolation:
            raise BusinessLogicException(
                "That email address is already in use",
                error_code=ErrorCode.RESOURCE_ALREADY_EXISTS,
            )

        if not row:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)

        logger.info("Profile updated: user=%s", user_id)
        if email_changed:
            await invalidate_tokens(user_id)
            await issue_and_send_verification(
                user_id=str(row["id"]),
                email=row["email"],
                name=row["name"],
                tenant_name=tenant_name,
                is_admin=str(row["role"]) == "admin",
            )
        return serialize_user(row)

    async def change_password(
        self, user_id: str, current_password: str, new_password: str
    ) -> None:
        """Change the caller's own password after re-checking the current one."""
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT email, password_hash FROM users WHERE id = %s",
                    (user_id,),
                )
                row = await cur.fetchone()

        if not row:
            raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)
        if not SecurityUtils.verify_password(current_password, row["password_hash"]):
            raise AuthenticationException("Current password is incorrect")
        if current_password == new_password:
            raise ValidationException("The new password must differ from the current one")

        strength = DataValidator.validate_password_strength(new_password)
        if not strength.is_valid:
            raise ValidationException(
                f"Weak password: {', '.join(strength.errors)}",
                error_code=ErrorCode.VALIDATION_ERROR,
            )

        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE users SET password_hash = %s, "
                    "token_version = token_version + 1 WHERE id = %s",
                    (SecurityUtils.hash_password(new_password), user_id),
                )
            await conn.commit()

        # A successful password change clears any failed-login counter.
        await get_account_lockout_manager().record_successful_attempt(str(row["email"]))
        logger.info("Password changed: user=%s", user_id)


_auth_service: Optional[AuthService] = None


def get_auth_service() -> AuthService:
    """Return the process-wide auth service."""
    global _auth_service
    if _auth_service is None:
        _auth_service = AuthService()
    return _auth_service
