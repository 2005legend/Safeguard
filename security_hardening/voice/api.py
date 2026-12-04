"""Voice API using the browser Web Speech API (local transcription)."""

import inspect
from dataclasses import dataclass
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, Optional, Union

from ..config import load_config_if_exists

BrowserBridge = Callable[[bytes, str], Union[Dict[str, Any], Awaitable[Dict[str, Any]]]]


class Language(Enum):
    ENGLISH = "en-US"
    TAMIL = "ta-IN"
    HINDI = "hi-IN"


DEFAULT_CONFIDENCE_THRESHOLDS: Dict[Language, float] = {
    Language.ENGLISH: 0.70,
    Language.TAMIL: 0.55,
    Language.HINDI: 0.55,
}

DEFAULT_READBACK_TEMPLATE = "I heard: {text}. Is that correct?"


@dataclass(frozen=True)
class TranscriptionRecord:
    text: str
    confidence: float
    language: Language
    language_probability: float


class VoiceAPI:
    """Transcribes audio locally via an injected browser SpeechRecognition bridge.

    The bridge is a callable ``(audio_blob, language_code) -> {'transcript', 'confidence'}``
    (sync or async). It represents the browser's native Web Speech API; no
    audio ever leaves the client and no third-party transcription service is
    contacted.
    """

    def __init__(
        self,
        default_language: Optional[Language] = None,
        browser_bridge: Optional[BrowserBridge] = None,
        confidence_thresholds: Optional[Dict[Language, float]] = None,
        readback_template: Optional[str] = None,
        readback_enabled: Optional[bool] = None,
    ) -> None:
        self.default_language = default_language or self._load_default_language()
        self.browser_bridge = browser_bridge
        self.confidence_threshold = self._load_thresholds()
        if confidence_thresholds:
            self.confidence_threshold.update(confidence_thresholds)
        self.readback_template = readback_template or self._load_readback_template()
        self.readback_enabled = (
            self._load_readback_enabled()
            if readback_enabled is None
            else bool(readback_enabled)
        )

    @staticmethod
    def _load_default_language() -> Language:
        try:
            config = load_config_if_exists("voice_config.yaml")
        except Exception:  # noqa: BLE001
            return Language.ENGLISH
        code = ((config or {}).get("voice") or {}).get("default_language")
        try:
            return Language(code)
        except (TypeError, ValueError):
            return Language.ENGLISH

    @staticmethod
    def _load_thresholds() -> Dict[Language, float]:
        thresholds = dict(DEFAULT_CONFIDENCE_THRESHOLDS)
        try:
            config = load_config_if_exists("voice_config.yaml")
        except Exception:  # noqa: BLE001 - config is optional at runtime
            return thresholds
        entries = ((config or {}).get("voice") or {}).get("supported_languages") or []
        for entry in entries:
            try:
                language = Language(entry["code"])
            except (KeyError, ValueError):
                continue
            try:
                thresholds[language] = float(entry["confidence_threshold"])
            except (KeyError, TypeError, ValueError):
                continue
        return thresholds

    @staticmethod
    def _load_readback_template() -> str:
        try:
            config = load_config_if_exists("voice_config.yaml")
        except Exception:  # noqa: BLE001
            return DEFAULT_READBACK_TEMPLATE
        readback = ((config or {}).get("voice") or {}).get("readback") or {}
        return readback.get("prompt_template") or DEFAULT_READBACK_TEMPLATE

    @staticmethod
    def _load_readback_enabled() -> bool:
        try:
            config = load_config_if_exists("voice_config.yaml")
        except Exception:  # noqa: BLE001
            return True
        readback = ((config or {}).get("voice") or {}).get("readback") or {}
        return bool(readback.get("enabled", True))

    async def transcribe_audio(
        self,
        audio_blob: bytes,
        language: Optional[Language] = None,
    ) -> TranscriptionRecord:
        """Transcribe audio with the browser engine for the requested language.

        Raises:
            ValueError: if the language is unsupported or the bridge result is malformed.
            RuntimeError: if no browser bridge is configured.
        """
        lang = language or self.default_language
        if not isinstance(lang, Language):
            raise ValueError(f"Unsupported language: {language!r}")

        result = await self._call_browser_api(audio_blob, lang.value)

        if not isinstance(result, dict):
            raise ValueError("Browser speech bridge returned an invalid result")
        if "transcript" not in result or "confidence" not in result:
            raise ValueError(
                "Browser speech bridge result must contain 'transcript' and 'confidence'"
            )

        confidence = float(result["confidence"])
        if not 0.0 <= confidence <= 1.0:
            raise ValueError(f"Confidence score out of range: {confidence}")

        return TranscriptionRecord(
            text=str(result["transcript"]),
            confidence=confidence,
            language=lang,
            language_probability=confidence,
        )

    def should_trigger_readback(self, record: TranscriptionRecord) -> bool:
        """True when confidence is below the language-specific threshold."""
        if not self.readback_enabled:
            return False
        threshold = self.confidence_threshold.get(record.language)

        if threshold is None:
            return False
        return record.confidence < threshold

    def readback_prompt(self, record: TranscriptionRecord) -> str:
        return self.readback_template.format(text=record.text)

    async def _call_browser_api(
        self, audio_blob: bytes, language_code: str
    ) -> Dict[str, Any]:
        if self.browser_bridge is None:
            raise RuntimeError(
                "No browser speech bridge configured; VoiceAPI requires a "
                "SpeechRecognition bridge to transcribe audio"
            )

        result = self.browser_bridge(audio_blob, language_code)
        if inspect.isawaitable(result):
            result = await result
        return result
