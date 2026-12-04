"""Shared data models.

The critical-architecture-fixes work package owns the canonical definitions of
``TaintLabel`` and ``Origin``. This module is a thin adapter: when the shared
models package lands, re-export from it here instead of defining the enums
locally so downstream imports keep working unchanged.
"""

from enum import Enum


class TaintLabel(Enum):
    USER_TEXT = "user_text"
    TOOL_TAINTED = "tool_tainted"
    TOOL_DERIVED = "tool_derived"


class Origin(Enum):
    USER_TEXT = "user_text"
    USER_VOICE = "user_voice"
    TOOL_DERIVED = "tool_derived"
    SYSTEM = "system"
