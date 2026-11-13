"""
AI subsystem configuration.

Everything here is environment-driven - no API keys, models, or
provider choices are hardcoded anywhere in the codebase. Copy
`.env.example` to `.env` and fill in real values when you have a real
LLM/embedding provider; every default below runs against the mock
implementations with no external calls at all, so the AI layer works
out of the box before any provider is configured.
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


_DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"


class AISettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Which concrete DataProvider to wire up - "mock" until the backend exists.
    data_provider: Literal["mock", "backend"] = "mock"

    # LLM provider configuration (Phase AI-7).
    llm_provider: Literal["mock", "anthropic", "openai"] = "mock"
    llm_model: str = "mock-model"
    llm_api_key: Optional[str] = None
    llm_base_url: Optional[str] = None  # only for OpenAI-compatible services (Gemini, local models...)
    llm_max_tokens: int = 1024
    llm_timeout_seconds: float = 60.0

    # Embedding provider configuration (Phase AI-6/7).
    embedding_provider: Literal["mock", "openai", "local"] = "mock"
    embedding_model: str = "mock-embedding"

    # Vector store backend (Phase AI-6).
    vector_store_type: Literal["local", "pgvector", "qdrant"] = "local"

    # Backend API base URL - only used once data_provider="backend" (not built yet).
    backend_api_base_url: Optional[str] = None

    # Knowledge base + RAG (Phases AI-5/6). Folder layout under ai_data_dir:
    #   device_knowledge/  curated general knowledge (JSON)     manuals/  manufacturer manuals
    #   sops/              WHO guidance + SOPs                   documents/  anything else
    #   processed/         generated index (gitignored)          manifest.json  per-file metadata
    ai_data_dir: Path = _DEFAULT_DATA_DIR
    rag_chunk_size: int = 800
    rag_chunk_overlap: int = 120
    rag_top_k: int = 5
    mock_embedding_dimensions: int = 512

    @property
    def knowledge_path(self) -> Path:
        return self.ai_data_dir / "device_knowledge"

    @property
    def processed_path(self) -> Path:
        return self.ai_data_dir / "processed"

    @property
    def manifest_path(self) -> Path:
        return self.ai_data_dir / "manifest.json"


@lru_cache
def get_settings() -> AISettings:
    """Cached settings singleton - import this, don't construct AISettings() directly."""
    return AISettings()
