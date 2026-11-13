"""Verifier configuration (Phase AI-9).

Read from environment variables only (prefix AI_AUTH_), never from a .env file
found in the working directory. There is deliberately NO default key: without
AI_AUTH_PUBLIC_KEY_FILE the AI cannot verify any context, so every request fails
closed. (Kept separate from ai/config.py, which is an AI-7 protected file.)

    AI_AUTH_PUBLIC_KEY_FILE   PEM file with the backend's Ed25519 PUBLIC key
    AI_AUTH_ISSUER            expected issuer        (default imedora-backend)
    AI_AUTH_AUDIENCE          expected audience      (default imedora-ai)
    AI_AUTH_MAX_LIFETIME_SECONDS / AI_AUTH_CLOCK_SKEW_SECONDS
"""
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

from ai.security.errors import AuthConfigurationError
from ai.security.verification import Ed25519ContextVerifier


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AI_AUTH_", env_file=None, extra="ignore")

    public_key_file: Optional[Path] = None
    issuer: str = "imedora-backend"
    audience: str = "imedora-ai"
    max_lifetime_seconds: int = 900
    clock_skew_seconds: int = 30


def build_verifier(settings: Optional[AuthSettings] = None) -> Ed25519ContextVerifier:
    s = settings or AuthSettings()
    if s.public_key_file is None:
        raise AuthConfigurationError("AI_AUTH_PUBLIC_KEY_FILE is not set: no context can be verified.")
    try:
        key = Path(s.public_key_file).read_bytes()
    except OSError:
        raise AuthConfigurationError("The backend public key file could not be read.") from None
    return Ed25519ContextVerifier(key, s.issuer, s.audience, s.max_lifetime_seconds, s.clock_skew_seconds)
