"""Email verification for admin-created accounts.

Shared by the tenant service (first tenant admin), the user service (staff
accounts) and the auth routes (verify / resend). Lives in ``libs/auth`` so
domain services never import from the gateway.

Tokens are random URL-safe strings; only their SHA-256 hash is stored
(``email_verification_tokens``, migration 0014). A token is single-use and
expires after ``EMAIL_VERIFICATION_TOKEN_TTL_HOURS``. Issuing a new token
invalidates the previous unused ones, and changing an account's email wipes
its pending tokens so a stale link can never verify a different address.

Sending is best-effort: :func:`issue_and_send_verification` never raises, so
a Mailtrap outage cannot fail tenant/user creation.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from backend.libs.common.config import get_config
from backend.libs.common.email_service import send_email
from backend.libs.common.email_templates import render_verification_email
from backend.libs.common.exceptions import (
    BusinessLogicException,
    ErrorCode,
    ValidationException,
)
from backend.libs.common.logging import get_logger
from backend.libs.contracts.models.user import USER_PUBLIC_COLUMNS
from backend.libs.db.connection import get_db_connection, with_connection_retry

logger = get_logger(__name__)

# Minimum gap between two verification mails to the same account.
_RESEND_COOLDOWN_SECONDS = 60


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def invalidate_tokens(user_id: str) -> None:
    """Drop every unused token for the account (email change, re-issue)."""

    async def _delete() -> None:
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "DELETE FROM email_verification_tokens "
                    "WHERE user_id = %s AND used_at IS NULL",
                    (user_id,),
                )
            await conn.commit()

    await with_connection_retry(_delete)


async def issue_and_send_verification(
    *,
    user_id: str,
    email: str,
    name: Optional[str] = None,
    tenant_name: Optional[str] = None,
    is_admin: bool = False,
) -> bool:
    """Create a fresh token and email the branded verification link.

    Returns True only when Mailtrap accepted the message. Never raises —
    account creation must survive token/email failures.
    """
    try:
        config = get_config().email
        ttl_hours = config.verification_token_ttl_hours
        token = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)

        async def _issue() -> None:
            async with get_db_connection() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "DELETE FROM email_verification_tokens "
                        "WHERE user_id = %s AND used_at IS NULL",
                        (user_id,),
                    )
                    await cur.execute(
                        "INSERT INTO email_verification_tokens "
                        "(user_id, token_hash, expires_at) VALUES (%s, %s, %s)",
                        (user_id, _hash_token(token), expires_at),
                    )
                await conn.commit()

        await with_connection_retry(_issue)

        verify_url = f"{config.crm_base_url.rstrip('/')}/verify-email?token={token}"
        subject, html_body, text_body = render_verification_email(
            name=name,
            email=email,
            verify_url=verify_url,
            expires_hours=ttl_hours,
            tenant_name=tenant_name,
            is_admin=is_admin,
        )
        return await send_email(
            to_email=email,
            to_name=name,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )
    except Exception:
        logger.exception(
            "Verification email flow failed: user=%s email=%s", user_id, email
        )
        return False


async def verify_token(token: str) -> Dict[str, Any]:
    """Consume a verification token; returns the verified account's email.

    Raises a typed domain error for unknown, already-used or expired tokens.
    """
    token = (token or "").strip()
    if not token:
        raise ValidationException("Verification token is required")
    token_hash = _hash_token(token)

    async def _consume() -> Dict[str, Any]:
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT t.id, t.user_id, t.expires_at, t.used_at, u.email "
                    "FROM email_verification_tokens t "
                    "JOIN users u ON u.id = t.user_id "
                    "WHERE t.token_hash = %s",
                    (token_hash,),
                )
                row = await cur.fetchone()
                if not row:
                    raise ValidationException(
                        "This verification link is invalid. Request a new one from your profile."
                    )
                if row["used_at"] is not None:
                    raise BusinessLogicException(
                        "This verification link has already been used.",
                        error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                    )
                expires_at = row["expires_at"]
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at <= datetime.now(timezone.utc):
                    raise BusinessLogicException(
                        "This verification link has expired. Request a new one from your profile.",
                        error_code=ErrorCode.OPERATION_NOT_ALLOWED,
                    )

                now = datetime.now(timezone.utc)
                await cur.execute(
                    "UPDATE email_verification_tokens SET used_at = %s WHERE id = %s",
                    (now, row["id"]),
                )
                await cur.execute(
                    "UPDATE users SET email_verified = true, email_verified_at = %s "
                    "WHERE id = %s",
                    (now, row["user_id"]),
                )
            await conn.commit()
        return {"email": row["email"], "user_id": str(row["user_id"])}

    result = await with_connection_retry(_consume)
    logger.info("Email verified: user=%s", result["user_id"])
    return result


async def resend_verification(user_id: str) -> bool:
    """Re-send the verification mail to a signed-in, unverified account."""

    async def _load() -> Optional[Dict[str, Any]]:
        async with get_db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    f"SELECT {USER_PUBLIC_COLUMNS} FROM users WHERE id = %s",
                    (user_id,),
                )
                row = await cur.fetchone()
                if row is None:
                    return None
                await cur.execute(
                    "SELECT max(created_at) AS last_sent "
                    "FROM email_verification_tokens WHERE user_id = %s",
                    (user_id,),
                )
                token_row = await cur.fetchone()
                row["last_sent"] = token_row["last_sent"] if token_row else None
                if row["tenant_id"] is not None:
                    await cur.execute(
                        "SELECT name FROM tenants WHERE id = %s",
                        (row["tenant_id"],),
                    )
                    tenant_row = await cur.fetchone()
                    row["tenant_name"] = tenant_row["name"] if tenant_row else None
                else:
                    row["tenant_name"] = None
        return row

    row = await with_connection_retry(_load)
    if row is None:
        raise BusinessLogicException("User not found", error_code=ErrorCode.RESOURCE_NOT_FOUND)
    if bool(row["email_verified"]):
        raise BusinessLogicException(
            "Your email address is already verified.",
            error_code=ErrorCode.OPERATION_NOT_ALLOWED,
        )

    last_sent = row["last_sent"]
    if last_sent is not None:
        if last_sent.tzinfo is None:
            last_sent = last_sent.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - last_sent).total_seconds()
        if elapsed < _RESEND_COOLDOWN_SECONDS:
            raise BusinessLogicException(
                "A verification email was just sent. Check your inbox (and spam "
                "folder) or try again in a minute.",
                error_code=ErrorCode.OPERATION_NOT_ALLOWED,
            )

    return await issue_and_send_verification(
        user_id=str(row["id"]),
        email=row["email"],
        name=row["name"],
        tenant_name=row["tenant_name"],
        is_admin=str(row["role"]) == "admin",
    )