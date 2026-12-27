"""Tenant access gate shared by login, token refresh and every guarded route.

A staff account is only usable while its tenant is active AND its subscription
has not expired. The check lives here so the three enforcement points can never
drift on the rule or the wording. The platform owner (``superadmin``) has no
tenant and is exempt — callers skip the gate when ``tenant_id`` is NULL.

``subscription_expires_at`` NULL means "no expiry configured" (open-ended),
matching the tenants schema where the column is nullable.
"""

from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Tuple

from backend.libs.common.exceptions import (
    AuthenticationException,
    ErrorCode,
)

SUBSCRIPTION_EXPIRED_MESSAGE = (
    "Your subscription has expired. Please contact your administrator to renew it."
)
TENANT_INACTIVE_MESSAGE = (
    "Your organization's account is inactive. Please contact your administrator."
)


def tenant_access_error(
    tenant_row: Optional[Mapping[str, Any]],
) -> Optional[Tuple[str, ErrorCode]]:
    """Return ``(message, error_code)`` when the tenant blocks access, else None.

    Pure inspection — never raises — so callers inside a database transaction
    can decide whether to commit (e.g. stamping ``last_login``) before raising.
    A missing tenant row blocks access: the FK should make that impossible, but
    failing closed is the safe direction for an access gate.
    """
    if tenant_row is None:
        return TENANT_INACTIVE_MESSAGE, ErrorCode.TENANT_INACTIVE

    if str(tenant_row["status"]) != "active":
        return TENANT_INACTIVE_MESSAGE, ErrorCode.TENANT_INACTIVE

    expires_at = tenant_row["subscription_expires_at"]
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            return SUBSCRIPTION_EXPIRED_MESSAGE, ErrorCode.SUBSCRIPTION_EXPIRED

    return None


def ensure_tenant_access(tenant_row: Optional[Mapping[str, Any]]) -> None:
    """Raise the typed 401 when the tenant blocks access; pass through otherwise."""
    error = tenant_access_error(tenant_row)
    if error is not None:
        message, error_code = error
        raise AuthenticationException(message, error_code=error_code)