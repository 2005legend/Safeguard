"""POST /confirm endpoint."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request, status

import app.services as services
from app.api.models import ConfirmationDecision, ConfirmRequest, ConfirmResponse
from src.core import activity_feed

logger = logging.getLogger("safeguard.api.confirm")
router = APIRouter()


@router.post("/confirm", response_model=ConfirmResponse, status_code=status.HTTP_200_OK)
async def confirm(request: ConfirmRequest, http_request: Request) -> ConfirmResponse:
    core = services.orchestrator.core
    engine = core.confirmation_engine

    action_id = request.effective_action_id
    pending = None
    if action_id:
        pending = engine.get_by_action_id(request.session_id, action_id)
        if pending is None:
            pending = engine.find_by_action_id(action_id)
            if pending is not None:
                # Allow lookup when caller omitted matching session_id
                session_id = pending.session_id
            else:
                raise HTTPException(
                    status_code=404,
                    detail=f"Confirmation '{action_id}' not found",
                )
        else:
            session_id = request.session_id
    else:
        session_id = request.session_id

    outcome = await core.handle_confirm(
        session_id=session_id,
        token=request.token,
        action_id=action_id,
        decision=request.decision.value,
        auth_phrase=request.auth_phrase,
    )
    if outcome["status"] == "error" and "not found" in outcome["message"].lower():
        raise HTTPException(status_code=404, detail=outcome["message"])

    # Activity feed (additive observability): mirror the approval result.
    try:
        source = (
            http_request.headers.get("x-origin")
            or http_request.headers.get("origin")
            or http_request.query_params.get("origin")
        )
        origin = source if source in activity_feed.VALID_ORIGINS else "web"
        executed = bool(outcome["executed"])
        pending_meta = (
            {"tool_names": [pending.tool_name]}
            if pending is not None
            else {}
        )
        activity_feed.record_event(
            session_id,
            activity_feed.KIND_APPROVAL_RESULT,
            origin=origin,
            text=outcome["message"],
            decision=request.decision.value,
            confirmation_id=action_id,
            **pending_meta,
        )
        if executed:
            activity_feed.record_event(
                session_id,
                activity_feed.KIND_ACTION_EXECUTED,
                origin=origin,
                text=outcome.get("result") or outcome["message"],
                confirmation_id=action_id,
                **pending_meta,
            )
    except Exception:  # pragma: no cover - feed must never break the turn
        logger.exception("Failed to record confirm activity event")

    return ConfirmResponse(
        status=outcome["status"],
        executed=bool(outcome["executed"]),
        result=outcome.get("result"),
        message=outcome["message"],
    )
