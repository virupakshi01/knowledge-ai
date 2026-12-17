"""Anthropic Claude, through the official `anthropic` SDK."""

import logging
from typing import Any

import anthropic
from pydantic import BaseModel, ValidationError

from app.ai.client import AIError, AIResult
from app.ai.prompts import PromptTemplate

logger = logging.getLogger(__name__)

# If the main model declines a request for safety reasons, the API retries it on a suitable
# fallback model inside the same call ("default" lets the API pick).
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicClient:
    def __init__(
        self,
        model: str,
        effort: str,
        timeout: float,
        api_key: str | None = None,
        http_client: Any = None,  # tests pass a fake transport here
    ) -> None:
        self.model = model
        self.effort = effort
        options: dict[str, Any] = {"timeout": timeout, "max_retries": 3}
        if api_key:
            options["api_key"] = api_key
        if http_client is not None:
            options["http_client"] = http_client
        # No api_key: the SDK uses ANTHROPIC_API_KEY or an `ant auth login` profile.
        self._client = anthropic.Anthropic(**options)

    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]:
        try:
            response = self._client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=prompt.system,
                messages=[{"role": "user", "content": prompt.render(**values)}],
                output_format=output_type,
                output_config={"effort": self.effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        # Most specific first. The SDK already retried rate limits and server errors.
        except anthropic.AuthenticationError as exc:
            raise AIError("AI credentials are missing or invalid") from exc
        except anthropic.RateLimitError as exc:
            raise AIError("The AI service is busy. Try again in a few minutes") from exc
        except anthropic.BadRequestError as exc:
            logger.error("AI request rejected: %s", exc.message)
            raise AIError("The AI service rejected the request") from exc
        except anthropic.APIStatusError as exc:
            raise AIError(f"The AI service returned an error ({exc.status_code})") from exc
        except anthropic.APIConnectionError as exc:
            raise AIError("Could not reach the AI service") from exc
        except ValidationError as exc:
            # The reply didn't match the schema. Happens when the model declines and returns
            # little or no text, so the parser fails before we can read stop_reason.
            raise AIError("The AI response could not be read. It may have declined") from exc

        if response.stop_reason == "refusal":
            raise AIError("The AI declined to process this content")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise AIError("The AI response was incomplete")

        usage = response.usage
        return AIResult(
            output=response.parsed_output,
            provider="anthropic",
            model=response.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
            request_id=response._request_id,
        )
