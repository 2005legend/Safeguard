"""Tests for the optional OpenAI-compatible planner provider."""

import pytest

from src.core.llm_provider import (
    OpenAICompatibleProvider,
    build_default_provider,
    extract_json_object,
)


def test_extract_json_object_handles_plain_and_fenced_replies():
    assert extract_json_object('{"text": "hi", "tool_calls": []}') == {
        "text": "hi",
        "tool_calls": [],
    }
    fenced = '```json\n{"verdict": "cleared", "reason": "ok"}\n```'
    assert extract_json_object(fenced)["verdict"] == "cleared"
    prefixed = 'Sure! Here is the plan:\n{"text": "ok"}'
    assert extract_json_object(prefixed)["text"] == "ok"


def test_extract_json_object_raises_on_non_json():
    with pytest.raises(ValueError):
        extract_json_object("no json here")


def test_provider_is_unavailable_without_key(monkeypatch):
    monkeypatch.delenv("SAFEGUARD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = OpenAICompatibleProvider()
    assert provider.available is False
    assert build_default_provider() is None


def test_provider_can_be_disabled_even_with_key(monkeypatch):
    monkeypatch.setenv("SAFEGUARD_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SAFEGUARD_LLM_DISABLED", "1")
    provider = OpenAICompatibleProvider()
    assert provider.available is False


def test_provider_reads_configuration_from_env(monkeypatch):
    monkeypatch.setenv("SAFEGUARD_LLM_API_KEY", "test-key")
    monkeypatch.setenv("SAFEGUARD_LLM_DISABLED", "0")
    monkeypatch.setenv("SAFEGUARD_LLM_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("SAFEGUARD_LLM_MODEL", "my-model")
    provider = OpenAICompatibleProvider()
    assert provider.available is True
    assert provider.base_url == "https://example.test/v1"
    assert provider.model == "my-model"


@pytest.mark.asyncio
async def test_chat_json_uses_injected_client(monkeypatch):
    # The suite import-time disables the provider via tests/conftest.py to keep
    # pipeline tests deterministic; an explicitly constructed provider with a
    # key and injected client must still work regardless of ambient env.
    monkeypatch.setenv("SAFEGUARD_LLM_DISABLED", "0")
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {"message": {"content": '{"text": "planned", "tool_calls": []}'}}
                ]
            }

    class FakeClient:
        def __init__(self):
            self.calls = []

        async def post(self, url, headers=None, json=None):
            self.calls.append((url, headers, json))
            return FakeResponse()

    client = FakeClient()
    provider = OpenAICompatibleProvider(
        api_key="test-key", base_url="https://example.test/v1", client=client
    )
    result = await provider.chat_json("system", "user")

    assert result == {"text": "planned", "tool_calls": []}
    assert client.calls[0][0] == "https://example.test/v1/chat/completions"
    assert client.calls[0][1]["Authorization"] == "Bearer test-key"
