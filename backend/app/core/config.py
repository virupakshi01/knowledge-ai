from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "Knowledge AI"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    database_url: str = "postgresql+psycopg://knowledge:knowledge@localhost:5432/knowledge_ai"
    jwt_secret_key: str = "dev-only-secret-key-01234"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    storage_dir: str = "storage"
    max_upload_mb: int = 20

    # AI (Phase 2). With ai_enabled=False, uploads still work but get no summary.
    ai_enabled: bool = True
    # Which company's model to use, and which model. Empty AI_MODEL = that provider's default
    # (see DEFAULT_MODELS in app/ai/client.py).
    ai_provider: Literal["anthropic", "groq", "gemini"] = "anthropic"
    ai_model: str | None = None
    # Keys. Leave empty to let each SDK find its own: ANTHROPIC_API_KEY (or `ant auth login`),
    # GROQ_API_KEY, GEMINI_API_KEY.
    anthropic_api_key: str | None = None
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    # Anthropic only: low | medium | high | xhigh | max. Summaries don't need deep thinking.
    ai_effort: str = "low"
    ai_timeout_seconds: float = 120
    # Longer documents are marked failed instead of being cut short (~100k tokens).
    ai_max_document_chars: int = 400_000

    # Chat can use a different provider/model than summaries, e.g. cheap Groq for summaries
    # and Claude for answers people read closely. Empty = same as AI_PROVIDER / AI_MODEL.
    chat_provider: Literal["anthropic", "groq", "gemini"] | None = None
    chat_model: str | None = None
    chat_effort: str = "medium"  # Anthropic only
    chat_history_messages: int = 20  # earlier turns sent with each question

    embedding_provider: Literal["gemini"] = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768
    chunk_size_tokens: int = 600
    chunk_overlap_tokens: int = 100

    # "Ask the company": how many chunks to give the model, and how similar a chunk must be
    # to the question (cosine similarity, 0 to 1) to count as a match. Tune with real data:
    # the Sources list shows each match's score.
    search_top_k: int = 6
    search_min_similarity: float = 0.5

        # Background jobs (Phase 4). "celery": the API puts jobs on a Redis queue and a separate
    # worker runs them (start it with: celery -A app.worker worker). "inline": run them inside
    # the API process after the response (no Redis needed; fine for quick local tries).
    background_jobs: Literal["celery", "inline"] = "celery"
    redis_url: str = "redis://localhost:6379/0"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
