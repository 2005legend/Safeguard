"""Speech-to-text service wrapping VoiceInputGateway & TalkTrans Sarvam."""

from __future__ import annotations

from typing import Any, Dict, Optional

from src.voice.gateway import VoiceGatewayResult, VoiceInputGateway


class SpeechToTextService:
    """Unified STT service supporting Browser SpeechRecognition and TalkTrans Sarvam."""

    def __init__(self, gateway: Optional[VoiceInputGateway] = None) -> None:
        self.gateway = gateway or VoiceInputGateway()

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "recording.webm",
        language_code: str = "en-US",
        session_id: str = "default",
        source_verified: bool = True,
        speech_rate: str = "normal",
        use_sarvam: bool = False,
    ) -> VoiceGatewayResult:
        return await self.gateway.process_audio_upload(
            audio_bytes=audio_bytes,
            filename=filename,
            language_code=language_code,
            session_id=session_id,
            source_verified=source_verified,
            speech_rate=speech_rate,
            use_sarvam=use_sarvam,
        )

    def from_browser_transcript(
        self,
        transcript: str,
        confidence: float,
        language_code: str = "en-US",
        session_id: str = "default",
        source_verified: bool = True,
        speech_rate: str = "normal",
    ) -> VoiceGatewayResult:
        return self.gateway.from_client_transcript(
            transcript=transcript,
            confidence=confidence,
            language_code=language_code,
            session_id=session_id,
            source_verified=source_verified,
            speech_rate=speech_rate,
        )
