"""Google Gemini, through the official `google-genai` SDK."""

import logging
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.ai.client import AIError, AIResult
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
        except errors.ClientError as exc:  # 4xx
            if exc.code in (401, 403):
                raise AIError("AI credentials are missing or invalid") from exc
            if exc.code == 429:
                raise AIError("The AI service is busy. Try again in a few minutes") from exc
            logger.error("AI request rejected: %s", exc.message)
            raise AIError("The AI service rejected the request") from exc
        except errors.APIError as exc:  # 5xx and anything else from the API
            raise AIError(f"The AI service returned an error ({exc.code})") from exc

        if response.prompt_feedback and response.prompt_feedback.block_reason:
            raise AIError("The AI declined to process this content")
        candidate = response.candidates[0] if response.candidates else None
        if candidate and candidate.finish_reason in BLOCKED_FINISH_REASONS:
            raise AIError("The AI declined to process this content")
        if (candidate and candidate.finish_reason == types.FinishReason.MAX_TOKENS) or not (
            response.text
        ):
            raise AIError("The AI response was incomplete")
        try:
            output = output_type.model_validate_json(response.text)
        except ValidationError as exc:
            raise AIError("The AI response could not be read") from exc

        usage = response.usage_metadata
        prompt_tokens = (usage.prompt_token_count or 0) if usage else 0
        cached = (usage.cached_content_token_count or 0) if usage else 0
        output_tokens = (usage.candidates_token_count or 0) if usage else 0
        thinking = (usage.thoughts_token_count or 0) if usage else 0
        return AIResult(
            output=output,
            provider="gemini",
            model=response.model_version or self.model,
            # Gemini counts cached tokens inside prompt_token_count; split them out so the
            # cheaper cache price applies. Thinking tokens bill at the output price.
            input_tokens=prompt_tokens - cached,
            output_tokens=output_tokens + thinking,
            cache_read_tokens=cached,
            cache_write_tokens=0,
            request_id=response.response_id,
        )
