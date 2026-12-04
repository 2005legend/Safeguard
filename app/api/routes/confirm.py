"""POST /confirm endpoint."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

import app.services as services
from app.api.models import ConfirmationDecision, ConfirmRequest, ConfirmResponse

router = APIRouter()


@router.post("/confirm", response_model=ConfirmResponse, status_code=status.HTTP_200_OK)
async def confirm(request: ConfirmRequest) -> ConfirmResponse:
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

    return ConfirmResponse(
        status=outcome["status"],
        executed=bool(outcome["executed"]),
        result=outcome.get("result"),
        message=outcome["message"],
    )
