"""Symmetric encryption for integration secrets stored in ``*_enc`` columns.

ElevenLabs API keys and webhook signing secrets are encrypted with Fernet
before they reach the database. The key comes from
``INTEGRATION_ENCRYPTION_KEY`` (a Fernet key or any passphrase); when it is not
set, a key is derived from ``AUTH_JWT_SECRET_KEY`` with a fixed domain prefix
so local development needs no extra configuration.

Plaintext values are never logged or returned by APIs — callers only expose
presence flags / masked hints.
"""

import base64
import binascii
import hashlib
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from backend.libs.common.config import get_config
from backend.libs.common.exceptions import ConfigurationException

_PREFIX = "enc:v1:"
_DERIVE_SALT = b"newcrm:integration-secrets:v1:"


def _derive_key(secret: str) -> bytes:
    """Derive a valid Fernet key from an arbitrary passphrase."""
    digest = hashlib.sha256(_DERIVE_SALT + secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _load_key() -> bytes:
    """Resolve the active Fernet key from configuration."""
    cfg = get_config()
    raw = (cfg.integrations.encryption_key or "").strip()
    if not raw:
        raw = (cfg.auth.jwt_secret_key or "").strip()
        if raw:
            return _derive_key(raw)
        raise ConfigurationException(
            "INTEGRATION_ENCRYPTION_KEY is not configured",
            config_key="INTEGRATION_ENCRYPTION_KEY",
        )

    # Accept a urlsafe-base64 32-byte Fernet key as-is; otherwise derive one.
    try:
        Fernet(raw.encode("ascii"))
        return raw.encode("ascii")
    except (ValueError, TypeError, binascii.Error):
        return _derive_key(raw)


def encrypt_secret(value: Optional[str]) -> Optional[str]:
    """Encrypt a secret for storage; blank/None values stay None."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    token = Fernet(_load_key()).encrypt(text.encode("utf-8")).decode("ascii")
    return f"{_PREFIX}{token}"


def decrypt_secret(value: Optional[str]) -> Optional[str]:
    """Decrypt a stored secret; raises ConfigurationException when unreadable."""
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if not text.startswith(_PREFIX):
        # Older rows written before encryption existed — returned as-is.
        return text
    token = text[len(_PREFIX):]
    try:
        return Fernet(_load_key()).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ConfigurationException(
            "Stored integration secret could not be decrypted; re-save it",
            config_key="INTEGRATION_ENCRYPTION_KEY",
        ) from exc


def mask_secret(value: Optional[str]) -> Optional[str]:
    """Return a display hint like ``••••abcd`` for a decrypted secret."""
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    tail = text[-4:] if len(text) >= 4 else text
    return f"••••{tail}"
