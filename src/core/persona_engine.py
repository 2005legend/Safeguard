"""Persona Adaptation Engine (DESIGN.md Section 9).

Adapts interaction style and friction conservatively using deterministic Zone A
behavioral signals only — never LLM free-form inference — and preserves the
monotone security invariant (persona can add friction, never remove it).
"""

from __future__ import annotations

import json
import re
import time
from typing import Callable, Dict, Optional

from security_hardening.config import load_config_if_exists
from security_hardening.memory.system import MemorySystem, SecurityError
from security_hardening.shared import TaintLabel as SecurityTaintLabel

from .models import AdaptationSignal, PersonaProfile

LEVEL_ORDER = ("novice", "balanced", "expert")

DEFAULT_LEVEL_SPECS: Dict[str, Dict[str, object]] = {
    "novice": {
        "friction_multiplier": 1.5,
        "speech_rate": "slow",
        "max_sentences": 4,
        "steps": "one_at_a_time",
        "jargon": "forbidden",
        "comprehension_checks": True,
    },
    "balanced": {
        "friction_multiplier": 1.0,
        "speech_rate": "normal",
        "max_sentences": 8,
        "steps": "grouped",
        "jargon": "define_first",
        "comprehension_checks": False,
    },
    "expert": {
        "friction_multiplier": 0.75,
        "speech_rate": "fast",
        "max_sentences": 12,
        "steps": "batched",
        "jargon": "ok",
        "comprehension_checks": False,
    },
}

DEFAULT_SIGNAL_DIRECTIONS: Dict[str, str] = {
    "clarification_requested": "novice",
    "comprehension_check_failed": "novice",
    "code_pasted": "expert",
    "short_reply": "expert",
    "confirmation_declined": "expert",
    "confirmation_accepted": "stabilize",
    "language_switch": "reset",
    # Explicit feedback controls (Gap 10).
    "feedback_too_complex": "novice",
    "feedback_too_basic": "expert",
    "feedback_wrong": "novice",
    "feedback_helpful": "stabilize",
}

FEEDBACK_SIGNAL_MAP: Dict[str, str] = {
    "helpful": "feedback_helpful",
    "too_complex": "feedback_too_complex",
    "too_basic": "feedback_too_basic",
    "wrong": "feedback_wrong",
    "clarify": "clarification_requested",
}

_CLARIFICATION_PATTERNS = (
    re.compile(r"\bwhat does (that|this) mean\b", re.IGNORECASE),
    re.compile(r"\bexplain\b", re.IGNORECASE),
    re.compile(r"\bdon'?t understand\b", re.IGNORECASE),
    re.compile(r"\bconfused\b", re.IGNORECASE),
    re.compile(r"\bstep by step\b", re.IGNORECASE),
    re.compile(r"புரியவில்லை"),
    re.compile(r"समझ नहीं"),
)

_CODE_PATTERNS = (
    re.compile(r"```[\s\S]*?```"),
    re.compile(r"(?:^|\n)(?: {4}|\t)\S+", re.MULTILINE),
    re.compile(r"\b(traceback|exception|def |class |import |curl |kubectl )\b", re.IGNORECASE),
)

_COMPREHENSION_FAIL_RE = re.compile(
    r"\b(no|not really|explain again|didn'?t get)\b", re.IGNORECASE
)


class PersonaAdaptationEngine:
    """Zone A behavioral persona adaptation engine with hysteresis and cooldown."""

    HYSTERESIS_COUNT = 2
    COOLDOWN_SECONDS = 120

    def __init__(
        self,
        memory_system: Optional[MemorySystem] = None,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._memory = memory_system
        self._clock = clock or time.time
        self._profiles: Dict[str, PersonaProfile] = {}
        self._session_languages: Dict[str, str] = {}
        self._consecutive_short_turns: Dict[str, int] = {}
        self._pending_comprehension_check: Dict[str, bool] = {}

        cfg = load_config_if_exists("persona_signals.yaml") or {}
        persona_cfg = cfg.get("persona") or {}
        self.hysteresis_count = int(
            persona_cfg.get("hysteresis_count", self.HYSTERESIS_COUNT)
        )
        self.cooldown_seconds = float(
            persona_cfg.get("cooldown_seconds", self.COOLDOWN_SECONDS)
        )
        self.level_specs = dict(DEFAULT_LEVEL_SPECS)
        for lvl, spec in (persona_cfg.get("levels") or {}).items():
            if lvl in self.level_specs and isinstance(spec, dict):
                merged = dict(self.level_specs[lvl])
                merged.update(spec)
                self.level_specs[lvl] = merged

        self.signal_directions = dict(DEFAULT_SIGNAL_DIRECTIONS)
        for sig, meta in (persona_cfg.get("signals") or {}).items():
            if isinstance(meta, dict) and "direction" in meta:
                self.signal_directions[sig] = str(meta["direction"])

    def get_profile(self, session_id: str) -> PersonaProfile:
        """Return the current ``PersonaProfile`` for ``session_id``."""
        if session_id not in self._profiles:
            loaded = self._load_from_memory(session_id)
            self._profiles[session_id] = loaded or self._build_profile("balanced")
        return self._profiles[session_id]

    def set_explicit(
        self,
        session_id: str,
        level: str,
        accessibility_mode: Optional[bool] = None,
        background: Optional[str] = None,
        domain: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> PersonaProfile:
        """Apply an explicit user level choice immediately and reset counters.

        Note: PermissionMatrix ignores multipliers < 1.0 so expert requests
        can never weaken Tier-2+ security decisions.
        """
        normalized = level.strip().lower()
        if normalized not in self.level_specs:
            raise ValueError(f"Unsupported persona level: {level!r}")

        current = self.get_profile(session_id)
        updated = self._apply_level(current, normalized, now=self._clock())
        updated.consecutive_signal_count = {"novice": 0, "expert": 0}
        updated.version = current.version + 1
        updated.confidence_per_field["level"] = 1.0
        if accessibility_mode is not None:
            updated.accessibility_mode = bool(accessibility_mode)
        if background is not None:
            updated.background = str(background).strip().lower() or "unknown"
            updated.confidence_per_field["background"] = 1.0
        if domain is not None:
            updated.domain = str(domain).strip().lower() or "general"
            updated.confidence_per_field["domain"] = 1.0
        if preferred_language is not None:
            updated.preferred_language = str(preferred_language)
            updated.confidence_per_field["preferred_language"] = 1.0
        self._profiles[session_id] = updated
        self._persist_to_memory(session_id, updated)
        return updated

    def record_feedback(self, session_id: str, feedback: str) -> PersonaProfile:
        """Apply an explicit feedback chip and adapt the failure strategy.

        ``wrong`` twice in a row switches the response strategy to
        ``confirm_first`` so the assistant verifies intent before acting.
        """
        normalized = (feedback or "").strip().lower()
        signal_type = FEEDBACK_SIGNAL_MAP.get(normalized)
        if signal_type is None:
            raise ValueError(f"Unsupported feedback value: {feedback!r}")

        profile = self.get_profile(session_id)
        counts = dict(profile.feedback_counts)
        counts[normalized] = counts.get(normalized, 0) + 1

        updated = self.record_signal(
            session_id,
            AdaptationSignal(
                signal_type=signal_type,
                turn_id=f"feedback-{counts[normalized]}",
                observed_value=normalized,
            ),
        )
        updated.feedback_counts = counts
        updated.last_feedback = normalized

        if normalized == "wrong" and counts.get("wrong", 0) >= 2:
            updated.response_strategy = "confirm_first"
        elif normalized == "too_complex":
            updated.response_strategy = "step_by_step"
        elif normalized in ("helpful", "too_basic") and counts.get("wrong", 0) == 0:
            updated.response_strategy = "direct"

        updated.version = max(updated.version, profile.version + 1)
        self._profiles[session_id] = updated
        self._persist_to_memory(session_id, updated)
        return updated

    def mark_comprehension_prompt_sent(self, session_id: str) -> None:
        """Record that the response included a comprehension check for novice users."""
        self._pending_comprehension_check[session_id] = True

    def observe_user_turn(
        self,
        session_id: str,
        text: str,
        turn_id: str,
        language_code: str = "en-US",
    ) -> PersonaProfile:
        """Run deterministic Zone A detectors on raw user text before LLM planning."""
        stripped = (text or "").strip()

        prev_lang = self._session_languages.get(session_id)
        if prev_lang is not None and language_code and prev_lang != language_code:
            self.record_signal(
                session_id,
                AdaptationSignal(
                    signal_type="language_switch",
                    turn_id=turn_id,
                    observed_value=f"{prev_lang}->{language_code}",
                ),
            )
        if language_code:
            self._session_languages[session_id] = language_code

        if self._pending_comprehension_check.pop(session_id, False):
            if _COMPREHENSION_FAIL_RE.search(stripped):
                self.record_signal(
                    session_id,
                    AdaptationSignal(
                        signal_type="comprehension_check_failed",
                        turn_id=turn_id,
                        observed_value=stripped[:40],
                    ),
                )

        if any(pattern.search(stripped) for pattern in _CLARIFICATION_PATTERNS):
            self.record_signal(
                session_id,
                AdaptationSignal(
                    signal_type="clarification_requested",
                    turn_id=turn_id,
                    observed_value="keyword",
                ),
            )

        if any(pattern.search(text or "") for pattern in _CODE_PATTERNS):
            self.record_signal(
                session_id,
                AdaptationSignal(
                    signal_type="code_pasted",
                    turn_id=turn_id,
                    observed_value="code",
                ),
            )

        if 0 < len(stripped) < 5:
            count = self._consecutive_short_turns.get(session_id, 0) + 1
            self._consecutive_short_turns[session_id] = count
            if count >= 2:
                self.record_signal(
                    session_id,
                    AdaptationSignal(
                        signal_type="short_reply",
                        turn_id=turn_id,
                        observed_value=str(len(stripped)),
                    ),
                )
        else:
            self._consecutive_short_turns[session_id] = 0

        return self.get_profile(session_id)

    def record_signal(self, session_id: str, signal: AdaptationSignal) -> PersonaProfile:
        """Record a Zone A signal and transition only after hysteresis + cooldown."""
        profile = self.get_profile(session_id)
        direction = self.signal_directions.get(signal.signal_type)
        if direction is None:
            return profile

        if direction == "reset":
            profile.consecutive_signal_count = {"novice": 0, "expert": 0}
            return profile

        if direction == "stabilize":
            # Confirmation acceptance means the current friction level fits;
            # keep counters damped without shifting levels.
            profile.consecutive_signal_count = {"novice": 0, "expert": 0}
            return profile

        if direction not in ("novice", "expert"):
            return profile

        opposite = "expert" if direction == "novice" else "novice"
        profile.consecutive_signal_count[opposite] = 0
        profile.consecutive_signal_count[direction] = (
            profile.consecutive_signal_count.get(direction, 0) + 1
        )

        if profile.consecutive_signal_count[direction] < self.hysteresis_count:
            return profile

        now = self._clock()
        if (
            profile.last_level_change > 0.0
            and (now - profile.last_level_change) < self.cooldown_seconds
        ):
            return profile

        idx = LEVEL_ORDER.index(profile.level)
        if direction == "novice" and idx > 0:
            target_level = LEVEL_ORDER[idx - 1]
        elif direction == "expert" and idx < len(LEVEL_ORDER) - 1:
            target_level = LEVEL_ORDER[idx + 1]
        else:
            profile.consecutive_signal_count = {"novice": 0, "expert": 0}
            return profile

        updated = self._apply_level(profile, target_level, now=now)
        updated.consecutive_signal_count = {"novice": 0, "expert": 0}
        updated.version = profile.version + 1
        updated.confidence_per_field["level"] = min(
            1.0, profile.confidence_per_field.get("level", 0.5) + 0.15
        )
        self._profiles[session_id] = updated
        self._persist_to_memory(session_id, updated)
        return updated

    def _build_profile(self, level: str) -> PersonaProfile:
        spec = self.level_specs[level]
        return PersonaProfile(
            level=level,
            friction_multiplier=float(spec["friction_multiplier"]),
            speech_rate=str(spec["speech_rate"]),
            max_sentences=int(spec["max_sentences"]),
            jargon=str(spec["jargon"]),
            comprehension_checks=bool(spec["comprehension_checks"]),
            steps=str(spec.get("steps", "grouped")),
            confidence_per_field={"level": 0.6},
        )

    def _apply_level(
        self, current: PersonaProfile, target_level: str, now: float
    ) -> PersonaProfile:
        spec = self.level_specs[target_level]
        return PersonaProfile(
            level=target_level,
            friction_multiplier=float(spec["friction_multiplier"]),
            speech_rate=str(spec["speech_rate"]),
            max_sentences=int(spec["max_sentences"]),
            jargon=str(spec["jargon"]),
            comprehension_checks=bool(spec["comprehension_checks"]),
            accessibility_mode=current.accessibility_mode,
            version=current.version,
            confidence_per_field=dict(current.confidence_per_field),
            consecutive_signal_count=dict(current.consecutive_signal_count),
            last_level_change=now,
            steps=str(spec.get("steps", "grouped")),
            background=current.background,
            domain=current.domain,
            preferred_language=current.preferred_language,
            topic_familiarity=dict(current.topic_familiarity),
            feedback_counts=dict(current.feedback_counts),
            last_feedback=current.last_feedback,
            response_strategy=current.response_strategy,
        )

    def _persist_to_memory(self, session_id: str, profile: PersonaProfile) -> None:
        if self._memory is None:
            return
        mem_key = f"persona_profile:{session_id}:v{profile.version}"
        payload = json.dumps(
            {
                "level": profile.level,
                "friction_multiplier": profile.friction_multiplier,
                "speech_rate": profile.speech_rate,
                "max_sentences": profile.max_sentences,
                "jargon": profile.jargon,
                "comprehension_checks": profile.comprehension_checks,
                "accessibility_mode": profile.accessibility_mode,
                "version": profile.version,
                "steps": profile.steps,
                "last_level_change": profile.last_level_change,
                "background": profile.background,
                "domain": profile.domain,
                "preferred_language": profile.preferred_language,
                "topic_familiarity": profile.topic_familiarity,
                "feedback_counts": profile.feedback_counts,
                "last_feedback": profile.last_feedback,
                "response_strategy": profile.response_strategy,
            },
            sort_keys=True,
        )
        try:
            self._memory.write(
                caller="user_input_handler",
                key=mem_key,
                value=payload,
                taint=SecurityTaintLabel.USER_TEXT,
                session_id=session_id,
            )
        except ValueError:
            pass

    def _load_from_memory(self, session_id: str) -> Optional[PersonaProfile]:
        if self._memory is None:
            return None
        for version in range(20, 0, -1):
            mem_key = f"persona_profile:{session_id}:v{version}"
            try:
                entry = self._memory.read(
                    key=mem_key,
                    session_id=session_id,
                    expected_taint=SecurityTaintLabel.USER_TEXT,
                )
            except SecurityError:
                return None
            if entry is not None:
                data = json.loads(entry.value)
                lvl = data.get("level", "balanced")
                prof = self._build_profile(lvl if lvl in self.level_specs else "balanced")
                prof.version = int(data.get("version", version))
                prof.accessibility_mode = bool(data.get("accessibility_mode", False))
                prof.last_level_change = float(data.get("last_level_change", 0.0))
                prof.background = str(data.get("background", "unknown"))
                prof.domain = str(data.get("domain", "general"))
                prof.preferred_language = str(
                    data.get("preferred_language", "en-US")
                )
                if isinstance(data.get("topic_familiarity"), dict):
                    prof.topic_familiarity = {
                        str(k): float(v)
                        for k, v in data["topic_familiarity"].items()
                    }
                if isinstance(data.get("feedback_counts"), dict):
                    prof.feedback_counts = {
                        str(k): int(v) for k, v in data["feedback_counts"].items()
                    }
                prof.last_feedback = data.get("last_feedback")
                prof.response_strategy = str(
                    data.get("response_strategy", "direct")
                )
                return prof
        return None
