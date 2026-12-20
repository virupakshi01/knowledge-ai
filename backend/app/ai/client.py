"""The AI interface the rest of the app uses, and the factory that picks a provider.

Business code only ever sees AIClient / AIResult / ChatDone / AIError. Which company's model
answers (Anthropic Claude, Groq, Google Gemini) is a setting, chosen per feature:
- summaries: AI_PROVIDER + AI_MODEL
- chat:      CHAT_PROVIDER + CHAT_MODEL (empty = same as summaries)
Each provider lives in app/ai/providers/ and translates between this interface and its SDK.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Protocol

from pydantic import BaseModel

from app.ai.prompts import PromptTemplate
from app.core.config import settings

logger = logging.getLogger(__name__)

Provider = Literal["anthropic", "groq", "gemini"]

# Used when no model is set for a provider. Capable enough, cheap per call.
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


@dataclass
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass
class ChatDone:
    """Sent once, after the last piece of streamed text: usage for the whole answer."""

    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    request_id: str | None
    truncated: bool = False  # the answer hit the length limit


class AIClient(Protocol):
    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]: ...

    def stream_chat(self, system: str, messages: list[ChatMessage]) -> Iterator[str | ChatDone]:
        """Yield the answer as text pieces as they arrive, then one ChatDone. Raises AIError."""
        ...


def build_client(provider: str, model: str | None = None, effort: str | None = None) -> AIClient:
    """Create the client for one provider. Imports lazily so unused SDKs aren't loaded."""
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"Unknown AI provider: {provider}")
    model = model or DEFAULT_MODELS[provider]
    timeout = settings.ai_timeout_seconds
    if provider == "anthropic":
        from app.ai.providers.anthropic import AnthropicClient

        return AnthropicClient(
            model=model,
            effort=effort or settings.ai_effort,
            timeout=timeout,
            api_key=settings.anthropic_api_key,
        )
    if provider == "groq":
        from app.ai.providers.groq import GroqClient

        return GroqClient(model=model, timeout=timeout, api_key=settings.groq_api_key)
    if provider == "gemini":
        from app.ai.providers.gemini import GeminiClient

        return GeminiClient(model=model, timeout=timeout, api_key=settings.gemini_api_key)
    raise ValueError(f"No client for provider: {provider}")


class UnavailableAIClient:
    """Used when the chosen provider can't be set up (usually a missing API key).

    Uploads and chats keep working; each AI call fails with this reason, instead of
    every request crashing with a 500 error.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def generate_structured[T: BaseModel](
        self, prompt: PromptTemplate, output_type: type[T], **values: str
    ) -> AIResult[T]:
        raise AIError(self.reason)

    def stream_chat(self, system: str, messages: list[ChatMessage]) -> Iterator[str | ChatDone]:
        raise AIError(self.reason)


@lru_cache
def _cached_client(provider: str, model: str | None, effort: str | None = None) -> AIClient:
    try:
        return build_client(provider, model, effort)
    except Exception as exc:  # e.g. the SDK refuses to start without an API key
        logger.error("Could not set up AI provider %r: %s", provider, exc)
        return UnavailableAIClient(
            f"AI provider '{provider}' is not configured (check its API key)"
        )


def get_ai_client() -> AIClient | None:
    """FastAPI dependency for summaries. None when AI is off. Tests override it with a fake."""
    if not settings.ai_enabled:
        return None
    return _cached_client(settings.ai_provider, settings.ai_model)


def get_chat_ai_client() -> AIClient | None:
    """FastAPI dependency for chat. Uses CHAT_PROVIDER / CHAT_MODEL, else the summary settings."""
    if not settings.ai_enabled:
        return None
    if settings.chat_provider:
        provider, model = settings.chat_provider, settings.chat_model
    else:
        provider, model = settings.ai_provider, settings.chat_model or settings.ai_model
    return _cached_client(provider, model, settings.chat_effort)
