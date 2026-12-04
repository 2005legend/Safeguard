import base64

import pytest

from security_hardening.keys import load_audit_key, load_memory_key


def test_valid_keys_are_loaded():
    assert len(load_memory_key()) == 32
    assert len(load_audit_key()) == 32


@pytest.mark.parametrize(
    "env_var, loader",
    [
        ("MEMORY_ENCRYPTION_KEY", load_memory_key),
        ("AUDIT_HMAC_KEY", load_audit_key),
    ],
)
def test_missing_key_raises(env_var, loader, monkeypatch):
    monkeypatch.delenv(env_var, raising=False)

    with pytest.raises(ValueError, match="environment variable not set"):
        loader()


@pytest.mark.parametrize(
    "env_var, loader",
    [
        ("MEMORY_ENCRYPTION_KEY", load_memory_key),
        ("AUDIT_HMAC_KEY", load_audit_key),
    ],
)
def test_malformed_key_raises(env_var, loader, monkeypatch):
    monkeypatch.setenv(env_var, "not-base64!!!")

    with pytest.raises(ValueError, match=f"Invalid {env_var}"):
        loader()


@pytest.mark.parametrize(
    "env_var, loader",
    [
        ("MEMORY_ENCRYPTION_KEY", load_memory_key),
        ("AUDIT_HMAC_KEY", load_audit_key),
    ],
)
def test_wrong_length_key_raises(env_var, loader, monkeypatch):
    monkeypatch.setenv(env_var, base64.b64encode(b"too-short").decode("ascii"))

    with pytest.raises(ValueError, match="32 bytes"):
        loader()
