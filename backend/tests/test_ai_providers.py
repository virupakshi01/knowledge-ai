"""Groq and Gemini adapters, plus the provider switch. No network: fake HTTP / fake SDK calls."""

import json

import httpx
import pytest
from google.genai import errors, types

from app.ai.client import (
    DEFAULT_MODELS,
    AIError,
    UnavailableAIClient,
    _cached_client,
    build_client,
    get_ai_client,
)
from app.ai.prompts import DOCUMENT_INSIGHTS_V1
from app.ai.providers.anthropic import AnthropicClient
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.groq import GroqClient
from app.ai.schemas import DocumentInsights
from app.core.config import get_settings

GOOD_JSON = '{"summary": "Leave rules.", "tags": ["leave", "hr"]}'


def call(ai) -> object:
    return ai.generate_structured(
        DOCUMENT_INSIGHTS_V1, DocumentInsights, title="Leave", text="25 days."
    )


# ---------- Groq: real SDK, fake HTTP server ----------


def fake_groq(
    model: str,
    content: str | None = GOOD_JSON,
    finish_reason: str = "stop",
    status: int = 200,
    captured: list | None = None,
) -> GroqClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        if status != 200:
            error = {"error": {"message": "nope", "type": "invalid_request_error"}}
            return httpx.Response(status, json=error)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 0,
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": finish_reason,
                    }
                ],
                "usage": {"prompt_tokens": 900, "completion_tokens": 120, "total_tokens": 1020},
            },
        )

    return GroqClient(
        model=model,
        timeout=10,
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_groq_strict_schema_model() -> None:
    captured: list[httpx.Request] = []
    ai = fake_groq("openai/gpt-oss-20b", captured=captured)

    result = call(ai)

    assert result.output == DocumentInsights(summary="Leave rules.", tags=["leave", "hr"])
    assert (result.provider, result.model) == ("groq", "openai/gpt-oss-20b")
    assert (result.input_tokens, result.output_tokens) == (900, 120)
    body = json.loads(captured[0].content)
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False


def test_groq_other_model_uses_json_object_mode_with_schema_in_prompt() -> None:
    captured: list[httpx.Request] = []
    ai = fake_groq("llama-3.3-70b-versatile", captured=captured)

    call(ai)

    body = json.loads(captured[0].content)
    assert body["response_format"] == {"type": "json_object"}
    system = body["messages"][0]["content"]
    assert "JSON object" in system and '"summary"' in system


def test_groq_errors() -> None:
    with pytest.raises(AIError, match="credentials"):
        call(fake_groq("openai/gpt-oss-20b", status=401))
    with pytest.raises(AIError, match="incomplete"):
        call(fake_groq("openai/gpt-oss-20b", finish_reason="length"))
    with pytest.raises(AIError, match="could not be read"):
        call(fake_groq("openai/gpt-oss-20b", content='{"wrong": true}'))


# ---------- Gemini: real SDK types, fake generate_content ----------


def fake_gemini(monkeypatch: pytest.MonkeyPatch, response: dict | None = None, error=None):
    ai = GeminiClient(model="gemini-3.1-flash-lite", timeout=10, api_key="test-key")
    captured: dict = {}

    def generate_content(**kwargs):
        captured.update(kwargs)
        if error:
            raise error
        return types.GenerateContentResponse.model_validate(response)

    monkeypatch.setattr(ai._client.models, "generate_content", generate_content)
    return ai, captured


def gemini_response(text: str = GOOD_JSON, finish_reason: str = "STOP", **extra) -> dict:
    return {
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": text}]},
                "finish_reason": finish_reason,
            }
        ],
        "usage_metadata": {
            "prompt_token_count": 1000,
            "cached_content_token_count": 200,
            "candidates_token_count": 80,
            "thoughts_token_count": 40,
        },
        "model_version": "gemini-3.1-flash-lite",
        "response_id": "resp_1",
        **extra,
    }


def test_gemini_success_and_token_accounting(monkeypatch: pytest.MonkeyPatch) -> None:
    ai, captured = fake_gemini(monkeypatch, gemini_response())

    result = call(ai)

    assert result.output == DocumentInsights(summary="Leave rules.", tags=["leave", "hr"])
    assert result.provider == "gemini"
    # cached tokens split out of the prompt; thinking billed as output
    assert (result.input_tokens, result.cache_read_tokens) == (800, 200)
    assert result.output_tokens == 120
    config = captured["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["required"] == ["summary", "tags"]
    assert config.system_instruction == DOCUMENT_INSIGHTS_V1.system


def test_gemini_safety_block(monkeypatch: pytest.MonkeyPatch) -> None:
    ai, _ = fake_gemini(monkeypatch, gemini_response(text="", finish_reason="SAFETY"))
    with pytest.raises(AIError, match="declined"):
        call(ai)


def test_gemini_prompt_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = {"candidates": [], "prompt_feedback": {"block_reason": "SAFETY"}}
    ai, _ = fake_gemini(monkeypatch, blocked)
    with pytest.raises(AIError, match="declined"):
        call(ai)


def test_gemini_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    ai, _ = fake_gemini(monkeypatch, gemini_response(finish_reason="MAX_TOKENS"))
    with pytest.raises(AIError, match="incomplete"):
        call(ai)


def test_gemini_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    bad_key = errors.ClientError(403, {"error": {"code": 403, "message": "bad key"}})
    ai, _ = fake_gemini(monkeypatch, error=bad_key)
    with pytest.raises(AIError, match="credentials"):
        call(ai)

    busy = errors.ClientError(429, {"error": {"code": 429, "message": "slow down"}})
    ai, _ = fake_gemini(monkeypatch, error=busy)
    with pytest.raises(AIError, match="busy"):
        call(ai)


# ---------- the switch ----------


@pytest.fixture
def api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("anthropic_api_key", "groq_api_key", "gemini_api_key"):
        monkeypatch.setattr(get_settings(), name, "test-key")
    _cached_client.cache_clear()
    yield
    _cached_client.cache_clear()


@pytest.mark.parametrize(
    ("provider", "client_type"),
    [("anthropic", AnthropicClient), ("groq", GroqClient), ("gemini", GeminiClient)],
)
def test_build_client_picks_provider_and_default_model(
    provider: str, client_type: type, api_keys: None
) -> None:
    ai = build_client(provider)

    assert isinstance(ai, client_type)
    assert ai.model == DEFAULT_MODELS[provider]


def test_settings_choose_provider_and_model(
    monkeypatch: pytest.MonkeyPatch, api_keys: None
) -> None:
    monkeypatch.setattr(get_settings(), "ai_provider", "groq")
    monkeypatch.setattr(get_settings(), "ai_model", "openai/gpt-oss-120b")

    ai = get_ai_client()

    assert isinstance(ai, GroqClient)
    assert ai.model == "openai/gpt-oss-120b"


def test_missing_key_gives_unavailable_client_not_crash(
    monkeypatch: pytest.MonkeyPatch, api_keys: None
) -> None:
    monkeypatch.setattr(get_settings(), "ai_provider", "groq")
    monkeypatch.setattr(get_settings(), "groq_api_key", None)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    ai = get_ai_client()

    assert isinstance(ai, UnavailableAIClient)
    with pytest.raises(AIError, match="not configured"):
        call(ai)


def test_unknown_provider() -> None:
    with pytest.raises(ValueError):
        build_client("someone-else")
