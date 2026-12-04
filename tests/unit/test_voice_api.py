import asyncio

import pytest

from security_hardening.voice.api import Language, TranscriptionRecord, VoiceAPI


def _run(coro):
    return asyncio.run(coro)


def _bridge(result, calls):
    def bridge(audio_blob, language_code):
        calls.append((audio_blob, language_code))
        return result

    return bridge


def test_tamil_audio_uses_ta_in_and_preserves_confidence():
    calls = []
    api = VoiceAPI(
        browser_bridge=_bridge(
            {"transcript": "vanakkam", "confidence": 0.62}, calls
        )
    )

    record = _run(api.transcribe_audio(b"audio", Language.TAMIL))

    assert calls == [(b"audio", "ta-IN")]
    assert record.text == "vanakkam"
    assert record.language is Language.TAMIL
    assert record.confidence == 0.62
    assert record.language_probability == 0.62


def test_hindi_audio_uses_hi_in():
    calls = []
    api = VoiceAPI(
        browser_bridge=_bridge(
            {"transcript": "namaste", "confidence": 0.71}, calls
        )
    )

    record = _run(api.transcribe_audio(b"audio", Language.HINDI))

    assert calls[0][1] == "hi-IN"
    assert record.language is Language.HINDI
    assert record.confidence == 0.71


def test_default_language_is_used_when_none_given():
    calls = []
    api = VoiceAPI(
        default_language=Language.TAMIL,
        browser_bridge=_bridge(
            {"transcript": "vanakkam", "confidence": 0.9}, calls
        ),
    )

    record = _run(api.transcribe_audio(b"audio"))

    assert calls[0][1] == "ta-IN"
    assert record.language is Language.TAMIL


def test_confidence_is_not_hardcoded_to_085():
    api = VoiceAPI(
        browser_bridge=lambda audio, lang: {
            "transcript": "hello",
            "confidence": 0.9123,
        }
    )

    record = _run(api.transcribe_audio(b"audio", Language.ENGLISH))

    assert record.confidence == 0.9123
    assert record.language_probability == 0.9123


def test_async_browser_bridge_is_supported():
    async def bridge(audio, lang):
        return {"transcript": "vanakkam", "confidence": 0.8}

    api = VoiceAPI(browser_bridge=bridge)

    record = _run(api.transcribe_audio(b"audio", Language.TAMIL))

    assert record.confidence == 0.8


def test_readback_thresholds_per_language():
    api = VoiceAPI(browser_bridge=lambda audio, lang: {})

    tamil_below = TranscriptionRecord("x", 0.54, Language.TAMIL, 0.54)
    tamil_at = TranscriptionRecord("x", 0.55, Language.TAMIL, 0.55)
    tamil_above = TranscriptionRecord("x", 0.56, Language.TAMIL, 0.56)
    english_above = TranscriptionRecord("x", 0.69, Language.ENGLISH, 0.69)

    assert api.should_trigger_readback(tamil_below) is True
    assert api.should_trigger_readback(tamil_at) is False
    assert api.should_trigger_readback(tamil_above) is False
    assert api.should_trigger_readback(english_above) is True


def test_low_confidence_triggers_readback_prompt():
    api = VoiceAPI(
        browser_bridge=lambda audio, lang: {
            "transcript": "vanakkam",
            "confidence": 0.40,
        }
    )

    record = _run(api.transcribe_audio(b"audio", Language.TAMIL))

    assert api.should_trigger_readback(record) is True
    assert "vanakkam" in api.readback_prompt(record)


def test_missing_browser_bridge_raises():
    api = VoiceAPI()

    with pytest.raises(RuntimeError, match="bridge"):
        _run(api.transcribe_audio(b"audio", Language.TAMIL))


def test_malformed_bridge_result_raises():
    api = VoiceAPI(browser_bridge=lambda audio, lang: {"transcript": "x"})

    with pytest.raises(ValueError, match="confidence"):
        _run(api.transcribe_audio(b"audio", Language.ENGLISH))


def test_confidence_out_of_range_raises():
    api = VoiceAPI(
        browser_bridge=lambda audio, lang: {
            "transcript": "x",
            "confidence": 1.5,
        }
    )

    with pytest.raises(ValueError, match="out of range"):
        _run(api.transcribe_audio(b"audio", Language.ENGLISH))


def test_readback_can_be_disabled_via_constructor():
    api = VoiceAPI(
        browser_bridge=lambda audio, lang: {}, readback_enabled=False
    )

    low_confidence = TranscriptionRecord("x", 0.10, Language.TAMIL, 0.10)

    assert api.should_trigger_readback(low_confidence) is False


def test_readback_enabled_by_default_from_config():
    api = VoiceAPI(browser_bridge=lambda audio, lang: {})

    assert api.readback_enabled is True
