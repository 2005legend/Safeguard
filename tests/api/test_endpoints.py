"""API endpoint & configuration validation tests."""

from pathlib import Path

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app import app
from app.config.validator import ConfigValidator

client = TestClient(app)


def test_openapi_schema_has_all_core_routes():
    res = client.get("/openapi.json")
    assert res.status_code == 200
    paths = res.json()["paths"]
    for route in ("/chat", "/voice", "/confirm", "/memory", "/persona", "/activity", "/health"):
        assert route in paths

    ui_res = client.get("/")
    assert ui_res.status_code == 200
    assert "Safeguard" in ui_res.text


def test_chat_endpoint_valid_and_validation_errors():
    res = client.post("/chat", json={"session_id": "api-s1", "message": "calculate 1000 * 2"})
    assert res.status_code == 200
    data = res.json()
    assert "2000" in data["response"]

    # Invalid role -> 422
    bad = client.post(
        "/chat",
        json={"messages": [{"role": "hacker", "content": "hi"}]},
    )
    assert bad.status_code == 422


def test_confirm_endpoint_404_and_real_execution():
    missing = client.post(
        "/confirm",
        json={"session_id": "api-s2", "confirmation_id": "nonexistent", "decision": "approve"},
    )
    assert missing.status_code == 404

    chat_res = client.post(
        "/chat",
        json={
            "session_id": "api-s2",
            "message": "Please send an email to friend@example.com about lunch",
        },
    )
    assert chat_res.status_code == 200
    body = chat_res.json()
    assert body["requires_confirmation"] is True
    cid = body["confirmation_id"]
    assert cid

    conf_res = client.post(
        "/confirm",
        json={"session_id": "api-s2", "confirmation_id": cid, "decision": "approve"},
    )
    assert conf_res.status_code == 200
    conf_body = conf_res.json()
    assert conf_body["executed"] is True
    assert "friend@example.com" in conf_body["message"]


def test_memory_and_persona_and_activity_endpoints():
    upd = client.post(
        "/memory",
        json={"session_id": "api-s3", "entries": {"city": "Chennai", "pref": "concise"}},
    )
    assert upd.status_code == 200
    assert set(upd.json()["updated_keys"]) == {"city", "pref"}

    q = client.get("/memory", params={"session_id": "api-s3", "keys": "city"})
    assert q.status_code == 200
    assert q.json()["entries"] == {"city": "Chennai"}

    # Empty entries -> 422
    bad_mem = client.post("/memory", json={"session_id": "api-s3", "entries": {}})
    assert bad_mem.status_code == 422

    # Persona explicit update
    p_res = client.post("/persona", json={"session_id": "api-s3", "level": "novice"})
    assert p_res.status_code == 200
    assert p_res.json()["friction_multiplier"] == 1.5

    act = client.get("/activity", params={"session_id": "api-s3"})
    assert act.status_code == 200
    assert act.json()["chain_valid"] is True

    act_html = client.get("/activity", headers={"Accept": "text/html"})
    assert act_html.status_code == 200
    assert "Safeguard — Audit Activity Log" in act_html.text

    fav = client.get("/favicon.ico")
    assert fav.status_code == 200


def test_spa_client_routes_serve_index_html():
    """ADAPTIX uses BrowserRouter, so deep links must return the SPA shell."""
    import pytest

    dist = Path(__file__).resolve().parent.parent.parent / "ui" / "dist"
    if not (dist / "index.html").is_file():
        pytest.skip("ui/dist not built")

    for path in ("/login", "/app", "/onboarding/2", "/onboarding/3", "/safeguard"):
        res = client.get(path)
        assert res.status_code == 200
        assert '<div id="root">' in res.text


def test_config_validator_passes_project_configs():
    validator = ConfigValidator(Path(__file__).resolve().parent.parent.parent / "config")
    result = validator.validate_all_configs()
    assert result.is_valid is True
    assert result.errors == []


@given(port=st.integers().filter(lambda p: p < 1024 or p > 65535))
@settings(max_examples=100, deadline=None)
def test_property_5_config_validator_enforces_schema(tmp_path_factory, port):
    """Property 5 (testing-polish-fixes): Invalid config fields produce ValidationResult errors."""
    cfg_dir = tmp_path_factory.mktemp("cfg")
    (cfg_dir / "system_settings.yaml").write_text(
        f"api:\n  host: 0.0.0.0\n  port: {port}\norchestrator:\n  llm_provider: openai\n  model: gpt-4o\nlogging:\n  level: INFO\n  format: json\n",
        encoding="utf-8",
    )
    res = ConfigValidator(cfg_dir).validate_file("system_settings.yaml")
    assert res.is_valid is False
    assert len(res.errors) >= 1
