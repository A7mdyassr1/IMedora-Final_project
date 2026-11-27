"""Phase AI-11.1: configuration resolution, production guard, safe startup diagnostics.

Hermetic: every test runs in an empty temporary working directory, with the package directory
(where development looks for ai/.env) pointed at an empty temporary directory, and all AI_* /
provider variables removed. No test reads the repository's real .env files, and no provider API
is called (SDK clients are only constructed; constructing them makes no request). Every secret
used here is a recognisable fake.
"""
import json
import logging
import os
import pickle
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from pydantic import SecretStr, ValidationError

from ai import config as config_module
from ai.config import AI_SETTING_NAMES, AISettings, get_settings, load_settings, resolve_settings_source
from ai.integration.handler import AIRequestHandler
from ai.runtime import environment as environment_module
from ai.runtime import guard as guard_module
from ai.runtime.environment import PACKAGE_DIR, RuntimeEnvironment, ai_keys_in_file, resolve_environment
from ai.runtime.errors import ConfigurationError, ProductionGuardError, StartupError
from ai.runtime.guard import (
    APPROVED_PRODUCTION_TYPES, DEVELOPMENT_ISSUERS, check_components, check_settings, read_index_embedder,
    settings_differences, type_name,
)
from ai.runtime.startup import clear_runtime_caches, safe_endpoint, safe_identifier, start_ai_runtime
from ai.security.settings import AuthSettings
from ai.security.testing import TEST_ISSUER, LocalContextIssuer
from ai.services.data.base import DataProvider
from ai.services.data.factory import get_data_provider
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.anthropic_llm import AnthropicLLMService
from ai.services.llm.factory import build_llm_service
from ai.services.llm.mock_llm import MockLLMService
from ai.services.rag.embeddings import LocalEmbeddingService, MockEmbeddingService, build_embedding_service

SECRET_KEY = "sk-ai111-SECRET-KEY-0123456789"
SECRET_PASSWORD = "pw-ai111-SECRET"
SECRET_QUERY = "q-ai111-SECRET"
SECRETS = (SECRET_KEY, SECRET_PASSWORD, SECRET_QUERY)
RUNTIME_LOGGER = "imedora.ai.runtime"


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    names = set(AI_SETTING_NAMES) | {
        "AI_ENVIRONMENT", "AI_ENV_FILE", "AI_AUTH_PUBLIC_KEY_FILE", "AI_AUTH_ISSUER", "AI_AUTH_AUDIENCE",
        "AI_AUTH_MAX_LIFETIME_SECONDS", "AI_AUTH_CLOCK_SKEW_SECONDS"}
    for name in names:
        monkeypatch.delenv(name, raising=False)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    (tmp_path / "pkg").mkdir()
    monkeypatch.chdir(cwd)
    # Development looks for <package>/.env: point it at an empty temp dir so the real ai/.env is never read.
    monkeypatch.setattr(environment_module, "PACKAGE_DIR", tmp_path / "pkg")
    clear_runtime_caches()
    yield
    clear_runtime_caches()


@pytest.fixture
def pkg(tmp_path):
    return tmp_path / "pkg"  # the package directory the resolver uses in these tests


@pytest.fixture
def fake_sentence_transformers(monkeypatch):
    """A stand-in for the sentence-transformers package (not installed; would download a model)."""
    class SentenceTransformer:
        def __init__(self, name, **options):
            self.name, self.options = name, options

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=SentenceTransformer))


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def public_key_file(tmp_path) -> Path:
    pem = Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    path = tmp_path / "backend_public.pem"
    path.write_bytes(pem)
    return path


def data_dir(tmp_path, embedder: str) -> Path:
    d = tmp_path / "data"
    write(d / "processed" / "ingest_state.json", '{"embedder": "%s", "documents": {}}' % embedder)
    (d / "device_knowledge").mkdir(parents=True, exist_ok=True)
    return d


TEST_EMBEDDING_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
TEST_INDEX_EMBEDDER = f"local:test-embedding-model@{TEST_EMBEDDING_REVISION}"


def real_production_env(monkeypatch, tmp_path, llm_provider="anthropic"):
    """Production configuration with real (non-mock) providers. Nothing here makes a network call."""
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    monkeypatch.setenv("LLM_PROVIDER", llm_provider)
    monkeypatch.setenv("LLM_MODEL", "claude-test-model")
    monkeypatch.setenv("LLM_API_KEY", SECRET_KEY)
    monkeypatch.setenv("DATA_PROVIDER", "backend")
    monkeypatch.setenv("BACKEND_API_BASE_URL", "http://backend:8000")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding-model")
    monkeypatch.setenv("EMBEDDING_MODEL_REVISION", TEST_EMBEDDING_REVISION)
    monkeypatch.setenv("EMBEDDING_LOCAL_FILES_ONLY", "true")
    monkeypatch.setenv("AI_DATA_DIR", str(data_dir(tmp_path, TEST_INDEX_EMBEDDER)))
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(public_key_file(tmp_path)))


class BackendDataProviderStub(DataProvider):
    """Plays a future real DataProvider; approved only inside the tests that need it."""


BackendDataProviderStub.__abstractmethods__ = frozenset()


def backend_stub() -> DataProvider:
    return BackendDataProviderStub()  # pyright: ignore[reportAbstractUsage]  (abstract methods cleared above)


class UnknownLLM:
    provider_name = "custom"


class RealLookingEmbedder(MockEmbeddingService):
    @property
    def identifier(self):
        return "local:pretend"


def local_embedder(model="test-embedding-model"):
    embedder = LocalEmbeddingService.__new__(LocalEmbeddingService)  # no model download
    embedder.model_name = model
    return embedder


def anthropic_llm():
    return AnthropicLLMService("claude-test-model", SECRET_KEY, client=object())


def assert_no_secrets(*texts):
    for text in texts:
        for secret in SECRETS:
            assert secret not in str(text)


# ---------------------------------------------------------------------------
# environment resolution
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    (None, RuntimeEnvironment.DEVELOPMENT), ("", RuntimeEnvironment.DEVELOPMENT),
    ("  ", RuntimeEnvironment.DEVELOPMENT), ("development", RuntimeEnvironment.DEVELOPMENT),
    ("test", RuntimeEnvironment.TEST), ("production", RuntimeEnvironment.PRODUCTION),
    (" Production ", RuntimeEnvironment.PRODUCTION), ("PRODUCTION", RuntimeEnvironment.PRODUCTION),
])
def test_environment_names(raw, expected):
    environ = {} if raw is None else {"AI_ENVIRONMENT": raw}
    assert resolve_environment(environ) is expected


@pytest.mark.parametrize("raw", ["prod", "staging", "live", "productionx", "dev", "Prod-X9-SECRET"])
def test_unknown_environment_fails_closed_without_echoing_the_value(raw):
    with pytest.raises(ConfigurationError) as exc:
        resolve_environment({"AI_ENVIRONMENT": raw})
    assert exc.value.code == "INVALID_ENVIRONMENT"
    assert repr(raw) not in str(exc.value) and "SECRET" not in str(exc.value)


def test_development_uses_the_package_env_file_whatever_the_working_directory(tmp_path, pkg):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    for cwd in (tmp_path / "cwd", tmp_path, pkg):
        r = resolve_settings_source(environ={}, cwd=cwd, package_dir=pkg)
        assert r.environment is RuntimeEnvironment.DEVELOPMENT
        assert r.env_file == (pkg / ".env").resolve() and r.source == "package"


def test_development_without_a_package_env_file_uses_no_file(pkg):
    r = resolve_settings_source(environ={}, cwd=pkg, package_dir=pkg)
    assert r.env_file is None and r.source == "none" and r.ignored == ()


@pytest.mark.parametrize("environment", ["test", "production"])
def test_test_and_production_load_no_file_by_default(environment, pkg):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    r = resolve_settings_source(environ={"AI_ENVIRONMENT": environment}, cwd=pkg, package_dir=pkg)
    assert r.env_file is None and r.source == "none"
    assert [f.keys for f in r.ignored] == [("LLM_MODEL",)]  # reported, never silently used


@pytest.mark.parametrize("environment", ["development", "test", "production"])
def test_explicit_env_file_is_used_in_every_environment(environment, tmp_path, pkg):
    chosen = write(tmp_path / "secrets" / "ai.env", "LLM_MODEL=explicit\n")
    r = resolve_settings_source(environ={"AI_ENVIRONMENT": environment, "AI_ENV_FILE": str(chosen)},
                         cwd=tmp_path / "cwd", package_dir=pkg)
    assert r.env_file == chosen.resolve() and r.source == "AI_ENV_FILE"


def test_explicit_env_file_must_be_absolute_and_exist(tmp_path, pkg):
    with pytest.raises(ConfigurationError) as exc:
        resolve_settings_source(environ={"AI_ENV_FILE": "ai/.env"}, cwd=tmp_path, package_dir=pkg)
    assert exc.value.code == "ENV_FILE_NOT_ABSOLUTE"
    missing = str(tmp_path / "missing" / "SECRET-name.env")
    with pytest.raises(ConfigurationError) as exc:
        resolve_settings_source(environ={"AI_ENV_FILE": missing}, cwd=tmp_path, package_dir=pkg)
    assert exc.value.code == "ENV_FILE_NOT_FOUND" and "SECRET-name" not in str(exc.value)


def test_working_directory_env_with_ai_settings_is_reported_as_ignored(tmp_path, pkg):
    write(pkg / ".env", "LLM_PROVIDER=openai\nLLM_MODEL=from-package\n")
    cwd_env = write(tmp_path / "cwd" / ".env", f"DATABASE_URL=postgresql://x\nllm_provider=anthropic\nLLM_API_KEY={SECRET_KEY}\n")
    r = resolve_settings_source(environ={}, cwd=tmp_path / "cwd", package_dir=pkg)
    assert r.env_file == (pkg / ".env").resolve()
    assert len(r.ignored) == 1 and r.ignored[0].path == cwd_env.resolve()
    assert r.ignored[0].keys == ("LLM_API_KEY", "LLM_PROVIDER")  # names only
    assert_no_secrets(r)


def test_working_directory_env_without_ai_settings_is_not_a_conflict(tmp_path, pkg):
    write(tmp_path / "cwd" / ".env", "DATABASE_URL=postgresql://imedora@localhost/imedora\n")
    assert resolve_settings_source(environ={}, cwd=tmp_path / "cwd", package_dir=pkg).ignored == ()


def test_ai_keys_in_file_returns_names_never_values(tmp_path):
    f = write(tmp_path / "x.env", f"LLM_API_KEY={SECRET_KEY}\nOTHER=1\n# LLM_MODEL=commented\n")
    assert ai_keys_in_file(f, AI_SETTING_NAMES) == ("LLM_API_KEY",)


def test_the_package_dir_is_the_ai_package():
    assert (PACKAGE_DIR / "config.py").is_file()


# ---------------------------------------------------------------------------
# centralized configuration: get_settings() follows the rule everywhere
# ---------------------------------------------------------------------------
def test_get_settings_reads_the_package_env_in_development_whatever_the_working_directory(tmp_path, pkg, monkeypatch):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    write(tmp_path / "cwd" / ".env", "LLM_MODEL=from-cwd\nEMBEDDING_MODEL=cwd-embed\n")
    elsewhere = write(tmp_path / "elsewhere" / ".env", "LLM_MODEL=from-elsewhere\n").parent
    seen = []
    for directory in (tmp_path / "cwd", elsewhere, pkg, tmp_path):
        monkeypatch.chdir(directory)
        clear_runtime_caches()
        s = get_settings()
        seen.append((s.llm_model, s.embedding_model))
    assert set(seen) == {("from-package", "mock-embedding")}  # nothing from any working-directory .env


def test_process_environment_overrides_the_env_file(pkg, monkeypatch):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    monkeypatch.setenv("LLM_MODEL", "from-environment")
    assert get_settings().llm_model == "from-environment"


@pytest.mark.parametrize("environment", ["test", "production"])
def test_test_and_production_read_environment_variables_only(tmp_path, pkg, monkeypatch, environment):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    write(tmp_path / "cwd" / ".env", "LLM_MODEL=from-cwd\n")
    monkeypatch.setenv("AI_ENVIRONMENT", environment)
    monkeypatch.setenv("EMBEDDING_MODEL", "from-env")
    s = get_settings()
    assert (s.llm_model, s.embedding_model) == ("mock-model", "from-env")


def test_explicit_env_file_is_what_get_settings_reads(tmp_path, monkeypatch):
    chosen = write(tmp_path / "secrets" / "ai.env", "LLM_MODEL=explicit\n")
    monkeypatch.setenv("AI_ENVIRONMENT", "test")
    monkeypatch.setenv("AI_ENV_FILE", str(chosen))
    assert get_settings().llm_model == "explicit"


def test_ai_environment_in_an_env_file_is_ignored(tmp_path, pkg):
    write(pkg / ".env", "AI_ENVIRONMENT=production\nAI_ENV_FILE=/elsewhere.env\n")
    write(tmp_path / "cwd" / ".env", "AI_ENVIRONMENT=production\n")
    r = resolve_settings_source()
    assert r.environment is RuntimeEnvironment.DEVELOPMENT and r.source == "package"


def test_directly_built_settings_read_no_env_file(tmp_path, pkg):
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    write(tmp_path / "cwd" / ".env", "LLM_MODEL=from-cwd\n")
    assert AISettings.model_config.get("env_file", "<unset>") is None
    assert AISettings().llm_model == "mock-model"


def test_load_settings_is_fresh_and_get_settings_is_cached(monkeypatch):
    first = get_settings()
    monkeypatch.setenv("LLM_MODEL", "changed")
    assert get_settings() is first and first.llm_model == "mock-model"
    assert load_settings().llm_model == "changed"


def test_settings_differences_names_fields_never_values():
    a = settings(llm_model="m1", llm_api_key=SECRET_KEY)
    b = settings(llm_model="m2")
    diff = settings_differences(a, b)
    assert diff == ("LLM_API_KEY", "LLM_MODEL") and settings_differences(a, a) == ()
    assert settings_differences(a, settings(llm_model="m1", llm_api_key="other")) == ("LLM_API_KEY",)
    assert_no_secrets(diff)


def test_configuration_module_dependencies_are_one_way():
    """config -> runtime.environment -> runtime.errors; the resolver never imports ai.config."""
    source = Path(environment_module.__file__).read_text(encoding="utf-8")
    assert "ai.config" not in source.replace("ai.config imports", "").replace("ai.config, which", "")
    import ast
    import ai.runtime as runtime_package
    init = ast.parse(Path(runtime_package.__file__).read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(init) if isinstance(n, (ast.Import, ast.ImportFrom))]  # package pulls nothing in


@pytest.mark.parametrize("environment", ["development", "test", "production"])
def test_startup_never_mutates_settings_configuration_or_the_environment(monkeypatch, environment):
    monkeypatch.setenv("AI_ENVIRONMENT", environment)
    env_before, config_before = dict(os.environ), dict(AISettings.model_config)
    try:
        start_ai_runtime(LocalContextIssuer().verifier() if environment != "production" else None)
    except ProductionGuardError:  # production refuses the default configuration; only side effects matter here
        assert environment == "production"
    assert dict(AISettings.model_config) == config_before and AISettings.model_config.get("env_file", "<unset>") is None
    assert dict(os.environ) == env_before


def test_repeated_startups_are_independent_and_consistent():
    issuer = LocalContextIssuer()
    first = start_ai_runtime(issuer.verifier())
    second = start_ai_runtime(issuer.verifier())
    assert first.diagnostics == second.diagnostics and first.handler is not second.handler


def test_concurrent_startups_do_not_interfere():
    from concurrent.futures import ThreadPoolExecutor
    issuer = LocalContextIssuer()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: start_ai_runtime(issuer.verifier()).diagnostics, range(16)))
    assert len(set(results)) == 1 and AISettings.model_config.get("env_file", "<unset>") is None


def test_concurrent_first_loads_agree(pkg):
    from concurrent.futures import ThreadPoolExecutor
    write(pkg / ".env", f"LLM_MODEL=from-package\nLLM_API_KEY={SECRET_KEY}\n")
    with ThreadPoolExecutor(max_workers=8) as pool:
        loaded = list(pool.map(lambda _: get_settings(), range(32)))
    assert {(s.llm_model, s.llm_api_key_value()) for s in loaded} == {("from-package", SECRET_KEY)}


def test_settings_cached_before_the_environment_changed_are_refused(monkeypatch, tmp_path, fake_sentence_transformers):
    get_settings()                                   # cached as development (mock everything)
    real_production_env(monkeypatch, tmp_path)       # ...then the process switches to production
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert "SETTINGS_MISMATCH" in exc.value.codes
    with pytest.raises(ProductionGuardError) as exc:  # the unguarded factory path refuses too
        build_llm_service()
    assert exc.value.codes == ("MOCK_LLM",)


def test_development_startup_refuses_settings_cached_before_a_change(monkeypatch):
    get_settings()
    monkeypatch.setenv("LLM_MODEL", "changed-later")
    with pytest.raises(StartupError) as exc:
        start_ai_runtime(LocalContextIssuer().verifier())
    assert exc.value.code == "SETTINGS_MISMATCH" and "LLM_MODEL" in str(exc.value)
    assert "changed-later" not in str(exc.value)


# ---------------------------------------------------------------------------
# production guard - settings
# ---------------------------------------------------------------------------
def settings(**values: Any) -> AISettings:
    """AISettings that reads no env file (`_env_file` is a pydantic-settings init option type checkers cannot see)."""
    return AISettings(_env_file=None, **values)  # pyright: ignore[reportCallIssue]


REAL = dict(llm_provider="anthropic", llm_model="claude-test-model", llm_api_key=SECRET_KEY,
            data_provider="backend", backend_api_base_url="http://backend:8000", embedding_provider="local",
            embedding_model="test-embedding-model", embedding_model_revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
            embedding_local_files_only=True)


def auth(tmp_path, **values):
    return AuthSettings(public_key_file=public_key_file(tmp_path), **values)


def codes(violations):
    return sorted(v.code for v in violations)


def test_default_configuration_is_refused_in_production(tmp_path):
    assert codes(check_settings(settings(), AuthSettings())) == [
        "AUTH_KEY_MISSING", "MOCK_DATA_PROVIDER", "MOCK_EMBEDDINGS", "MOCK_LLM"]


def test_real_configuration_passes_the_settings_checks(tmp_path):
    assert check_settings(settings(**REAL), auth(tmp_path)) == []


@pytest.mark.parametrize("change, expected", [
    ({"llm_provider": "mock"}, "MOCK_LLM"),
    ({"data_provider": "mock"}, "MOCK_DATA_PROVIDER"),
    ({"embedding_provider": "mock"}, "MOCK_EMBEDDINGS"),
    ({"llm_model": "mock-model"}, "LLM_MODEL_NOT_SET"),
    ({"llm_model": "  "}, "LLM_MODEL_NOT_SET"),
    ({"llm_api_key": None}, "LLM_API_KEY_MISSING"),
    ({"llm_api_key": " "}, "LLM_API_KEY_MISSING"),
    ({"embedding_model": "mock-embedding"}, "EMBEDDING_MODEL_NOT_SET"),
])
def test_each_mock_or_missing_setting_is_refused(tmp_path, change, expected):
    assert codes(check_settings(settings(**{**REAL, **change}), auth(tmp_path))) == [expected]


def test_the_local_test_issuer_is_refused_and_kept_in_sync(tmp_path):
    assert TEST_ISSUER in DEVELOPMENT_ISSUERS
    assert codes(check_settings(settings(**REAL), auth(tmp_path, issuer=TEST_ISSUER))) == ["DEVELOPMENT_AUTH_ISSUER"]


def test_an_ignored_env_file_with_ai_settings_is_refused_in_production(tmp_path, pkg):
    write(tmp_path / "cwd" / ".env", f"LLM_API_KEY={SECRET_KEY}\n")
    r = resolve_settings_source(environ={"AI_ENVIRONMENT": "production"}, cwd=tmp_path / "cwd", package_dir=pkg)
    v = check_settings(settings(**REAL), auth(tmp_path), r)
    assert codes(v) == ["CONFLICTING_ENV_FILE"] and "LLM_API_KEY" in v[0].message
    assert_no_secrets(*(x.message for x in v))


# ---------------------------------------------------------------------------
# production guard - components
# ---------------------------------------------------------------------------
def approve_backend_stub(monkeypatch):
    monkeypatch.setitem(APPROVED_PRODUCTION_TYPES, "data_provider",
                        frozenset({type_name(backend_stub())}))


def test_real_components_pass(monkeypatch):
    approve_backend_stub(monkeypatch)
    assert check_components(anthropic_llm(), backend_stub(), local_embedder(),
                            "local:test-embedding-model") == []


def test_mock_components_are_refused():
    v = check_components(MockLLMService(), MockDataProvider(), MockEmbeddingService(), "mock:512")
    assert codes(v) == ["MOCK_DATA_PROVIDER", "MOCK_EMBEDDINGS", "MOCK_LLM", "MOCK_RAG_INDEX"]


def test_a_mock_subclass_pretending_to_be_real_is_still_refused(monkeypatch):
    class DisguisedLLM(MockLLMService):
        provider_name = "anthropic"

    class DisguisedProvider(MockDataProvider):
        pass

    approve_backend_stub(monkeypatch)
    v = check_components(DisguisedLLM(), DisguisedProvider(), RealLookingEmbedder(), "local:pretend")
    assert codes(v) == ["MOCK_DATA_PROVIDER", "MOCK_EMBEDDINGS", "MOCK_LLM"]


def test_unknown_implementations_are_refused():
    v = check_components(UnknownLLM(), backend_stub(), object(), "local:x")
    assert codes(v) == ["UNAPPROVED_DATA_PROVIDER", "UNAPPROVED_EMBEDDING", "UNAPPROVED_LLM"]


def test_only_the_backend_data_provider_is_approved():
    assert APPROVED_PRODUCTION_TYPES["data_provider"] == frozenset(
        {"ai.services.data.backend_provider.BackendDataProvider"})


@pytest.mark.parametrize("index, expected", [
    (None, "RAG_INDEX_MISSING"), ("mock:512", "MOCK_RAG_INDEX"), ("local:other-model", "RAG_INDEX_EMBEDDER_MISMATCH"),
])
def test_the_document_index_must_match_the_production_embedder(monkeypatch, index, expected):
    approve_backend_stub(monkeypatch)
    assert codes(check_components(anthropic_llm(), backend_stub(), local_embedder(), index)) == [expected]


def test_read_index_embedder(tmp_path):
    assert read_index_embedder(tmp_path / "nothing") is None
    assert read_index_embedder(data_dir(tmp_path, "local:m") / "processed") == "local:m"
    write(tmp_path / "bad" / "ingest_state.json", "{not json")
    assert read_index_embedder(tmp_path / "bad") is None


# ---------------------------------------------------------------------------
# factories refuse mocks in production, allow them elsewhere
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("build, code", [
    (lambda: build_llm_service(settings()), "MOCK_LLM"),
    (lambda: get_data_provider(), "MOCK_DATA_PROVIDER"),
    (lambda: build_embedding_service(settings()), "MOCK_EMBEDDINGS"),
])
def test_factories_refuse_mocks_in_production(monkeypatch, build, code):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        build()
    assert exc.value.codes == (code,)


@pytest.mark.parametrize("environment", [None, "development", "test"])
def test_factories_still_build_mocks_in_development_and_test(monkeypatch, environment):
    if environment:
        monkeypatch.setenv("AI_ENVIRONMENT", environment)
    assert isinstance(build_llm_service(settings()), MockLLMService)
    assert isinstance(get_data_provider(), MockDataProvider)
    assert isinstance(build_embedding_service(settings()), MockEmbeddingService)


def test_factories_fail_closed_on_an_unknown_environment(monkeypatch):
    monkeypatch.setenv("AI_ENVIRONMENT", "prod")
    with pytest.raises(ConfigurationError):
        build_llm_service(settings())


# ---------------------------------------------------------------------------
# guarded startup
# ---------------------------------------------------------------------------
def test_production_with_defaults_is_refused_before_anything_is_built(monkeypatch, pkg, caplog):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")

    def must_not_build():
        raise AssertionError("a component was built before the settings checks")

    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", must_not_build)
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", must_not_build)
    caplog.set_level(logging.INFO, logger=RUNTIME_LOGGER)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert set(exc.value.codes) == {"MOCK_LLM", "MOCK_DATA_PROVIDER", "MOCK_EMBEDDINGS", "AUTH_KEY_MISSING"}
    record = next(r for r in caplog.records if r.name == RUNTIME_LOGGER)
    assert record.levelno == logging.ERROR and record.startup["production_guard"] == "failed"
    assert record.startup["llm_implementation"] == "not_built"


@pytest.mark.parametrize("mock_setting, code", [
    ("LLM_PROVIDER", "MOCK_LLM"), ("DATA_PROVIDER", "MOCK_DATA_PROVIDER"), ("EMBEDDING_PROVIDER", "MOCK_EMBEDDINGS"),
])
def test_production_with_one_mock_provider_is_refused(monkeypatch, tmp_path, pkg, fake_sentence_transformers,
                                                      mock_setting, code):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.setenv(mock_setting, "mock")
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert exc.value.codes == (code,)


def test_production_with_real_configuration_is_blocked_by_a_missing_backend_url(
        monkeypatch, tmp_path, pkg, fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.delenv("BACKEND_API_BASE_URL", raising=False)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert "BACKEND_API_BASE_URL_INVALID" in exc.value.codes
    assert "BACKEND_API_BASE_URL is required" in str(exc.value)


@pytest.mark.parametrize("url", ["ftp://backend", "http://user:pw@backend:8000", "http://backend:8000/api",
                                 "http://backend:8000?x=1", "backend:8000"])
def test_production_refuses_an_unusable_backend_url(monkeypatch, tmp_path, pkg, fake_sentence_transformers, url):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.setenv("BACKEND_API_BASE_URL", url)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert "BACKEND_API_BASE_URL_INVALID" in exc.value.codes
    assert "pw" not in str(exc.value) and "user" not in str(exc.value)


def test_production_with_real_configuration_and_the_backend_provider_starts(
        monkeypatch, tmp_path, pkg, fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.setenv("BACKEND_API_BASE_URL", "http://backend:8000")
    result = start_ai_runtime()
    assert type(result.handler._orchestrator._tools.provider).__name__ == "BackendDataProvider"


def test_production_with_real_configuration_and_an_approved_data_provider_starts(
        monkeypatch, tmp_path, pkg, fake_sentence_transformers, caplog):
    real_production_env(monkeypatch, tmp_path)
    approve_backend_stub(monkeypatch)
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: backend_stub())
    caplog.set_level(logging.INFO, logger=RUNTIME_LOGGER)
    result = start_ai_runtime()
    assert isinstance(result.handler, AIRequestHandler)
    d = result.diagnostics
    assert (d.environment, d.production_guard, d.violations) == ("production", "passed", ())
    assert (d.llm_implementation, d.data_provider_implementation, d.embedding_implementation) == (
        "AnthropicLLMService", "BackendDataProviderStub", "LocalEmbeddingService")
    assert d.llm_model == "claude-test-model" and d.rag_index_embedder == TEST_INDEX_EMBEDDER
    assert_no_secrets(caplog.text, repr(d), d.log_line())


def test_production_refuses_a_missing_api_key_and_placeholder_model(monkeypatch, tmp_path, pkg,
                                                                   fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.delenv("LLM_API_KEY")
    monkeypatch.setenv("LLM_MODEL", "mock-model")
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert set(exc.value.codes) == {"LLM_API_KEY_MISSING", "LLM_MODEL_NOT_SET"}


def test_production_refuses_an_injected_verifier(monkeypatch, tmp_path, pkg, fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime(LocalContextIssuer().verifier())
    assert exc.value.codes == ("INJECTED_VERIFIER",)


def test_production_refuses_a_conflicting_env_file_in_the_working_directory(monkeypatch, tmp_path, pkg,
                                                                           fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    write(tmp_path / "cwd" / ".env", "DATABASE_URL=x\nLLM_PROVIDER=mock\n")
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert exc.value.codes == ("CONFLICTING_ENV_FILE",)


def test_development_startup_ignores_a_working_directory_env_and_warns(tmp_path, pkg, caplog):
    """Repo-root situation: the root .env defines AI settings, ai/.env is the configuration."""
    write(pkg / ".env", "LLM_PROVIDER=mock\nLLM_MODEL=from-package\n")
    write(tmp_path / "cwd" / ".env", f"LLM_PROVIDER=anthropic\nLLM_MODEL=claude-x\nLLM_API_KEY={SECRET_KEY}\n")
    caplog.set_level(logging.INFO, logger=RUNTIME_LOGGER)
    result = start_ai_runtime(LocalContextIssuer().verifier())
    d = result.diagnostics
    assert (d.llm_provider, d.llm_model, d.llm_implementation) == ("mock", "from-package", "MockLLMService")
    warning = next(r for r in caplog.records if r.levelno == logging.WARNING)
    assert "env_file_ignored" in warning.getMessage()
    assert "LLM_API_KEY,LLM_MODEL,LLM_PROVIDER" in warning.getMessage()
    assert_no_secrets(caplog.text, repr(d))


def test_development_startup_uses_mocks_and_logs_safe_diagnostics(tmp_path, pkg, monkeypatch, caplog):
    write(pkg / ".env", "LLM_PROVIDER=mock\nLLM_MODEL=from-package\n")
    caplog.set_level(logging.INFO, logger=RUNTIME_LOGGER)
    issuer = LocalContextIssuer()
    result = start_ai_runtime(issuer.verifier())

    d = result.diagnostics
    assert (d.environment, d.env_file_source, d.production_guard) == ("development", "package", "not_required")
    assert (d.llm_provider, d.llm_implementation, d.llm_model) == ("mock", "MockLLMService", "from-package")
    assert (d.data_provider_implementation, d.embedding_implementation) == ("MockDataProvider", "MockEmbeddingService")
    info = next(r for r in caplog.records if r.levelno == logging.INFO and r.name == RUNTIME_LOGGER)
    for expected in ("environment=development", "llm_implementation=MockLLMService",
                     "embedding_implementation=MockEmbeddingService", "production_guard=not_required"):
        assert expected in info.getMessage()
    assert_no_secrets(caplog.text, repr(d))

    outcome = result.handler.handle({"question": "Status of DEV-001?"}, issuer.token())
    assert outcome.status is not None  # the AI-9 boundary serves requests as before


def test_an_ignored_file_with_identical_values_only_warns_in_development(tmp_path, pkg, caplog):
    write(tmp_path / "cwd" / ".env", "LLM_MODEL=mock-model\n")  # same value as the selected (default) settings
    caplog.set_level(logging.INFO, logger=RUNTIME_LOGGER)
    start_ai_runtime(LocalContextIssuer().verifier())
    warning = next(r for r in caplog.records if r.levelno == logging.WARNING)
    assert "env_file_ignored" in warning.getMessage() and "keys=LLM_MODEL" in warning.getMessage()


def test_development_startup_without_a_verifier_fails_closed(pkg):
    with pytest.raises(StartupError) as exc:
        start_ai_runtime()
    assert exc.value.code == "AUTH_NOT_CONFIGURED"


def test_development_startup_reports_an_unbuildable_provider(monkeypatch, pkg):
    monkeypatch.setenv("DATA_PROVIDER", "backend")
    with pytest.raises(StartupError) as exc:
        start_ai_runtime(LocalContextIssuer().verifier())
    assert exc.value.code == "DATA_PROVIDER_UNAVAILABLE"


def test_test_environment_startup_allows_mocks_and_ignores_the_package_file(monkeypatch, pkg):
    monkeypatch.setenv("AI_ENVIRONMENT", "test")
    write(pkg / ".env", "LLM_MODEL=from-package\n")
    result = start_ai_runtime(LocalContextIssuer().verifier())
    assert result.diagnostics.env_file_source == "none" and result.diagnostics.llm_model == "mock-model"


# ---------------------------------------------------------------------------
# secret redaction
# ---------------------------------------------------------------------------
def test_secrets_never_reach_errors_or_logs(monkeypatch, tmp_path, pkg, caplog):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "gpt-test")
    monkeypatch.setenv("LLM_API_KEY", SECRET_KEY)
    monkeypatch.setenv("LLM_BASE_URL", f"https://user:{SECRET_PASSWORD}@api.example.com/v1?key={SECRET_QUERY}")
    write(tmp_path / "cwd" / ".env", f"LLM_API_KEY={SECRET_KEY}\n")
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    record = next(r for r in caplog.records if r.name == RUNTIME_LOGGER and r.levelno == logging.ERROR)
    assert record.startup["llm_endpoint"] == "api.example.com"
    assert_no_secrets(caplog.text, str(exc.value), repr(exc.value.violations), record.startup)


@pytest.mark.parametrize("value, expected", [
    (None, "unset"), ("", "unset"), ("claude-sonnet-5-5", "claude-sonnet-5-5"),
    ("models/gemini-3.5-flash", "models/gemini-3.5-flash"), (SECRET_KEY, "<redacted>"),
    (f"prefix-{SECRET_KEY}", "<redacted>"), ("has space", "<unprintable>"), ("x" * 101, "<unprintable>"),
    ("Bearer\nabc", "<unprintable>"),
])
def test_safe_identifier(value, expected):
    assert safe_identifier(value, (SECRET_KEY,)) == expected


@pytest.mark.parametrize("url, expected", [
    (None, None), ("", None), ("https://api.example.com/v1", "api.example.com"),
    (f"https://user:{SECRET_PASSWORD}@host.example/v1?key={SECRET_QUERY}", "host.example"),
    ("not a url", "<invalid>"), ("http://[::1", "<invalid>"),
])
def test_safe_endpoint_keeps_only_the_host(url, expected):
    assert safe_endpoint(url) == expected


def test_guard_messages_never_contain_setting_values(tmp_path):
    s = settings(llm_provider="anthropic", llm_model=SECRET_KEY, llm_api_key=SECRET_KEY,
                 data_provider="mock", embedding_provider="mock")
    assert_no_secrets(*(v.message for v in check_settings(s, AuthSettings())))
    assert "LLM_API_KEY" not in {v.setting for v in check_settings(s, AuthSettings())}  # key present -> no violation


# ---------------------------------------------------------------------------
# AI-11.1 review: entry-point consistency in production
# ---------------------------------------------------------------------------
def test_production_refuses_a_value_that_only_a_working_directory_env_provides(monkeypatch, tmp_path, pkg,
                                                                              fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    write(tmp_path / "cwd" / ".env", "LLM_BASE_URL=https://stray.example/v1\n")  # not in the environment
    assert get_settings().llm_base_url is None                                        # never loaded
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    assert exc.value.codes == ("CONFLICTING_ENV_FILE",)
    assert "LLM_BASE_URL" in str(exc.value) and "stray.example" not in str(exc.value)


@pytest.mark.parametrize("entry_point", ["build_request_handler", "build_chatbot_agent", "get_llm_service",
                                         "get_data_provider", "build_embedding_service"])
def test_unguarded_entry_points_cannot_get_a_mock_in_production(monkeypatch, tmp_path, entry_point):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(public_key_file(tmp_path)))
    from ai.agents.chatbot import build_chatbot_agent
    from ai.integration.handler import build_request_handler
    from ai.services.llm.factory import get_llm_service
    calls = {
        # no verifier: the configured one is built (an injected one is refused first - review M-2), so the
        # refusal under test is the mock provider's
        "build_request_handler": lambda: build_request_handler(),
        "build_chatbot_agent": build_chatbot_agent,
        "get_llm_service": get_llm_service,
        "get_data_provider": get_data_provider,
        "build_embedding_service": build_embedding_service,
    }
    with pytest.raises(ProductionGuardError) as exc:
        calls[entry_point]()
    assert exc.value.codes[0] in {"MOCK_LLM", "MOCK_DATA_PROVIDER", "MOCK_EMBEDDINGS"}


class MockSubclassWithOwnInit(MockLLMService):
    def __init__(self):  # does not call super().__init__ - __new__ still guards it
        self.calls = []


@pytest.mark.parametrize("make, code", [
    (MockLLMService, "MOCK_LLM"), (MockDataProvider, "MOCK_DATA_PROVIDER"),
    (MockEmbeddingService, "MOCK_EMBEDDINGS"), (MockSubclassWithOwnInit, "MOCK_LLM"),
    (RealLookingEmbedder, "MOCK_EMBEDDINGS"),
])
def test_mocks_cannot_be_constructed_in_production(monkeypatch, make, code):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError) as exc:
        make()
    assert exc.value.codes == (code,)


def test_an_injected_mock_cannot_reach_build_request_handler_in_production(monkeypatch):
    from ai.integration.handler import build_request_handler
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    with pytest.raises(ProductionGuardError):
        build_request_handler(LocalContextIssuer().verifier(), llm=MockLLMService(), provider=MockDataProvider())


@pytest.mark.parametrize("environment", [None, "development", "test"])
def test_mocks_and_subclasses_still_construct_outside_production(monkeypatch, environment):
    if environment:
        monkeypatch.setenv("AI_ENVIRONMENT", environment)
    for make in (MockLLMService, MockDataProvider, MockEmbeddingService, MockSubclassWithOwnInit,
                 RealLookingEmbedder, lambda: MockLLMService(responses=["a"]), lambda: MockEmbeddingService(64)):
        assert make() is not None


def test_production_factory_accepts_settings_from_the_environment(monkeypatch, tmp_path):
    real_production_env(monkeypatch, tmp_path)
    assert isinstance(build_llm_service(get_settings()), AnthropicLLMService)


def test_production_factory_refuses_settings_that_differ_from_the_environment(monkeypatch, tmp_path):
    real_production_env(monkeypatch, tmp_path)
    forged = settings(llm_provider="anthropic", llm_model="other-model", llm_api_key=SECRET_KEY)
    with pytest.raises(ProductionGuardError) as exc:
        build_llm_service(forged)
    assert exc.value.codes == ("SETTINGS_MISMATCH",) and "LLM_MODEL" in str(exc.value)
    assert_no_secrets(str(exc.value))


def test_production_factory_never_uses_a_stray_working_directory_env(monkeypatch, tmp_path):
    real_production_env(monkeypatch, tmp_path)
    write(tmp_path / "cwd" / ".env", "LLM_MODEL=stray-model\nLLM_BASE_URL=https://stray.example/v1\n")
    from ai.services.llm.factory import get_llm_service
    service = get_llm_service()
    assert isinstance(service, AnthropicLLMService) and service.model == "claude-test-model"


# ---------------------------------------------------------------------------
# AI-11.1 review: the settings object and validation errors
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("variable", ["LLM_PROVIDER", "LLM_MAX_TOKENS", "DATA_PROVIDER"])
@pytest.mark.parametrize("environment", ["development", "production"])
def test_invalid_settings_never_echo_their_values(monkeypatch, pkg, caplog, variable, environment):
    monkeypatch.setenv("AI_ENVIRONMENT", environment)
    monkeypatch.setenv("LLM_API_KEY", SECRET_KEY)
    monkeypatch.setenv(variable, SECRET_PASSWORD)  # e.g. a key pasted into the wrong variable
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ConfigurationError) as exc:
        start_ai_runtime(LocalContextIssuer().verifier() if environment != "production" else None)
    assert exc.value.code == "INVALID_SETTINGS" and variable in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__context__ is None  # no chained ValidationError
    assert_no_secrets(str(exc.value), caplog.text)


def test_invalid_auth_settings_never_echo_their_values(monkeypatch, tmp_path, pkg, fake_sentence_transformers):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.setenv("AI_AUTH_MAX_LIFETIME_SECONDS", SECRET_PASSWORD)
    with pytest.raises(ConfigurationError) as exc:
        start_ai_runtime()
    assert "AI_AUTH_MAX_LIFETIME_SECONDS" in str(exc.value) and exc.value.__context__ is None
    assert_no_secrets(str(exc.value))


def test_runtime_logs_never_carry_the_settings_object(monkeypatch, tmp_path, pkg, fake_sentence_transformers, caplog):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.delenv("BACKEND_API_BASE_URL")         # keep a guard failure: the test inspects its logs
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ProductionGuardError):
        start_ai_runtime()
    assert caplog.records
    for record in caplog.records:
        values = list(record.args) if isinstance(record.args, tuple) else [record.args]
        values += list(vars(record).values())
        assert not any(isinstance(v, (AISettings, AuthSettings)) for v in values)
        assert_no_secrets(record.getMessage(), getattr(record, "startup", ""))


SETTINGS_REPRESENTATIONS = {
    "repr": repr, "str": str, "format": lambda s: f"{s}", "percent": lambda s: "%s" % (s,),
    "logging": lambda s: logging.Formatter().format(logging.LogRecord("x", logging.INFO, "", 0, "%s", (s,), None)),
}


@pytest.mark.parametrize("representation", sorted(SETTINGS_REPRESENTATIONS))
def test_settings_object_representations_do_not_expose_the_api_key(representation):
    s = settings(llm_provider="anthropic", llm_model="m", llm_api_key=SECRET_KEY)
    assert SECRET_KEY not in SETTINGS_REPRESENTATIONS[representation](s)


def test_get_settings_validation_errors_do_not_echo_values(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", SECRET_KEY)
    with pytest.raises(Exception) as exc:
        get_settings()
    assert SECRET_KEY not in str(exc.value)


def fake_key_settings(**extra):
    return settings(llm_provider="anthropic", llm_model="m", llm_api_key=SECRET_KEY, **extra)


SERIALISATIONS = {
    "model_dump": lambda s: str(s.model_dump()),
    "model_dump_json_mode": lambda s: str(s.model_dump(mode="json")),
    "model_dump_json": lambda s: s.model_dump_json(),
    "json_dumps_default_str": lambda s: json.dumps(s.model_dump(), default=str),
    "vars": lambda s: str(vars(s)),
    "field_repr": lambda s: repr(s.llm_api_key),
    "field_str": lambda s: str(s.llm_api_key),
    "field_format": lambda s: f"{s.llm_api_key}",
    "logging_extra": lambda s: logging.Formatter("%(message)s %(settings)s").format(_record_with_extra(s)),
}


def _record_with_extra(s):
    record = logging.LogRecord("x", logging.INFO, "", 0, "loaded %s", (s,), None)
    record.settings = s
    return record


@pytest.mark.parametrize("serialisation", sorted(SERIALISATIONS))
def test_settings_serialisation_never_exposes_the_api_key(serialisation):
    assert SECRET_KEY not in SERIALISATIONS[serialisation](fake_key_settings())


def test_the_api_key_is_a_secret_and_only_unwrapped_on_request():
    s = fake_key_settings()
    assert isinstance(s.llm_api_key, SecretStr) and s.llm_api_key_value() == SECRET_KEY
    assert settings().llm_api_key_value() is None


def test_the_provider_sdk_still_receives_the_real_key(monkeypatch):
    made = {}

    class FakeSDK:
        def __init__(self, **kw):
            made.update(kw)

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=FakeSDK))
    service = build_llm_service(fake_key_settings())
    assert made["api_key"] == SECRET_KEY and isinstance(service, AnthropicLLMService)


@pytest.mark.parametrize("values", [
    {"llm_provider": SECRET_KEY},                       # a key pasted into the wrong setting
    {"llm_max_tokens": SECRET_KEY},
    {"llm_api_key": [SECRET_KEY]},                      # the key field itself failing validation
    {"llm_api_key": SECRET_KEY, "llm_timeout_seconds": "not-a-number"},
])
def test_direct_validation_errors_never_echo_values(values):
    with pytest.raises(ValidationError) as exc:
        settings(**values)
    assert SECRET_KEY not in str(exc.value) and SECRET_KEY not in repr(exc.value)
    assert SECRET_KEY not in json.dumps(exc.value.errors(include_input=False), default=str)


def test_invalid_env_file_values_never_echo_through_get_settings(pkg, caplog):
    write(pkg / ".env", f"LLM_API_KEY={SECRET_KEY}\nLLM_PROVIDER={SECRET_PASSWORD}\n")
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ConfigurationError) as exc:
        get_settings()
    assert exc.value.code == "INVALID_SETTINGS" and "LLM_PROVIDER" in str(exc.value)
    assert exc.value.__context__ is None and exc.value.__cause__ is None
    assert_no_secrets(str(exc.value), repr(exc.value), caplog.text)


def test_startup_errors_and_diagnostics_never_carry_the_key(monkeypatch, tmp_path, fake_sentence_transformers,
                                                            caplog):
    real_production_env(monkeypatch, tmp_path)
    monkeypatch.delenv("BACKEND_API_BASE_URL")         # keep a guard failure: the test inspects its logs
    monkeypatch.setenv("LLM_MODEL", SECRET_KEY)        # even a key pasted into the model id is redacted
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ProductionGuardError) as exc:
        start_ai_runtime()
    record = next(r for r in caplog.records if r.name == RUNTIME_LOGGER and r.levelno == logging.ERROR)
    assert record.startup["llm_model"] == "<redacted>"
    assert_no_secrets(str(exc.value), repr(exc.value.violations), caplog.text, record.startup)


def test_guard_module_does_not_import_the_testing_issuer():
    source = Path(guard_module.__file__).read_text(encoding="utf-8")
    assert "ai.security.testing" not in source.replace("ai/security/testing", "")



# ---- local embeddings: pinned, offline, prefixed (production readiness) -------------------------------------
@pytest.mark.parametrize("change, code", [
    ({"embedding_model_revision": None}, "EMBEDDING_REVISION_NOT_PINNED"),
    ({"embedding_model_revision": "main"}, "EMBEDDING_REVISION_NOT_PINNED"),
    ({"embedding_local_files_only": False}, "EMBEDDING_DOWNLOAD_ALLOWED"),
])
def test_production_needs_a_pinned_offline_embedding_model(change, code):
    assert code in codes(check_settings(settings(**{**REAL, **change})))


def test_the_local_embedder_passes_pin_offline_and_prefixes(fake_sentence_transformers):
    e = LocalEmbeddingService("intfloat/multilingual-e5-small", revision="614241f622f53c4eeff9890bdc4f31cfecc418b3", local_files_only=True,
                              query_prefix="query: ", document_prefix="passage: ")
    assert e._model.options == {"revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3", "local_files_only": True}
    assert e.identifier.startswith("local:intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3+p")
    plain = LocalEmbeddingService("intfloat/multilingual-e5-small", revision="614241f622f53c4eeff9890bdc4f31cfecc418b3")
    assert plain.identifier == "local:intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3"   # prefixes change the identity
    assert LocalEmbeddingService("m").identifier == "local:m"                   # unchanged without pin/prefixes
    with pytest.raises(ValueError):
        LocalEmbeddingService("m", revision="main")


def test_the_local_embedder_applies_prefixes_on_the_right_side(fake_sentence_transformers):
    seen = []

    class Model:
        def encode(self, texts, normalize_embeddings):
            seen.append(texts)
            import numpy as np
            return np.zeros((len(texts), 3)) if isinstance(texts, list) else np.zeros(3)

    e = LocalEmbeddingService("m", query_prefix="query: ", document_prefix="passage: ")
    e._model = Model()
    e.embed_text("pump alarm")
    e.embed_documents(["chapter 1", "chapter 2"])
    assert seen == ["query: pump alarm", ["passage: chapter 1", "passage: chapter 2"]]
