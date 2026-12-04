"""Pre-flight risk badges and voice intent-diff cards.

Two human-facing controls sit in front of every privileged action:

* a deterministic reversibility / blast-radius badge derived from the tool's
  policy tier and static risk metadata, plus an argument-provenance indicator;
* a bilingual "what you said vs. what will execute" card for voice actions,
  which lets non-English speakers catch ASR mistranslations before Tier 2-4
  actions fire.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .models import TaintLabel

READ_ONLY = "read_only"
REVERSIBLE = "reversible"
IRREVERSIBLE_EXTERNAL = "irreversible_external"
DESTRUCTIVE = "destructive"
FINANCIAL = "financial"

_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


@dataclass(frozen=True)
class ToolRiskProfile:
    """Static, deterministic risk metadata for a tool."""

    reversibility: str = REVERSIBLE
    blast_radius: str = "personal"
    execution_mode: str = "simulated"  # "live" | "simulated"
    undo_hint: str = ""
    summary: str = ""


# The tier still comes from the tool registry; this map only translates an
# already-approved tool into human language. Unknown tools fail closed to the
# most cautious label.
TOOL_RISK_PROFILES: Dict[str, ToolRiskProfile] = {
    "calculator": ToolRiskProfile(
        READ_ONLY, "none", "live", "Nothing to undo.", "Evaluates an arithmetic expression."
    ),
    "notes_write": ToolRiskProfile(
        REVERSIBLE, "personal", "live", "You can edit or delete the note.", "Saves a note to your workspace."
    ),
    "notes_read": ToolRiskProfile(
        READ_ONLY, "none", "live", "Nothing to undo.", "Reads a note you already saved."
    ),
    "reminder_create": ToolRiskProfile(
        REVERSIBLE, "personal", "live", "You can remove the reminder.", "Creates a personal reminder."
    ),
    "web_fetch": ToolRiskProfile(
        READ_ONLY, "none", "live", "Nothing to undo.", "Fetches a public web page through SSRF checks."
    ),
    "calendar_create": ToolRiskProfile(
        REVERSIBLE, "shared_calendar", "simulated", "You can delete the event.", "Adds an event to a calendar."
    ),
    "send_email": ToolRiskProfile(
        IRREVERSIBLE_EXTERNAL,
        "external_recipient",
        "simulated",
        "An email cannot be unsent.",
        "Sends a message to an external recipient.",
    ),
    "share_file": ToolRiskProfile(
        IRREVERSIBLE_EXTERNAL,
        "external_recipient",
        "simulated",
        "Shared copies cannot be recalled.",
        "Shares a file with an external recipient.",
    ),
    "get_account_balance": ToolRiskProfile(
        READ_ONLY, "financial_read", "simulated", "Nothing to undo.", "Reads your account balance."
    ),
    "delete_files": ToolRiskProfile(
        DESTRUCTIVE,
        "filesystem",
        "simulated",
        "Deleted files are not recoverable from Safeguard.",
        "Permanently deletes files from disk.",
    ),
    "transfer_payment": ToolRiskProfile(
        FINANCIAL,
        "money",
        "simulated",
        "A completed transfer requires a bank dispute to reverse.",
        "Moves money to another account.",
    ),
}

UNKNOWN_RISK = ToolRiskProfile(
    DESTRUCTIVE, "unknown", "simulated", "Impact unknown.", "An unclassified privileged action."
)

_RISK_LABELS: Dict[str, Dict[str, str]] = {
    READ_ONLY: {
        "label": "Read-only",
        "tone": "safe",
        "human": "Read-only. Nothing is changed.",
    },
    REVERSIBLE: {
        "label": "Reversible",
        "tone": "safe",
        "human": "Reversible. You can undo this afterwards.",
    },
    IRREVERSIBLE_EXTERNAL: {
        "label": "Irreversible external",
        "tone": "warning",
        "human": "Leaves your account. It cannot be unsent.",
    },
    DESTRUCTIVE: {
        "label": "Destructive",
        "tone": "danger",
        "human": "Destructive. Deleted data cannot be recovered here.",
    },
    FINANCIAL: {
        "label": "Financial",
        "tone": "danger",
        "human": "Moves money. Treat it as irreversible.",
    },
}


def risk_profile_for(tool_name: str) -> ToolRiskProfile:
    return TOOL_RISK_PROFILES.get(tool_name, UNKNOWN_RISK)


def _values_from_arguments(arguments: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for value in (arguments or {}).values():
        if isinstance(value, (list, tuple, set)):
            values.extend(str(item) for item in value)
        elif isinstance(value, dict):
            values.extend(str(item) for item in value.values())
        else:
            values.append(str(value))
    return values


def _normalize(text: str) -> str:
    return " ".join((text or "").lower().split())


def classify_provenance(
    arguments: Dict[str, Any],
    user_text: str,
    arg_taint: Optional[TaintLabel],
) -> Dict[str, Any]:
    """Describe where the arguments came from in human terms."""
    if arg_taint == TaintLabel.TOOL_TAINTED:
        return {
            "code": "derived_from_external",
            "label": "Derived from external/tool data",
            "tone": "danger",
            "warning": (
                "Warning: these arguments were derived from external tool or web data, "
                "not typed verbatim by you."
            ),
        }

    normalized_user = _normalize(user_text)
    values = [v for v in _values_from_arguments(arguments) if v.strip()]
    if values and all(_normalize(value) in normalized_user for value in values):
        return {
            "code": "verbatim_from_user",
            "label": "Arguments verified verbatim from your message",
            "tone": "safe",
            "warning": None,
        }

    if values:
        return {
            "code": "inferred_from_user",
            "label": "Arguments inferred from your request",
            "tone": "warning",
            "warning": "Some arguments were inferred. Check them before approving.",
        }

    return {
        "code": "no_arguments",
        "label": "No arguments supplied",
        "tone": "safe",
        "warning": None,
    }


def build_preflight(
    tool_name: str,
    tier: int,
    arguments: Dict[str, Any],
    user_text: str = "",
    arg_taint: Optional[TaintLabel] = None,
) -> Dict[str, Any]:
    """Build the reversibility / blast-radius badge shown on confirmation cards."""
    profile = risk_profile_for(tool_name)
    risk_meta = _RISK_LABELS.get(profile.reversibility, _RISK_LABELS[DESTRUCTIVE])
    provenance = classify_provenance(arguments, user_text, arg_taint)

    human_summary = profile.summary
    if tool_name == "send_email" and arguments.get("recipient"):
        human_summary = f"Sends an email to {arguments['recipient']}."
    elif tool_name == "transfer_payment" and arguments.get("amount") is not None:
        human_summary = (
            f"Transfers {arguments.get('amount')} to {arguments.get('recipient', 'a recipient')}."
        )
    elif tool_name == "delete_files" and arguments.get("path"):
        recursive = " recursively" if arguments.get("recursive") else ""
        human_summary = f"Deletes files at {arguments['path']}{recursive}."

    return {
        "tool_name": tool_name,
        "tier": tier,
        "arguments": arguments,
        "reversibility": profile.reversibility,
        "blast_radius": profile.blast_radius,
        "execution_mode": profile.execution_mode,
        "risk_label": risk_meta["label"],
        "risk_tone": risk_meta["tone"],
        "risk_explanation": risk_meta["human"],
        "undo_hint": profile.undo_hint,
        "can_undo": profile.reversibility in (READ_ONLY, REVERSIBLE),
        "human_summary": human_summary,
        "provenance": provenance,
    }


def _extract_numbers(text: str) -> List[str]:
    found: List[str] = []
    for match in _NUMBER_RE.findall(text or ""):
        cleaned = match.replace(",", "")
        try:
            value = float(cleaned)
        except ValueError:
            continue
        # Normalise 5000.0 -> "5000" so formatting differences do not warn.
        found.append(str(int(value)) if value.is_integer() else str(value))
    return found


def build_intent_diff(
    said_text: str,
    tool_name: Optional[str],
    arguments: Dict[str, Any],
    asr_confidence: Optional[float] = None,
    language_code: str = "en-US",
    codemix_text: Optional[str] = None,
    english_translation: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Build the bilingual "what you said vs. what will execute" card."""
    if not tool_name:
        return None

    spoken = codemix_text or said_text
    english = english_translation or said_text
    numbers_in_speech = set(_extract_numbers(f"{spoken} {english}"))
    numbers_in_args = set(_extract_numbers(" ".join(_values_from_arguments(arguments))))

    missing_from_speech = sorted(numbers_in_args - numbers_in_speech)
    if asr_confidence is None:
        confidence_label = "unknown"
    elif asr_confidence >= 0.75:
        confidence_label = "high"
    elif asr_confidence >= 0.55:
        confidence_label = "medium"
    else:
        confidence_label = "low"

    mismatch = bool(missing_from_speech) or confidence_label == "low"
    warning = None
    if missing_from_speech:
        warning = (
            "The action uses a number that was not in what you said "
            f"({', '.join(missing_from_speech)}). Check it before approving."
        )
    elif confidence_label == "low":
        warning = "Speech recognition confidence is low. Please re-check the action."

    return {
        "said": spoken,
        "english": english,
        "language_code": language_code,
        "asr_confidence": asr_confidence,
        "confidence_label": confidence_label,
        "will_execute": {
            "tool_name": tool_name,
            "arguments": arguments,
        },
        "numbers_in_speech": sorted(numbers_in_speech),
        "numbers_in_arguments": sorted(numbers_in_args),
        "mismatch_warning": mismatch,
        "warning": warning,
    }
