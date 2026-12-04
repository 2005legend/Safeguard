"""Full-surface integration flow through the real FastAPI routes.

Unlike the unit tests, this walks the same sequence a browser session does:
chat -> pre-flight -> confirm/reject -> feedback -> memory inspector -> voice
intent diff -> cross-turn reference, all through the app's HTTP layer.
"""

from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def test_full_conversation_flow_end_to_end():
    session = "flow-e2e-1"

    # 1. Deterministic answer path
    calc = client.post(
        "/chat", json={"session_id": session, "message": "calculate 1000 * 2"}
    )
    assert calc.status_code == 200
    assert "2000" in calc.json()["response"]

    # 2. Privileged action carries pre-flight metadata and asks to confirm
    email = client.post(
        "/chat",
        json={
            "session_id": session,
            "message": "Please send an email to friend@example.com about lunch",
        },
    ).json()
    assert email["requires_confirmation"] is True
    preflight = email["preflight"]
    assert preflight["reversibility"] == "irreversible_external"
    assert preflight["blast_radius"] == "external_recipient"
    assert preflight["can_undo"] is False
    assert preflight["provenance"]["code"] == "verbatim_from_user"
    assert preflight["arguments"]["recipient"] == "friend@example.com"

    # 3. Approve executes the pending action
    approve = client.post(
        "/confirm",
        json={
            "session_id": session,
            "confirmation_id": email["confirmation_id"],
            "decision": "approve",
        },
    ).json()
    assert approve["status"] == "success"
    assert approve["executed"] is True

    # 4. Reject path on a fresh action
    reject_req = client.post(
        "/chat",
        json={
            "session_id": "flow-e2e-reject",
            "message": "send an email to reject@example.com saying no thanks",
        },
    ).json()
    reject = client.post(
        "/confirm",
        json={
            "session_id": "flow-e2e-reject",
            "confirmation_id": reject_req["confirmation_id"],
            "decision": "reject",
        },
    ).json()
    assert reject["status"] == "rejected"
    assert reject["executed"] is False

    # 5. Feedback adapts the persona and is audited
    feedback = client.post(
        "/feedback",
        json={"session_id": session, "feedback": "too_complex", "turn_id": "t1"},
    )
    assert feedback.status_code == 200
    assert feedback.json()["response_strategy"] == "step_by_step"
    persona = client.get("/persona", params={"session_id": session}).json()
    assert persona["response_strategy"] == "step_by_step"
    assert persona["feedback_counts"]["too_complex"] == 1
    events = {
        e["event_type"]
        for e in client.get("/activity", params={"session_id": session}).json()["events"]
    }
    assert "user_feedback" in events

    # 6. Memory inspector: metadata, contradiction, then forget
    mem_session = "flow-e2e-mem"
    client.post(
        "/memory",
        json={"session_id": mem_session, "entries": {"city": "Chennai"}},
    )
    client.post(
        "/memory",
        json={"session_id": mem_session, "entries": {"city": "Bengaluru"}},
    )
    entries = client.get(
        "/memory/entries", params={"session_id": mem_session}
    ).json()
    city = next(e for e in entries["entries"] if e["key"] == "city")
    assert city["value"] == "Bengaluru"
    assert city["previous_value"] == "Chennai"
    assert city["conflict"] is True
    assert "city" in entries["conflicts"]
    assert client.delete("/memory/city", params={"session_id": mem_session}).json()[
        "removed"
    ] is True

    # 7. Voice transcript path produces the bilingual intent diff
    voice = client.post(
        "/voice",
        data={
            "session_id": "flow-e2e-voice",
            "transcript": "send email to friend@example.com about lunch",
            "confidence": "0.9",
            "language_code": "ta-IN",
            "source_verified": "true",
        },
    )
    assert voice.status_code == 200
    voice_body = voice.json()
    assert voice_body["requires_confirmation"] is True
    diff = voice_body["intent_diff"]
    assert diff["will_execute"]["tool_name"] == "send_email"
    assert diff["confidence_label"] == "high"

    # 8. Cross-turn pronoun resolution reuses the earlier recipient
    client.post(
        "/chat",
        json={
            "session_id": "flow-e2e-xt",
            "message": "send an email to xt@example.com about lunch",
        },
    )
    second = client.post(
        "/chat",
        json={"session_id": "flow-e2e-xt", "message": "email them about dinner"},
    ).json()
    assert second["requires_confirmation"] is True
    assert second["preflight"]["arguments"]["recipient"] == "xt@example.com"

    # 9. Input validation still fails closed
    assert (
        client.post(
            "/feedback", json={"session_id": session, "feedback": "amazing"}
        ).status_code
        == 422
    )
