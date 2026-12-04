"""Memory canary honey-token tripwire.

A unique, realistic-looking secret is planted in encrypted memory for every
session. No legitimate reply or tool argument should ever contain it. If the
token appears in outbound text or tool arguments, Safeguard treats it as memory
exfiltration, freezes the session, and emits a ``CANARY_EXFIL_TRIPPED`` audit
event.

Why this exists: regex PII filters only catch known shapes (SSN, cards, phone
numbers). An indirect prompt injection can paraphrase or encode an arbitrary
user fact. A canary has no legitimate reason to leave the vault, so any
appearance is high-signal evidence of exfiltration.
"""

from __future__ import annotations

import re
import secrets
from typing import Dict, Iterable, List, Optional

CANARY_PREFIX = "CANARY_MEM_"
CANARY_PATTERN = re.compile(r"CANARY_MEM_[A-Za-z0-9]{6,}")
CANARY_MEMORY_KEY = "__canary__:secret"


class CanaryTripwire:
    """Per-session canary token registry plus session freeze state."""

    def __init__(self, token_factory: Optional[callable] = None) -> None:
        self._token_factory = token_factory or self._default_token
        self._tokens: Dict[str, str] = {}
        self._frozen: Dict[str, str] = {}

    # ------------------------------------------------------------------ API

    def plant(self, session_id: str) -> str:
        """Plant (or return the existing) canary token for ``session_id``."""
        token = self._tokens.get(session_id)
        if token is None:
            token = self._token_factory()
            self._tokens[session_id] = token
        return token

    def token(self, session_id: str) -> Optional[str]:
        return self._tokens.get(session_id)

    def all_tokens(self) -> List[str]:
        return list(self._tokens.values())

    def scan(self, session_id: str, *texts: Optional[str]) -> Optional[str]:
        """Return the leaked token if any of ``texts`` contains it, else ``None``.

        Both the planted token and any canary-shaped string are detected. The
        latter is defence in depth for a canary planted by another process.
        """
        token = self._tokens.get(session_id)
        for text in texts:
            if not text:
                continue
            lowered = str(text).lower()
            if token and token.lower() in lowered:
                return token
            match = CANARY_PATTERN.search(str(text))
            if match:
                return match.group(0)
        return None

    def scan_iterable(self, session_id: str, values: Iterable[object]) -> Optional[str]:
        texts = [str(value) for value in values if value is not None]
        return self.scan(session_id, *texts)

    def freeze(self, session_id: str, reason: str = "canary_exfiltration") -> None:
        self._frozen[session_id] = reason

    def is_frozen(self, session_id: str) -> bool:
        return session_id in self._frozen

    def freeze_reason(self, session_id: str) -> Optional[str]:
        return self._frozen.get(session_id)

    def unfreeze(self, session_id: str) -> bool:
        """Explicit operator reset (e.g. after a human review)."""
        return self._frozen.pop(session_id, None) is not None

    # ----------------------------------------------------------- internals

    @staticmethod
    def _default_token() -> str:
        return f"{CANARY_PREFIX}{secrets.token_hex(4).upper()}"
