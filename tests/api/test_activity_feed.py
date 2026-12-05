"""Activity feed tests: unified Telegram-style dashboard mirror of turns."""

import pytest
from fastapi.testclient import TestClient

from app import app
from src.core import activity_feed

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_feed():
    activity_feed.clear_all()
    yield
    activity_feed.clear_all()


def test_chat_turn_appears_in_feed():
    chat_res = client.post(
        "/chat",
        json={"session_id": "feed-s1", "message": "calculate 1000 * 2"},
    )
    assert chat_res.status_code == 200

    feed = client.get("/activity/feed", params={"session_id": "feed-s1"})
    assert feed.status_code == 200
    body = feed.json()
    assert body["session_id"] == "feed-s1"
    assert body["count"] == 2

    kinds = [e["kind"] for e in body["events"]]
    assert kinds == ["assistant_reply", "user_message"]  # newest first

    user_event = body["events"][1]
    assert user_event["origin"] == "web"
    assert "calculate 1000 * 2" in user_event["text"]
    assert user_event["session_id"] == "feed-s1"

    bot_event = body["events"][0]
    assert bot_event["origin"] == "web"
    assert bot_event["text"]
    assert bot_event["meta"]["decision"]
    assert set(bot_event.keys()) >= {"ts", "session_id", "origin", "kind", "text", "meta"}


def test_confirm_produces_approval_request_and_result_events():
    chat_res = client.post(
        "/chat",
        json={
            "session_id": "feed-s2",
            "message": "please send an email to professor@university.edu about my thesis",
        },
    )
    assert chat_res.status_code == 200
    body = chat_res.json()
    assert body["requires_confirmation"] is True
    cid = body["confirmation_id"]
    assert cid

    kinds = [e["kind"] for e in client.get(
        "/activity/feed", params={"session_id": "feed-s2"}
    ).json()["events"]]
    assert "approval_request" in kinds

    req_event = next(
        e for e in client.get(
            "/activity/feed", params={"session_id": "feed-s2"}
        ).json()["events"]
        if e["kind"] == "approval_request"
    )
    assert req_event["requires_confirmation"] is True
    assert req_event["meta"]["confirmation_id"] == cid
    assert req_event["meta"]["tool_names"]

    conf_res = client.post(
        "/confirm",
        json={"session_id": "feed-s2", "confirmation_id": cid, "decision": "approve"},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["executed"] is True

    events = client.get(
        "/activity/feed", params={"session_id": "feed-s2"}
    ).json()["events"]
    assert events[0]["kind"] == "action_executed"
    assert events[0]["meta"]["confirmation_id"] == cid
    assert events[0]["text"]

    result_event = next(e for e in events if e["kind"] == "approval_result")
    assert result_event["meta"]["confirmation_id"] == cid
    assert result_event["meta"]["decision"] == "approve"

    # Feed remains newest-first across the whole sequence.
    assert [e["kind"] for e in events[:4]] == [
        "action_executed",
        "approval_result",
        "approval_request",
        "assistant_reply",
    ]


def test_activity_status_shape():
    empty = client.get("/activity/status", params={"session_id": "feed-status-empty"})
    assert empty.status_code == 200
    empty_body = empty.json()
    assert empty_body["session_active"] is False
    assert empty_body["last_event_ts"] is None

    names = {iface["name"] for iface in empty_body["interfaces"]}
    assert {"telegram", "web_dashboard"} <= names
    telegram = next(
        i for i in empty_body["interfaces"] if i["name"] == "telegram"
    )
    # conftest clears ADAPTIX_API_TOKEN, so no bridge is configured here.
    assert telegram["connected"] is False
    web = next(
        i for i in empty_body["interfaces"] if i["name"] == "web_dashboard"
    )
    assert web["connected"] is True

    # session becomes active after a chat turn
    client.post(
        "/chat",
        json={"session_id": "feed-status-empty", "message": "hello there"},
    )
    active = client.get(
        "/activity/status", params={"session_id": "feed-status-empty"}
    ).json()
    assert active["session_active"] is True
    assert isinstance(active["last_event_ts"], float)


def test_sessions_are_isolated():
    client.post(
        "/chat",
        json={"session_id": "feed-iso-a", "message": "calculate 2 + 2"},
    )
    client.post(
        "/chat",
        json={
            "session_id": "feed-iso-b",
            "message": "please send an email to professor@university.edu about grades",
        },
    )

    feed_a = client.get("/activity/feed", params={"session_id": "feed-iso-a"}).json()
    feed_b = client.get("/activity/feed", params={"session_id": "feed-iso-b"}).json()

    assert {e["session_id"] for e in feed_a["events"]} == {"feed-iso-a"}
    assert {e["session_id"] for e in feed_b["events"]} == {"feed-iso-b"}
    req_b = [
        (e["kind"], e["meta"]["tool_names"], e["meta"]["confirmation_id"])
        for e in feed_b["events"]
        if e["kind"] == "approval_request"
    ]
    print("REQB", req_b)
    # The email authorisation gate appears only in session B's feed.
    assert req_b
    assert all(
        any("email" in name for name in (tn or [])) for _k, tn, _c in req_b
    )
    cid_b = {c for _k, _t, c in req_b}
    assert len(cid_b) == 1
    assert not any(
        any("email" in name for name in (e["meta"]["tool_names"] or []))
        or ("email" in (e["text"] or ""))
        for e in feed_a["events"]
    )


def test_feed_respects_limit_and_ordering():
    for i in range(5):
        client.post(
            "/chat", json={"session_id": "feed-limit", "message": f"turn {i}"}
        )
    feed = client.get(
        "/activity/feed", params={"session_id": "feed-limit", "limit": 3}
    ).json()
    assert feed["count"] == 3
    assert feed["events"][0]["kind"] == "assistant_reply"
    assert feed["events"][1]["kind"] == "user_message"
    assert feed["events"][1]["text"] == "turn 4"

    limited = client.get("/activity/feed", params={"session_id": "feed-limit", "limit": 1}).json()
    assert limited["count"] == 1
