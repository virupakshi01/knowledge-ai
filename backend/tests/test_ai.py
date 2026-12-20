"""The AI building blocks: the Claude client (with a fake HTTP server), extraction, pricing."""

import json
from decimal import Decimal
from io import BytesIO

import anthropic
import docx
import httpx2
import pytest

from app.ai.client import AIError
from app.ai.extract import ExtractionError, extract_text
from app.ai.pricing import estimate_cost
from app.ai.prompts import DOCUMENT_INSIGHTS_V1
from app.ai.providers.anthropic import AnthropicClient
from app.ai.schemas import DocumentInsights
from app.services.processing import clean_tags

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def fake_claude(
    response_json: dict, status: int = 200, captured: list | None = None
) -> AnthropicClient:
    """An AnthropicClient whose HTTP calls go to a fake server instead of the internet."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if captured is not None:
            captured.append(request)
        return httpx2.Response(status, json=response_json, headers={"request-id": "req_123"})

    return AnthropicClient(
        model="claude-opus-5-5",
        effort="low",
        timeout=10,
        api_key="test-key",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )


def message(text: str, stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1200, "output_tokens": 80},
    }


def test_client_sends_expected_request_and_parses_output() -> None:
    captured: list[httpx2.Request] = []
    ai = fake_claude(
        message('{"summary": "Leave rules.", "tags": ["leave", "hr"]}'), captured=captured
    )

    result = ai.generate_structured(
        DOCUMENT_INSIGHTS_V1, DocumentInsights, title="Leave", text="25 days."
    )

    assert result.output == DocumentInsights(summary="Leave rules.", tags=["leave", "hr"])
    assert (result.input_tokens, result.output_tokens) == (1200, 80)
    assert result.request_id == "req_123"

    body = json.loads(captured[0].content)
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "25 days." in body["messages"][0]["content"]
    assert "server-side-fallback-2026-07-01" in captured[0].headers["anthropic-beta"]


def test_client_raises_on_refusal_with_empty_reply() -> None:
    ai = fake_claude(message("", stop_reason="refusal"))

    with pytest.raises(AIError, match="declined"):
        ai.generate_structured(DOCUMENT_INSIGHTS_V1, DocumentInsights, title="x", text="y")


def test_client_raises_on_refusal_with_parseable_reply() -> None:
    ai = fake_claude(message('{"summary": "", "tags": []}', stop_reason="refusal"))

    with pytest.raises(AIError, match="declined"):
        ai.generate_structured(DOCUMENT_INSIGHTS_V1, DocumentInsights, title="x", text="y")


def test_client_raises_when_reply_is_cut_off() -> None:
    ai = fake_claude(message('{"summary": "ok", "tags": []}', stop_reason="max_tokens"))

    with pytest.raises(AIError, match="incomplete"):
        ai.generate_structured(DOCUMENT_INSIGHTS_V1, DocumentInsights, title="x", text="y")


def test_client_turns_auth_error_into_friendly_message() -> None:
    error = {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}
    ai = fake_claude(error, status=401)

    with pytest.raises(AIError, match="credentials"):
        ai.generate_structured(DOCUMENT_INSIGHTS_V1, DocumentInsights, title="x", text="y")


def test_extract_text_from_txt_and_docx() -> None:
    assert extract_text(b"Hello\n\n\n\nWorld", "text/plain") == "Hello\n\nWorld"

    document = docx.Document()
    document.add_paragraph("Travel policy")
    document.add_paragraph("Book flights 14 days ahead.")
    buffer = BytesIO()
    document.save(buffer)

    assert extract_text(buffer.getvalue(), DOCX) == "Travel policy\n\nBook flights 14 days ahead."


def test_extract_text_rejects_empty_file() -> None:
    with pytest.raises(ExtractionError):
        extract_text(b"  \n ", "text/plain")


def test_estimate_cost() -> None:
    # 1M input at $4 + 1M output at $20
    assert estimate_cost("claude-opus-5-5", 1_000_000, 1_000_000) == Decimal("24.000000")
    assert estimate_cost("some-unknown-model", 100, 100) is None


def test_clean_tags() -> None:
    assert clean_tags([" HR ", "hr", "", "Leave Policy", "leave policy"]) == ["hr", "leave policy"]
