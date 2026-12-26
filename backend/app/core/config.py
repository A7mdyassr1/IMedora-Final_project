"""
Application settings - everything environment-driven, nothing hardcoded.

Values come from real environment variables first, then from the
repository-root `.env` (the same file database/ already uses). The
database URL is a SecretStr so it can never leak through repr()/logs.
"""
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repository root
REPO_ROOT = Path(__file__).resolve().parents[3]

# A browser origin: scheme, host, optional port; no path, query or trailing slash (B11).
_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.\-]+(:[0-9]{1,5})?$|^https?://\[[0-9A-Fa-f:.]+\](:[0-9]{1,5})?$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # the shared .env also holds variables for other services
        # B11: a configuration error (printed at startup, e.g. in container logs) names the setting and
        # the rule, never the values, which include DATABASE_URL and JWT_SECRET_KEY.
        hide_input_in_errors=True,
    )

    app_name: str = "IMedora API"
    app_version: str = "0.1.0"
    app_env: Literal["development", "test", "production"] = "development"
    api_v1_prefix: str = "/api/v1"

    # Required: no default on purpose, the app must not start pointed at a guess.
    database_url: SecretStr

    # Required, no default: a default signing key would be a published secret.
    jwt_secret_key: SecretStr
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    # Default = one 8-hour hospital shift (Decision 2). Configurable via ACCESS_TOKEN_EXPIRE_MINUTES.
    access_token_expire_minutes: int = Field(default=480, ge=1, le=1440)
    # Decision 7: the read-only DATA token the backend gives the AI service for one chat request, so it can
    # read data back through this API (app/core/ai_data_access.py). Off by default: an unused credential never
    # leaves the backend. Turn on together with the AI's DATA_PROVIDER=backend.
    ai_data_callbacks_enabled: bool = False
    # Lifetime; never longer than AI_SERVICE_TIMEOUT_SECONDS (the token is also revoked when the chat ends).
    ai_data_token_ttl_seconds: int = Field(default=60, ge=5, le=120)
    # Callbacks one token may make (one chat request).
    ai_data_token_max_calls: int = Field(default=60, ge=1, le=200)

    # Local demo only: usernames for the four synthetic demo accounts (app/core/demo_login.py). Never active in
    # production or on any database other than the synthetic one, whatever this says.
    demo_login_aliases_enabled: bool = False

    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout: int = Field(default=30, ge=1)
    db_connect_timeout: int = Field(default=5, ge=1)

    # Comma-separated list, e.g. "http://localhost:3000,https://imedora.hospital.local"
    cors_origins: str = "http://localhost:3000"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_json: bool = True

    # Attachments (B5, Decision 5). Files are private: they are served only through the API.
    # "local" is the only backend today; S3-compatible storage can be added behind the same
    # interface (app/storage) without changing business logic.
    storage_backend: Literal["local"] = "local"
    # Back this directory up together with the database. Git-ignored when left at the default.
    storage_dir: Path = REPO_ROOT / "storage" / "attachments"
    max_upload_mb: int = Field(default=5, ge=1, le=50)

    # Data import (B12, Master Prompt §36). A preview is kept on the server until it is confirmed,
    # discarded or expires. Every API worker must see the same folder (one container: any folder).
    import_dir: Path = REPO_ROOT / "storage" / "imports"
    import_max_mb: int = Field(default=5, ge=1, le=50)
    import_max_rows: int = Field(default=5000, ge=1, le=50000)
    import_preview_ttl_minutes: int = Field(default=30, ge=1, le=1440)

    # Profile pictures (B14): one file per user, named by the user's id, kept apart from business
    # attachments (its own folder; its own volume in compose). Persistent: back it up with attachments.
    avatar_dir: Path = REPO_ROOT / "storage" / "avatars"
    avatar_max_mb: int = Field(default=2, ge=1, le=10)

    # Reminders job (B13): maintenance and QA due within this many days are announced (and again once
    # overdue). Read by scripts/run_reminders.py, not by the API.
    reminder_days_ahead: int = Field(default=7, ge=0, le=90)

    # B13: the interactive API documentation (/docs, /redoc, /openapi.json). On by default; turn it off
    # where the API is reachable by people who should not browse its endpoints.
    api_docs_enabled: bool = True

    # AI assistant proxy (B9). The AI service runs on the internal network. Every request carries a
    # context signed with the backend's Ed25519 PRIVATE key (AI-11.2 contract, app/core/ai_context.py);
    # the AI service holds the matching public key (its AI_AUTH_PUBLIC_KEY_FILE).
    # Unset AI_SERVICE_URL = the assistant is off (503).
    ai_service_url: Optional[str] = None                      # e.g. http://ai:8100
    ai_context_private_key_file: Optional[Path] = None        # required when AI_SERVICE_URL is set
    ai_context_issuer: str = Field(default="imedora-backend", min_length=1, max_length=200)  # = AI_AUTH_ISSUER
    ai_context_audience: str = Field(default="imedora-ai", min_length=1, max_length=200)     # = AI_AUTH_AUDIENCE
    # One token per HTTP request; it only has to outlive the trip to the AI (max 900 on the AI side).
    ai_context_ttl_seconds: int = Field(default=60, ge=5, le=300)
    ai_service_timeout_seconds: float = Field(default=30, ge=1, le=120)
    # Limits of POST /ai/chat (team decision 2026-11-26).
    ai_question_max_chars: int = Field(default=2000, ge=1, le=10000)
    ai_history_max_messages: int = Field(default=20, ge=0, le=100)
    ai_history_message_max_chars: int = Field(default=4000, ge=1, le=20000)

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value):
        return value.upper() if isinstance(value, str) else value

    @field_validator("database_url")
    @classmethod
    def _must_be_postgres(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql"):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg2://...)")
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def _strong_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters (see .env.example)")
        return value

    @field_validator("cors_origins")
    @classmethod
    def _cors_origins_are_origins(cls, value: str) -> str:
        # B11: a typo such as a trailing slash silently blocks the web frontend, because browsers
        # compare origins exactly. Refuse anything that is not an origin (or the wildcard).
        for origin in (o.strip() for o in value.split(",")):
            if origin and origin != "*" and not _ORIGIN.match(origin):
                raise ValueError(f"CORS_ORIGINS: {origin!r} is not an origin (scheme://host[:port], no path)")
        return value

    @field_validator("ai_service_url", mode="before")
    @classmethod
    def _http_url(cls, value):
        if isinstance(value, str):
            value = value.strip().rstrip("/") or None
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("AI_SERVICE_URL must start with http:// or https://")
        return value

    @model_validator(mode="after")
    def _no_wildcard_cors_in_production(self):
        # B11: a production deployment lists the hospital's web origin(s) explicitly.
        if self.app_env == "production" and "*" in self.cors_origins_list:
            raise ValueError("CORS_ORIGINS must list explicit origins when APP_ENV=production (no '*')")
        return self

    @model_validator(mode="after")
    def _ai_key_with_url(self):
        # The backend never calls the AI service without signing the request context.
        if self.ai_service_url and self.ai_context_private_key_file is None:
            raise ValueError("AI_CONTEXT_PRIVATE_KEY_FILE is required when AI_SERVICE_URL is set")
        if self.ai_context_private_key_file is not None and not self.ai_context_private_key_file.is_absolute():
            raise ValueError("AI_CONTEXT_PRIVATE_KEY_FILE must be an absolute path")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def avatar_max_bytes(self) -> int:
        return self.avatar_max_mb * 1024 * 1024

    @property
    def import_max_bytes(self) -> int:
        return self.import_max_mb * 1024 * 1024

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton - import this, don't construct Settings() directly.

    SECRETS_DIR (e.g. /run/secrets in a container): a directory of one-file-per-setting secrets, named after the
    setting in lower case (jwt_secret_key, database_url). Environment variables still take precedence."""
    secrets_dir = os.environ.get("SECRETS_DIR", "").strip()
    if secrets_dir:
        if not Path(secrets_dir).is_dir():
            raise ValueError("SECRETS_DIR does not name a directory")
        return Settings(_secrets_dir=secrets_dir)
    return Settings()
