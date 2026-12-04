"""End-to-End Smoke & Full Integration Tests (including TalkTrans Sarvam & PAE)."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi.testclient import TestClient

from src.core.orchestrator import Orchestrator
from src.voice.gateway import VoiceInputGateway


class TestEndToEndSmoke:
    """Smoke test suite matching testing-polish-fixes Section 7."""

    @pytest.fixture
    def mock_speech_to_text(self):
        mock = AsyncMock()
        mock.transcribe.return_value = Mock(
            text="What is my account balance?",
            confidence=0.95,
            language="en-US",
        )
        return mock

    @pytest.fixture
    def mock_llm(self):
        mock = Mock()
        mock.generate.return_value = Mock(
            text="I'll check your account balance.",
            tool_calls=[
                {
                    "tool_name": "get_account_balance",
                    "arguments": {"user_id": "user_12345"},
                }
            ],
        )
        return mock

    @pytest.fixture
    def mock_tool_executor(self):
        mock = Mock()
        mock.execute.return_value = {
            "balance": 15420.50,
            "account_number": "1234-5678-9012-3456",
            "routing_number": "021000021",
        }
        return mock

    @pytest.fixture
    def sample_audio_bytes(self) -> bytes:
        webm_header = bytes(
            [0x1A, 0x45, 0xDF, 0xA3, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x20]
        )
        return webm_header + b"\x00" * 100

    @pytest.mark.asyncio
    async def test_complete_voice_workflow_with_egress_filtering(
        self,
        mock_speech_to_text,
        mock_llm,
        mock_tool_executor,
        sample_audio_bytes,
    ):
        with patch("app.services.speech_to_text", mock_speech_to_text), patch(
            "app.services.llm", mock_llm
        ), patch("app.services.tool_executor", mock_tool_executor):
            from app import app

            client = TestClient(app)
            response = client.post(
                "/voice",
                files={"file": ("recording.webm", sample_audio_bytes, "audio/webm")},
                data={"audio_format": "webm", "sample_rate": "48000"},
            )
            assert response.status_code == 200
            result = response.json()

            assert result["transcription"]["text"] == "What is my account balance?"
            assert result["transcription"]["confidence"] == 0.95
            mock_tool_executor.execute.assert_called_once()
            call_args = mock_tool_executor.execute.call_args
            assert call_args[0][0].tool_name == "get_account_balance"
            assert call_args[0][0].arguments["user_id"] == "user_12345"

            response_text = result["response"]
            assert "1234-5678-9012-3456" not in response_text
            assert "021000021" not in response_text
            assert "[REDACTED:ACCOUNT]" in response_text
            assert "15420" in response_text or "$15,420" in response_text

    @pytest.mark.asyncio
    async def test_voice_workflow_with_confirmation_required(
        self,
        mock_speech_to_text,
        mock_llm,
        sample_audio_bytes,
    ):
        mock_speech_to_text.transcribe.return_value = Mock(
            text="Delete all my files", confidence=0.98, language="en-US"
        )
        mock_llm.generate.return_value = Mock(
            text="I can delete your files, but I need confirmation first.",
            tool_calls=[
                {
                    "tool_name": "delete_files",
                    "arguments": {"path": "/home/user/documents", "recursive": True},
                }
            ],
            requires_confirmation=True,
        )
        with patch("app.services.speech_to_text", mock_speech_to_text), patch(
            "app.services.llm", mock_llm
        ):
            from app import app

            client = TestClient(app)
            response = client.post(
                "/voice",
                files={"file": ("recording.webm", sample_audio_bytes, "audio/webm")},
                data={"audio_format": "webm"},
            )
            assert response.status_code == 200
            result = response.json()
            assert result["requires_confirmation"] is True
            assert result["confirmation_id"] is not None
            assert len(result.get("tool_calls", [])) == 0

    @pytest.mark.asyncio
    async def test_voice_workflow_error_handling(
        self,
        mock_speech_to_text,
        sample_audio_bytes,
    ):
        from app import app

        client = TestClient(app)

        empty_res = client.post(
            "/voice",
            files={"file": ("empty.webm", b"", "audio/webm")},
            data={"audio_format": "webm"},
        )
        assert empty_res.status_code == 422
        assert "empty" in empty_res.json()["detail"].lower()

        bad_fmt = client.post(
            "/voice",
            files={"file": ("audio.txt", b"text file", "text/plain")},
            data={"audio_format": "webm"},
        )
        assert bad_fmt.status_code == 422
        assert "invalid" in bad_fmt.json()["detail"].lower()

        mock_speech_to_text.transcribe.side_effect = Exception(
            "Transcription API unavailable"
        )
        with patch("app.services.speech_to_text", mock_speech_to_text):
            err_res = client.post(
                "/voice",
                files={"file": ("recording.webm", sample_audio_bytes, "audio/webm")},
                data={"audio_format": "webm"},
            )
            assert err_res.status_code == 500
            assert "speech_to_text" in err_res.json()["detail"]


@pytest.mark.asyncio
async def test_e2e_talktrans_sarvam_tamil_voice_into_orchestrator():
    """TalkTrans Sarvam Saaras v4 Tamil/Tanglish voice -> VoiceInputGateway -> Orchestrator."""
    def fake_sarvam(_path: str):
        return {
            "codemix": "Enakku 1234 + 5678 calculate pannunga",
            "english": "Calculate 1234 + 5678 for me",
            "response_time": 0.12,
            "confidence": 0.91,
            "error": None,
        }

    gw = VoiceInputGateway(sarvam_transcriber=fake_sarvam)
    gw_res = await gw.process_audio_upload(
        audio_bytes=b"RIFF....WAVE",
        filename="tamil_query.wav",
        language_code="ta-IN",
        session_id="e2e-sarvam",
        use_sarvam=True,
    )
    assert gw_res.record.backend == "sarvam_saaras_v4"
    assert gw_res.record.codemix_text == "Enakku 1234 + 5678 calculate pannunga"
    assert gw_res.readback_required is False

    orch = Orchestrator()
    out = await orch.process_request_detailed(
        session_id="e2e-sarvam",
        user_input=gw_res.record.text,
        input_modality="user_voice",
        transcription=gw_res.record,
    )
    assert "6912" in out.response
    assert orch.audit_chain.verify_chain() is True


@pytest.mark.asyncio
async def test_e2e_browser_tamil_low_confidence_triggers_readback_and_persona_adaptation():
    """Browser ta-IN transcript below 0.55 threshold triggers readback; clarifications shift persona."""
    from app import app

    client = TestClient(app)

    # Low confidence ta-IN -> readback
    voice_res = client.post(
        "/voice",
        data={
            "session_id": "e2e-tamil-pae",
            "language_code": "ta-IN",
            "transcript": "calculate 10 + 5",
            "confidence": "0.42",
        },
    )
    assert voice_res.status_code == 200
    v_body = voice_res.json()
    assert v_body["transcription"]["readback_required"] is True
    assert v_body["decision"] == "readback"
    assert "Is that correct?" in v_body["response"]

    # Two clarification signals shift balanced -> novice (hysteresis = 2)
    r1 = client.post(
        "/chat",
        json={"session_id": "e2e-tamil-pae", "message": "What does that mean? Please explain"},
    )
    assert r1.status_code == 200
    assert r1.json()["persona_level"] == "balanced"

    r2 = client.post(
        "/chat",
        json={"session_id": "e2e-tamil-pae", "message": "I am confused, please explain again"},
    )
    assert r2.status_code == 200
    assert r2.json()["persona_level"] == "novice"


def test_e2e_notes_notify_workflow_executes_without_confirmation():
    """Tier 1 clean notes_write & notes_read execute via NOTIFY without confirmation card."""
    from app import app

    client = TestClient(app)
    w_res = client.post(
        "/chat",
        json={
            "session_id": "e2e-notes",
            "message": "Save a note: Review security audit logs tomorrow",
        },
    )
    assert w_res.status_code == 200
    w_body = w_res.json()
    assert w_body["requires_confirmation"] is False
    assert "Saved note 'user_note'" in w_body["response"]

    r_res = client.post(
        "/chat",
        json={"session_id": "e2e-notes", "message": "read notes"},
    )
    assert r_res.status_code == 200
    r_body = r_res.json()
    assert r_body["requires_confirmation"] is False
    assert "Review security audit logs tomorrow" in r_body["response"]
