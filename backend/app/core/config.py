"""Application configuration loaded from environment variables (12-factor).

Secrets are never hardcoded: every secret has an insecure *development* default
that is rejected at startup when ``VALCORE_ENV=production``.
"""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="VALCORE_", extra="ignore")

    env: str = "development"  # development | test | production
    app_name: str = "VALCORE"

    # Runtime connection uses a NON-owner role so PostgreSQL row-level security applies.
    database_url: str = "postgresql+psycopg://valcore_app:valcore_app@localhost:5432/valcore"
    # Migrations run as the schema owner.
    migration_database_url: str = "postgresql+psycopg://valcore_owner:valcore_owner@localhost:5432/valcore"

    jwt_secret: str = _DEV_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480  # absolute session lifetime
    idle_timeout_minutes: int = 30  # inactivity timeout (Annex 11 §12 / Part 11 §11.300 considerations)
    cookie_secure: bool = False

    # Password policy
    password_min_length: int = 12
    bcrypt_rounds: int = Field(default=12, ge=4, le=16)  # lower only in automated tests
    max_failed_logins: int = 5
    lockout_minutes: int = 30

    # Storage
    storage_backend: str = "local"  # local | s3
    storage_path: str = "./var/storage"
    s3_bucket: str = ""
    s3_endpoint_url: str | None = None
    s3_region: str = "eu-west-1"
    max_upload_mb: int = 50

    # AI (LLM-agnostic). provider: none | anthropic | openai | azure_openai
    ai_provider: str = "none"
    ai_model: str = ""  # empty -> provider default
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_openai_deployment: str | None = None
    azure_openai_api_version: str = "2024-10-21"
    ai_max_tokens: int = 16000

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    def validate_for_production(self) -> None:
        if self.env == "production":
            if self.jwt_secret == _DEV_SECRET or len(self.jwt_secret) < 32:
                raise RuntimeError("VALCORE_JWT_SECRET must be set to a strong secret in production")
            if not self.cookie_secure:
                raise RuntimeError("VALCORE_COOKIE_SECURE must be true in production")
            if self.bcrypt_rounds < 12:
                raise RuntimeError("VALCORE_BCRYPT_ROUNDS must be at least 12 in production")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.validate_for_production()
    return s
