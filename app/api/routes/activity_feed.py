"""GET /activity/feed and GET /activity/status — Telegram-style activity mirror."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Query

from src.core import activity_feed

router = APIRouter()


@router.get("/activity/feed")
async def activity_feed_endpoint(
    session_id: str = Query(default="default", min_length=1),
    limit: int = Query(default=50, ge=1, le=activity_feed.MAX_EVENTS_PER_SESSION),
) -> Dict[str, Any]:
    events = activity_feed.get_events(session_id, limit=limit)
    return {
        "session_id": session_id,
        "events": events,
        "count": len(events),
    }


@router.get("/activity/status")
async def activity_status_endpoint(
    session_id: str = Query(default="default", min_length=1),
) -> Dict[str, Any]:
    return {
        "session_id": session_id,
        "interfaces": activity_feed.interface_status(),
        "session_active": activity_feed.session_active(session_id),
        "last_event_ts": activity_feed.last_event_ts(session_id),
    }
