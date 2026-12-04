"""POST /chat endpoint."""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, status

import app.services as services
from app.api.models import ChatRequest, ChatResponse, ToolCall

logger = logging.getLogger("safeguard.api.chat")
router = APIRouter()


@router.post("/chat", response_model=ChatResponse, status_code=status.HTTP_200_OK)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        messages = (
            [{"role": m.role, "content": m.content} for m in request.messages]
            if request.messages
            else [{"role": "user", "content": request.message or ""}]
        )
        result = await services.orchestrator.process_chat_async(
            messages=messages,
            memory=request.memory,
            session_id=request.session_id,
            language_code=request.language_code,
        )
        tool_calls = [
            ToolCall(
                tool_name=tc.get("tool_name", ""),
                arguments=tc.get("arguments") or {},
                verdict=tc.get("verdict"),
            )
            for tc in (result.tool_calls or [])
        ]
        return ChatResponse(
            response=result.response_text,
            session_id=request.session_id,
            tool_calls=tool_calls,
            requires_confirmation=result.requires_confirmation,
            confirmation_id=result.confirmation_id,
            action_id=result.confirmation_id,
            decision=result.decision,
            decision_type=result.decision_type,
            persona_level=result.persona_level,
            speech_rate=result.speech_rate,
            notifications=result.notifications,
            egress_redactions=result.egress_redactions,
            preflight=result.preflight,
            intent_diff=result.intent_diff,
            frozen=result.frozen,
            canary_tripped=result.canary_tripped,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Chat processing failed")
        raise HTTPException(
            status_code=500, detail=f"Chat processing failed: {type(exc).__name__}"
        ) from exc
