"""Confirmation & Authorization Engine (DESIGN.md Section 5.4)."""

from __future__ import annotations

import copy
import secrets
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.core.models import PendingConfirmation, VerificationResult


class ConfirmationEngine:
    """Multi-pending confirmation engine with TTL, deep-copy isolation, and privacy."""

    def __init__(
        self,
        expiry_seconds: float = 300.0,
        max_pending_per_session: int = 5,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.expiry_seconds = float(expiry_seconds)
        self.max_pending_per_session = int(max_pending_per_session)
        self._clock = clock or time.time
        self.pending: Dict[str, List[PendingConfirmation]] = {}

    def generate_confirmation(
        self,
        session_id: str,
        tool_name: str,
        args: Dict[str, Any],
        decision_type: str = "confirm",
        readback_summary: Optional[str] = None,
        expected_phrase: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Create a pending confirmation and return ``(token, message_without_token)``.

        Stores an immutable deep copy of ``args`` and purges the oldest entry
        when the session already has ``max_pending_per_session`` entries.
        """
        entry = self.create_pending(
            session_id=session_id,
            tool_name=tool_name,
            args=args,
            decision_type=decision_type,
            readback_summary=readback_summary,
            expected_phrase=expected_phrase,
        )
        message = (
            f"Action '{tool_name}' requires {decision_type} "
            f"(action_id={entry.action_id}). "
            f"Approve via the confirmation prompt within {int(self.expiry_seconds)} seconds."
        )
        return entry.token, message

    def create_pending(
        self,
        session_id: str,
        tool_name: str,
        args: Dict[str, Any],
        decision_type: str = "confirm",
        readback_summary: Optional[str] = None,
        expected_phrase: Optional[str] = None,
    ) -> PendingConfirmation:
        """Create and store a ``PendingConfirmation`` keyed by ``(session_id, action_id)``."""
        now = self._clock()
        token = f"tok_{secrets.token_urlsafe(24)}"
        action_id = str(uuid.uuid4())
        stored_args = copy.deepcopy(args if args is not None else {})

        entry = PendingConfirmation(
            token=token,
            tool_name=tool_name,
            stored_args=stored_args,
            created_at=now,
            expires_at=now + self.expiry_seconds,
            session_id=session_id,
            action_id=action_id,
            decision_type=decision_type,
            readback_summary=readback_summary,
            expected_phrase=expected_phrase,
        )

        queue = self.pending.setdefault(session_id, [])
        while len(queue) >= self.max_pending_per_session:
            queue.pop(0)
        queue.append(entry)
        return entry

    def get_by_action_id(
        self, session_id: str, action_id: str
    ) -> Optional[PendingConfirmation]:
        """Look up a pending confirmation by ``(session_id, action_id)``."""
        for entry in self.pending.get(session_id, []):
            if entry.action_id == action_id:
                return entry
        return None

    def find_by_action_id(self, action_id: str) -> Optional[PendingConfirmation]:
        """Look up a pending confirmation across sessions by ``action_id``."""
        for entries in self.pending.values():
            for entry in entries:
                if entry.action_id == action_id:
                    return entry
        return None

    def reject_confirmation(
        self, session_id: str, action_id: Optional[str] = None, token: Optional[str] = None
    ) -> bool:
        """Reject and remove a pending confirmation."""
        queue = self.pending.get(session_id, [])
        for idx, entry in enumerate(queue):
            if (action_id and entry.action_id == action_id) or (
                token and entry.token == token
            ):
                queue.pop(idx)
                return True
        return False

    def verify_confirmation(
        self,
        session_id: str,
        token: Optional[str] = None,
        action_id: Optional[str] = None,
        auth_phrase: Optional[str] = None,
    ) -> VerificationResult:
        """Verify token or action_id with wall-clock expiry and single-use semantics."""
        queue = self.pending.get(session_id)
        if not queue:
            return VerificationResult(
                valid=False,
                error_message="No pending confirmations for this session",
            )

        match_idx = -1
        for idx, entry in enumerate(queue):
            if token is not None and entry.token == token:
                match_idx = idx
                break
            if token is None and action_id is not None and entry.action_id == action_id:
                match_idx = idx
                break

        if match_idx == -1:
            return VerificationResult(
                valid=False,
                error_message="Invalid or unknown confirmation token",
            )

        entry = queue[match_idx]
        now = self._clock()
        if now > entry.expires_at:
            queue.pop(match_idx)
            return VerificationResult(
                valid=False,
                action_id=entry.action_id,
                expired=True,
                error_message=f"Confirmation token expired at {entry.expires_at}",
            )

        if entry.decision_type == "authorize" and entry.expected_phrase:
            provided = (auth_phrase or "").strip().lower()
            expected = entry.expected_phrase.strip().lower()
            if provided != expected:
                return VerificationResult(
                    valid=False,
                    action_id=entry.action_id,
                    decision_type=entry.decision_type,
                    error_message="Authorization phrase or PIN did not match",
                )

        # Single-use removal on success
        queue.pop(match_idx)
        return VerificationResult(
            valid=True,
            tool_name=entry.tool_name,
            stored_args=copy.deepcopy(entry.stored_args),
            action_id=entry.action_id,
            decision_type=entry.decision_type,
        )
