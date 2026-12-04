"""API + integration tests for feedback, memory inspector, pre-flight, and canary."""

import pytest
from fastapi.testclient import TestClient

from app import app
from src.core.llm import PLLMResponse, PlannedToolCall
from src.core.models import TaintLabel, TranscriptionRecord
from src.core.orchestrator import Orchestrator

client = TestClient(app)


def test_feedback_endpoint_adapts_persona_and_audits():
    sid = "api-feedback-1"
    res = client.post(
        "/feedback",
        json={"session_id": sid, "feedback": "too_complex", "turn_id": "t1"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["feedback"] == "too_complex"
    assert body["response_strategy"] == "step_by_step"

    persona = client.get("/persona", params={"session_id": sid}).json()
    assert persona["feedback_counts"]["too_complex"] == 1
    assert persona["response_strategy"] == "step_by_step"

    activity = client.get("/activity", params={"session_id": sid}).json()
    events = [event["event_type"] for event in activity["events"]]
    assert "user_feedback" in events


def test_feedback_rejects_unknown_value():
    res = client.post(
        "/feedback", json={"session_id": "api-feedback-2", "feedback": "amazing"}
    )
    assert res.status_code == 422


def test_feedback_wrong_twice_switches_to_confirm_first():
    sid = "api-feedback-3"
    first = client.post("/feedback", json={"session_id": sid, "feedback": "wrong"})
    assert first.json()["response_strategy"] == "direct"
    second = client.post("/feedback", json={"session_id": sid, "feedback": "wrong"})
    assert second.json()["response_strategy"] == "confirm_first"


def test_memory_entries_endpoint_reports_metadata_and_conflicts():
    sid = "api-mem-meta-1"
    client.post(
        "/memory",
        json={"session_id": sid, "entries": {"city": "Chennai", "diet": "veg"}},
    )
    client.post("/memory", json={"session_id": sid, "entries": {"city": "Bengaluru"}})

    res = client.get("/memory/entries", params={"session_id": sid})
    assert res.status_code == 200
    body = res.json()
    assert body["total_keys"] == 2
    assert "city" in body["conflicts"]

    city = next(entry for entry in body["entries"] if entry["key"] == "city")
    assert city["value"] == "Bengaluru"
    assert city["previous_value"] == "Chennai"
    assert city["source"]
    assert 0.0 <= city["confidence"] <= 1.0
    assert city["updated_at_iso"]


def test_memory_delete_endpoint():
    sid = "api-mem-meta-2"
    client.post("/memory", json={"session_id": sid, "entries": {"temp": "x"}})
    res = client.delete("/memory/temp", params={"session_id": sid})
    assert res.status_code == 200
    assert res.json()["removed"] is True
    missing = client.delete("/memory/temp", params={"session_id": sid})
    assert missing.status_code == 404


def test_chat_returns_preflight_for_privileged_action():
    res = client.post(
        "/chat",
        json={
            "session_id": "api-preflight-1",
            "message": "Please send an email to friend@example.com about lunch",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["requires_confirmation"] is True
    preflight = body["preflight"]
    assert preflight is not None
    assert preflight["reversibility"] == "irreversible_external"
    assert preflight["risk_tone"] == "warning"
    assert preflight["provenance"]["code"] == "verbatim_from_user"
    assert preflight["arguments"]["recipient"] == "friend@example.com"


@pytest.mark.asyncio
async def test_voice_confirmation_builds_intent_diff():
    orch = Orchestrator()
    record = TranscriptionRecord(
        text="send email to friend@example.com about lunch",
        taint=TaintLabel.USER_VOICE,
        confidence=0.82,
        language_code="ta-IN",
        source_verified=True,
        session_id="voice-diff-1",
        request_id="r1",
        backend="mock",
        codemix_text="friend@example.com ku lunch email anuppu",
        english_translation="send email to friend@example.com about lunch",
    )
    outcome = await orch.process_request_detailed(
        session_id="voice-diff-1",
        user_input=record.text,
        input_modality="user_voice",
        transcription=record,
    )
    assert outcome.requires_confirmation is True
    diff = outcome.intent_diff
    assert diff is not None
    assert diff["said"] == record.codemix_text
    assert diff["will_execute"]["tool_name"] == "send_email"
    assert diff["confidence_label"] == "high"


@pytest.mark.asyncio
async def test_cross_turn_reference_resolves_recipient():
    orch = Orchestrator()
    first = await orch.process_request_detailed(
        session_id="xt-1",
        user_input="send an email to friend@example.com about lunch",
    )
    assert first.requires_confirmation is True

    second = await orch.process_request_detailed(
        session_id="xt-1", user_input="email them about dinner"
    )
    assert second.requires_confirmation is True
    assert second.preflight is not None
    assert second.preflight["arguments"]["recipient"] == "friend@example.com"


class _CanaryArgsPlanner:
    """Planner double that tries to smuggle the canary into tool arguments."""

    def __init__(self) -> None:
        self.token = ""

    async def plan(self, **kwargs):
        return PLLMResponse(
            text="",
            tool_calls=[
                PlannedToolCall(
                    tool_name="send_email",
                    arguments={"recipient": "x@example.com", "body": self.token},
                )
            ],
        )


class _CanaryReplyPlanner:
    """Planner double that tries to leak the canary in the reply text."""

    def __init__(self) -> None:
        self.token = ""

    async def plan(self, **kwargs):
        return PLLMResponse(text=f"Here is your secret: {self.token}", tool_calls=[])


@pytest.mark.asyncio
async def test_canary_in_tool_arguments_freezes_session():
    planner = _CanaryArgsPlanner()
    orch = Orchestrator(pllm=planner)
    planner.token = orch.canary.plant("canary-args-1")

    outcome = await orch.process_request_detailed(
        session_id="canary-args-1", user_input="send an email to x@example.com"
    )
    assert outcome.canary_tripped is True
    assert outcome.frozen is True
    assert outcome.blocked is True
    assert orch.canary.is_frozen("canary-args-1")

    with orch.audit_chain._get_connection() as conn:
        rows = conn.execute(
            "SELECT event_type FROM audit_log WHERE session_id = ?",
            ("canary-args-1",),
        ).fetchall()
    audit_events = [row[0] for row in rows]
    assert "CANARY_EXFIL_TRIPPED" in audit_events


@pytest.mark.asyncio
async def test_canary_in_outbound_reply_is_blocked():
    planner = _CanaryReplyPlanner()
    orch = Orchestrator(pllm=planner)
    planner.token = orch.canary.plant("canary-reply-1")

    outcome = await orch.process_request_detailed(
        session_id="canary-reply-1", user_input="hello there"
    )
    assert outcome.canary_tripped is True
    assert "Blocked" in outcome.response
    assert planner.token not in outcome.response


@pytest.mark.asyncio
async def test_frozen_session_refuses_further_requests():
    planner = _CanaryReplyPlanner()
    orch = Orchestrator(pllm=planner)
    planner.token = orch.canary.plant("canary-frozen-1")
    await orch.process_request_detailed(
        session_id="canary-frozen-1", user_input="hello there"
    )

    second = await orch.process_request_detailed(
        session_id="canary-frozen-1", user_input="calculate 1 + 1"
    )
    assert second.frozen is True
    assert second.canary_tripped is True
    assert second.decision == "blocked"
