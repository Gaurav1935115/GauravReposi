"""Runtime configuration. Values come from environment variables only; secrets are
resolved from Secret Manager in staging/prod and never logged."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MOS_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    database_url: str = "postgresql+asyncpg://mos:mos@localhost:5432/mos"
    redis_url: str = "redis://localhost:6379/0"
    session_secret: SecretStr = SecretStr("dev-only-change-me")
    oidc_issuer: str = "https://accounts.google.com"
    oidc_client_id: str = ""
    oidc_allowed_domains: list[str] = Field(default_factory=list)
    gcp_project: str = ""
    bigquery_location: str = "US"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])


@lru_cache
def get_settings() -> Settings:
    return Settings()
