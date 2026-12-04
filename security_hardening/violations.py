"""Central security-violation handling with safe user-facing messages."""

import logging
from dataclasses import dataclass
from enum import Enum


class SecurityViolationType(Enum):
    PROVENANCE_VIOLATION = "provenance_violation"
    AAD_MISMATCH = "aad_mismatch"
    SSRF_ATTEMPT = "ssrf_attempt"
    EGRESS_BLOCK = "egress_block"
    AUDIT_TAMPER = "audit_tamper"
    AUTONOMOUS_CHAIN = "autonomous_chain"


USER_MESSAGES = {
    SecurityViolationType.PROVENANCE_VIOLATION: (
        "Access denied. This action is not permitted."
    ),
    SecurityViolationType.AAD_MISMATCH: (
        "Data integrity check failed. Please try again."
    ),
    SecurityViolationType.SSRF_ATTEMPT: (
        "The requested URL is not accessible."
    ),
    SecurityViolationType.EGRESS_BLOCK: (
        "This message contains sensitive information and cannot be sent."
    ),
    SecurityViolationType.AUDIT_TAMPER: (
        "System integrity check failed. Please contact support."
    ),
    SecurityViolationType.AUTONOMOUS_CHAIN: (
        "This action requires explicit user authorization."
    ),
}


@dataclass(frozen=True)
class SecurityViolation:
    violation_type: SecurityViolationType
    session_id: str
    details: str
    timestamp: str


class SecurityErrorHandler:
    """Logs full violation details for operators, returns safe user text."""

    def __init__(self) -> None:
        self.logger = logging.getLogger("security")
        self.logger.setLevel(logging.WARNING)

    def handle_violation(self, violation: SecurityViolation) -> str:
        self.logger.warning(
            "Security violation: %s | Session: %s | Details: %s",
            violation.violation_type.value,
            violation.session_id,
            violation.details,
        )
        return USER_MESSAGES.get(
            violation.violation_type,
            "An error occurred. Please try again.",
        )
