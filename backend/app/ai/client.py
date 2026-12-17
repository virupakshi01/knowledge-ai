"""The AI interface the rest of the app uses, and the factory that picks a provider.

Business code only ever sees AIClient / AIResult / AIError. Which company's model answers
(Anthropic Claude, Groq, Google Gemini) is a setting: AI_PROVIDER and AI_MODEL in .env.
Each provider lives in app/ai/providers/ and translates between this interface and its SDK.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Protocol

from pydantic import BaseModel

from app.ai.prompts import PromptTemplate
from app.core.config import get_settings

logger = logging.getLogger(__name__)

Provider = Literal["anthropic", "groq", "gemini"]

# Used when AI_MODEL is empty. Chosen for summaries: capable enough, cheap per call.
DEFAULT_MODELS: dict[str, str] = {
    "anthropic": "claude-opus-5-5",
    "groq": "openai/gpt-oss-20b",
    "gemini": "gemini-3.1-flash-lite",
}


class AIError(Exception):
    """Any failure talking to a model, with a message safe to show users."""


@dataclass
class AIResult[T]:
    output: T
    provider: str
    model: str  # the model that actually answered (may be a fallback)
    input_tokens: int  # billed at the full input price
    output_tokens: int  # includes any thinking / reasoning tokens
    cache_read_tokens: int
    cache_write_tokens: int
    request_id: str | None


class AIClient(Protocol):
    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]: ...


def build_client(provider: str, model: str | None = None) -> AIClient:
    """Create the client for one provider. Imports lazily so unused SDKs aren't loaded."""
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"Unknown AI provider: {provider}")
    model = model or DEFAULT_MODELS[provider]
    timeout = get_settings().ai_timeout_seconds
    if provider == "anthropic":
        from app.ai.providers.anthropic import AnthropicClient

        return AnthropicClient(
            model=model,
            effort=get_settings().ai_effort,
            timeout=timeout,
            api_key=get_settings().anthropic_api_key,
        )
    if provider == "groq":
        from app.ai.providers.groq import GroqClient

        return GroqClient(model=model, timeout=timeout, api_key=get_settings().groq_api_key)
    if provider == "gemini":
        from app.ai.providers.gemini import GeminiClient

        return GeminiClient(model=model, timeout=timeout, api_key=get_settings().gemini_api_key)
    raise ValueError(f"No client for provider: {provider}")


class UnavailableAIClient:
    """Used when the chosen provider can't be set up (usually a missing API key).

    Uploads keep working; each document is marked failed with this reason, instead of
    every upload crashing with a 500 error.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]:
        raise AIError(self.reason)


@lru_cache
def _cached_client(provider: str, model: str | None) -> AIClient:
    try:
        return build_client(provider, model)
    except Exception as exc:  # e.g. the SDK refuses to start without an API key
        logger.error("Could not set up AI provider %r: %s", provider, exc)
        return UnavailableAIClient(
            f"AI provider '{provider}' is not configured (check its API key)"
        )


def get_ai_client() -> AIClient | None:
    """FastAPI dependency. None when AI is turned off. Tests override it with a fake."""
    if not get_settings().ai_enabled:
        return None
    return _cached_client(get_settings().ai_provider, get_settings().ai_model)
