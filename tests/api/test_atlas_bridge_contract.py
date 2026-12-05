"""Drift-lock contract test: atlas_bridge/adaptix_mcp.py <-> FastAPI backend.

AdaptixConnect (Hermes MCP on VM 1) calls these routes with the exact payloads
reproduced below. If a route/model/response field changes shape without this
test being updated, the Telegram bridge breaks only at demo time — this file
exists to make that drift impossible to merge quietly.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


CHAT = "/chat"
VOICE = "/voice"
CONFIRM = "/confirm"
MEMORY = "/memory/entries"
ACTIVITY = "/activity"
STATUS = "/health"
SID = "atlas-bridge-contract"


def test_health_open_and_shape(client):
    r = client.get(STATUS)
    assert r.status_code == 200
    assert "status" in r.json()


def test_chat_bridge_payload_accepted(client):
    # Exact body from adaptix_chat() in atlas_bridge/adaptix_mcp.py.
    payload = {
        "session_id": SID,
        "message": "when is my thesis due?",
        "modality": "text",
        "language_code": "en-US",
    }
    r = client.post(CHAT, json=payload)
    assert r.status_code == 200
    # Fields the bridge formats via _fmt() must exist.
    body = r.json()
    for key in (
        "response",
        "session_id",
        "requires_confirmation",
        "decision_type",
        "confirmation_id",
        "frozen",
        "canary_tripped",
    ):
        assert key in body, f"chat response lost field {key!r}"


def test_confirm_bridge_payload_accepted(client):
    # Seed a pending privileged action via the deterministic planner first.
    chat = client.post(
        CHAT,
        json={
            "session_id": SID,
            "message": "please send an email to professor@university.edu about my thesis",
            "modality": "text",
            "language_code": "en-US",
        },
    )
    assert chat.status_code == 200
    cid = chat.json().get("confirmation_id") or chat.json().get("action_id")
    if not cid:
        pytest.skip("deterministic planner produced no AUTHORIZE gate for seed")
    # Exact body from adaptix_confirm() in atlas_bridge/adaptix_mcp.py.
    payload = {
        "session_id": SID,
        "confirmation_id": cid,
        "effective_action_id": cid,
        "decision": "approve",
        "auth_phrase": None,
    }
    r = client.post(CONFIRM, json=payload)
    assert r.status_code == 200
    body = r.json()
    for key in ("status", "executed", "result"):
        assert key in body, f"confirm response lost field {key!r}"


def test_memory_entries_bridge_shape(client):
    r = client.get(MEMORY, params={"session_id": SID})
    assert r.status_code == 200
    body = r.json()
    for key in ("session_id", "entries", "total_keys"):
        assert key in body, f"memory response lost field {key!r}"
    assert body["session_id"] == SID


def test_activity_bridge_shape(client):
    r = client.get(ACTIVITY, params={"session_id": SID})
    assert r.status_code == 200
    body = r.json()
    for key in ("chain_valid", "events"):
        assert key in body, f"activity response lost field {key!r}"
    assert isinstance(body["events"], list)


def test_voice_bridge_form_fields_accepted(client):
    # adaptix_voice() posts a multipart form with exactly these five fields.
    r = client.post(
        VOICE,
        data={
            "session_id": SID,
            "transcript": "please send the reminder to professor",
            "confidence": "0.85",
            "language_code": "en-US",
            "source_verified": "true",
        },
    )
    assert r.status_code == 200
    body = r.json()
    # Voice-origin privileged actions must demand the strict AUTHORIZE gate
    # fields the bridge relays to the Telegram user.
    for key in (
        "response",
        "requires_confirmation",
        "decision_type",
        "confirmation_id",
    ):
        assert key in body, f"voice response lost field {key!r}"
