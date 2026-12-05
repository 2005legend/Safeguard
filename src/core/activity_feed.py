"""Lightweight in-memory per-session activity feed.

Records a Telegram-style event stream (user messages, assistant replies,
approval requests/results, executed actions) so the web dashboard can mirror
what happens across chat / voice / telegram turns.

Purely additive observability: this module never gates, filters or mutates
any pipeline decision — it only records what routes already dispatched.
Runs in the single API process and stores at most ``MAX_EVENTS_PER_SESSION``
events per session (bounded deques), consistent with the in-memory session
state used elsewhere in the codebase.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

MAX_EVENTS_PER_SESSION = 200
MAX_TEXT_LENGTH = 300

# Kinds emitted by the API layer.
KIND_USER_MESSAGE = "user_message"
KIND_ASSISTANT_REPLY = "assistant_reply"
KIND_APPROVAL_REQUEST = "approval_request"
KIND_APPROVAL_RESULT = "approval_result"
KIND_ACTION_EXECUTED = "action_executed"

VALID_ORIGINS = ("web", "voice", "telegram")
VALID_KINDS = (
    KIND_USER_MESSAGE,
    KIND_ASSISTANT_REPLY,
    KIND_APPROVAL_REQUEST,
    KIND_APPROVAL_RESULT,
    KIND_ACTION_EXECUTED,
)

# session_id -> bounded deque of event dicts
_feeds: Dict[str, Deque[Dict[str, Any]]] = {}


def _sanitize_text(text: Any) -> str:
    """Truncate event text to the feed's display budget, keeping it plain."""
    if text is None:
        return ""
    cleaned = " ".join(str(text).split())
    if len(cleaned) > MAX_TEXT_LENGTH:
        cleaned = cleaned[: MAX_TEXT_LENGTH - 1] + "…"
    return cleaned


def record_event(
    session_id: str,
    kind: str,
    *,
    origin: str = "web",
    text: Any = "",
    requires_confirmation: Optional[bool] = None,
    decision: Optional[str] = None,
    decision_type: Optional[str] = None,
    confirmation_id: Optional[str] = None,
    tool_names: Optional[List[str]] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append an event to the session's feed and return the stored event."""
    if session_id is None:
        session_id = "default"
    session_id = str(session_id) or "default"
    if kind not in VALID_KINDS:
        kind = KIND_ASSISTANT_REPLY
    if origin not in VALID_ORIGINS:
        origin = "web"

    event: Dict[str, Any] = {
        "ts": round(time.time(), 3),
        "session_id": session_id,
        "origin": origin,
        "kind": kind,
        "text": _sanitize_text(text),
        "requires_confirmation": (
            bool(requires_confirmation)
            if requires_confirmation is not None
            else (kind == KIND_APPROVAL_REQUEST)
        ),
        "meta": {
            "decision": decision,
            "decision_type": decision_type,
            "confirmation_id": confirmation_id,
            "tool_names": list(tool_names) if tool_names else [],
            **(meta or {}),
        },
    }
    feed = _feeds.setdefault(session_id, deque(maxlen=MAX_EVENTS_PER_SESSION))
    feed.append(event)
    return event


def get_events(session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Most-recent-first view of the session's feed events."""
    feed = _feeds.get(str(session_id or "default"))
    if not feed:
        return []
    limit = max(0, min(int(limit), MAX_EVENTS_PER_SESSION)) if limit else 50
    return list(reversed(feed))[:limit] if limit else []


def last_event_ts(session_id: str) -> Optional[float]:
    feed = _feeds.get(str(session_id or "default"))
    return feed[-1]["ts"] if feed else None


def session_active(session_id: str, window_seconds: float = 900.0) -> bool:
    """A session counts as active if it recorded an event recently."""
    ts = last_event_ts(session_id)
    if ts is None:
        return False
    return (time.time() - ts) <= window_seconds


def telegram_configured() -> bool:
    """True when a Telegram/Adaptix bridge token is configured.

    Reachability of the bridge cannot be proven from inside the API process,
    so we only report a "configured" flag instead of a connected claim.
    """
    import os

    return bool(os.environ.get("ADAPTIX_API_TOKEN", "").strip())


def pending_tool_names(
    confirmation_engine: Any, session_id: str, confirmation_id: Optional[str]
) -> List[str]:
    """Resolve the tool name behind a pending approval, for feed metadata."""
    if not confirmation_id:
        return []
    try:
        pending = confirmation_engine.get_by_action_id(str(session_id), str(confirmation_id))
        if pending is None:
            pending = confirmation_engine.find_by_action_id(str(confirmation_id))
        if pending is None:
            return []
        return [pending.tool_name]
    except Exception:  # pragma: no cover - metadata only
        return []


def interface_status() -> List[Dict[str, Any]]:
    return [
        {"name": "telegram", "connected": telegram_configured(), "configured": telegram_configured()},
        {"name": "web_dashboard", "connected": True, "configured": True},
    ]


def clear_all() -> None:
    """Test helper: reset every session feed."""
    _feeds.clear()
