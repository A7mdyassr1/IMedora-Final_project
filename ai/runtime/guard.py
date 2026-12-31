"""Production guard (Phase AI-11.1).

With AI_ENVIRONMENT=production the AI service must not start - or build a component -
on a mock or development-only implementation. Fail closed:

  1. Settings checks (`check_settings`) run before anything is built: mock providers,
     placeholder model names, a missing API key, a missing backend public key, the
     local test issuer, and ignored env files that define AI settings.
  2. Component checks (`check_components`) run on the instances that will actually
     serve requests. Implementations are identified by exact class: only the classes
     in APPROVED_PRODUCTION_TYPES are accepted, so a mock, a subclass of a mock or an
     unknown stand-in is refused. The RAG index must have been built with that same,
     non-mock embedder.
  3. Alternate entry points (build_request_handler, build_chatbot_agent, scripts) are
     covered without the startup:
       - the provider factories call `check_factory_settings()`: in production they refuse
         a mock setting AND settings that differ from a fresh load of the configuration
         (settings cached before the environment changed, or built by code);
       - the mock classes call `refuse_mock_construction()` in `__new__`: in production a
         mock (or any subclass of one) cannot even be instantiated, so it cannot be
         injected into build_request_handler(llm=..., provider=...) either.

Development and test environments are not restricted.
Violation messages name settings and classes only - never values.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, List, Optional

from ai.config import load_settings
from ai.runtime.environment import EnvFileResolution, RuntimeEnvironment, resolve_environment
from ai.runtime.errors import ProductionGuardError

# Implementations allowed in production, by exact "module.QualName". A new real provider must be added here
# explicitly.
APPROVED_PRODUCTION_TYPES = {
    "llm": frozenset({
        "ai.services.llm.anthropic_llm.AnthropicLLMService",
        "ai.services.llm.openai_llm.OpenAILLMService",
    }),
    # Decision 7: hospital data read back through the backend API with the per-request read-only data token.
    "data_provider": frozenset({"ai.services.data.backend_provider.BackendDataProvider"}),
    "embedding": frozenset({"ai.services.rag.embeddings.LocalEmbeddingService"}),
}

PLACEHOLDER_LLM_MODELS = frozenset({"", "mock-model"})
PLACEHOLDER_EMBEDDING_MODELS = frozenset({"", "mock-embedding"})
_COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
# Issuer of ai/security/testing.LocalContextIssuer (kept as a literal so production code never imports
# the testing module; a test keeps the two in sync).
DEVELOPMENT_ISSUERS = frozenset({"imedora-backend-local"})

_MOCK_SETTING = {
    "LLM_PROVIDER": ("MOCK_LLM", "LLM_PROVIDER is 'mock'. Set LLM_PROVIDER to anthropic or openai."),
    "DATA_PROVIDER": ("MOCK_DATA_PROVIDER", "DATA_PROVIDER is 'mock' (fake hospital data). A production data "
                                            "provider is required."),
    "EMBEDDING_PROVIDER": ("MOCK_EMBEDDINGS", "EMBEDDING_PROVIDER is 'mock'. Configure a real embedding provider."),
}


@dataclass(frozen=True)
class GuardViolation:
    code: str
    setting: str      # the setting or component concerned - a name, never a value
    message: str


def type_name(obj: Any) -> str:
    cls = type(obj)
    return f"{cls.__module__}.{cls.__qualname__}"


def is_production(environment: Optional[RuntimeEnvironment] = None) -> bool:
    return (environment or resolve_environment()) is RuntimeEnvironment.PRODUCTION


_SETTING_FIELD = {"LLM_PROVIDER": "llm_provider", "DATA_PROVIDER": "data_provider",
                  "EMBEDDING_PROVIDER": "embedding_provider"}
_MOCK_CLASS_CODE = {"llm": "MOCK_LLM", "data_provider": "MOCK_DATA_PROVIDER", "embedding": "MOCK_EMBEDDINGS"}


def check_factory_settings(settings: Any, setting: str) -> None:
    """Called by each provider factory before it builds anything. No effect outside production.

    In production: the provider named by `setting` must not be 'mock', and `settings` must equal a fresh
    load of the configuration (ai.config.load_settings) - otherwise they were cached before the
    environment changed (e.g. loaded as development, then AI_ENVIRONMENT=production) or built by code.
    """
    if not is_production():
        return
    if getattr(settings, _SETTING_FIELD[setting]) == "mock":
        code, message = _MOCK_SETTING[setting]
        raise ProductionGuardError([GuardViolation(code, setting, message)])
    differing = settings_differences(settings, load_settings())
    if differing:
        raise ProductionGuardError([settings_mismatch(differing)])


def refuse_mock_construction(component: str, cls: type) -> None:
    """Called from the mock classes' __new__: no mock object exists in a production process."""
    if is_production():
        raise ProductionGuardError([GuardViolation(
            _MOCK_CLASS_CODE[component], component,
            f"{cls.__name__} is a mock and cannot be created when AI_ENVIRONMENT=production.")])


def settings_differences(actual: Any, expected: Any) -> tuple:
    """Names (env var spelling) of the settings whose values differ. Values are compared, never returned
    (SecretStr compares by value)."""
    a, b = actual.model_dump(), expected.model_dump()
    return tuple(sorted(name.upper() for name in a if a[name] != b.get(name)))


def settings_mismatch(differing: Iterable[str]) -> GuardViolation:
    return GuardViolation(
        "SETTINGS_MISMATCH", "settings",
        f"The settings in use differ from the current configuration for: {', '.join(differing)}. They were "
        "loaded before the environment changed, or built by code instead of loaded. Restart the process with "
        "the final environment (values not shown).")


def check_settings(settings: Any, auth_settings: Any = None,
                   resolution: Optional[EnvFileResolution] = None) -> List[GuardViolation]:
    """Production checks on configuration alone - nothing is built, nothing is called."""
    v: List[GuardViolation] = []
    if settings.llm_provider == "mock":
        v.append(GuardViolation(*_mock("LLM_PROVIDER")))
    else:
        if (settings.llm_model or "").strip() in PLACEHOLDER_LLM_MODELS:
            v.append(GuardViolation("LLM_MODEL_NOT_SET", "LLM_MODEL",
                                    "LLM_MODEL is empty or the mock placeholder. Set the provider's model name."))
        if not (_secret(settings.llm_api_key) or "").strip():
            v.append(GuardViolation("LLM_API_KEY_MISSING", "LLM_API_KEY",
                                    "LLM_API_KEY is not set. Production requires it explicitly."))
    if settings.data_provider == "mock":
        v.append(GuardViolation(*_mock("DATA_PROVIDER")))
    elif settings.data_provider == "backend":
        from ai.services.data.backend_provider import BackendProviderConfigError, validate_base_url
        try:
            validate_base_url(settings.backend_api_base_url)
        except BackendProviderConfigError as exc:
            v.append(GuardViolation("BACKEND_API_BASE_URL_INVALID", "BACKEND_API_BASE_URL", str(exc)))
    if settings.embedding_provider == "mock":
        v.append(GuardViolation(*_mock("EMBEDDING_PROVIDER")))
    elif (settings.embedding_model or "").strip() in PLACEHOLDER_EMBEDDING_MODELS:
        v.append(GuardViolation("EMBEDDING_MODEL_NOT_SET", "EMBEDDING_MODEL",
                                "EMBEDDING_MODEL is empty or the mock placeholder. Set the embedding model name."))
    if settings.embedding_provider == "local":
        if not _COMMIT_SHA.fullmatch((settings.embedding_model_revision or "").strip()):
            v.append(GuardViolation("EMBEDDING_REVISION_NOT_PINNED", "EMBEDDING_MODEL_REVISION",
                                    "EMBEDDING_MODEL_REVISION must be the model's 40-character commit SHA."))
        if not settings.embedding_local_files_only:
            v.append(GuardViolation("EMBEDDING_DOWNLOAD_ALLOWED", "EMBEDDING_LOCAL_FILES_ONLY",
                                    "EMBEDDING_LOCAL_FILES_ONLY must be true: the model is loaded from the local "
                                    "cache, never downloaded at runtime."))
    if auth_settings is not None:
        if auth_settings.public_key_file is None:
            v.append(GuardViolation("AUTH_KEY_MISSING", "AI_AUTH_PUBLIC_KEY_FILE",
                                    "AI_AUTH_PUBLIC_KEY_FILE is not set: no backend context could be verified."))
        if auth_settings.issuer in DEVELOPMENT_ISSUERS:
            v.append(GuardViolation("DEVELOPMENT_AUTH_ISSUER", "AI_AUTH_ISSUER",
                                    "AI_AUTH_ISSUER is the local test issuer. Use the production backend issuer."))
    if resolution is not None:
        for f in resolution.ignored:
            v.append(GuardViolation(
                "CONFLICTING_ENV_FILE", "AI_ENV_FILE",
                f"{f.path} defines AI settings ({', '.join(f.keys)}) but is not the selected configuration. "
                "Remove those settings from it, or select it explicitly with AI_ENV_FILE.",
            ))
    return v


def check_components(llm: Any, data_provider: Any, embedder: Any,
                     index_embedder: Optional[str]) -> List[GuardViolation]:
    """Production checks on the instances that will serve requests."""
    from ai.services.data.mock_provider import MockDataProvider
    from ai.services.llm.mock_llm import MockLLMService
    from ai.services.rag.embeddings import MockEmbeddingService

    v: List[GuardViolation] = []
    if isinstance(llm, MockLLMService) or getattr(llm, "provider_name", None) == "mock":
        v.append(GuardViolation("MOCK_LLM", "llm", f"The LLM service is a mock ({type(llm).__name__})."))
    elif type_name(llm) not in APPROVED_PRODUCTION_TYPES["llm"]:
        v.append(GuardViolation("UNAPPROVED_LLM", "llm",
                                f"{type(llm).__name__} is not an approved production LLM implementation."))

    if isinstance(data_provider, MockDataProvider):
        v.append(GuardViolation("MOCK_DATA_PROVIDER", "data_provider",
                                f"The data provider is a mock ({type(data_provider).__name__})."))
    elif type_name(data_provider) not in APPROVED_PRODUCTION_TYPES["data_provider"]:
        v.append(GuardViolation("UNAPPROVED_DATA_PROVIDER", "data_provider",
                                f"{type(data_provider).__name__} is not an approved production data provider."))

    embedder_id = str(getattr(embedder, "identifier", "") or "")
    if isinstance(embedder, MockEmbeddingService) or embedder_id.startswith("mock"):
        v.append(GuardViolation("MOCK_EMBEDDINGS", "embedding",
                                f"The embedding service is a mock ({type(embedder).__name__})."))
    elif type_name(embedder) not in APPROVED_PRODUCTION_TYPES["embedding"]:
        v.append(GuardViolation("UNAPPROVED_EMBEDDING", "embedding",
                                f"{type(embedder).__name__} is not an approved production embedding implementation."))

    if not index_embedder:
        v.append(GuardViolation("RAG_INDEX_MISSING", "rag_index",
                                "No document index was found. Build it with the production embedding provider."))
    elif index_embedder.startswith("mock"):
        v.append(GuardViolation("MOCK_RAG_INDEX", "rag_index",
                                "The document index was built with mock embeddings. Rebuild it with the production "
                                "embedding provider."))
    elif embedder_id and index_embedder != embedder_id:
        v.append(GuardViolation("RAG_INDEX_EMBEDDER_MISMATCH", "rag_index",
                                "The document index was built with a different embedder than the one configured. "
                                "Rebuild the index."))
    return v


def read_index_embedder(processed_dir: Path) -> Optional[str]:
    """Identifier of the embedder the document index was built with (ai/services/rag/ingest.py state file)."""
    from ai.services.rag.ingest import STATE_FILE
    try:
        state = json.loads((Path(processed_dir) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = state.get("embedder") if isinstance(state, dict) else None
    return value if isinstance(value, str) and value else None


def _secret(value: Any) -> Optional[str]:
    """Plain value of a SecretStr (or str) for an emptiness check - never stored or returned outward."""
    return value.get_secret_value() if hasattr(value, "get_secret_value") else value


def _mock(setting: str) -> tuple:
    code, message = _MOCK_SETTING[setting]
    return code, setting, message
