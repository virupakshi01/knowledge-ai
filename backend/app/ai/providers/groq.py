"""Groq (fast, cheap open models), through the official `groq` SDK.

Groq's API follows the OpenAI chat-completions format. Some models support strict JSON-schema
output; the rest get "JSON object" mode plus the schema in the prompt, and we validate the
reply ourselves.
"""

import json
import logging
from collections.abc import Iterator
from typing import Any

import groq
from pydantic import BaseModel, ValidationError

from app.ai.client import AIError, AIResult, ChatDone, ChatMessage
from app.ai.prompts import PromptTemplate

logger = logging.getLogger(__name__)


def _to_ai_error(exc: groq.APIError) -> AIError:
    """Translate an SDK error into a message safe to show users. Most specific first."""
    if isinstance(exc, groq.AuthenticationError):
        return AIError("AI credentials are missing or invalid")
    if isinstance(exc, groq.RateLimitError):
        return AIError("The AI service is busy. Try again in a few minutes")
    if isinstance(exc, groq.BadRequestError):
        logger.error("AI request rejected: %s", exc.message)
        return AIError("The AI service rejected the request")
    if isinstance(exc, groq.APIStatusError):
        return AIError(f"The AI service returned an error ({exc.status_code})")
    return AIError("Could not reach the AI service")


# Models Groq documents as supporting strict json_schema output (console.groq.com/docs/
# structured-outputs, checked December 2026). Others fall back to JSON object mode.
STRICT_SCHEMA_MODELS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}


class GroqClient:
    def __init__(
        self,
        model: str,
        timeout: float,
        api_key: str | None = None,
        http_client: Any = None,  # tests pass a fake transport here
    ) -> None:
        self.model = model
        options: dict[str, Any] = {"timeout": timeout, "max_retries": 3}
        if api_key:
            options["api_key"] = api_key  # otherwise the SDK reads GROQ_API_KEY
        if http_client is not None:
            options["http_client"] = http_client
        self._client = groq.Groq(**options)

    def _response_format(self, output_type: type[BaseModel]) -> dict[str, Any]:
        if self.model in STRICT_SCHEMA_MODELS:
            return {
                "type": "json_schema",
                "json_schema": {
                    "name": output_type.__name__,
                    "strict": True,
                    "schema": output_type.model_json_schema(),
                },
            }
        return {"type": "json_object"}

    def _system_prompt(self, prompt: PromptTemplate, output_type: type[BaseModel]) -> str:
        if self.model in STRICT_SCHEMA_MODELS:
            return prompt.system
        # JSON object mode only guarantees valid JSON, not our fields: describe them.
        schema = json.dumps(output_type.model_json_schema())
        return f"{prompt.system}\n\nRespond with only a JSON object matching this schema:\n{schema}"

    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]:
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                max_completion_tokens=8000,
                messages=[
                    {"role": "system", "content": self._system_prompt(prompt, output_type)},
                    {"role": "user", "content": prompt.render(**values)},
                ],
                response_format=self._response_format(output_type),
            )
        except groq.APIError as exc:
            raise _to_ai_error(exc) from exc

        choice = response.choices[0]
        if choice.finish_reason == "length" or not choice.message.content:
            raise AIError("The AI response was incomplete")
        try:
            output = output_type.model_validate_json(choice.message.content)
        except ValidationError as exc:
            raise AIError("The AI response could not be read") from exc

        usage = response.usage
        return AIResult(
            output=output,
            provider="groq",
            model=response.model,
            # Groq publishes no separate cached-input price, so all input is billed as input.
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cache_read_tokens=0,
            cache_write_tokens=0,
            request_id=response.id,
        )

    def stream_chat(self, system: str, messages: list[ChatMessage]) -> Iterator[str | ChatDone]:
        usage = None
        finish_reason = None
        model = self.model
        request_id = None
        try:
            stream = self._client.chat.completions.create(
                model=self.model,
                max_completion_tokens=8000,
                messages=[
                    {"role": "system", "content": system},
                    *({"role": m.role, "content": m.content} for m in messages),
                ],
                stream=True,
            )
            for chunk in stream:
                request_id, model = chunk.id, chunk.model or model
                if chunk.x_groq and chunk.x_groq.error:
                    logger.error("Groq stream error: %s", chunk.x_groq.error)
                    raise AIError("The AI service returned an error")
                # Token counts arrive on the last chunk.
                usage = chunk.usage or (chunk.x_groq.usage if chunk.x_groq else None) or usage
                if chunk.choices:
                    choice = chunk.choices[0]
                    if choice.delta.content:
                        yield choice.delta.content
                    finish_reason = choice.finish_reason or finish_reason
        except groq.APIError as exc:
            raise _to_ai_error(exc) from exc

        yield ChatDone(
            provider="groq",
            model=model,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cache_read_tokens=0,
            cache_write_tokens=0,
            request_id=request_id,
            truncated=finish_reason == "length",
        )
