"""
AI subsystem configuration.

Everything here is environment-driven - no API keys, models, or
provider choices are hardcoded anywhere in the codebase. Every default
below runs against the mock implementations with no external calls at
all, so the AI layer works out of the box before any provider is
configured.

Which env file is read (Phase AI-11.1) - decided in ONE place,
`ai/runtime/environment.py`, and applied here by `load_settings()`,
never by the current working directory:

    AI_ENV_FILE set (absolute path)   -> that file
    development (AI_ENVIRONMENT unset) -> ai/.env, if it exists
    test / production                  -> no file: process environment only

Process environment variables always override the file. AI_ENVIRONMENT
and AI_ENV_FILE themselves are read from the process environment only.

The API key is a SecretStr: masked in repr/str/logging and in
model_dump()/model_dump_json(). Use `llm_api_key_value()` only where a
provider SDK actually needs the key.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ai.runtime.environment import EnvFileResolution, resolve_env_file
from ai.runtime.errors import ConfigurationError


_DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"


class AISettings(BaseSettings):
    # env_file=None: an AISettings() built directly reads the process environment only - never a .env
    # from the working directory. load_settings() passes the resolved file explicitly.
    # hide_input_in_errors: a ValidationError names the field but never echoes the rejected value.
    model_config = SettingsConfigDict(env_file=None, env_file_encoding="utf-8", extra="ignore",
                                      hide_input_in_errors=True)

    # Which concrete DataProvider to wire up - "mock" until the backend exists.
    data_provider: Literal["mock", "backend"] = "mock"

    # LLM provider configuration (Phase AI-7).
    llm_provider: Literal["mock", "anthropic", "openai"] = "mock"
    llm_model: str = "mock-model"
    llm_api_key: Optional[SecretStr] = None  # AI-11.1: masked everywhere; read with llm_api_key_value()
    llm_base_url: Optional[str] = None  # only for OpenAI-compatible services (Gemini, local models...)
    llm_max_tokens: int = 1024
    # AI-12 Phase 2: the model's context window in tokens (prompt + answer). Every prompt is budgeted to fit it
    # with LLM_MAX_TOKENS reserved for the answer (ai/services/llm/budget.py). 8192 = this deployment's Ollama
    # context; set it to the server's real context length (a larger value only helps if the server has it).
    llm_context_tokens: int = 8192
    # Sampling temperature. Unset: 0.2 for a local / OpenAI-compatible server (LLM_BASE_URL), whose own default is far more
    # random and makes a small model repeat itself and invent words; nothing is sent to the hosted APIs.
    llm_temperature: Optional[float] = Field(default=None, ge=0, le=2)
    llm_timeout_seconds: float = 60.0

    # Embedding provider configuration (Phase AI-6/7).
    embedding_provider: Literal["mock", "openai", "local"] = "mock"
    embedding_model: str = "mock-embedding"
    # Local embeddings (EMBEDDING_PROVIDER=local). Production requires a pinned revision and offline loading.
    embedding_model_revision: Optional[str] = None      # 40-character commit SHA of the model repository
    embedding_local_files_only: bool = False            # never download at runtime (cache: HF_HOME)
    embedding_query_prefix: str = ""                    # e.g. "query: " for E5 models
    embedding_document_prefix: str = ""                 # e.g. "passage: " for E5 models

    # Vector store backend (Phase AI-6).
    vector_store_type: Literal["local", "pgvector", "qdrant"] = "local"

    # Backend data access (Decision 7) - used only when data_provider="backend" (BackendDataProvider): the AI
    # reads hospital data back through the backend API with the per-request read-only data token.
    backend_api_base_url: Optional[str] = None          # scheme://host[:port] only, e.g. http://backend:8000
    backend_api_timeout_seconds: float = 5.0            # per call (connect/read/write/pool)
    backend_api_max_response_bytes: int = 1_048_576     # per reply
    backend_api_max_pages: int = 10                     # pages of 100 per list
    backend_api_max_calls: int = 60                     # per chat request (the backend enforces its own budget too)
    backend_api_retries: int = 1                        # only when the connection could not be made

    # Knowledge base + RAG (Phases AI-5/6). Folder layout under ai_data_dir:
    #   device_knowledge/  curated general knowledge (JSON)     manuals/  manufacturer manuals
    #   sops/              WHO guidance + SOPs                   documents/  anything else
    #   processed/         generated index (gitignored)          manifest.json  per-file metadata
    ai_data_dir: Path = _DEFAULT_DATA_DIR
    rag_chunk_size: int = 800
    rag_chunk_overlap: int = 120
    rag_top_k: int = 5
    mock_embedding_dimensions: int = 512

    # Arabic Proofreading Agent (ARCH-1). Its model review sends the reviewer-instructions text to the configured
    # LLM; until the data-handling decision (ARCH-1c) is taken only local / private-network OpenAI-compatible
    # servers receive it. True also allows remote providers. The budget is checked before each model call.
    proofreading_allow_remote_llm: bool = False
    proofreading_time_budget_seconds: float = 50.0

    @field_validator("llm_context_tokens")
    @classmethod
    def _context_holds_a_prompt(cls, value: int, info: ValidationInfo) -> int:
        from ai.services.llm.budget import ContextBudget
        max_tokens = info.data.get("llm_max_tokens")
        if isinstance(max_tokens, int):
            ContextBudget.for_context(value, max_tokens)  # ValueError if too little room is left for the prompt
        return value

    def llm_api_key_value(self) -> Optional[str]:
        """The raw key, for the provider SDK only. Never log or return it."""
        return self.llm_api_key.get_secret_value() if self.llm_api_key is not None else None

    @property
    def knowledge_path(self) -> Path:
        return self.ai_data_dir / "device_knowledge"

    @property
    def processed_path(self) -> Path:
        return self.ai_data_dir / "processed"

    @property
    def manifest_path(self) -> Path:
        return self.ai_data_dir / "manifest.json"


# Environment variable names AISettings reads (no prefix; matched case-insensitively).
AI_SETTING_NAMES = frozenset(name.upper() for name in AISettings.model_fields)


def resolve_settings_source(**options) -> EnvFileResolution:
    """The env-file decision for AISettings (see module docstring). Options: environment, environ, cwd,
    package_dir, scan_ignored - forwarded to ai.runtime.environment.resolve_env_file."""
    return resolve_env_file(setting_names=AI_SETTING_NAMES, **options)


def load_settings(resolution: Optional[EnvFileResolution] = None) -> AISettings:
    """A fresh AISettings from the process environment + the resolved env file. Not cached.

    Invalid values raise ConfigurationError naming the settings - never their values, and without a
    chained ValidationError.
    """
    resolution = resolution or resolve_settings_source(scan_ignored=False)
    env_file = str(resolution.env_file) if resolution.env_file else None
    try:
        return AISettings(_env_file=env_file)
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]).upper() for e in exc.errors() if e.get("loc")}) or ["?"]
    # Raised outside the except block: no __context__ carrying the original error.
    raise ConfigurationError("INVALID_SETTINGS", f"Invalid AI settings: {', '.join(fields)} (values not shown).")


@lru_cache
def get_settings() -> AISettings:
    """Cached settings singleton - import this, don't construct AISettings() directly."""
    return load_settings()
