"""HTTP service settings (Phase AI-11.2). Process environment only (prefix AI_HTTP_), never an env file.

    AI_HTTP_HOST                      bind address (default 127.0.0.1; the container sets 0.0.0.0 on its
                                      private network - the port is never published to the host)
    AI_HTTP_PORT                      default 8100
    AI_HTTP_MAX_BODY_BYTES            request body limit (default 256 KiB)
    AI_HTTP_MAX_CONCURRENT_REQUESTS   chat requests in flight at once, INCLUDING reading their body; more get 503
                                      (default 8) - so at most this many bodies are ever buffered
    AI_HTTP_BODY_READ_TIMEOUT_SECONDS deadline for receiving a request body (default 10; slow senders get 408)
    AI_HTTP_MAX_CONNECTIONS           uvicorn limit on open connections + tasks; more get 503 (default 64)
    AI_HTTP_HEADER_TIMEOUT_SECONDS    bound on every wait on the peer (default 5; ai/service/protocol.py): an
                                      idle connection, incomplete request headers, a body still pending after
                                      the request was answered, responses the peer does not read (writing
                                      paused) and a close the peer never lets complete
    AI_HTTP_AGENT_TIMEOUT_SECONDS     orchestrator timeout per request (default 120)
    AI_HTTP_REQUEST_TIMEOUT_SECONDS   HTTP-level ceiling, must exceed the agent timeout (default 130)
    AI_HTTP_SHUTDOWN_GRACE_SECONDS    on SIGTERM/SIGINT: how long uvicorn waits for requests in flight after it
                                      stops accepting new ones (default 30). Keep it above the request timeout,
                                      and the platform's stop timeout (compose stop_grace_period) above it.
"""
from typing import List

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ai.runtime.errors import ConfigurationError


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AI_HTTP_", env_file=None, extra="ignore", hide_input_in_errors=True)

    host: str = "127.0.0.1"
    port: int = Field(default=8100, ge=1, le=65535)
    max_body_bytes: int = Field(default=262_144, ge=1_024, le=10 * 1024 * 1024)
    max_concurrent_requests: int = Field(default=8, ge=1, le=64)
    body_read_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    max_connections: int = Field(default=64, ge=2, le=4096)
    header_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    agent_timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    request_timeout_seconds: float = Field(default=130.0, gt=0, le=900)
    shutdown_grace_seconds: int = Field(default=30, ge=1, le=900)

    @model_validator(mode="after")
    def _timeouts(self) -> "ServiceSettings":
        if self.request_timeout_seconds <= self.agent_timeout_seconds:
            raise ValueError("request timeout must exceed the agent timeout")
        if self.max_connections <= self.max_concurrent_requests:
            raise ValueError("max connections must exceed max concurrent requests (health checks need room)")
        return self


def load_service_settings() -> ServiceSettings:
    invalid: List[str] = []
    try:
        return ServiceSettings()
    except ValidationError as exc:
        invalid = sorted({("AI_HTTP_" + str(e["loc"][0]).upper()) if e.get("loc") else "AI_HTTP_*"
                          for e in exc.errors()}) or ["AI_HTTP_*"]
    raise ConfigurationError("INVALID_SETTINGS", f"Invalid HTTP service settings: {', '.join(invalid)} "
                                                 "(values not shown).")
