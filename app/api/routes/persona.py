"""GET/POST /persona and GET /activity endpoints."""

from __future__ import annotations

import html
import json
from typing import Any, Dict, List

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse

import app.services as services
from app.api.models import (
    FeedbackRequest,
    FeedbackResponse,
    PersonaResponse,
    PersonaUpdateRequest,
)

router = APIRouter()


def _to_persona_response(session_id: str, prof) -> PersonaResponse:
    return PersonaResponse(
        session_id=session_id,
        level=prof.level,
        friction_multiplier=prof.friction_multiplier,
        speech_rate=prof.speech_rate,
        max_sentences=prof.max_sentences,
        jargon=prof.jargon,
        comprehension_checks=prof.comprehension_checks,
        accessibility_mode=prof.accessibility_mode,
        steps=prof.steps,
        version=prof.version,
        background=prof.background,
        domain=prof.domain,
        preferred_language=prof.preferred_language,
        response_strategy=prof.response_strategy,
        feedback_counts=dict(prof.feedback_counts),
    )


@router.get("/persona", response_model=PersonaResponse, status_code=status.HTTP_200_OK)
async def get_persona(
    session_id: str = Query(default="default", min_length=1),
) -> PersonaResponse:
    prof = services.orchestrator.core.persona_engine.get_profile(session_id)
    return _to_persona_response(session_id, prof)


@router.post("/persona", response_model=PersonaResponse, status_code=status.HTTP_200_OK)
async def set_persona(request: PersonaUpdateRequest) -> PersonaResponse:
    prof = services.orchestrator.core.persona_engine.set_explicit(
        session_id=request.session_id,
        level=request.level,
        accessibility_mode=request.accessibility_mode,
        background=request.background,
        domain=request.domain,
        preferred_language=request.preferred_language,
    )
    return _to_persona_response(request.session_id, prof)


@router.post(
    "/feedback", response_model=FeedbackResponse, status_code=status.HTTP_200_OK
)
async def submit_feedback(request: FeedbackRequest) -> FeedbackResponse:
    """Record an explicit feedback chip and adapt the persona response strategy."""
    core = services.orchestrator.core
    prof = core.persona_engine.record_feedback(request.session_id, request.feedback)
    core._audit_event(
        "user_feedback",
        request.session_id,
        {
            "feedback": request.feedback,
            "turn_id": request.turn_id,
            "message_id": request.message_id,
            "persona_level": prof.level,
            "response_strategy": prof.response_strategy,
            "persona_version": prof.version,
        },
    )
    return FeedbackResponse(
        status="recorded",
        session_id=request.session_id,
        feedback=request.feedback,
        level=prof.level,
        response_strategy=prof.response_strategy,
        persona_version=prof.version,
    )


def _render_activity_html(
    session_id: str, chain_valid: bool, events: List[Dict[str, Any]]
) -> str:
    badge_bg = "rgba(16,185,129,0.16)" if chain_valid else "rgba(244,63,94,0.18)"
    badge_fg = "#34d399" if chain_valid else "#fda4af"
    badge_text = "HMAC Chain Verified" if chain_valid else "Audit Tamper Detected"

    rows_html = []
    for ev in reversed(events):
        pretty_data = html.escape(json.dumps(ev.get("data", {}), indent=2))
        rows_html.append(
            f"""
            <tr>
              <td class="mono">#{ev.get('id')}</td>
              <td><span class="tag">{html.escape(str(ev.get('event_type', '')))}</span></td>
              <td class="mono">{html.escape(str(ev.get('session_id', '')))}</td>
              <td class="mono">{html.escape(str(ev.get('timestamp', '')))}</td>
              <td><pre>{pretty_data}</pre></td>
            </tr>
            """
        )

    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="5" class="empty">No audit events recorded yet.</td></tr>'
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Safeguard — Audit Activity Log</title>
  <style>
    body {{
      margin: 0; font-family: Inter, system-ui, sans-serif;
      background: #070b14; color: #f8fafc; padding: 28px;
    }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    .top {{
      display: flex; flex-wrap: wrap; justify-content: space-between;
      align-items: center; gap: 14px; margin-bottom: 20px;
      padding: 16px 20px; border-radius: 14px;
      background: rgba(15, 23, 42, 0.85);
      border: 1px solid rgba(148, 163, 184, 0.18);
    }}
    h1 {{ margin: 0; font-size: 20px; }}
    .meta {{ color: #94a3b8; font-size: 13px; margin-top: 4px; }}
    .actions {{ display: flex; align-items: center; gap: 10px; }}
    .badge {{
      padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
      background: {badge_bg}; color: {badge_fg};
      border: 1px solid {badge_fg};
    }}
    .back {{
      color: #a5b4fc; text-decoration: none; font-size: 13px; font-weight: 600;
      padding: 7px 14px; border-radius: 10px;
      border: 1px solid rgba(99, 102, 241, 0.4);
      background: rgba(99, 102, 241, 0.14);
    }}
    table {{
      width: 100%; border-collapse: collapse;
      background: rgba(15, 23, 42, 0.82);
      border: 1px solid rgba(148, 163, 184, 0.16);
      border-radius: 14px; overflow: hidden;
    }}
    th, td {{
      text-align: left; padding: 12px 14px; vertical-align: top;
      border-bottom: 1px solid rgba(148, 163, 184, 0.12);
      font-size: 13px;
    }}
    th {{ background: rgba(30, 41, 59, 0.7); color: #cbd5e1; font-size: 12px; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; color: #94a3b8; }}
    .tag {{
      display: inline-block; padding: 3px 8px; border-radius: 6px;
      background: rgba(99, 102, 241, 0.18); color: #c7d2fe;
      font-size: 11px; font-weight: 600;
    }}
    pre {{
      margin: 0; white-space: pre-wrap; word-break: break-word;
      font-family: ui-monospace, SFMono-Regular, monospace; font-size: 11px; color: #e2e8f0;
    }}
    .empty {{ text-align: center; padding: 36px; color: #64748b; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <h1>Safeguard — Audit Activity Log</h1>
        <div class="meta">Session filter: <code>{html.escape(session_id)}</code> · {len(events)} event(s)</div>
      </div>
      <div class="actions">
        <span class="badge">{badge_text}</span>
        <a class="back" href="/">← Back to Safeguard</a>
      </div>
    </div>
    <table>
      <thead>
        <tr>
          <th>ID</th>
          <th>Event Type</th>
          <th>Session</th>
          <th>Timestamp</th>
          <th>Details</th>
        </tr>
      </thead>
      <tbody>{table_body}</tbody>
    </table>
  </div>
</body>
</html>"""


@router.get("/activity", status_code=status.HTTP_200_OK, response_model=None)
async def get_activity(
    request: Request,
    session_id: str = Query(default="all"),
    limit: int = Query(default=50, ge=1, le=200),
):
    audit = services.orchestrator.core.audit_chain
    entries: List[Dict[str, Any]] = []
    with audit._get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, timestamp, event_type, session_id, data_blob
            FROM audit_log
            WHERE session_id = ? OR ? = 'all'
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, session_id, limit),
        ).fetchall()
    for row_id, ts, event_type, sess, blob in rows:
        try:
            data = json.loads(blob)
        except Exception:  # noqa: BLE001
            data = {"raw": blob}
        entries.append(
            {
                "id": row_id,
                "timestamp": ts,
                "event_type": event_type,
                "session_id": sess,
                "data": data,
            }
        )
    ordered_events = list(reversed(entries))
    chain_valid = audit.verify_chain()

    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept and "application/json" not in accept:
        return HTMLResponse(
            content=_render_activity_html(session_id, chain_valid, ordered_events)
        )

    return JSONResponse(
        content={
            "session_id": session_id,
            "chain_valid": chain_valid,
            "events": ordered_events,
        }
    )
