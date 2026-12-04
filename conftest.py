import base64

import pytest
from hypothesis import HealthCheck, settings

settings.register_profile(
    "security",
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
settings.load_profile("security")


@pytest.fixture(autouse=True)
def security_keys(monkeypatch):
    """Provide deterministic per-test keys via the environment."""
    monkeypatch.setenv(
        "MEMORY_ENCRYPTION_KEY", base64.b64encode(b"m" * 32).decode("ascii")
    )
    monkeypatch.setenv(
        "AUDIT_HMAC_KEY", base64.b64encode(b"a" * 32).decode("ascii")
    )
