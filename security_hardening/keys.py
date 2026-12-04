"""Key loading helpers for memory encryption and audit HMAC keys."""

import base64
import os

MEMORY_KEY_ENV = "MEMORY_ENCRYPTION_KEY"
AUDIT_KEY_ENV = "AUDIT_HMAC_KEY"
KEY_SIZE_BYTES = 32


def _load_key(env_var: str) -> bytes:
    raw = os.environ.get(env_var)
    if not raw:
        raise ValueError(f"{env_var} environment variable not set")

    try:
        key = base64.b64decode(raw, validate=True)
    except Exception as exc:  # noqa: BLE001 - normalize all decode failures
        raise ValueError(f"Invalid {env_var}: {exc}") from exc

    if len(key) != KEY_SIZE_BYTES:
        raise ValueError(f"{env_var} must be 32 bytes (256 bits)")
    return key


def load_memory_key() -> bytes:
    """Load the AES-256 key for memory encryption (base64-encoded 32 bytes)."""
    return _load_key(MEMORY_KEY_ENV)


def load_audit_key() -> bytes:
    """Load the HMAC-SHA256 key for the audit chain (base64-encoded 32 bytes)."""
    return _load_key(AUDIT_KEY_ENV)
