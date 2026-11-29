"""Settings loaded from environment variables or a local .env file.

Secrets (API keys, tokens) are never hard-coded. Phase 0 needs none of them:
every field has a safe default so the dry run works out of the box.
"""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from jobradar.sources.gmail import DEFAULT_QUERY


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JOBRADAR_", env_file=".env", extra="ignore")

    # Pipeline behaviour
    min_fit_score: int = Field(
        70, ge=0, le=100, description="Jobs below this never reach the digest"
    )
    scam_block_threshold: float = Field(
        0.8, ge=0, le=1, description="Scam probability at or above which a job is blocked"
    )
    dedupe_similarity: float = Field(
        0.88, ge=0, le=1, description="How similar two leads must be to count as the same job"
    )

    # Phase 1b: storage. SQLite file by default; a postgresql:// URL works too (Phase 5).
    database_url: str = "sqlite:///jobradar.db"

    # Phase 1: Gmail (both files hold secrets and are git-ignored)
    gmail_credentials_path: Path = Path("credentials.json")
    gmail_token_path: Path = Path("token.json")
    gmail_query: str = DEFAULT_QUERY
    gmail_max_messages: int = Field(50, ge=1, le=500)

    # Filled in later phases
    gemini_api_key: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None


def get_settings() -> Settings:
    return Settings()
