"""POST /voice endpoint integrating Browser SpeechRecognition + TalkTrans Sarvam."""

from __future__ import annotations

import inspect
import logging
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status

import app.services as services
from app.api.models import ToolCall, TranscriptionResult, VoiceResponse
from src.core import activity_feed
from src.core.models import TaintLabel, TranscriptionRecord
from src.voice.gateway import VoiceGatewayResult, VoiceInputGateway

logger = logging.getLogger("safeguard.api.voice")
router = APIRouter()

ALLOWED_AUDIO_CONTENT_TYPES = {
    "audio/webm",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp3",
    "audio/ogg",
    "audio/mp4",
    "audio/x-m4a",
    "audio/flac",
}


def _infer_voice_origin(http_request: Request) -> str:
    """Voice turns default to the "voice" origin unless the bridge flags itself."""
    source = (
        http_request.headers.get("x-origin")
        or http_request.headers.get("origin")
        or http_request.query_params.get("origin")
    )
    return str(source) if source in activity_feed.VALID_ORIGINS else "voice"


@router.post("/voice", response_model=VoiceResponse, status_code=status.HTTP_200_OK)
async def voice(
    http_request: Request,
    file: Optional[UploadFile] = File(default=None),
    audio: Optional[UploadFile] = File(default=None),
    session_id: str = Form(default="default"),
    language_code: str = Form(default="en-US"),
    audio_format: Optional[str] = Form(default=None),
    sample_rate: Optional[str] = Form(default=None),
    transcript: Optional[str] = Form(default=None),
    confidence: Optional[float] = Form(default=None),
    source_verified: bool = Form(default=True),
    use_sarvam: bool = Form(default=False),
) -> VoiceResponse:
    upload = file or audio

    # Path A: Local browser SpeechRecognition transcript submitted directly (no audio leaves device)
    if upload is None and transcript is not None and transcript.strip():
        conf = 0.85 if confidence is None else float(confidence)
        persona = services.orchestrator.core.persona_engine.get_profile(session_id)
        gw_res = services.speech_to_text.from_browser_transcript(
            transcript=transcript.strip(),
            confidence=conf,
            language_code=language_code,
            session_id=session_id,
            source_verified=source_verified,
            speech_rate=persona.speech_rate,
        )
        return await _run_orchestration_for_voice(
            session_id=session_id,
            text=gw_res.record.text,
            conf=gw_res.record.confidence or conf,
            lang=gw_res.record.language_code,
            record=gw_res.record,
            readback_required=gw_res.readback_required,
            readback_prompt=gw_res.readback_prompt,
            tts_hints=gw_res.tts_hints,
            origin=_infer_voice_origin(http_request),
        )

    if upload is None:
        raise HTTPException(
            status_code=422, detail="Audio file or browser transcript is required"
        )

    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_AUDIO_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid audio format '{upload.content_type}'. Allowed: {sorted(ALLOWED_AUDIO_CONTENT_TYPES)}",
        )

    audio_bytes = await upload.read()
    if not audio_bytes:
        raise HTTPException(status_code=422, detail="Uploaded audio file is empty")

    # Step 1: Transcribe audio via patched/real Speech-to-Text service
    try:
        stt = services.speech_to_text
        persona = services.orchestrator.core.persona_engine.get_profile(session_id)
        sig = inspect.signature(stt.transcribe)
        if len(sig.parameters) <= 2:
            raw_stt = stt.transcribe(audio_bytes)
        else:
            raw_stt = stt.transcribe(
                audio_bytes,
                filename=upload.filename or "recording.webm",
                language_code=language_code,
                session_id=session_id,
                source_verified=source_verified,
                speech_rate=persona.speech_rate,
                use_sarvam=use_sarvam,
            )
        if inspect.isawaitable(raw_stt):
            raw_stt = await raw_stt
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Voice transcription step failed")
        raise HTTPException(
            status_code=500,
            detail=f"Transcription failed at stage 'speech_to_text': {exc}",
        ) from exc

    # Normalize either VoiceGatewayResult or mock TranscriptionResult
    if isinstance(raw_stt, VoiceGatewayResult):
        rec: TranscriptionRecord = raw_stt.record
        text = rec.text
        conf = float(rec.confidence or 0.0)
        lang = rec.language_code
        readback_required = bool(raw_stt.readback_required)
        readback_prompt = raw_stt.readback_prompt
        tts_hints = raw_stt.tts_hints
    else:
        text = str(getattr(raw_stt, "text", ""))
        conf = float(getattr(raw_stt, "confidence", 0.0))
        lang = str(getattr(raw_stt, "language", language_code))
        rec = TranscriptionRecord(
            text=text,
            taint=TaintLabel.USER_VOICE,
            confidence=conf,
            language_code=lang,
            source_verified=source_verified,
            session_id=session_id,
            request_id="voice-req",
            backend="mock_stt",
        )
        gw = VoiceInputGateway()
        readback_required = gw.should_trigger_readback(rec)
        readback_prompt = (
            gw.readback_template.format(text=text) if readback_required else None
        )
        tts_hints = gw.build_tts_hints(lang, persona.speech_rate)

    return await _run_orchestration_for_voice(
        session_id=session_id,
        text=text,
        conf=conf,
        lang=lang,
        record=rec,
        readback_required=readback_required,
        readback_prompt=readback_prompt,
        tts_hints=tts_hints,
        origin=_infer_voice_origin(http_request),
    )


async def _run_orchestration_for_voice(
    session_id: str,
    text: str,
    conf: float,
    lang: str,
    record: TranscriptionRecord,
    readback_required: bool,
    readback_prompt: Optional[str],
    tts_hints: Optional[dict],
    origin: str = "voice",
) -> VoiceResponse:
    transcription_model = TranscriptionResult(
        text=text,
        confidence=conf,
        language=lang,
        codemix_text=record.codemix_text,
        english_translation=record.english_translation,
        readback_required=readback_required,
        readback_prompt=readback_prompt,
        backend=record.backend,
    )

    # Activity feed (additive observability): record the transcribed user turn.
    try:
        if text.strip():
            activity_feed.record_event(
                session_id,
                activity_feed.KIND_USER_MESSAGE,
                origin=origin,
                text=text,
            )
    except Exception:  # pragma: no cover - feed must never break the turn
        logger.exception("Failed to record voice activity event")

    if readback_required and readback_prompt:
        return VoiceResponse(
            transcription=transcription_model,
            response=readback_prompt,
            session_id=session_id,
            decision="readback",
            tts_hints=tts_hints,
        )

    try:
        # Support test doubles patched onto app.services.llm / app.services.tool_executor
        if hasattr(services.llm, "generate"):
            chat_result = await services.orchestrator.process_with_external_doubles(
                user_text=text,
                llm_double=services.llm,
                tool_executor_double=services.tool_executor,
                session_id=session_id,
            )
        else:
            chat_result = await services.orchestrator.process_chat_async(
                messages=[{"role": "user", "content": text}],
                session_id=session_id,
                input_modality="user_voice",
                transcription=record,
                language_code=lang,
                source_verified=record.source_verified,
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Voice orchestration step failed")
        raise HTTPException(
            status_code=500,
            detail=f"Voice processing failed at stage 'orchestrator': {exc}",
        ) from exc

    tool_calls = [
        ToolCall(
            tool_name=tc.get("tool_name", ""),
            arguments=tc.get("arguments") or {},
            verdict=tc.get("verdict"),
        )
        for tc in (chat_result.tool_calls or [])
    ]
    # Activity feed (additive observability): mirror the assistant turn.
    try:
        feed_tool_names = [tc.tool_name for tc in tool_calls]
        if chat_result.requires_confirmation:
            feed_tool_names = (
                feed_tool_names
                or activity_feed.pending_tool_names(
                    services.orchestrator.core.confirmation_engine,
                    session_id,
                    chat_result.confirmation_id,
                )
            )
        activity_feed.record_event(
            session_id,
            activity_feed.KIND_ASSISTANT_REPLY,
            origin=origin,
            text=chat_result.response_text,
            requires_confirmation=chat_result.requires_confirmation,
            decision=chat_result.decision,
            decision_type=chat_result.decision_type,
            confirmation_id=chat_result.confirmation_id,
            tool_names=feed_tool_names,
        )
        if chat_result.requires_confirmation:
            activity_feed.record_event(
                session_id,
                activity_feed.KIND_APPROVAL_REQUEST,
                origin=origin,
                text=chat_result.response_text,
                decision=chat_result.decision,
                decision_type=chat_result.decision_type,
                confirmation_id=chat_result.confirmation_id,
                tool_names=feed_tool_names,
            )
    except Exception:  # pragma: no cover - feed must never break the turn
        logger.exception("Failed to record voice activity event")
    return VoiceResponse(
        transcription=transcription_model,
        response=chat_result.response_text,
        session_id=session_id,
        tool_calls=tool_calls,
        requires_confirmation=chat_result.requires_confirmation,
        confirmation_id=chat_result.confirmation_id,
        action_id=chat_result.confirmation_id,
        decision=chat_result.decision,
        decision_type=chat_result.decision_type,
        persona_level=chat_result.persona_level,
        tts_hints=tts_hints,
        notifications=chat_result.notifications,
        preflight=chat_result.preflight,
        intent_diff=chat_result.intent_diff,
        frozen=chat_result.frozen,
        canary_tripped=chat_result.canary_tripped,
    )
