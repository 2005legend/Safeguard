"""Canonical data models for Safeguard (DESIGN.md Section 8)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Any, Dict, Generic, List, Optional, TypeVar

from security_hardening.shared import Origin as SecurityOrigin
from security_hardening.shared import TaintLabel as SecurityTaintLabel

T = TypeVar("T")


class TaintLabel(IntEnum):
    """Canonical taint ordering (DESIGN.md Section 8).

    Composition follows ``max(labels)`` (Property P1).
    """

    SYSTEM = 0
    TOOL_CLEAN = 1
    USER_TEXT = 2
    USER_VOICE = 3
    TOOL_TAINTED = 4


def compose_taint(*labels: TaintLabel) -> TaintLabel:
    """Compose multiple taint labels using the monotone max rule (Property P1)."""
    if not labels:
        return TaintLabel.SYSTEM
    return TaintLabel(max(int(label) for label in labels))


def to_security_taint(label: TaintLabel) -> SecurityTaintLabel:
    """Adapt canonical ``TaintLabel`` to ``security_hardening.shared.TaintLabel``."""
    if label == TaintLabel.TOOL_TAINTED:
        return SecurityTaintLabel.TOOL_TAINTED
    return SecurityTaintLabel.USER_TEXT


def to_origin(label: TaintLabel) -> SecurityOrigin:
    """Adapt canonical ``TaintLabel`` to ``security_hardening.shared.Origin``."""
    mapping = {
        TaintLabel.SYSTEM: SecurityOrigin.SYSTEM,
        TaintLabel.TOOL_CLEAN: SecurityOrigin.SYSTEM,
        TaintLabel.USER_TEXT: SecurityOrigin.USER_TEXT,
        TaintLabel.USER_VOICE: SecurityOrigin.USER_VOICE,
        TaintLabel.TOOL_TAINTED: SecurityOrigin.TOOL_DERIVED,
    }
    return mapping.get(label, SecurityOrigin.TOOL_DERIVED)


@dataclass(frozen=True)
class TaintedValue(Generic[T]):
    """Immutable value paired with its provenance taint and trace."""

    value: T
    taint: TaintLabel
    provenance: List[str] = field(default_factory=list)


class AuthorizationDecision(str, Enum):
    """Six canonical policy matrix decisions (DESIGN.md Section 6)."""

    AUTO = "auto"
    NOTIFY = "notify"
    CONFIRM = "confirm"
    AUTHORIZE = "authorize"
    GUIDE = "guide"
    BLOCK = "block"


DECISION_RESTRICTIVENESS: Dict[AuthorizationDecision, int] = {
    AuthorizationDecision.AUTO: 0,
    AuthorizationDecision.NOTIFY: 1,
    AuthorizationDecision.CONFIRM: 2,
    AuthorizationDecision.AUTHORIZE: 3,
    AuthorizationDecision.GUIDE: 4,
    AuthorizationDecision.BLOCK: 5,
}


@dataclass
class TranscriptionRecord:
    """Canonical voice/text input record (DESIGN.md Section 8)."""

    text: str
    taint: TaintLabel
    confidence: Optional[float]
    language_code: str
    source_verified: bool
    session_id: str
    request_id: str
    timestamp_iso: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    codemix_text: Optional[str] = None
    english_translation: Optional[str] = None
    backend: str = "text"


@dataclass
class TaintTriggerLabel:
    """Metadata attached when trigger tokens are matched in text."""

    origin: str
    timestamp: float
    session_id: str
    trigger_tokens: List[str] = field(default_factory=list)


@dataclass
class PendingConfirmation:
    """Stored confirmation/authorization request with immutable args snapshot."""

    token: str
    tool_name: str
    stored_args: Dict[str, Any]
    created_at: float
    expires_at: float
    session_id: str
    action_id: str
    decision_type: str = "confirm"  # "confirm" | "authorize"
    readback_summary: Optional[str] = None
    expected_phrase: Optional[str] = None


@dataclass
class VerificationResult:
    """Outcome of confirmation or authorization token verification."""

    valid: bool
    tool_name: Optional[str] = None
    stored_args: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    action_id: Optional[str] = None
    expired: bool = False
    decision_type: str = "confirm"


@dataclass
class ToolResult:
    """Result from tool execution with Q-LLM quarantine status."""

    tool_name: str
    content: str
    success: bool = True
    taint_label: Optional[TaintLabel] = None
    taint_meta: Optional[TaintTriggerLabel] = None
    qllm_verdict: Optional[str] = None  # "cleared" | "unsafe"
    sanitized_content: Optional[str] = None
    raw_data: Optional[Any] = None


@dataclass
class AdaptationSignal:
    """Deterministic Zone A behavioral signal for persona adaptation."""

    signal_type: str
    turn_id: str
    weight: float = 1.0
    observed_value: Optional[str] = None


@dataclass
class PersonaProfile:
    """User persona configuration & live adaptation state (DESIGN.md Section 8)."""

    level: str = "balanced"  # "novice" | "balanced" | "expert"
    friction_multiplier: float = 1.0  # 1.5 / 1.0 / 0.75
    speech_rate: str = "normal"  # "slow" | "normal" | "fast"
    max_sentences: int = 8
    jargon: str = "define_first"  # "forbidden" | "define_first" | "ok"
    comprehension_checks: bool = False
    accessibility_mode: bool = False
    version: int = 1
    confidence_per_field: Dict[str, float] = field(default_factory=dict)
    consecutive_signal_count: Dict[str, int] = field(
        default_factory=lambda: {"novice": 0, "expert": 0}
    )
    last_level_change: float = 0.0
    steps: str = "grouped"  # "one_at_a_time" | "grouped" | "batched"
    # Dynamic user intelligence profile (Gap 1): optional onboarding context.
    background: str = "unknown"  # "student" | "non_technical" | "developer" | ...
    domain: str = "general"  # e.g. "finance", "healthcare", "education"
    preferred_language: str = "en-US"
    topic_familiarity: Dict[str, float] = field(default_factory=dict)
    # Continuous feedback loop (Gap 10).
    feedback_counts: Dict[str, int] = field(default_factory=dict)
    last_feedback: Optional[str] = None
    response_strategy: str = "direct"  # "direct" | "confirm_first" | "step_by_step"


@dataclass
class SessionContext:
    """Per-session context and memory snapshot."""

    session_id: str
    context_data: Dict[str, Any] = field(default_factory=dict)
    memory_values: Dict[str, Any] = field(default_factory=dict)
    context_taint: Dict[str, TaintLabel] = field(default_factory=dict)
    created_at: float = 0.0
    last_accessed: float = 0.0
