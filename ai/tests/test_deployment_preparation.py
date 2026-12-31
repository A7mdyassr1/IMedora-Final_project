"""
Deployment Preparation regression tests (offline: no Docker, no network, no package index).

- dependency lock: the requirement files, ai/constraints.txt and the Dockerfile agree;
- image contents: no local index, benchmark data, test tooling or secrets in the build context;
- configuration: shutdown grace and log format are validated and fail clearly, without echoing values;
- observability: one log format with a request id on every line (also in worker and agent threads), exceptions
  without their messages, JSON output, context-budget rejections logged;
- health: provider availability is passive (no model call) and separate from readiness;
- lifecycle: shutdown cancels requests still running and closes the provider clients.
"""
import io
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, cast

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from ai.agents.base import AgentRequest
from ai.agents.catalog import build_agent_registry
from ai.agents.orchestrator import Orchestrator
from ai.runtime.errors import ConfigurationError
from ai.runtime.log_context import (
    REQUEST_ID, JsonFormatter, RequestContextFilter, SafeTextFormatter, build_handler, resolve_log_format,
)
from ai.security.testing import LocalContextIssuer
from ai.service.settings import ServiceSettings, load_service_settings
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.budget import ContextBudget, PromptBudgetExceeded
from ai.services.llm.health import ProviderHealth
from ai.services.llm.limits import RequestBoundLLM
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_http_service import (  # noqa: F401 - pytest fixtures (hermetic is autouse) and helpers
    NO_MORE_TOOLS, REQUEST_ID_HEADER, ask, backend_key, client, hermetic, make_token, wiring,
)
from ai.tools.registry import build_registry

ROOT = Path(__file__).resolve().parents[2]
AI = ROOT / "ai"
DOCKERFILE = (AI / "Dockerfile").read_text(encoding="utf-8")
INSTRUCTIONS = [line for line in DOCKERFILE.splitlines() if not line.lstrip().startswith("#")]
DOCKERIGNORE = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
REQUIREMENT_FILES = ("requirements.txt", "requirements-providers.txt", "requirements-embeddings.txt",
                     "requirements-dev.txt")
PATIENT = "PATIENT Jane Doe MRN 4471"


def requirements(name: str):
    lines = (AI / name).read_text(encoding="utf-8").splitlines()
    return [Requirement(line.strip()) for line in lines if line.strip() and not line.lstrip().startswith(("#", "-"))]


def pins():
    out = {}
    for line in (AI / "constraints.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][0-9A-Za-z.]*)", line.strip())
        assert match, f"not an exact pin: {line!r}"
        name = canonicalize_name(match.group(1))
        assert name not in out, f"pinned twice: {name}"
        out[name] = match.group(2)
    return out


# ===================================================================== dependency lock (static, offline)
def test_every_direct_requirement_is_locked_and_its_pin_is_in_range():
    locked = pins()
    for name in REQUIREMENT_FILES:
        for req in requirements(name):
            key = canonicalize_name(req.name)
            assert key in locked, f"{name}: {req.name} is not in ai/constraints.txt"
            assert req.specifier.contains(locked[key], prereleases=True), (name, str(req), locked[key])


def test_test_tools_are_kept_out_of_the_runtime_requirements_and_the_image():
    runtime = {canonicalize_name(r.name) for f in REQUIREMENT_FILES[:3] for r in requirements(f)}
    assert "pytest" not in runtime
    assert "-r requirements.txt" in (AI / "requirements-dev.txt").read_text(encoding="utf-8")
    assert not any("requirements-dev" in line for line in INSTRUCTIONS)
    assert "ai/requirements-dev.txt" in DOCKERIGNORE


def test_the_image_installs_every_requirement_file_with_the_lock_and_checks_it():
    run = " ".join(INSTRUCTIONS)
    for name in REQUIREMENT_FILES[:3]:
        assert f"-r /app/ai/{name}" in run, name
    assert run.count("-c /app/ai/constraints.txt") == 2 and "pip check" in run
    assert "AI_PROVIDER_PACKAGES" not in run and "AI_EMBEDDING_PACKAGES" not in run   # one place for versions


def test_the_lock_states_its_limits():
    header = (AI / "constraints.txt").read_text(encoding="utf-8").split("\n# ---", 1)[0]
    for phrase in ("NO HASHES", "NOT verified", "vulnerability", "OFFLINE"):
        assert phrase in header, phrase


# ===================================================================== image contents
def test_no_local_index_benchmark_data_or_tooling_enters_the_build_context():
    for pattern in ("ai/data/processed/", "ai/benchmarks/", "ai/evaluation/", ".claude/", "**/*.npy", "**/.env",
                    "deploy/", "ai/tests/"):
        assert pattern in DOCKERIGNORE, pattern
    run = "\n".join(INSTRUCTIONS)
    # the empty index directory is created for the ai_index volume (and owned by the service user) instead
    assert run.index("mkdir -p /app/ai/data/processed") < run.index("chown -R 10001:10001 /app/ai/data/processed")


def test_production_image_defaults():
    for env in ("AI_ENVIRONMENT=production", "AI_LOG_FORMAT=json", "HF_HUB_OFFLINE=1"):
        assert env in DOCKERFILE, env
    assert re.search(r"^USER 10001$", DOCKERFILE, flags=re.M)


@pytest.mark.parametrize("path", ["ai/Dockerfile", ".dockerignore", "ai/constraints.txt", "ai/requirements.txt",
                                  "ai/requirements-providers.txt", "ai/requirements-embeddings.txt",
                                  "ai/requirements-dev.txt", "deploy/ai/env.example", "docs/deployment/ai-service.md"])
def test_deployment_files_have_no_developer_machine_paths(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    assert not re.search(r"\b[A-Za-z]:[\\/]|/Users/|venvs[\\/]|dell", text), path


# ===================================================================== configuration
def test_shutdown_grace_is_configurable_and_validated(monkeypatch):
    assert ServiceSettings().shutdown_grace_seconds == 30
    monkeypatch.setenv("AI_HTTP_SHUTDOWN_GRACE_SECONDS", "45")
    assert load_service_settings().shutdown_grace_seconds == 45
    for bad in ("0", "901", "soon"):
        monkeypatch.setenv("AI_HTTP_SHUTDOWN_GRACE_SECONDS", bad)
        with pytest.raises(ConfigurationError) as caught:
            load_service_settings()
        assert "AI_HTTP_SHUTDOWN_GRACE_SECONDS" in str(caught.value) and bad not in str(caught.value)


def test_main_passes_the_grace_and_one_log_config_to_uvicorn(monkeypatch, caplog):
    import uvicorn

    from ai.service import __main__ as entry
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw, app=app))
    monkeypatch.setenv("AI_HTTP_SHUTDOWN_GRACE_SECONDS", "20")
    monkeypatch.setenv("AI_HTTP_AGENT_TIMEOUT_SECONDS", "28")
    monkeypatch.setenv("AI_HTTP_REQUEST_TIMEOUT_SECONDS", "29")
    with caplog.at_level(logging.WARNING, logger="imedora.ai.http"):
        entry.main()
    assert seen["timeout_graceful_shutdown"] == 20 and seen["log_config"] is None and seen["workers"] == 1
    assert "shorter than request_timeout_seconds" in caplog.text   # 20 s < 29 s: said at startup


def test_an_invalid_log_format_refuses_to_start_without_echoing_it(monkeypatch, capsys):
    from ai.service import __main__ as entry
    monkeypatch.setenv("AI_LOG_FORMAT", "yaml-secret-ish")
    with pytest.raises(SystemExit) as caught:
        entry.main()
    err = capsys.readouterr().err
    assert caught.value.code == 2 and "AI_LOG_FORMAT" in err and "yaml-secret-ish" not in err


@pytest.mark.parametrize("value, expected", [(None, "text"), ("", "text"), ("JSON", "json"), (" text ", "text")])
def test_log_format_resolution(value, expected):
    assert resolve_log_format({} if value is None else {"AI_LOG_FORMAT": value}) == expected


# ===================================================================== log output
def _emit(formatter, *, exc=None, request_id=None):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(formatter)
    log = logging.getLogger("imedora.test.deploy")
    log.addHandler(handler)
    log.propagate = False
    token = REQUEST_ID.set(request_id) if request_id else None
    try:
        if exc is None:
            log.warning("llm call failed cause=%s", "timeout")
        else:
            try:
                raise exc
            except Exception:  # noqa: BLE001
                log.exception("orchestration failed")
    finally:
        if token is not None:
            REQUEST_ID.reset(token)
        log.removeHandler(handler)
        log.propagate = True
    return stream.getvalue()


def test_json_lines_carry_level_logger_request_id_and_message():
    entry = json.loads(_emit(JsonFormatter(), request_id="abc123"))
    assert entry["level"] == "WARNING" and entry["logger"] == "imedora.test.deploy"
    assert entry["request_id"] == "abc123" and entry["message"] == "llm call failed cause=timeout"
    assert entry["ts"].endswith("Z")
    assert json.loads(_emit(JsonFormatter()))["request_id"] == "-"     # outside a request


@pytest.mark.parametrize("formatter", [JsonFormatter(), SafeTextFormatter()])
def test_exceptions_are_logged_without_their_message(formatter):
    out = _emit(formatter, exc=ValueError(f"input_value={PATIENT!r}"), request_id="r1")
    assert "ValueError (message not logged)" in out and "test_deployment_preparation.py" in out
    assert "Jane" not in out and "4471" not in out


def test_the_text_format_has_the_request_id():
    assert "[r9] llm call failed cause=timeout" in _emit(SafeTextFormatter(), request_id="r9")
    assert isinstance(build_handler("json").formatter, JsonFormatter)
    assert isinstance(build_handler("text").formatter, SafeTextFormatter)


def test_the_request_id_reaches_the_agent_thread(client, backend_key, wiring):
    seen = []

    def answer(prompt, system):
        seen.append((REQUEST_ID.get(), threading.current_thread().name))
        return NO_MORE_TOOLS if "Decide which tools" in prompt else "OK."
    wiring.behaviour = answer
    response = ask(client, make_token(backend_key))
    assert response.status_code == 200 and seen
    rid = response.headers[REQUEST_ID_HEADER]
    assert all(r == rid for r, _ in seen) and all(name.startswith("imedora-agent") for _, name in seen)
    assert REQUEST_ID.get() == "-"     # bound per request only


def test_a_context_budget_rejection_is_logged(caplog):
    llm = RequestBoundLLM(MockLLMService(), None, ContextBudget.for_context(2048, 256))
    with caplog.at_level(logging.WARNING, logger="imedora.ai.llm"):
        with pytest.raises(PromptBudgetExceeded):
            llm.generate("word " * 20000)
    assert "llm prompt refused cause=prompt_budget" in caplog.text


# ===================================================================== health
def test_provider_health_is_passive_and_separate_from_readiness():
    clock = [100.0]
    health = ProviderHealth(clock=lambda: clock[0])
    assert health.snapshot()["status"] == "unknown"
    health.record_success("openai")
    clock[0] = 130.0
    assert health.snapshot()["status"] == "available" and health.snapshot()["last_success_seconds_ago"] == 30
    health.record_failure("openai", "invalid_output")     # the provider answered: not an availability failure
    assert health.snapshot()["status"] == "available"
    health.record_failure("openai", "unreachable")
    snap = health.snapshot()
    assert (snap["status"], snap["last_failure_cause"], snap["consecutive_failures"]) == ("degraded", "unreachable", 1)
    health.record_success("openai")
    assert health.snapshot()["status"] == "available"


def test_the_provider_endpoint_never_calls_the_model_and_readiness_ignores_it(client, wiring):
    from ai.services.llm.health import PROVIDER_HEALTH
    PROVIDER_HEALTH.reset()
    PROVIDER_HEALTH.record_failure("openai", "unreachable")
    try:
        before = len(wiring.llm.calls)
        provider = client.get("/health/provider")
        assert provider.status_code == 200 and provider.json()["status"] == "degraded"
        assert client.get("/health/ready").status_code == 200           # provider down: the service is still ready
        assert len(wiring.llm.calls) == before
        assert set(provider.json()) == {"status", "provider", "calls", "availability_failures",
                                        "consecutive_failures", "last_success_seconds_ago", "last_failure_cause",
                                        "last_failure_seconds_ago"}
    finally:
        PROVIDER_HEALTH.reset()


def test_real_provider_calls_are_recorded():
    from ai.services.llm.health import PROVIDER_HEALTH
    from ai.tests.test_security_reliability_final import APIStatusError, FakeClient, openai
    PROVIDER_HEALTH.reset()
    try:
        openai(FakeClient()).generate("Q")
        assert PROVIDER_HEALTH.snapshot()["status"] == "available"
        with pytest.raises(Exception):
            openai(FakeClient(APIStatusError(503))).generate("Q")
        assert PROVIDER_HEALTH.snapshot()["last_failure_cause"] == "server_error"
    finally:
        PROVIDER_HEALTH.reset()


# ===================================================================== lifecycle
def test_shutdown_cancels_a_request_still_running():
    entered, release = threading.Event(), threading.Event()
    calls = []

    def answer(prompt, system):
        calls.append(prompt[:20])
        if len(calls) == 1:          # the planning call: still in flight when the service shuts down
            entered.set()
            release.wait(5)
        return NO_MORE_TOOLS if "Decide which tools" in prompt else "Answer."
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()),
                                MockLLMService(handler=answer), timeout_seconds=30)
    out = {}
    worker = threading.Thread(target=lambda: out.update(
        result=orchestrator.handle(AgentRequest(question="Which tickets are open?",
                                                context=LocalContextIssuer().trusted()))))
    worker.start()
    assert entered.wait(5)
    orchestrator.close()             # SIGTERM path: the running request's deadline is cancelled
    release.set()
    worker.join(10)
    assert not worker.is_alive() and len(calls) == 1          # no further model call after the cancel
    assert out["result"].status.value != "SUCCESS" and not orchestrator._active


def test_close_runtime_closes_every_resource_once_and_survives_failures(monkeypatch):
    from types import SimpleNamespace as NS

    from ai.runtime import startup
    closed = []

    class Closable:
        def __init__(self, name, fail=False):
            self.name, self.fail = name, fail

        def close(self):
            closed.append(self.name)
            if self.fail:
                raise RuntimeError(f"secret detail {PATIENT}")
    cleared = []
    monkeypatch.setattr(startup, "clear_runtime_caches", lambda: cleared.append(True))
    result = startup.StartupResult(NS(_orchestrator=Closable("orchestrator")), cast(Any, None),
                                   resources=(Closable("llm", fail=True), Closable("data")))
    startup.close_runtime(result)
    startup.close_runtime(None)
    assert closed == ["orchestrator", "llm", "data"] and cleared == [True]


def test_the_llm_service_closes_its_sdk_client():
    from ai.services.llm.openai_llm import OpenAILLMService

    class Client:
        closed = 0

        def close(self):
            Client.closed += 1
    svc = OpenAILLMService("qwen", api_key="k", client=Client(), base_url="http://127.0.0.1:11434/v1")
    svc.close()
    svc.close()
    assert Client.closed == 2
    MockLLMService().close()                                   # no client: nothing to do, no error
