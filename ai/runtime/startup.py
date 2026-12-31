"""Guarded startup (Phase AI-11.1): the production entry point for building the AI service.

    from ai.runtime.startup import build_guarded_request_handler
    handler = build_guarded_request_handler()      # once, before serving any request

It takes the settings every factory uses (ai.config.get_settings, resolved by ai/runtime/environment.py),
verifies they still equal a fresh load (a cache filled before the environment changed is refused - nothing
is ever overridden), reports ignored env files, runs the production guard
(ai/runtime/guard.py) BEFORE anything is built and again on the built components, logs
one line of safe startup diagnostics, and only then returns the AI-9 request handler
(ai/integration/handler.py, unchanged). Any problem raises a RuntimeConfigurationError
subclass: the service must not start.

Diagnostics (logger "imedora.ai.runtime") hold allow-listed metadata only: environment,
env-file source, provider settings, implementation class names, a sanitised model id,
the LLM endpoint HOST (never path, query or credentials), the embedder identifiers,
the guard result and violation codes. Never: API keys, tokens, headers, full URLs,
environment dumps or the settings object.
"""
import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlsplit

from ai.config import get_settings, load_settings, resolve_settings_source
from ai.runtime.environment import EnvFileResolution, RuntimeEnvironment
from ai.runtime.errors import ConfigurationError, ProductionGuardError, RuntimeConfigurationError, StartupError
from ai.runtime.guard import (
    GuardViolation, check_components, check_settings, read_index_embedder, settings_differences, settings_mismatch,
)

logger = logging.getLogger("imedora.ai.runtime")

_SAFE_ID = re.compile(r"[A-Za-z0-9._:/@+-]{1,100}")
NOT_BUILT = "not_built"


def safe_identifier(value: Optional[str], secrets: Iterable[Optional[str]] = ()) -> str:
    """A model/embedder id fit for a log line: unset, redacted if it contains a secret, or a short plain token."""
    if not value:
        return "unset"
    if any(s and s in value for s in secrets):
        return "<redacted>"
    return value if _SAFE_ID.fullmatch(value) else "<unprintable>"


def safe_endpoint(url: Optional[str]) -> Optional[str]:
    """Only the host of a base URL - userinfo, path and query (where credentials can hide) are dropped."""
    if not url:
        return None
    try:
        host = urlsplit(url).hostname
    except ValueError:
        host = None
    return host if host and _SAFE_ID.fullmatch(host) else "<invalid>"


@dataclass(frozen=True)
class StartupDiagnostics:
    environment: str
    env_file_source: str
    ignored_env_files: Tuple[str, ...]
    llm_provider: str
    llm_implementation: str
    llm_model: str
    llm_endpoint: Optional[str]
    data_provider: str
    data_provider_implementation: str
    embedding_provider: str
    embedding_implementation: str
    embedding_model: str
    rag_index_embedder: str
    vector_store: str
    production_guard: str            # passed | failed (production) | not_required | refused (dev/test)
    violations: Tuple[str, ...] = ()

    def log_fields(self) -> Dict[str, Any]:
        return asdict(self)

    def log_line(self) -> str:
        parts = []
        for key, value in self.log_fields().items():
            if isinstance(value, tuple):
                value = ",".join(value)
            if value not in (None, ""):
                parts.append(f"{key}={value}")
        return "startup " + " ".join(parts)


@dataclass
class StartupResult:
    handler: Any
    diagnostics: StartupDiagnostics
    replay_cache: Any = None  # ai.runtime.trust.TokenReplayCache guarding this handler's tokens
    verifier: Any = None      # the ReplayGuardVerifier the handler uses (its admit() is the HTTP pre-check)
    resources: Tuple[Any, ...] = ()  # what close_runtime() releases: the LLM service, the data provider


@dataclass
class _Components:
    llm: Any = None
    data_provider: Any = None
    embedder: Any = None
    index_embedder: Optional[str] = None
    violations: List[GuardViolation] = field(default_factory=list)


def start_ai_runtime(verifier: Any = None, *, timeout_seconds: float = 120.0, agent_workers: int = 4) -> StartupResult:
    """Resolve configuration, enforce the production guard, log diagnostics, build the request handler.
    `agent_workers`: the orchestrator's thread pool; the HTTP service passes its concurrency limit, so an admitted
    request never waits for a worker while its timeout runs."""
    resolution = resolve_settings_source()          # same rule get_settings() uses, plus the ignored-file scan
    production = resolution.environment is RuntimeEnvironment.PRODUCTION
    settings = get_settings()                       # what every factory will use (cached)
    current = load_settings(resolution)             # a fresh load right now
    for ignored in resolution.ignored:
        logger.warning("config env_file_ignored path=%s keys=%s environment=%s", ignored.path,
                       ",".join(ignored.keys), resolution.environment.value)

    differing = settings_differences(settings, current)
    if differing and not production:
        mismatch = settings_mismatch(differing)
        _log_failure(current, resolution, _Components(), [mismatch], "refused")
        raise StartupError(mismatch.code, mismatch.message)

    if production:
        violations = ([settings_mismatch(differing)] if differing else []) + check_settings(
            settings, _auth_settings(), resolution)
        if verifier is not None:
            violations.append(GuardViolation("INJECTED_VERIFIER", "verifier",
                                             "Production builds its verifier from AI_AUTH_* settings; "
                                             "an injected verifier is refused."))
        if violations:  # refuse before building anything (no SDK client, no index load)
            _fail(settings, resolution, _Components(), violations)

    components = _build_components(settings, production)
    if production:
        # A component that could not be built is already a violation; don't report it twice.
        not_built = {name for name, obj in (("llm", components.llm), ("data_provider", components.data_provider),
                                            ("embedding", components.embedder)) if obj is None}
        violations = components.violations + [
            v for v in check_components(components.llm, components.data_provider, components.embedder,
                                        components.index_embedder)
            if v.setting not in not_built]
        if violations:
            _fail(settings, resolution, components, violations)

    # AI-11.2: the verifier is the AI-9 Ed25519 check under the current + previous backend keys, wrapped in
    # single-use (replay) protection - built here from configuration; production never accepts an injected one.
    from ai.runtime.trust import ReplayGuardVerifier, TokenReplayCache, TrustSettings, build_trusted_verifier
    from ai.security.errors import AuthConfigurationError
    if verifier is None:
        try:
            verifier, replay_cache = build_trusted_verifier()
        except AuthConfigurationError as exc:  # its messages carry no key material
            raise StartupError("AUTH_NOT_CONFIGURED", str(exc)) from None
    else:  # development / test only (production refused it above)
        replay_cache = TokenReplayCache(TrustSettings().replay_cache_max_entries)
        verifier = ReplayGuardVerifier(verifier, replay_cache)

    from ai.integration.handler import build_request_handler
    handler = build_request_handler(verifier, llm=components.llm, provider=components.data_provider,
                                    timeout_seconds=timeout_seconds, agent_workers=agent_workers)
    diagnostics = _diagnostics(settings, resolution, components, "passed" if production else "not_required")
    logger.info(diagnostics.log_line(), extra={"startup": diagnostics.log_fields()})
    return StartupResult(handler, diagnostics, replay_cache, verifier,
                         tuple(r for r in (components.llm, components.data_provider) if r is not None))


def close_runtime(result: Optional[StartupResult]) -> None:
    """Process shutdown (the HTTP service's lifespan): cancel the requests still running (no further model or tool
    call), close the provider clients, forget the cached services. Every step is attempted; a failure is logged as
    its type only. Idempotent."""
    if result is None:
        return
    orchestrator = getattr(result.handler, "_orchestrator", None)
    targets = ([orchestrator] if orchestrator is not None else []) + list(result.resources)
    for target in targets:
        close = getattr(target, "close", None)
        if not callable(close):
            continue
        try:
            close()
        except Exception as exc:  # noqa: BLE001 - shutdown goes on
            logger.warning("shutdown close failed component=%s error=%s", type(target).__name__, type(exc).__name__)
    clear_runtime_caches()  # a closed client is never served again (a restart in the same process rebuilds)


def build_guarded_request_handler(verifier: Any = None, *, timeout_seconds: float = 120.0) -> Any:
    return start_ai_runtime(verifier, timeout_seconds=timeout_seconds).handler


def clear_runtime_caches() -> None:
    """Forget cached settings and the services built from them (tests; a process restart does the same)."""
    from ai.services.knowledge.knowledge_base import get_knowledge_base
    from ai.services.llm.factory import get_llm_service
    from ai.services.rag.factory import get_rag_runtime

    for cached in (get_settings, get_llm_service, get_rag_runtime, get_knowledge_base):
        clear = getattr(cached, "cache_clear", None)  # absent only if a test replaced the function
        if clear is not None:
            clear()


# ---------------------------------------------------------------------------
def _build_components(settings: Any, production: bool) -> _Components:
    """Build the instances that will serve requests (the cached ones the tools use).

    In production a component that cannot be built becomes a guard violation (reported together with
    the others); elsewhere it is a StartupError. Only messages written by IMedora are passed on.
    """
    from ai.services.data.factory import get_data_provider
    from ai.services.llm.errors import LLMNotConfiguredError
    from ai.services.llm.factory import get_llm_service
    from ai.services.rag.factory import get_rag_runtime

    out = _Components()

    def attempt(code: str, setting: str, build, safe_errors: tuple):
        try:
            return build()
        except ProductionGuardError:
            raise
        except safe_errors as exc:
            message = f"{setting}: {exc}"
        except Exception as exc:  # noqa: BLE001 - foreign text could hold request or key data
            message = f"{setting}: the component could not be created ({type(exc).__name__})."
        if not production:
            raise StartupError(code, message)
        out.violations.append(GuardViolation(code, setting, message))
        return None

    out.llm = attempt("LLM_UNAVAILABLE", "LLM_PROVIDER", get_llm_service, (LLMNotConfiguredError,))
    from ai.services.data.backend_provider import BackendProviderConfigError
    out.data_provider = attempt("DATA_PROVIDER_UNAVAILABLE", "DATA_PROVIDER", get_data_provider,
                                (NotImplementedError, BackendProviderConfigError))
    runtime = attempt("EMBEDDING_UNAVAILABLE", "EMBEDDING_PROVIDER", get_rag_runtime,
                      (NotImplementedError, RuntimeError))
    if runtime is not None:
        out.embedder = runtime.retriever.embedder
    out.index_embedder = read_index_embedder(settings.processed_path)
    return out


def _fail(settings: Any, resolution: EnvFileResolution, components: _Components,
          violations: List[GuardViolation]) -> None:
    _log_failure(settings, resolution, components, violations, "failed")
    raise ProductionGuardError(violations)


def _log_failure(settings: Any, resolution: EnvFileResolution, components: _Components,
                 violations: List[GuardViolation], guard: str) -> None:
    diagnostics = _diagnostics(settings, resolution, components, guard, violations)
    logger.error(diagnostics.log_line(), extra={"startup": diagnostics.log_fields()})


def _auth_settings() -> Any:
    """AI-9 verifier settings (environment only), without letting a ValidationError echo values."""
    from pydantic import ValidationError

    from ai.security.settings import AuthSettings
    try:
        return AuthSettings()
    except ValidationError as exc:
        fields = sorted({"AI_AUTH_" + str(e["loc"][0]).upper() for e in exc.errors() if e.get("loc")}) or ["?"]
    # Raised outside the except block: no __context__ chain carrying the original message and its values.
    raise ConfigurationError("INVALID_SETTINGS", f"Invalid verifier settings: {', '.join(fields)} (values not shown).")


def _diagnostics(settings: Any, resolution: EnvFileResolution, components: _Components, guard: str,
                 violations: Iterable[GuardViolation] = ()) -> StartupDiagnostics:
    secrets = (settings.llm_api_key_value(),)  # used only to redact, never emitted

    def impl(obj: Any) -> str:
        return type(obj).__name__ if obj is not None else NOT_BUILT

    return StartupDiagnostics(
        environment=resolution.environment.value,
        env_file_source=resolution.source,
        ignored_env_files=tuple(str(f.path) for f in resolution.ignored),
        llm_provider=settings.llm_provider,
        llm_implementation=impl(components.llm),
        llm_model=safe_identifier(settings.llm_model, secrets),
        llm_endpoint=safe_endpoint(settings.llm_base_url),
        data_provider=settings.data_provider,
        data_provider_implementation=impl(components.data_provider),
        embedding_provider=settings.embedding_provider,
        embedding_implementation=impl(components.embedder),
        embedding_model=safe_identifier(settings.embedding_model, secrets),
        rag_index_embedder=safe_identifier(components.index_embedder, secrets),
        vector_store=settings.vector_store_type,
        production_guard=guard,
        violations=tuple(v.code for v in violations),
    )


__all__ = ["StartupDiagnostics", "StartupResult", "build_guarded_request_handler", "clear_runtime_caches", "close_runtime",
           "safe_endpoint", "safe_identifier", "start_ai_runtime", "RuntimeConfigurationError"]
