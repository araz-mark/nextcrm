"""Unit tests for the tenant access gate and the token revocation claim."""

from datetime import datetime, timedelta, timezone

import pytest

from backend.libs.auth.jwt_handler import create_token_pair, decode_token
from backend.libs.auth.tenant_access import (
    SUBSCRIPTION_EXPIRED_MESSAGE,
    TENANT_INACTIVE_MESSAGE,
    ensure_tenant_access,
    tenant_access_error,
)
from backend.libs.common.exceptions import AuthenticationException, ErrorCode


def _tenant(status="active", expires_at=None):
    return {"status": status, "subscription_expires_at": expires_at}


class TestTenantAccessError:
    def test_active_without_expiry_passes(self):
        assert tenant_access_error(_tenant()) is None

    def test_active_with_future_expiry_passes(self):
        future = datetime.now(timezone.utc) + timedelta(days=30)
        assert tenant_access_error(_tenant(expires_at=future)) is None

    def test_expired_subscription_blocks(self):
        past = datetime.now(timezone.utc) - timedelta(seconds=1)
        error = tenant_access_error(_tenant(expires_at=past))
        assert error == (SUBSCRIPTION_EXPIRED_MESSAGE, ErrorCode.SUBSCRIPTION_EXPIRED)

    def test_naive_expiry_is_read_as_utc(self):
        past = datetime.utcnow() - timedelta(hours=1)
        error = tenant_access_error(_tenant(expires_at=past))
        assert error is not None
        assert error[1] == ErrorCode.SUBSCRIPTION_EXPIRED

    def test_inactive_tenant_blocks(self):
        error = tenant_access_error(_tenant(status="inactive"))
        assert error == (TENANT_INACTIVE_MESSAGE, ErrorCode.TENANT_INACTIVE)

    def test_missing_tenant_row_fails_closed(self):
        error = tenant_access_error(None)
        assert error == (TENANT_INACTIVE_MESSAGE, ErrorCode.TENANT_INACTIVE)

    def test_inactive_wins_over_expiry(self):
        past = datetime.now(timezone.utc) - timedelta(days=1)
        error = tenant_access_error(_tenant(status="inactive", expires_at=past))
        assert error is not None
        assert error[1] == ErrorCode.TENANT_INACTIVE


class TestEnsureTenantAccess:
    def test_passes_for_active_tenant(self):
        ensure_tenant_access(_tenant())

    def test_raises_typed_exception_for_expired(self):
        past = datetime.now(timezone.utc) - timedelta(days=1)
        with pytest.raises(AuthenticationException) as excinfo:
            ensure_tenant_access(_tenant(expires_at=past))
        assert excinfo.value.error_code == ErrorCode.SUBSCRIPTION_EXPIRED
        assert excinfo.value.message == SUBSCRIPTION_EXPIRED_MESSAGE


class TestTokenVersionClaim:
    _USER = {
        "user_id": "11111111-1111-1111-1111-111111111111",
        "email": "staff@example.com",
        "role": "admin",
        "tenant_id": "22222222-2222-2222-2222-222222222222",
    }

    def test_pair_embeds_version_in_both_tokens(self):
        pair = create_token_pair({**self._USER, "token_version": 7})
        for key in ("access_token", "refresh_token"):
            payload = decode_token(pair[key])
            assert payload["ver"] == 7

    def test_missing_version_defaults_to_zero(self):
        pair = create_token_pair(dict(self._USER))
        assert decode_token(pair["access_token"])["ver"] == 0