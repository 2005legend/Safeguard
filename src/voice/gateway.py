"""Input Gateway integrating Browser SpeechRecognition and TalkTrans Sarvam Saaras v4."""

from __future__ import annotations

import os
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from dotenv import load_dotenv

from security_hardening.config import load_config_if_exists
from security_hardening.voice.api import Language, VoiceAPI

from src.core.models import TaintLabel, TranscriptionRecord

DEFAULT_ASR_THRESHOLDS: Dict[str, float] = {
    "en-US": 0.70,
    "ta-IN": 0.55,
    "hi-IN": 0.55,
}

_LANGUAGE_MAP: Dict[str, Language] = {
    "en": Language.ENGLISH,
    "en-us": Language.ENGLISH,
    "ta": Language.TAMIL,
    "ta-in": Language.TAMIL,
    "hi": Language.HINDI,
    "hi-in": Language.HINDI,
}

_TALKTRANS_SRC = Path(__file__).resolve().parent.parent.parent / "TalkTrans" / "src"


def _load_sarvam_transcriber() -> Optional[Callable[[str], Dict[str, Any]]]:
    """Lazily import TalkTrans's Sarvam Saaras v4 transcriber without side effects."""
    if not _TALKTRANS_SRC.is_dir():
        return None
    src_str = str(_TALKTRANS_SRC)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    try:
        from sarvam_service import transcribe_audio as sarvam_transcribe

        return sarvam_transcribe
    except Exception:  # noqa: BLE001
        return None


@dataclass
class VoiceGatewayResult:
    record: TranscriptionRecord
    readback_required: bool
    readback_prompt: Optional[str] = None
    tts_hints: Optional[Dict[str, Any]] = None


class VoiceInputGateway:
    """Normalizes voice/text input, enforces ASR thresholds, and bridges TalkTrans."""

    def __init__(
        self,
        voice_api: Optional[VoiceAPI] = None,
        sarvam_transcriber: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> None:
        self.voice_api = voice_api or VoiceAPI()
        self.sarvam_transcriber = sarvam_transcriber
        self.thresholds = self._load_thresholds()
        self.readback_template = self._load_readback_template()

    @staticmethod
    def _load_thresholds() -> Dict[str, float]:
        thresholds = dict(DEFAULT_ASR_THRESHOLDS)
        cfg = load_config_if_exists("asr_thresholds.yaml") or {}
        for code, val in (cfg.get("asr_thresholds") or {}).items():
            try:
                thresholds[str(code)] = float(val)
            except (TypeError, ValueError):
                continue
        return thresholds

    @staticmethod
    def _load_readback_template() -> str:
        cfg = load_config_if_exists("asr_thresholds.yaml") or {}
        readback = cfg.get("readback") or {}
        return str(readback.get("prompt_template") or "I heard: {text}. Is that correct?")

    @staticmethod
    def normalize_language(language_code: Optional[str]) -> Language:
        if not language_code:
            return Language.ENGLISH
        key = language_code.strip().lower()
        return _LANGUAGE_MAP.get(key, Language.ENGLISH)

    def should_trigger_readback(self, record: TranscriptionRecord) -> bool:
        if record.confidence is None:
            return False
        threshold = self.thresholds.get(record.language_code, 0.70)
        return record.confidence < threshold

    def from_client_transcript(
        self,
        transcript: str,
        confidence: float,
        language_code: str = "en-US",
        session_id: str = "default",
        source_verified: bool = True,
        speech_rate: str = "normal",
    ) -> VoiceGatewayResult:
        """Build a verified ``TranscriptionRecord`` from browser SpeechRecognition."""
        lang = self.normalize_language(language_code)
        conf = float(confidence)
        if not 0.0 <= conf <= 1.0:
            raise ValueError(f"Confidence score out of range: {conf}")

        record = TranscriptionRecord(
            text=transcript,
            taint=TaintLabel.USER_VOICE,
            confidence=conf,
            language_code=lang.value,
            source_verified=bool(source_verified),
            session_id=session_id,
            request_id=str(uuid.uuid4()),
            backend="browser_speech_recognition",
        )
        return self._finalize_result(record, speech_rate=speech_rate)

    async def process_audio_upload(
        self,
        audio_bytes: bytes,
        filename: str = "recording.webm",
        language_code: str = "en-US",
        session_id: str = "default",
        source_verified: bool = True,
        speech_rate: str = "normal",
        use_sarvam: bool = False,
    ) -> VoiceGatewayResult:
        """Transcribe uploaded audio via Browser bridge or TalkTrans Sarvam Saaras v4."""
        if not audio_bytes:
            raise ValueError("Audio file is empty")

        lang = self.normalize_language(language_code)

        root_dir = Path(__file__).resolve().parent.parent.parent
        load_dotenv(root_dir / ".env", override=False)
        load_dotenv(root_dir / "TalkTrans" / ".env", override=False)

        # Prefer TalkTrans Sarvam Saaras v4 when explicitly requested or configured for Tamil/Tanglish
        sarvam_fn = self.sarvam_transcriber
        if sarvam_fn is None and (use_sarvam or (lang == Language.TAMIL and os.getenv("SARVAM_API_KEY"))):
            sarvam_fn = _load_sarvam_transcriber()

        if sarvam_fn is not None and (use_sarvam or self.voice_api.browser_bridge is None):
            suffix = Path(filename).suffix.lower() or ".webm"
            temp_path: Optional[str] = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(audio_bytes)
                    temp_path = tmp.name
                sarvam_out = sarvam_fn(temp_path)
            finally:
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)

            codemix = sarvam_out.get("codemix")
            english = sarvam_out.get("english")
            text = (english or codemix or "").strip()
            if not text:
                raise RuntimeError(
                    sarvam_out.get("error") or "Sarvam transcription returned empty text"
                )
            confidence = float(sarvam_out.get("confidence", 0.85))
            record = TranscriptionRecord(
                text=text,
                taint=TaintLabel.USER_VOICE,
                confidence=confidence,
                language_code=lang.value,
                source_verified=bool(source_verified),
                session_id=session_id,
                request_id=str(uuid.uuid4()),
                codemix_text=codemix,
                english_translation=english,
                backend="sarvam_saaras_v4",
            )
            return self._finalize_result(record, speech_rate=speech_rate)

        # Otherwise use local VoiceAPI browser bridge
        sec_record = await self.voice_api.transcribe_audio(audio_bytes, lang)
        record = TranscriptionRecord(
            text=sec_record.text,
            taint=TaintLabel.USER_VOICE,
            confidence=sec_record.confidence,
            language_code=sec_record.language.value,
            source_verified=bool(source_verified),
            session_id=session_id,
            request_id=str(uuid.uuid4()),
            backend="voice_api_bridge",
        )
        return self._finalize_result(record, speech_rate=speech_rate)

    def _finalize_result(
        self, record: TranscriptionRecord, speech_rate: str
    ) -> VoiceGatewayResult:
        needs_readback = self.should_trigger_readback(record)
        prompt = (
            self.readback_template.format(text=record.text) if needs_readback else None
        )
        return VoiceGatewayResult(
            record=record,
            readback_required=needs_readback,
            readback_prompt=prompt,
            tts_hints=self.build_tts_hints(record.language_code, speech_rate),
        )

    @staticmethod
    def build_tts_hints(language_code: str, speech_rate: str = "normal") -> Dict[str, Any]:
        """Return TTS priority order & rate tuning per DESIGN.md Section 10."""
        rate_numeric = {"slow": 0.82, "normal": 1.0, "fast": 1.2}.get(speech_rate, 1.0)
        return {
            "language_code": language_code,
            "speech_rate": speech_rate,
            "numeric_rate": rate_numeric,
            "priority": [
                "browser_speech_synthesis",
                "piper_onnx" if language_code in ("en-US", "hi-IN") else "mms_tts_tam",
                "facebook/mms-tts-tam" if language_code == "ta-IN" else "piper_onnx",
            ],
        }
