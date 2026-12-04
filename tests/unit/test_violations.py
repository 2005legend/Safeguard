import logging

import pytest

from security_hardening.violations import (
    SecurityErrorHandler,
    SecurityViolation,
    SecurityViolationType,
    USER_MESSAGES,
)


@pytest.mark.parametrize("violation_type", list(SecurityViolationType))
def test_returns_safe_message_and_logs_details(violation_type, caplog):
    handler = SecurityErrorHandler()
    violation = SecurityViolation(
        violation_type=violation_type,
        session_id="sess-123",
        details="internal implementation detail",
        timestamp="2024-01-01T00:00:00+00:00",
    )

    with caplog.at_level(logging.WARNING, logger="security"):
        message = handler.handle_violation(violation)

    assert message == USER_MESSAGES[violation_type]
    assert "internal implementation detail" not in message
    assert "internal implementation detail" in caplog.text
    assert violation_type.value in caplog.text
    assert "sess-123" in caplog.text


def test_messages_are_defined_for_every_violation_type():
    assert set(USER_MESSAGES) == set(SecurityViolationType)
