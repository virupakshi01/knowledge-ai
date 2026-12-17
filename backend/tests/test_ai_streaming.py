"""stream_chat for each provider, through the real SDKs with fake servers / fake SDK calls."""

import json

import anthropic
import httpx
import httpx2
import pytest
from google.genai import errors, types

from app.ai.client import AIError, ChatDone, ChatMessage
from app.ai.providers.anthropic import AnthropicClient
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.groq import GroqClient

MESSAGES = [
    ChatMessage(role="user", content="How much leave?"),
    ChatMessage(role="assistant", content="25 days."),
    ChatMessage(role="user", content="Does it carry over?"),
]


def collect(stream) -> tuple[str, ChatDone]:
    items = list(stream)
    assert isinstance(items[-1], ChatDone)
    return "".join(items[:-1]), items[-1]


def sse_body(events: list[tuple[str | None, dict | str]]) -> bytes:
    lines = []
    for name, data in events:
        if name:
            lines.append(f"event: {name}")
        lines.append(f"data: {data if isinstance(data, str) else json.dumps(data)}")
        lines.append("")
    return ("\n".join(lines) + "\n").encode()


# ---------- Anthropic ----------


def claude_stream_events(stop_reason: str = "end_turn") -> list:
    return [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-opus-5-5",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {
                        "input_tokens": 300,
                        "output_tokens": 1,
                        "cache_read_input_tokens": 2000,
                        "cache_creation_input_tokens": 0,
                    },
                },
            },
        ),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        *[
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": t},
                },
            )
            for t in ("Yes, up ", "to 5 days.")
        ],
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                "usage": {"output_tokens": 12},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]


def fake_claude_stream(events: list, captured: list) -> AnthropicClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(request)
        return httpx2.Response(
            200,
            content=sse_body(events),
            headers={"content-type": "text/event-stream", "request-id": "req_9"},
        )

    return AnthropicClient(
        model="claude-opus-5-5",
        effort="medium",
        timeout=10,
        api_key="test-key",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def test_anthropic_stream_chat() -> None:
    captured: list = []
    ai = fake_claude_stream(claude_stream_events(), captured)

    text, done = collect(ai.stream_chat("You answer questions.", MESSAGES))

    assert text == "Yes, up to 5 days."
    assert (done.provider, done.model) == ("anthropic", "claude-opus-5-5")
    assert (done.input_tokens, done.cache_read_tokens, done.output_tokens) == (300, 2000, 12)
    assert done.truncated is False
    body = json.loads(captured[0].content)
    assert body["stream"] is True
    assert body["system"] == "You answer questions."
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["fallbacks"] == "default"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]


def test_anthropic_stream_refusal_and_truncation() -> None:
    ai = fake_claude_stream(claude_stream_events("refusal"), [])
    with pytest.raises(AIError, match="declined"):
        list(ai.stream_chat("x", MESSAGES))

    ai = fake_claude_stream(claude_stream_events("max_tokens"), [])
    _, done = collect(ai.stream_chat("x", MESSAGES))
    assert done.truncated is True


# ---------- Groq ----------


def groq_chunk(content: str | None, finish: str | None = None, usage: dict | None = None) -> dict:
    chunk = {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "openai/gpt-oss-20b",
        "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": finish}],
    }
    if usage:
        chunk["x_groq"] = {"id": "req_g", "usage": usage}
    return chunk


def fake_groq_stream(chunks: list[dict], captured: list) -> GroqClient:
    events = [(None, c) for c in chunks] + [(None, "[DONE]")]

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200, content=sse_body(events), headers={"content-type": "text/event-stream"}
        )

    return GroqClient(
        model="openai/gpt-oss-20b",
        timeout=10,
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_groq_stream_chat() -> None:
    captured: list = []
    usage = {"prompt_tokens": 2500, "completion_tokens": 9, "total_tokens": 2509}
    ai = fake_groq_stream(
        [groq_chunk("Yes, up "), groq_chunk("to 5 days."), groq_chunk(None, "stop", usage)],
        captured,
    )

    text, done = collect(ai.stream_chat("You answer questions.", MESSAGES))

    assert text == "Yes, up to 5 days."
    assert (done.provider, done.input_tokens, done.output_tokens) == ("groq", 2500, 9)
    body = json.loads(captured[0].content)
    assert body["stream"] is True
    assert body["messages"][0] == {"role": "system", "content": "You answer questions."}
    assert [m["role"] for m in body["messages"][1:]] == ["user", "assistant", "user"]


def test_groq_stream_truncated() -> None:
    ai = fake_groq_stream([groq_chunk("Partial"), groq_chunk(None, "length")], [])
    _, done = collect(ai.stream_chat("x", MESSAGES))
    assert done.truncated is True


# ---------- Gemini ----------


def gemini_chunk(text: str, finish: str | None = None, usage: dict | None = None) -> dict:
    candidate: dict = {"content": {"role": "model", "parts": [{"text": text}]}}
    if finish:
        candidate["finish_reason"] = finish
    chunk: dict = {"candidates": [candidate], "model_version": "gemini-3.1-flash-lite"}
    if usage:
        chunk["usage_metadata"] = usage
    return chunk


def fake_gemini_stream(monkeypatch: pytest.MonkeyPatch, chunks=None, error=None):
    ai = GeminiClient(model="gemini-3.1-flash-lite", timeout=10, api_key="test-key")
    captured: dict = {}

    def generate_content_stream(**kwargs):
        captured.update(kwargs)
        if error:
            raise error
        for chunk in chunks:
            yield types.GenerateContentResponse.model_validate(chunk)

    monkeypatch.setattr(ai._client.models, "generate_content_stream", generate_content_stream)
    return ai, captured


def test_gemini_stream_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    usage = {"prompt_token_count": 2600, "candidates_token_count": 9, "thoughts_token_count": 3}
    ai, captured = fake_gemini_stream(
        monkeypatch,
        [gemini_chunk("Yes, up "), gemini_chunk("to 5 days.", "STOP", usage)],
    )

    text, done = collect(ai.stream_chat("You answer questions.", MESSAGES))

    assert text == "Yes, up to 5 days."
    assert (done.provider, done.input_tokens, done.output_tokens) == ("gemini", 2600, 12)
    assert [c.role for c in captured["contents"]] == ["user", "model", "user"]
    assert captured["config"].system_instruction == "You answer questions."


def test_gemini_stream_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    ai, _ = fake_gemini_stream(monkeypatch, [gemini_chunk("", "SAFETY")])
    with pytest.raises(AIError, match="declined"):
        list(ai.stream_chat("x", MESSAGES))


def test_gemini_stream_api_error(monkeypatch: pytest.MonkeyPatch) -> None:
    busy = errors.ClientError(429, {"error": {"code": 429, "message": "slow down"}})
    ai, _ = fake_gemini_stream(monkeypatch, error=busy)
    with pytest.raises(AIError, match="busy"):
        list(ai.stream_chat("x", MESSAGES))
