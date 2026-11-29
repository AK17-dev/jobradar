"""Settings loaded from environment variables or a local .env file.

Secrets (API keys, tokens) are never hard-coded. Phase 0 needs none of them:
every field has a safe default so the dry run works out of the box.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # Filled in later phases
    gemini_api_key: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    database_url: str | None = None


def get_settings() -> Settings:
    return Settings()
