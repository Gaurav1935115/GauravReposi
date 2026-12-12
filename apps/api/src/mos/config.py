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
    oidc_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    session_ttl_hours: int = 12
    # First login by this address becomes owner on every brand (one-time bootstrap).
    bootstrap_owner_email: str = ""
    # HMAC key for pseudonymising customer ids before they leave the connector (no raw PII in the warehouse).
    pii_hash_key: SecretStr = SecretStr("dev-only-pii-key")
    sink: Literal["memory", "bigquery"] = "memory"
    # "Connect with Google" for Search Console: the sign-in OAuth client's secret (a secret reference)
    # and the Secret Manager secret (projects/<p>/secrets/<id>) that receives refresh tokens.
    google_oauth_client_secret_ref: str = ""
    gsc_token_secret: str = ""
    # AI gateway (D6): Claude API key as a secret reference (gsm:...); empty = AI features off.
    anthropic_api_key_ref: str = ""
    ai_model: str = "claude-opus-5-5"
    # Spend cap per gateway instance (one daily Action Centre run), in US$.
    ai_run_budget_usd: float = 1.0
    content_budget_usd: float = 1.0  # per brief or draft generation

    @property
    def dev_login_enabled(self) -> bool:
        return self.env in ("dev", "test")

    @property
    def secure_cookies(self) -> bool:
        return self.env in ("staging", "prod")


@lru_cache
def get_settings() -> Settings:
    return Settings()
