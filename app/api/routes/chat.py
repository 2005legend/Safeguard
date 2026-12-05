"""POST /chat endpoint."""

from __future__ import annotations

import logging
from fastapi import APIRouter, HTTPException, Request, status

import app.services as services
from app.api.models import ChatRequest, ChatResponse, ToolCall
from src.core import activity_feed

logger = logging.getLogger("safeguard.api.chat")
router = APIRouter()


def _infer_origin(request: Request, default: str) -> str:
    """Adaptix bridge turns may flag themselves via an origin header or param."""
    source = (
        request.headers.get("x-origin")
        or request.headers.get("origin")
        or request.query_params.get("origin")
        or default
    )
    return str(source) if source in activity_feed.VALID_ORIGINS else default


@router.post("/chat", response_model=ChatResponse, status_code=status.HTTP_200_OK)
async def chat(request: ChatRequest, http_request: Request) -> ChatResponse:
    origin = _infer_origin(http_request, default="web")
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
        # Activity feed (additive observability): mirror the turn for the dashboard.
        try:
            feed_tool_names = [tc.tool_name for tc in tool_calls]
            if result.requires_confirmation:
                feed_tool_names = (
                    feed_tool_names
                    or activity_feed.pending_tool_names(
                        services.orchestrator.core.confirmation_engine,
                        request.session_id,
                        result.confirmation_id,
                    )
                )
            activity_feed.record_event(
                request.session_id,
                activity_feed.KIND_USER_MESSAGE,
                origin=origin,
                text=request.message
                or " ".join(
                    m.get("content", "") for m in messages if m.get("role") == "user"
                ),
            )
            activity_feed.record_event(
                request.session_id,
                activity_feed.KIND_ASSISTANT_REPLY,
                origin=origin,
                text=result.response_text,
                requires_confirmation=result.requires_confirmation,
                decision=result.decision,
                decision_type=result.decision_type,
                confirmation_id=result.confirmation_id,
                tool_names=feed_tool_names,
            )
            if result.requires_confirmation:
                activity_feed.record_event(
                    request.session_id,
                    activity_feed.KIND_APPROVAL_REQUEST,
                    origin=origin,
                    text=result.response_text,
                    decision=result.decision,
                    decision_type=result.decision_type,
                    confirmation_id=result.confirmation_id,
                    tool_names=feed_tool_names,
                )
        except Exception:  # pragma: no cover - feed must never break the turn
            logger.exception("Failed to record chat activity event")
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
