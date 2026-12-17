"""Google Gemini, through the official `google-genai` SDK."""

import logging
from collections.abc import Iterator
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.ai.client import AIError, AIResult, ChatDone, ChatMessage
from app.ai.prompts import PromptTemplate

logger = logging.getLogger(__name__)

# Finish reasons that mean Gemini stopped for policy reasons rather than finishing.
BLOCKED_FINISH_REASONS = {
    types.FinishReason.SAFETY,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.SPII,
    types.FinishReason.RECITATION,
}


def _to_ai_error(exc: errors.APIError) -> AIError:
    """Translate an SDK error into a message safe to show users."""
    if isinstance(exc, errors.ClientError):  # 4xx
        if exc.code in (401, 403):
            return AIError("AI credentials are missing or invalid")
        if exc.code == 429:
            return AIError("The AI service is busy. Try again in a few minutes")
        logger.error("AI request rejected: %s", exc.message)
        return AIError("The AI service rejected the request")
    return AIError(f"The AI service returned an error ({exc.code})")  # 5xx and others


def _check_not_blocked(response: types.GenerateContentResponse) -> types.Candidate | None:
    """Raise if Gemini blocked the prompt or stopped the answer for policy reasons."""
    if response.prompt_feedback and response.prompt_feedback.block_reason:
        raise AIError("The AI declined to process this content")
    candidate = response.candidates[0] if response.candidates else None
    if candidate and candidate.finish_reason in BLOCKED_FINISH_REASONS:
        raise AIError("The AI declined to process this content")
    return candidate


def _token_counts(usage: types.GenerateContentResponseUsageMetadata | None) -> dict[str, int]:
    """Gemini counts cached tokens inside prompt_token_count; split them out so the cheaper
    cache price applies. Thinking tokens are billed at the output price."""
    if usage is None:
        return {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}
    cached = usage.cached_content_token_count or 0
    return {
        "input_tokens": (usage.prompt_token_count or 0) - cached,
        "output_tokens": (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
        "cache_read_tokens": cached,
    }


class GeminiClient:
    def __init__(self, model: str, timeout: float, api_key: str | None = None) -> None:
        self.model = model
        options: dict[str, Any] = {
            "http_options": types.HttpOptions(timeout=int(timeout * 1000)),  # milliseconds
        }
        if api_key:
            options["api_key"] = api_key  # otherwise the SDK reads GEMINI_API_KEY
        self._client = genai.Client(**options)

    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]:
        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt.render(**values),
                config=types.GenerateContentConfig(
                    system_instruction=prompt.system,
                    response_mime_type="application/json",
                    response_json_schema=output_type.model_json_schema(),
                    max_output_tokens=8000,
                ),
            )
        except errors.APIError as exc:
            raise _to_ai_error(exc) from exc

        candidate = _check_not_blocked(response)
        if (candidate and candidate.finish_reason == types.FinishReason.MAX_TOKENS) or not (
            response.text
        ):
            raise AIError("The AI response was incomplete")
        try:
            output = output_type.model_validate_json(response.text)
        except ValidationError as exc:
            raise AIError("The AI response could not be read") from exc

        return AIResult(
            output=output,
            provider="gemini",
            model=response.model_version or self.model,
            cache_write_tokens=0,
            request_id=response.response_id,
            **_token_counts(response.usage_metadata),
        )

    def stream_chat(self, system: str, messages: list[ChatMessage]) -> Iterator[str | ChatDone]:
        # Gemini calls the assistant role "model".
        contents = [
            types.Content(
                role="model" if m.role == "assistant" else "user",
                parts=[types.Part(text=m.content)],
            )
            for m in messages
        ]
        usage = None
        finish_reason = None
        model = self.model
        request_id = None
        try:
            stream = self._client.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system, max_output_tokens=8000
                ),
            )
            for chunk in stream:
                candidate = _check_not_blocked(chunk)
                if candidate and candidate.finish_reason:
                    finish_reason = candidate.finish_reason
                usage = chunk.usage_metadata or usage  # complete on the last chunk
                model = chunk.model_version or model
                request_id = chunk.response_id or request_id
                if chunk.text:
                    yield chunk.text
        except errors.APIError as exc:
            raise _to_ai_error(exc) from exc

        yield ChatDone(
            provider="gemini",
            model=model,
            cache_write_tokens=0,
            request_id=request_id,
            truncated=finish_reason == types.FinishReason.MAX_TOKENS,
            **_token_counts(usage),
        )
