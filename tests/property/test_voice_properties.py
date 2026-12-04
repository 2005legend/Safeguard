import asyncio

from hypothesis import given, strategies as st

from security_hardening.voice.api import Language, VoiceAPI
from security_hardening.voice.config_parser import (
    LanguageConfig,
    LanguageConfigPrettyPrinter,
    VoiceConfigParser,
)


# Feature: security-hardening-fixes, Property 1: Non-English Audio Handling
@given(language=st.sampled_from([Language.TAMIL, Language.HINDI]))
def test_property_1_non_english_audio_handling(language):
    """For any non-English language, transcription configures that language
    code and never raises.

    Validates: Requirements 1.1
    """
    calls = []

    def bridge(audio_blob, language_code):
        calls.append(language_code)
        return {"transcript": "transcribed text", "confidence": 0.8}

    api = VoiceAPI(browser_bridge=bridge)

    record = asyncio.run(api.transcribe_audio(b"audio", language))

    assert calls == [language.value]
    assert record.language is language
    assert record.text == "transcribed text"


# Feature: security-hardening-fixes, Property 2: Confidence Score Preservation
@given(
    confidence=st.floats(
        min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False
    )
)
def test_property_2_confidence_preservation(confidence):
    """For any recognition confidence, the record preserves the exact value.

    Validates: Requirements 1.3, 1.4
    """
    api = VoiceAPI(
        browser_bridge=lambda audio, lang: {
            "transcript": "text",
            "confidence": confidence,
        }
    )

    record = asyncio.run(api.transcribe_audio(b"audio", Language.TAMIL))

    assert record.confidence == confidence
    assert record.language_probability == confidence


# Feature: security-hardening-fixes, Property 3: Language Config Round-Trip
@given(
    code=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-",
        min_size=1,
        max_size=8,
    ),
    name=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ ",
        min_size=1,
        max_size=20,
    ),
    threshold=st.floats(
        min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False
    ),
)
def test_property_3_language_config_round_trip(code, name, threshold):
    """Parse(print(parse(print(config)))) preserves the config.

    Validates: Requirements 8.4
    """
    original = LanguageConfig(
        code=code, name=name, confidence_threshold=threshold
    )
    printer = LanguageConfigPrettyPrinter()
    parser = VoiceConfigParser()

    reparsed = parser.parse(printer.format(original))

    assert reparsed == original
