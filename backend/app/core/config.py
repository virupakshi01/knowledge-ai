from functools import lru_cache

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
