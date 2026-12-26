"""Phase AI-11.2: the HTTP service end to end - real app, real lifespan (AI-11.1 guarded startup), real AI-9
verifier with real key files, replay protection, scripted mock LLM and a spy data provider.

No network: requests go through httpx's in-process transport (fastapi TestClient). Keys are generated per
test; no real .env or credential is read. Fake secrets are recognisable (`ai112-SECRET`)."""
import json
import logging
import sys
import threading
import time
from typing import Any, cast
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.runtime.errors import ProductionGuardError, StartupError
from ai.security.testing import LocalContextIssuer, grant
from ai.security.verification import b64url_encode, signing_input
from ai.service.app import CHAT_PATH, CONTEXT_HEADER, CORRELATION_HEADER, REQUEST_ID_HEADER, create_app
from ai.service.settings import ServiceSettings, load_service_settings
from ai.services.data.base import DataProvider
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.errors import LLMError
from ai.services.llm.mock_llm import MockLLMService

ISSUER, AUDIENCE = "imedora-backend", "imedora-ai"
SECRET = "sk-ai112-SECRET-0123456789"
NO_MORE_TOOLS = '{"tool_calls": []}'
DATA_METHODS = frozenset(DataProvider.__abstractmethods__)


def plan(*calls):
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in calls]})


class SpyProvider(MockDataProvider):
    """Records every DataProvider call (the data layer the AI-9 ScopedDataProvider wraps)."""

    def __init__(self):
        self.calls = []

    def __getattribute__(self, name):
        attr = object.__getattribute__(self, name)
        if name in DATA_METHODS:
            calls = object.__getattribute__(self, "calls")

            def recorded(*args, **kwargs):
                calls.append((name, args, kwargs))
                return attr(*args, **kwargs)
            return recorded
        return attr


class Wiring:
    """One LLM instance for the app's whole life (the startup captures it once); tests script it afterwards."""

    def __init__(self):
        self.provider = SpyProvider()
        self._queue = []
        self.behaviour = None
        self.llm = MockLLMService(handler=self._answer)

    def _answer(self, prompt, system):
        if self.behaviour is not None:
            return self.behaviour(prompt, system)
        if self._queue:
            return self._queue.pop(0)
        return NO_MORE_TOOLS if "Decide which tools" in prompt else "OK."

    def replies(self, *replies):
        self._queue.extend(replies)

    def prompts(self) -> str:
        return " ".join((c["prompt"] or "") + (c["system"] or "") for c in self.llm.calls)


@pytest.fixture(autouse=True)
def hermetic(tmp_path, monkeypatch):
    """Never read the repository's real .env / ai/.env - not even their key names."""
    from ai.runtime import environment
    (tmp_path / "cwd").mkdir(exist_ok=True)
    (tmp_path / "pkg").mkdir(exist_ok=True)
    monkeypatch.chdir(tmp_path / "cwd")
    monkeypatch.setattr(environment, "PACKAGE_DIR", tmp_path / "pkg")


@pytest.fixture
def backend_key(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "backend_public.pem"
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(pem))
    monkeypatch.setenv("AI_AUTH_ISSUER", ISSUER)
    return key


@pytest.fixture
def wiring(monkeypatch):
    w = Wiring()
    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", lambda: w.llm)
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: w.provider)
    return w


def make_token(key, **overrides) -> str:
    now = datetime.now(timezone.utc)
    base = dict(issued_at=now.isoformat(), expires_at=(now + timedelta(minutes=5)).isoformat())
    payload = LocalContextIssuer(issuer=ISSUER, audience=AUDIENCE).payload(**{**base, **overrides})
    body = b64url_encode(json.dumps(payload, default=str).encode("utf-8"))
    return f"v1.{body}.{b64url_encode(key.sign(signing_input(body)))}"


def settings(**values):
    return ServiceSettings(**values)


@pytest.fixture
def client(backend_key, wiring):
    with TestClient(create_app(settings=settings()), raise_server_exceptions=False) as c:
        yield c


def ask(client, token=None, body=None, **kwargs):
    headers = {CONTEXT_HEADER: token} if token is not None else {}
    return client.post(CHAT_PATH, json=body if body is not None else {"question": "Status of dev-001?"},
                       headers=headers, **kwargs)


def assert_untouched(wiring):
    assert wiring.provider.calls == [] and wiring.llm.calls == []


def assert_safe(response, *secrets):
    text = response.text
    assert "Traceback" not in text and "File \"" not in text
    for s in secrets:
        assert s not in text


# ---------------------------------------------------------------------------
# trusted identity
# ---------------------------------------------------------------------------
def test_missing_context_is_401_and_touches_nothing(client, wiring):
    r = ask(client)
    assert r.status_code == 401 and r.json()["error_code"] == "AUTH_CONTEXT_MISSING"
    assert_untouched(wiring)


def test_invalid_signature_is_401(client, wiring):
    r = ask(client, make_token(Ed25519PrivateKey.generate()))
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID")
    assert_untouched(wiring)


def test_expired_context_is_401(client, backend_key, wiring):
    past = datetime.now(timezone.utc) - timedelta(minutes=10)
    token = make_token(backend_key, issued_at=past.isoformat(), expires_at=(past + timedelta(minutes=5)).isoformat())
    r = ask(client, token)
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_EXPIRED")
    assert_untouched(wiring)


@pytest.mark.parametrize("override", [{"issuer": "evil-backend"}, {"audience": "some-other-service"}])
def test_wrong_issuer_or_audience_is_401(client, backend_key, wiring, override):
    r = ask(client, make_token(backend_key, **override))
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID")
    assert_untouched(wiring)


def test_unexpected_algorithms_and_formats_are_401(client, backend_key, wiring):
    valid = make_token(backend_key)
    none_jwt = (b64url_encode(b'{"alg":"none","typ":"JWT"}') + "." + b64url_encode(b'{"sub":"user-1"}') + ".")
    for token in ("v2." + valid[3:], "v0." + valid[3:], none_jwt, "v1.not-base64!.x", "garbage", "v1." + "A" * 17_000):
        r = ask(client, token)
        assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID"), token[:20]
        assert_safe(r, token)
    assert_untouched(wiring)


def test_two_context_headers_are_refused(client, backend_key, wiring):
    r = client.post(CHAT_PATH, json={"question": "hi"},
                    headers=[(CONTEXT_HEADER, make_token(backend_key)), (CONTEXT_HEADER, make_token(backend_key))])
    assert (r.status_code, r.json()["error_code"]) == (400, "INVALID_CONTEXT_HEADER")
    assert_untouched(wiring)


def test_a_replayed_token_is_401(client, backend_key, wiring):
    wiring.replies(NO_MORE_TOOLS, "Hello.")
    token = make_token(backend_key)
    assert ask(client, token, {"question": "hello"}).status_code == 200
    calls_after_first = (len(wiring.provider.calls), len(wiring.llm.calls))
    r = ask(client, token, {"question": "hello"})
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID")
    assert (len(wiring.provider.calls), len(wiring.llm.calls)) == calls_after_first


def test_key_rotation_over_http(tmp_path, backend_key, wiring, monkeypatch):
    previous = Ed25519PrivateKey.generate()
    prev_pem = tmp_path / "previous_public.pem"
    prev_pem.write_bytes(previous.public_key().public_bytes(serialization.Encoding.PEM,
                                                            serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("AI_AUTH_PREVIOUS_PUBLIC_KEY_FILES", str(prev_pem))
    wiring.replies(NO_MORE_TOOLS, "Hi.", NO_MORE_TOOLS, "Hi.")
    with TestClient(create_app(settings=settings()), raise_server_exceptions=False) as c:
        assert ask(c, make_token(backend_key), {"question": "hi"}).status_code == 200
        assert ask(c, make_token(previous), {"question": "hi"}).status_code == 200
        assert ask(c, make_token(Ed25519PrivateKey.generate()), {"question": "hi"}).status_code == 401


def test_a_token_in_the_body_is_never_used(client, backend_key, wiring):
    r = ask(client, None, {"question": "hi", "auth_token": make_token(backend_key)})
    assert r.status_code == 401  # verification comes first and finds no header token
    r = ask(client, make_token(backend_key), {"question": "hi", "context": "anything"})
    assert (r.status_code, r.json()["status"]) == (400, "INVALID_INPUT")
    assert_untouched(wiring)


# ---------------------------------------------------------------------------
# tenant and hospital isolation
# ---------------------------------------------------------------------------
def test_authorized_request_succeeds_within_scope(client, backend_key, wiring):
    wiring.replies(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "DEV-001 is a Philips Ventilator.")
    token = make_token(backend_key, hospitals=[grant("h1")], active_hospital_id="h1", correlation_id="req-ok-1")
    r = ask(client, token)
    body = r.json()
    # dev-001's mock records contain a genuine conflict: DATA_CONFLICT is the grounded outcome (also HTTP 200)
    assert r.status_code == 200 and body["status"] in ("SUCCESS", "DATA_CONFLICT") and body["response"]["message"]
    assert r.headers[CORRELATION_HEADER] == "req-ok-1" and "tool_results" not in body
    assert any(name == "get_device" for name, _, _ in wiring.provider.calls)


@pytest.mark.parametrize("payload, why", [
    ({"organization_id": "org-2", "hospitals": [grant("h1", organization_id="org-1")]}, "tenant mismatch"),
    ({"hospitals": [grant("h1")], "active_hospital_id": "h2"}, "active hospital outside the grants"),
    ({"hospitals": [grant("h1"), grant("h1")]}, "duplicate hospital"),
])
def test_inconsistent_scope_in_a_signed_token_is_401(client, backend_key, wiring, payload, why):
    r = ask(client, make_token(backend_key, **payload))
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID"), why
    assert_untouched(wiring)


@pytest.mark.parametrize("field", ["organization_id", "hospital_id", "hospital_ids", "active_hospital_id",
                                   "permissions", "user_id"])
def test_scope_fields_in_the_body_are_refused_before_any_data_access(client, backend_key, wiring, field):
    r = ask(client, make_token(backend_key), {"question": "Status of dev-005?", field: "h2"})
    assert (r.status_code, r.json()["status"]) == (400, "INVALID_INPUT")
    assert_untouched(wiring)


def test_cross_hospital_records_never_reach_the_model(client, backend_key, wiring):
    wiring.replies(plan(("get_device", {"device_id": "dev-005"})), NO_MORE_TOOLS, "I could not find it.")
    token = make_token(backend_key, hospitals=[grant("h1")], active_hospital_id="h1")  # dev-005 is in h2
    r = ask(client, token, {"question": "Status of dev-005?"})
    assert r.status_code in (200, 403)
    assert "MRI Scanner" not in wiring.prompts() and "MRI Scanner" not in r.text


def test_cross_tenant_records_never_reach_the_model(client, backend_key, wiring):
    wiring.replies(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "I could not find it.")
    token = make_token(backend_key, organization_id="org-2", hospitals=[grant("h9", organization_id="org-2")],
                       active_hospital_id="h9")  # a valid tenant that is not org-1
    r = ask(client, token)
    assert r.status_code in (200, 403)
    assert "Philips Ventilator" not in wiring.prompts() and "Philips Ventilator" not in r.text


def test_a_tool_without_permission_is_never_executed(client, backend_key, wiring):
    wiring.replies(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "Not available.")
    token = make_token(backend_key, hospitals=[grant("h1", permissions=["ticket:read"])], active_hospital_id="h1",
                       organization_permissions=[])
    r = ask(client, token)
    assert r.status_code in (200, 403)
    assert not any(name == "get_device" for name, _, _ in wiring.provider.calls)
    assert "Philips Ventilator" not in wiring.prompts()


def test_no_authorization_scope_is_403_without_data_access(client, backend_key, wiring):
    token = make_token(backend_key, hospitals=[], organization_permissions=[], active_hospital_id=None)
    r = ask(client, token)
    assert (r.status_code, r.json()["status"]) == (403, "DENIED")
    assert wiring.provider.calls == []


# ---------------------------------------------------------------------------
# production safety through the HTTP startup
# ---------------------------------------------------------------------------
EMB_REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"   # any 40-hex commit SHA (the fake model loads nothing)


def production(monkeypatch, tmp_path, **overrides):
    monkeypatch.setenv("AI_ENVIRONMENT", "production")
    data = tmp_path / "data"
    (data / "processed").mkdir(parents=True)
    (data / "processed" / "ingest_state.json").write_text(json.dumps({"embedder": f"local:emb@{EMB_REV}",
                                                                       "documents": {}}))
    values = dict(LLM_PROVIDER="anthropic", LLM_MODEL="claude-test", LLM_API_KEY=SECRET, DATA_PROVIDER="backend",
                  BACKEND_API_BASE_URL="http://backend:8000", EMBEDDING_PROVIDER="local", EMBEDDING_MODEL="emb",
                  EMBEDDING_MODEL_REVISION=EMB_REV, EMBEDDING_LOCAL_FILES_ONLY="true", AI_DATA_DIR=str(data))
    values.update(overrides)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    fake = type(sys)("sentence_transformers")
    setattr(fake, "SentenceTransformer", lambda name, **options: object())
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)


def start(verifier=None):
    with TestClient(create_app(verifier=verifier, settings=settings()), raise_server_exceptions=True):
        pass


@pytest.mark.parametrize("override, code", [
    ({"LLM_PROVIDER": "mock"}, "MOCK_LLM"),
    ({"EMBEDDING_PROVIDER": "mock"}, "MOCK_EMBEDDINGS"),
    ({"DATA_PROVIDER": "mock"}, "MOCK_DATA_PROVIDER"),
])
def test_production_with_a_mock_provider_does_not_start(monkeypatch, tmp_path, backend_key, override, code):
    production(monkeypatch, tmp_path, **override)
    with pytest.raises(ProductionGuardError) as exc:
        start()
    assert code in exc.value.codes and SECRET not in str(exc.value)


def test_production_without_a_backend_url_does_not_start(monkeypatch, tmp_path, backend_key):
    production(monkeypatch, tmp_path, BACKEND_API_BASE_URL="")
    with pytest.raises(ProductionGuardError) as exc:
        start()
    assert "BACKEND_API_BASE_URL_INVALID" in exc.value.codes


def test_production_without_a_real_llm_or_embedding_configuration_does_not_start(monkeypatch, tmp_path, backend_key):
    production(monkeypatch, tmp_path, LLM_API_KEY="", EMBEDDING_MODEL="mock-embedding")
    with pytest.raises(ProductionGuardError) as exc:
        start()
    assert {"LLM_API_KEY_MISSING", "EMBEDDING_MODEL_NOT_SET"} <= set(exc.value.codes)


def test_a_failing_real_provider_never_falls_back_to_a_mock(monkeypatch, tmp_path, backend_key):
    production(monkeypatch, tmp_path, LLM_PROVIDER="openai")
    monkeypatch.setitem(sys.modules, "openai", None)            # the SDK cannot be imported
    with pytest.raises(ProductionGuardError) as exc:
        start()
    assert "LLM_UNAVAILABLE" in exc.value.codes and "MOCK_LLM" not in exc.value.codes
    monkeypatch.setenv("AI_ENVIRONMENT", "test")               # same failure outside production: still no fallback
    monkeypatch.setenv("DATA_PROVIDER", "mock")
    from ai.runtime.startup import clear_runtime_caches
    clear_runtime_caches()                                      # a fresh process (else SETTINGS_MISMATCH, by design)
    with pytest.raises(StartupError) as exc:
        start()
    assert exc.value.code == "LLM_UNAVAILABLE"


def test_production_refuses_an_injected_verifier(monkeypatch, tmp_path, backend_key):
    production(monkeypatch, tmp_path)
    with pytest.raises(ProductionGuardError) as exc:
        start(verifier=LocalContextIssuer().verifier())
    assert "INJECTED_VERIFIER" in exc.value.codes


def test_test_mode_runs_on_explicit_mocks(client, backend_key, wiring):
    wiring.replies(NO_MORE_TOOLS, "Hello.")
    assert ask(client, make_token(backend_key), {"question": "hello"}).status_code == 200


def test_no_verifier_configured_means_no_start(wiring, monkeypatch):
    monkeypatch.delenv("AI_AUTH_PUBLIC_KEY_FILE", raising=False)
    with pytest.raises(StartupError) as exc:
        start()
    assert exc.value.code == "AUTH_NOT_CONFIGURED"


# ---------------------------------------------------------------------------
# HTTP behaviour
# ---------------------------------------------------------------------------
def test_wrong_content_type_is_415(client, backend_key, wiring):
    r = client.post(CHAT_PATH, content=b"question=hi", headers={CONTEXT_HEADER: make_token(backend_key),
                                                                "Content-Type": "application/x-www-form-urlencoded"})
    assert (r.status_code, r.json()["error_code"]) == (415, "UNSUPPORTED_MEDIA_TYPE")
    assert_untouched(wiring)


@pytest.mark.parametrize("kind", ["broken", "not-utf8", "deeply-nested"])
def test_invalid_json_is_400(client, backend_key, wiring, kind):
    raw = {"broken": b"{not json", "not-utf8": b"\xff\xfe", "deeply-nested": b"[" * 100_000 + b"]" * 100_000}[kind]
    r = client.post(CHAT_PATH, content=raw, headers={CONTEXT_HEADER: make_token(backend_key),
                                                     "Content-Type": "application/json"})
    assert r.status_code in (400, 413) and r.json()["status"] == "INVALID_INPUT"
    assert_untouched(wiring)


@pytest.mark.parametrize("body", [[], "text", {"question": 5}, {"question": "hi", "history": "x"}])
def test_invalid_payload_structure_is_400(client, backend_key, wiring, body):
    r = ask(client, make_token(backend_key), body)
    assert (r.status_code, r.json()["status"]) == (400, "INVALID_INPUT")
    assert_untouched(wiring)


def test_oversized_bodies_are_413_without_processing(backend_key, wiring):
    with TestClient(create_app(settings=settings(max_body_bytes=2048)), raise_server_exceptions=False) as c:
        token = make_token(backend_key)
        big = {"question": "x" * 5000}
        r = ask(c, token, big)
        assert (r.status_code, r.json()["error_code"]) == (413, "PAYLOAD_TOO_LARGE")

        def chunks():  # no Content-Length: the limit applies to the bytes actually received
            yield b'{"question": "'
            for _ in range(10):
                yield b"x" * 1000
            yield b'"}'
        # a fresh token: the first one was used up when its (refused) request took a slot - review M-1
        r = c.post(CHAT_PATH, content=chunks(), headers={CONTEXT_HEADER: make_token(backend_key),
                                                         "Content-Type": "application/json"})
        assert (r.status_code, r.json()["error_code"]) == (413, "PAYLOAD_TOO_LARGE")
    assert_untouched(wiring)


def test_a_provider_failure_is_reported_safely(client, backend_key, wiring):
    def explode(prompt, system):
        raise LLMError(f"upstream failed with key {SECRET}")
    wiring.behaviour = explode
    r = ask(client, make_token(backend_key))
    assert r.status_code in (502, 503) and r.json()["status"] in ("TOOL_ERROR", "SERVICE_UNAVAILABLE")
    assert_safe(r, SECRET)


def test_the_agent_timeout_is_503(backend_key, wiring):
    def slow(prompt, system):
        time.sleep(1.0)
        return NO_MORE_TOOLS
    wiring.behaviour = slow
    with TestClient(create_app(settings=settings(agent_timeout_seconds=0.2, request_timeout_seconds=5)),
                    raise_server_exceptions=False) as c:
        r = ask(c, make_token(backend_key))
    assert (r.status_code, r.json()["status"]) == (503, "SERVICE_UNAVAILABLE")


def test_the_http_timeout_is_503(client, backend_key):
    release = threading.Event()
    service_of(client).runtime.handler = type("Slow", (), {"handle": lambda self, p, t: release.wait(5)})()
    service_of(client).settings = settings(agent_timeout_seconds=0.1, request_timeout_seconds=0.3)
    try:
        r = ask(client, make_token(backend_key))
    finally:
        release.set()
    assert (r.status_code, r.json()["error_code"]) == (503, "REQUEST_TIMEOUT")


def test_concurrency_is_bounded(backend_key, wiring):
    entered, release = threading.Event(), threading.Event()

    class Blocking:
        def handle(self, payload, token):
            entered.set()
            release.wait(5)
            from ai.agents.orchestrator import OrchestrationResult
            from ai.models.agent import ExecutionStatus
            return OrchestrationResult(status=ExecutionStatus.SUCCESS)

    with TestClient(create_app(settings=settings(max_concurrent_requests=1)), raise_server_exceptions=False) as c:
        service_of(c).runtime.handler = Blocking()
        first = threading.Thread(target=lambda: ask(c, make_token(backend_key)))
        first.start()
        assert entered.wait(5)
        r = ask(c, make_token(backend_key))
        release.set()
        first.join(5)
    assert (r.status_code, r.json()["error_code"], r.headers.get("Retry-After")) == (503, "SERVICE_BUSY", "1")


def test_an_unexpected_failure_is_a_generic_500(client, backend_key):
    class Broken:
        def handle(self, payload, token):
            raise RuntimeError(f"internal detail {SECRET} at /srv/ai/handler.py")
    service_of(client).runtime.handler = Broken()
    r = ask(client, make_token(backend_key))
    assert (r.status_code, r.json()["error_code"]) == (500, "INTERNAL_ERROR")
    assert_safe(r, SECRET, "/srv/ai", "RuntimeError")


def test_replay_storage_exhaustion_fails_closed(backend_key, wiring, monkeypatch):
    monkeypatch.setenv("AI_AUTH_REPLAY_CACHE_MAX_ENTRIES", "1")
    wiring.replies(NO_MORE_TOOLS, "Hi.")
    with TestClient(create_app(settings=settings()), raise_server_exceptions=False) as c:
        assert ask(c, make_token(backend_key), {"question": "hi"}).status_code == 200
        r = ask(c, make_token(backend_key), {"question": "hi"})
        ready = c.get("/health/ready")
    assert (r.status_code, r.json()["error_code"]) == (503, "SERVICE_BUSY")
    assert (ready.status_code, ready.json()) == (503, {"status": "not_ready"})


def test_health_endpoints(backend_key, wiring):
    app = create_app(settings=settings())
    cold = TestClient(app)                                         # lifespan not run: never started
    assert cold.get("/health/live").json() == {"status": "alive"}
    assert cold.get("/health/ready").status_code == 503
    with TestClient(app) as c:
        live, ready = c.get("/health/live"), c.get("/health/ready")
        assert (live.status_code, live.json()) == (200, {"status": "alive"})
        assert (ready.status_code, ready.json()) == (200, {"status": "ready"})
    assert app.state.service.ready is False                         # shutdown: no longer ready


def test_requests_before_startup_are_refused(backend_key, wiring):
    r = TestClient(create_app(settings=settings())).post(CHAT_PATH, json={"question": "hi"})
    assert (r.status_code, r.json()["error_code"]) == (503, "SERVICE_NOT_READY")


def test_no_docs_unknown_routes_and_methods_are_safe(client):
    for path in ("/docs", "/redoc", "/openapi.json", "/internal/v1/admin"):
        r = client.get(path)
        assert (r.status_code, r.json()["error_code"]) == (404, "NOT_FOUND")
    r = client.get(CHAT_PATH)
    assert (r.status_code, r.json()["error_code"]) == (405, "METHOD_NOT_ALLOWED")


def test_every_response_has_a_server_request_id_and_no_echo(client):
    r = client.get("/health/live", headers={REQUEST_ID_HEADER: "client-chosen-id"})
    assert len(r.headers[REQUEST_ID_HEADER]) == 32 and r.headers[REQUEST_ID_HEADER] != "client-chosen-id"
    assert "server" not in {k.lower() for k in r.headers}


def test_logs_carry_metadata_only(client, backend_key, wiring, caplog):
    caplog.set_level(logging.DEBUG)
    wiring.replies(NO_MORE_TOOLS, "Hello.")
    token = make_token(backend_key)
    ask(client, token, {"question": f"my private question {SECRET}"})
    ask(client, token, {"question": "replay"})
    text = caplog.text
    assert "route=/internal/v1/chat" in text and "status=200" in text and "status=401" in text
    assert token not in text and SECRET not in text and "private question" not in text


# ---------------------------------------------------------------------------
# settings and entry point
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name, value", [("AI_HTTP_MAX_BODY_BYTES", "lots-SECRET"), ("AI_HTTP_PORT", "0"),
                                          ("AI_HTTP_REQUEST_TIMEOUT_SECONDS", "1")])
def test_invalid_http_settings_fail_without_echoing(monkeypatch, name, value):
    from ai.runtime.errors import ConfigurationError
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError) as exc:
        load_service_settings()
    assert "SECRET" not in str(exc.value) and exc.value.__context__ is None


def test_python_m_ai_service_runs_one_hardened_worker(monkeypatch):
    import ai.service.__main__ as entry
    seen = {}
    monkeypatch.setattr(entry.uvicorn, "run", lambda target, **kw: seen.update(kw, target=target))
    monkeypatch.setattr(entry, "configure_logging", lambda: seen.update(logging_configured=True))
    entry.main()
    assert seen["logging_configured"] is True
    assert seen["target"] == "ai.service.app:app" and seen["workers"] == 1 and seen["host"] == "127.0.0.1"
    assert seen["proxy_headers"] is False and seen["server_header"] is False
    assert seen["limit_concurrency"] == 64 and seen["backlog"] == 128 and seen["timeout_keep_alive"] == 5
    from ai.service.protocol import HeaderTimeoutH11Protocol
    assert issubclass(seen["http"], HeaderTimeoutH11Protocol) and seen["http"].header_timeout_seconds == 5.0
    assert seen["ws"] == "none"            # an upgrade must never leave the bounded protocol


# ---------------------------------------------------------------------------
# AI-11.2 remediation: the concurrency slot comes BEFORE the body; it is released on every path
# ---------------------------------------------------------------------------
def tampered(token: str) -> str:
    """Change a MIDDLE signature character (all 6 bits significant) - never the last one, whose low bits are
    unused: replacing it can leave the token unchanged or merely non-canonical."""
    head, sig = token.rsplit(".", 1)
    middle = len(sig) // 2
    return f"{head}.{sig[:middle]}{'B' if sig[middle] != 'B' else 'C'}{sig[middle + 1:]}"


def service_of(client: TestClient) -> Any:
    """The running app's per-app service state (TestClient types `app` as a bare ASGI callable)."""
    return cast(FastAPI, client.app).state.service


def slot_free(app) -> bool:
    slots = app.state.service.slots
    if slots.acquire(blocking=False):
        slots.release()
        return True
    return False


class _Blocking:
    def __init__(self):
        self.entered, self.release = threading.Event(), threading.Event()

    def handle(self, payload, token):
        from ai.agents.orchestrator import OrchestrationResult
        from ai.models.agent import ExecutionStatus
        self.entered.set()
        self.release.wait(5)
        return OrchestrationResult(status=ExecutionStatus.SUCCESS)


def test_unauthenticated_oversized_requests_cannot_bypass_the_bound_or_be_buffered(backend_key, wiring):
    blocking = _Blocking()
    with TestClient(create_app(settings=settings(max_concurrent_requests=1, max_body_bytes=2048)),
                    raise_server_exceptions=False) as c:
        service_of(c).runtime.handler = blocking
        holder = threading.Thread(target=lambda: ask(c, make_token(backend_key)))
        holder.start()
        assert blocking.entered.wait(5)                        # the only slot is taken

        def oversized():                                       # chunked, no Content-Length, no token
            yield b'{"question": "' + b"x" * 100_000 + b'"}'

        acquisitions = []
        original = service_of(c).slots.acquire
        service_of(c).slots.acquire = lambda *a, **k: acquisitions.append(1) or original(*a, **k)

        results = []

        def attack():
            r = c.post(CHAT_PATH, content=oversized(), headers={"Content-Type": "application/json"})
            results.append((r.status_code, r.json()["error_code"]))

        attackers = [threading.Thread(target=attack) for _ in range(12)]
        for a in attackers:
            a.start()
        for a in attackers:
            a.join(10)
        blocking.release.set()
        holder.join(5)
        # M-2: refused at admission from the header alone - no slot attempted, no body read
        assert results == [(401, "AUTH_CONTEXT_MISSING")] * 12 and acquisitions == []
        service_of(c).slots.acquire = original
        assert slot_free(c.app)
    assert_untouched(wiring)


def test_the_slot_is_released_on_every_failure_path(backend_key, wiring):
    class Broken:
        def handle(self, payload, token):
            raise RuntimeError("boom")

    with TestClient(create_app(settings=settings(max_concurrent_requests=1, max_body_bytes=2048)),
                    raise_server_exceptions=False) as c:
        token = make_token(backend_key)
        json_type = {"Content-Type": "application/json"}
        attempts = [
            lambda: c.post(CHAT_PATH, content=b"q=1", headers={"Content-Type": "text/plain",
                                                               CONTEXT_HEADER: make_token(backend_key)}),    # 415
            lambda: ask(c, token, {"question": "x" * 5000}),                                         # 413 declared
            lambda: c.post(CHAT_PATH, content=iter([b"[" * 3000]),
                           headers={**json_type, CONTEXT_HEADER: make_token(backend_key)}),              # 413 chunked
            lambda: c.post(CHAT_PATH, content=b"{bad",
                           headers={**json_type, CONTEXT_HEADER: make_token(backend_key)}),              # 400 JSON
            lambda: c.post(CHAT_PATH, json={"question": "hi"},
                           headers=[(CONTEXT_HEADER, token), (CONTEXT_HEADER, token)]),              # 400 header
            lambda: ask(c, None),                                                                    # 401 missing
            lambda: ask(c, make_token(Ed25519PrivateKey.generate())),                                # 401 signature
            lambda: ask(c, tampered(make_token(backend_key))),                                       # 401 tampered
            lambda: ask(c, make_token(backend_key), {"question": "hi", "hospital_id": "h2"}),        # 400 scope
        ]
        statuses = []
        for attempt in attempts:
            statuses.append(attempt().status_code)
            assert slot_free(c.app), statuses
        service_of(c).runtime.handler = Broken()
        assert ask(c, make_token(backend_key)).status_code == 500 and slot_free(c.app)       # exception
    assert statuses == [415, 413, 413, 400, 400, 401, 401, 401, 400]


def test_a_slow_body_gets_408_and_frees_the_slot(backend_key, wiring):
    def trickle():
        yield b'{"question": '
        time.sleep(1.0)
        yield b'"hi"}'

    with TestClient(create_app(settings=settings(max_concurrent_requests=1, body_read_timeout_seconds=0.2)),
                    raise_server_exceptions=False) as c:
        r = c.post(CHAT_PATH, content=trickle(), headers={CONTEXT_HEADER: make_token(backend_key),
                                                          "Content-Type": "application/json"})
        assert (r.status_code, r.json()["error_code"]) == (408, "REQUEST_BODY_TIMEOUT")
        assert slot_free(c.app)
    assert_untouched(wiring)


def test_a_client_disconnect_mid_body_frees_the_slot(backend_key, wiring):
    with TestClient(create_app(settings=settings(max_concurrent_requests=1)), raise_server_exceptions=False) as c:
        async def disconnected():
            messages = [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.disconnect"}]

            async def receive():
                return messages.pop(0) if messages else {"type": "http.disconnect"}

            sent = []

            async def send(message):
                sent.append(message)

            scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                     "scheme": "http", "path": CHAT_PATH, "raw_path": CHAT_PATH.encode(), "query_string": b"",
                     "root_path": "", "headers": [(b"content-type", b"application/json"), (b"host", b"test"),
                                                  (b"x-imedora-context", make_token(backend_key).encode())],
                     "client": ("test", 1), "server": ("test", 80)}
            await c.app(scope, receive, send)
            return sent

        assert c.portal is not None
        sent = c.portal.call(disconnected)
        assert slot_free(c.app)
        starts = [m for m in sent if m["type"] == "http.response.start"]
        assert [m["status"] for m in starts] == [400]                 # CLIENT_DISCONNECTED, not a 401 or a 500
    assert_untouched(wiring)


def test_only_max_concurrent_requests_are_ever_in_flight(backend_key, wiring):
    """Resource bound: with N slots, at most N requests are past the slot check at any moment."""
    peak, current, lock = [0], [0], threading.Lock()

    class Counting:
        def handle(self, payload, token):
            from ai.agents.orchestrator import OrchestrationResult
            from ai.models.agent import ExecutionStatus
            with lock:
                current[0] += 1
                peak[0] = max(peak[0], current[0])
            time.sleep(0.05)
            with lock:
                current[0] -= 1
            return OrchestrationResult(status=ExecutionStatus.SUCCESS)

    with TestClient(create_app(settings=settings(max_concurrent_requests=2)), raise_server_exceptions=False) as c:
        service_of(c).runtime.handler = Counting()
        codes = []
        threads = [threading.Thread(target=lambda: codes.append(ask(c, make_token(backend_key)).status_code))
                   for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        assert peak[0] <= 2 and set(codes) <= {200, 503} and 200 in codes and slot_free(c.app)


# ---------------------------------------------------------------------------
# AI-11.2 remediation: access-log injection
# ---------------------------------------------------------------------------
FORGERY_PATHS = ["/x%20status=200%20route=/internal/v1/chat", "/x%0Astatus=200", "/a%22b%3Dc", "/" + "y" * 500]


@pytest.mark.parametrize("path", FORGERY_PATHS, ids=["spaces-and-fields", "newline", "quote-and-equals", "long"])
def test_client_paths_cannot_forge_log_fields(client, caplog, path):
    caplog.set_level(logging.INFO, logger="imedora.ai.http")
    assert client.get(path).status_code == 404
    line = next(r.getMessage() for r in caplog.records
                if r.name == "imedora.ai.http" and "request_id=" in r.getMessage())
    assert "\n" not in line and line.count("status=") == 1 and "status=404" in line
    assert line.count("route=") == 1 and " route=unmatched:/" in line
    logged = line.split(" route=", 1)[1].split(" ", 1)[0]
    assert "=" not in logged.split(":", 1)[1] and chr(34) not in logged
    assert len(logged) <= len("unmatched:") + 200


def test_matched_routes_log_their_template(client, caplog):
    caplog.set_level(logging.INFO, logger="imedora.ai.http")
    client.get("/health/live")
    ask(client, None)
    lines = [r.getMessage() for r in caplog.records if r.name == "imedora.ai.http" and "request_id=" in r.getMessage()]
    assert any("route=/health/live status=200" in line for line in lines)
    assert any("route=/internal/v1/chat status=401" in line for line in lines)


def test_connection_settings_are_validated(monkeypatch):
    from ai.runtime.errors import ConfigurationError
    monkeypatch.setenv("AI_HTTP_MAX_CONCURRENT_REQUESTS", "8")
    monkeypatch.setenv("AI_HTTP_MAX_CONNECTIONS", "8")
    with pytest.raises(ConfigurationError):
        load_service_settings()


# ---------------------------------------------------------------------------
# M-2 (app layer): authenticated admission happens from the header, before any slot or body byte
# ---------------------------------------------------------------------------
def _count_acquisitions(app):
    calls, original = [], app.state.service.slots.acquire

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    app.state.service.slots.acquire = counting
    return calls


def test_invalid_tokens_never_take_a_slot_or_reach_the_handler(backend_key, wiring):
    past = datetime.now(timezone.utc) - timedelta(minutes=10)
    expired = make_token(backend_key, issued_at=past.isoformat(), expires_at=(past + timedelta(minutes=5)).isoformat())
    with TestClient(create_app(settings=settings()), raise_server_exceptions=False) as c:
        used = make_token(backend_key)
        assert ask(c, used, {"question": "hi"}).status_code == 200
        calls = _count_acquisitions(c.app)
        for token, code in [(None, "AUTH_CONTEXT_MISSING"), ("garbage", "AUTH_CONTEXT_INVALID"),
                            (make_token(Ed25519PrivateKey.generate()), "AUTH_CONTEXT_INVALID"),
                            (expired, "AUTH_CONTEXT_EXPIRED"), (used + "==", "AUTH_CONTEXT_INVALID"),
                            (used, "AUTH_CONTEXT_INVALID")]:                     # last one: replayed
            r = ask(c, token, {"question": "x" * 100})
            assert (r.status_code, r.json()["error_code"]) == (401, code), token
        assert calls == []                                                       # no slot was even attempted
    assert len([c for c in wiring.llm.calls]) <= 3                                # only the one legitimate request


PRE_HANDLER_FAILURES = {
    "415": lambda c, t: c.post(CHAT_PATH, content=b"q=1", headers={CONTEXT_HEADER: t, "Content-Type": "text/plain"}),
    "413-declared": lambda c, t: ask(c, t, {"question": "x" * 5000}),
    "413-chunked": lambda c, t: c.post(CHAT_PATH, content=iter([b"[" * 3000]),
                                       headers={CONTEXT_HEADER: t, "Content-Type": "application/json"}),
    "400-json": lambda c, t: c.post(CHAT_PATH, content=b"{bad",
                                    headers={CONTEXT_HEADER: t, "Content-Type": "application/json"}),
}


@pytest.mark.parametrize("fail", PRE_HANDLER_FAILURES.values(), ids=PRE_HANDLER_FAILURES.keys())
def test_a_token_that_took_a_slot_is_used_up_even_if_the_request_fails_before_the_handler(backend_key, wiring,
                                                                                            fail):
    """Review M-1: one token can hold a slot at most once - a request refused for its body cannot be repeated."""
    with TestClient(create_app(settings=settings(max_body_bytes=2048)), raise_server_exceptions=False) as c:
        token = make_token(backend_key)
        assert fail(c, token).status_code in (400, 413, 415)
        calls = _count_acquisitions(c.app)
        r = ask(c, token, {"question": "hi"})
        assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID")   # replayed, at admission
        assert calls == [] and slot_free(c.app)                                        # no slot taken again
        assert service_of(c).runtime.verifier.pending_claims == 0                # no claim left behind
    assert_untouched(wiring)


def test_a_slow_body_cannot_reuse_its_token_to_hold_a_slot_again(backend_key, wiring):
    """Review M-1 attack: slow body -> 408 -> same token again. The token is used up at the first slot."""
    def trickle():
        yield b'{"question": '
        time.sleep(0.6)
        yield b'"hi"}'

    with TestClient(create_app(settings=settings(max_concurrent_requests=1, body_read_timeout_seconds=0.2)),
                    raise_server_exceptions=False) as c:
        token = make_token(backend_key)
        headers = {CONTEXT_HEADER: token, "Content-Type": "application/json"}
        assert c.post(CHAT_PATH, content=trickle(), headers=headers).status_code == 408
        calls = _count_acquisitions(c.app)
        r = c.post(CHAT_PATH, content=trickle(), headers=headers)
        assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID") and calls == []
        assert slot_free(c.app)
    assert_untouched(wiring)


def test_a_busy_refusal_does_not_use_the_token_up(backend_key, wiring):
    """503 SERVICE_BUSY happens before the claim: nothing is held and the caller may retry with the same token."""
    blocking = _Blocking()
    with TestClient(create_app(settings=settings(max_concurrent_requests=1)), raise_server_exceptions=False) as c:
        service_of(c).runtime.handler = blocking
        holder = threading.Thread(target=lambda: ask(c, make_token(backend_key)))
        holder.start()
        assert blocking.entered.wait(5)                                    # the only slot is taken
        token = make_token(backend_key)
        r = ask(c, token)
        assert (r.status_code, r.json()["error_code"]) == (503, "SERVICE_BUSY")
        blocking.release.set()
        holder.join(5)
        assert ask(c, token).status_code == 200                            # the retry is admitted and claims it
        assert ask(c, token).status_code == 401                            # once
        assert slot_free(c.app) and service_of(c).runtime.verifier.pending_claims == 0


def test_the_handler_redeems_the_claim_of_its_own_request(client, backend_key, wiring):
    token = make_token(backend_key)
    assert ask(client, token, {"question": "hi"}).status_code == 200      # admitted, claimed, redeemed
    assert service_of(client).runtime.verifier.pending_claims == 0
    assert ask(client, token, {"question": "hi"}).status_code == 401


def test_admission_denials_are_logged_without_the_token(client, backend_key, caplog):
    caplog.set_level(logging.INFO, logger="imedora.ai.security")
    token = make_token(Ed25519PrivateKey.generate())
    ask(client, token)
    line = next(r.getMessage() for r in caplog.records if "context_verification" in r.getMessage())
    assert "detail=admission: signature" in line and token not in caplog.text


# ---------------------------------------------------------------------------
# M-2 (connection + app layers, REAL server over raw sockets): uvicorn with HeaderTimeoutH11Protocol
# ---------------------------------------------------------------------------
import asyncio  # noqa: E402
import socket  # noqa: E402
import weakref  # noqa: E402

import uvicorn  # noqa: E402

from ai.service.protocol import protocol_with_header_timeout  # noqa: E402

HEADER_TIMEOUT, BODY_TIMEOUT, SLOTS, CONNECTIONS = 0.5, 1.0, 2, 8


@pytest.fixture
def live(live_server):
    return live_server[0]


@pytest.fixture
def live_server(backend_key, wiring):
    """(port, uvicorn.Server) - the server is exposed so tests can check what uvicorn still counts."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = create_app(settings=settings(max_concurrent_requests=SLOTS, max_connections=CONNECTIONS,
                                       body_read_timeout_seconds=BODY_TIMEOUT, header_timeout_seconds=HEADER_TIMEOUT))
    server = uvicorn.Server(uvicorn.Config(app, http=protocol_with_header_timeout(HEADER_TIMEOUT),
                                           limit_concurrency=CONNECTIONS, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    yield port, server
    server.should_exit = True
    thread.join(15)


def _connect(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=10)
    s.settimeout(10)
    return s


def _read_all(s) -> bytes:
    data = b""
    try:
        while chunk := s.recv(65536):
            data += chunk
    except (ConnectionResetError, ConnectionAbortedError):
        pass
    return data


def _status(response: bytes) -> int:
    return int(response.split(b" ", 2)[1]) if response.startswith(b"HTTP/") else 0


def _chat(port, token=None, body=b'{"question": "hello"}', send_body=True, declared=None):
    s = _connect(port)
    head = (b"POST /internal/v1/chat HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\nConnection: close\r\n"
            b"Content-Length: " + str(declared if declared is not None else len(body)).encode() + b"\r\n")
    if token:
        head += b"X-IMedora-Context: " + token.encode() + b"\r\n"
    s.sendall(head + b"\r\n" + (body if send_body else b""))
    return s


def _health(port) -> int:
    s = _connect(port)
    s.sendall(b"GET /health/live HTTP/1.1\r\nHost: t\r\nConnection: close\r\n\r\n")
    return _status(_read_all(s))


def test_idle_connections_are_closed_at_the_header_deadline(live):
    s = _connect(live)
    started = time.monotonic()
    assert _read_all(s) == b""                                   # the server closed it, nothing was sent
    assert HEADER_TIMEOUT * 0.8 <= time.monotonic() - started < HEADER_TIMEOUT + 3


def test_slow_headers_are_closed_at_the_header_deadline(live):
    s = _connect(live)
    s.sendall(b"POST /internal/v1/chat HTTP/1.1\r\nHost: t\r\n")   # headers never completed
    started = time.monotonic()
    assert _read_all(s) == b"" and time.monotonic() - started < HEADER_TIMEOUT + 3


_PENDING: "weakref.WeakKeyDictionary[socket.socket, bytes]" = weakref.WeakKeyDictionary()  # bytes past a response


def _recv_more(s, data: bytes) -> bytes:
    chunk = s.recv(65536)
    if not chunk:  # EOF: fail instead of spinning on b"" (the socket timeout never fires on a closed peer)
        raise ConnectionError("connection closed before a complete response")
    return data + chunk


def _read_one_response(s) -> bytes:
    """Exactly one HTTP response (headers + Content-Length body) - TCP may deliver it in several pieces, and
    pipelined responses may arrive together: bytes past this response are kept for the next call."""
    data = _PENDING.pop(s, b"")
    while b"\r\n\r\n" not in data:
        data = _recv_more(s, data)
    head, _, body = data.partition(b"\r\n\r\n")
    length = int(next(line.split(b":", 1)[1] for line in head.split(b"\r\n") if line.lower().startswith(b"content-length:")))
    while len(body) < length:
        body = _recv_more(s, body)
    _PENDING[s] = body[length:]
    return head + b"\r\n\r\n" + body[:length]


def test_slow_headers_on_a_kept_alive_connection_are_closed(live):
    s = _connect(live)
    s.sendall(b"GET /health/live HTTP/1.1\r\nHost: t\r\n\r\n")     # keep-alive
    first = _read_one_response(s)                                   # the WHOLE first response, nothing left over
    assert _status(first) == 200
    s.sendall(b"GET /health/live HTTP/1.1\r\nHo")                  # the next request stalls mid-headers
    assert _read_all(s) == b""


def test_idle_connection_exhaustion_recovers_after_the_header_deadline(live):
    hogs = [_connect(live) for _ in range(CONNECTIONS)]           # every connection slot held by idle peers
    time.sleep(HEADER_TIMEOUT + 0.7)                              # ... until the deadline closes them
    assert _health(live) == 200
    for h in hogs:
        h.close()


def test_unauthenticated_slow_bodies_are_refused_before_the_body_and_hold_nothing(live, backend_key):
    stalled = [_chat(live, token=None, declared=10_000, send_body=False) for _ in range(SLOTS * 3)]
    assert [_status(_read_all(s)) for s in stalled] == [401] * (SLOTS * 3)   # answered without reading a body
    ok = _chat(live, token=make_token(backend_key))
    assert _status(_read_all(ok)) == 200                                     # every slot is still free


def test_concurrent_slow_authenticated_bodies_are_bounded_then_released(live, backend_key):
    slow = [_chat(live, token=make_token(backend_key), body=b'{"quest', declared=200) for _ in range(SLOTS)]
    time.sleep(0.2)                                                          # both slots now held by slow bodies
    busy = _chat(live, token=make_token(backend_key))
    assert _status(_read_all(busy)) == 503                                   # bounded: no third slot
    assert [_status(_read_all(s)) for s in slow] == [408] * SLOTS            # body deadline reached
    ok = _chat(live, token=make_token(backend_key))
    assert _status(_read_all(ok)) == 200                                     # released


def test_an_incomplete_body_frees_its_slot(live, backend_key):
    for _ in range(SLOTS):
        s = _chat(live, token=make_token(backend_key), body=b'{"question": "par', declared=500)
        time.sleep(0.1)
        s.close()                                                            # the client goes away mid-body
    time.sleep(0.3)
    results = []
    threads = [threading.Thread(target=lambda: results.append(_status(_read_all(_chat(live, make_token(backend_key))))))
               for _ in range(SLOTS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    assert results == [200] * SLOTS


def test_oversized_bodies_are_413_over_real_http(live, backend_key):
    s = _chat(live, token=make_token(backend_key), body=b"x", declared=10_000_000, send_body=False)
    assert _status(_read_all(s)) == 413


def test_normal_requests_under_concurrency_over_real_http(live, backend_key):
    results = []
    threads = [threading.Thread(target=lambda: results.append(_status(_read_all(_chat(live, make_token(backend_key))))))
               for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert set(results) <= {200, 503} and results.count(200) >= SLOTS
    assert _health(live) == 200


# ---------------------------------------------------------------------------
# Review H-1 (REAL server, keep-alive - deliberately WITHOUT `Connection: close`): a request answered before
# its body was read (401 at admission, 413, 408, a route that takes no body) must not keep the connection
# open once the client sends a body byte - uvicorn cancels its keep-alive timer on that byte and never re-arms it.
# ---------------------------------------------------------------------------
KEEP_ALIVE_LIMIT = HEADER_TIMEOUT + 3          # well under uvicorn's 5 s keep-alive: the close is the deadline's


def _answered_early(port, head: bytes):
    """Send request headers announcing a body that is never sent; read the (early) response; keep the socket."""
    s = _connect(port)
    s.sendall(head + b"\r\n")
    return s, _status(_read_one_response(s))


def _chat_head(token=None, declared=1000) -> bytes:
    head = (b"POST /internal/v1/chat HTTP/1.1\r\nHost: t\r\nContent-Type: application/json\r\n"
            b"Content-Length: " + str(declared).encode() + b"\r\n")
    return head + (b"X-IMedora-Context: " + token.encode() + b"\r\n" if token else b"")


def _closed_by_server_within(s, limit) -> bool:
    started = time.monotonic()
    try:
        rest = _read_all(s)                                                # b"" once the server closes
    except socket.timeout:
        return False
    return rest == b"" and time.monotonic() - started < limit


EARLY_ANSWERS = {
    "401-unauthenticated": (lambda key: _chat_head(), 401),
    "413-declared": (lambda key: _chat_head(make_token(key), declared=10_000_000), 413),
    "health-with-a-body": (lambda key: b"GET /health/live HTTP/1.1\r\nHost: t\r\nContent-Length: 1000\r\n", 200),
    "404-with-a-body": (lambda key: b"POST /nowhere HTTP/1.1\r\nHost: t\r\nContent-Length: 1000\r\n", 404),
}


@pytest.mark.parametrize("head, status", EARLY_ANSWERS.values(), ids=EARLY_ANSWERS.keys())
def test_one_body_byte_after_an_early_answer_cannot_hold_the_connection(live, backend_key, head, status):
    s, answered = _answered_early(live, head(backend_key))
    assert answered == status
    s.sendall(b"x")                                                        # cancels uvicorn's keep-alive timer
    assert _closed_by_server_within(s, KEEP_ALIVE_LIMIT)


def test_a_body_trickled_after_an_early_answer_cannot_hold_the_connection(live):
    s, answered = _answered_early(live, _chat_head())
    assert answered == 401
    started = time.monotonic()
    try:
        while time.monotonic() - started < KEEP_ALIVE_LIMIT:               # a byte every 0.1 s never resets it
            s.sendall(b"x")
            time.sleep(0.1)
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
        pass                                                               # closed under us: what we want
    assert _closed_by_server_within(s, 2)


def test_completing_the_body_after_an_early_answer_then_idling_is_closed(live):
    s, answered = _answered_early(live, _chat_head(declared=5))
    assert answered == 401
    s.sendall(b"12345")                                                    # body complete: h11 starts a new cycle
    assert _closed_by_server_within(s, KEEP_ALIVE_LIMIT)                   # ... with no keep-alive timer left


def test_a_408_then_a_body_byte_is_closed(live, backend_key):
    s = _connect(live)
    s.sendall(_chat_head(make_token(backend_key), declared=200) + b"\r\n" + b'{"quest')
    assert _status(_read_one_response(s)) == 408                          # body deadline (BODY_TIMEOUT)
    s.sendall(b"x")
    assert _closed_by_server_within(s, KEEP_ALIVE_LIMIT)


def test_early_answer_hogs_cannot_exhaust_the_connection_limit(live):
    """The review's PoC: CONNECTIONS-1 unauthenticated hogs, each answered 401 and then sent one byte."""
    hogs = []
    for _ in range(CONNECTIONS - 1):
        s, answered = _answered_early(live, _chat_head())
        assert answered == 401
        s.sendall(b"x")
        hogs.append(s)
    time.sleep(HEADER_TIMEOUT + 1.0)
    assert _health(live) == 200                                            # every hog was closed
    for s in hogs:
        s.close()


def test_kept_alive_connections_still_serve_several_requests(live, backend_key):
    s = _connect(live)
    for _ in range(3):                                                     # health, then fully-read chat bodies
        s.sendall(b"GET /health/live HTTP/1.1\r\nHost: t\r\n\r\n")
        assert _status(_read_one_response(s)) == 200
        body = b'{"question": "hello"}'
        s.sendall(_chat_head(make_token(backend_key), declared=len(body)) + b"\r\n" + body)
        assert _status(_read_one_response(s)) == 200
    s.close()


def test_a_slow_but_live_authenticated_body_is_not_cut_by_the_connection_deadline(live, backend_key):
    """While a request is being served the application's limits apply, not the connection deadline."""
    body = b'{"question": "hello"}'
    s = _connect(live)
    s.sendall(_chat_head(make_token(backend_key), declared=len(body)) + b"\r\n")
    time.sleep(HEADER_TIMEOUT + 0.2)                                       # longer than the connection deadline,
    s.sendall(body)                                                        # within the body deadline (BODY_TIMEOUT)
    assert _status(_read_one_response(s)) == 200


# ---------------------------------------------------------------------------
# Review round 3 (H-1 slow read, REAL server, keep-alive - no `Connection: close` anywhere): a peer that
# pipelines requests and never reads the responses (zero receive window). Two distinct stalls were found:
#   RC-1  the transport buffer passes its high-water mark: writing pauses and uvicorn's send() waits for a
#         drain that never comes - h11 (our SEND_BODY, their DONE), connection AND app task held forever;
#   RC-2  the buffer stays below the mark, the connection goes idle and is close()d - but close() waits for
#         a flush that never comes, so connection_lost never runs and uvicorn keeps counting it.
# Which one a pipeline depth reaches depends on the platform's socket buffers, so several depths are tried
# over real sockets and RC-2 is also pinned deterministically below (a transport that can never flush).
# ---------------------------------------------------------------------------
PIPELINED_HEALTH = b"GET /health/live HTTP/1.1\r\nHost: t\r\n\r\n"
RELEASE_LIMIT = 2 * HEADER_TIMEOUT + 3          # idle deadline + flush deadline (+ scheduling slack)


def _never_reading(port, depth, seconds=1.5):
    """Pipeline `depth` keep-alive requests through a tiny receive window, never reading a byte back."""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
    s.connect(("127.0.0.1", port))
    s.setblocking(False)
    data, sent, started = PIPELINED_HEALTH * depth, 0, time.monotonic()
    while sent < len(data) and time.monotonic() - started < seconds:
        try:
            sent += s.send(data[sent:sent + 65536])
        except BlockingIOError:                                            # the server stopped reading: stalled
            time.sleep(0.01)
        except OSError:
            break                                                          # already cut off
    return s


def _released_within(server, limit) -> bool:
    """uvicorn no longer counts any connection or application task (what limit_concurrency compares against)."""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if not server.server_state.connections and not server.server_state.tasks:
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("depth", [600, 1_200, 20_000])
def test_a_peer_that_never_reads_its_responses_is_released(live_server, depth):
    port, server = live_server
    s = _never_reading(port, depth)
    try:
        assert _released_within(server, RELEASE_LIMIT)
    finally:
        s.close()


def test_never_reading_peers_cannot_exhaust_the_connection_limit(live_server):
    """The round-3 PoC: CONNECTIONS-1 zero-window pipelines held every slot, /health/live answered 503 forever."""
    port, server = live_server
    hogs = [_never_reading(port, depth, seconds=0.7) for depth in [20_000, 600] * ((CONNECTIONS - 1) // 2)]
    try:
        assert _released_within(server, RELEASE_LIMIT)
        assert [_health(port) for _ in range(3)] == [200] * 3
    finally:
        for h in hogs:
            h.close()


def test_every_kind_of_hog_together_cannot_exhaust_the_connection_limit(live_server):
    """Idle, slow-header, answered-early-then-trickling and never-reading peers at once: capacity recovers."""
    port, server = live_server
    hogs = [_connect(port)]                                                  # idle
    slow = _connect(port)
    slow.sendall(b"GET /health/live HTTP/1.1\r\nHo")                         # incomplete headers
    hogs.append(slow)
    early, answered = _answered_early(port, _chat_head())                    # answered 401, body pending
    assert answered == 401
    early.sendall(b"x")
    hogs.append(early)
    hogs += [_never_reading(port, d, seconds=0.7) for d in (20_000, 600)]   # zero window
    try:
        assert _released_within(server, RELEASE_LIMIT)
        assert _health(port) == 200
    finally:
        for h in hogs:
            h.close()


def test_pipelined_requests_are_all_answered_then_a_stalled_one_is_closed(live):
    s = _connect(live)
    s.sendall(PIPELINED_HEALTH * 3 + b"GET /health/live HTTP/1.1\r\nHo")    # one write: 3 complete + 1 partial
    assert [_status(_read_one_response(s)) for _ in range(3)] == [200] * 3
    assert _closed_by_server_within(s, KEEP_ALIVE_LIMIT)


def test_pipelined_requests_after_a_completed_body_are_served(live, backend_key):
    """An answered-early request whose body then completes, pipelined with the next requests in one write."""
    s, answered = _answered_early(live, _chat_head(declared=5))
    assert answered == 401
    body = b'{"question": "hello"}'
    s.sendall(b"12345" + _chat_head(make_token(backend_key), declared=len(body)) + b"\r\n" + body + PIPELINED_HEALTH)
    assert [_status(_read_one_response(s)) for _ in range(2)] == [200, 200]


# ---- every wait gets a FRESH deadline: a new request never inherits what is left of the previous one's ----
WAIT = HEADER_TIMEOUT * 0.7                    # each pause alone is within the deadline; two together exceed it


def test_a_request_after_an_answered_early_body_completes_gets_a_fresh_deadline(live, backend_key):
    s, answered = _answered_early(live, _chat_head(declared=5))
    assert answered == 401
    time.sleep(WAIT)
    s.sendall(b"12345")                                                    # the body completes: a new wait begins
    time.sleep(WAIT)                                                       # 1.4 x the deadline since the answer
    body = b'{"question": "hello"}'
    s.sendall(_chat_head(make_token(backend_key), declared=len(body)) + b"\r\n" + body)
    assert _status(_read_one_response(s)) == 200


def test_the_next_request_on_a_kept_alive_connection_gets_fresh_idle_and_header_deadlines(live):
    s = _connect(live)
    s.sendall(PIPELINED_HEALTH)
    assert _status(_read_one_response(s)) == 200
    time.sleep(WAIT)                                                       # idle after the response
    s.sendall(b"GET /health/live HTTP/1.1\r\n")                            # first byte: the header deadline starts
    time.sleep(WAIT)
    s.sendall(b"Host: t\r\n\r\n")
    assert _status(_read_one_response(s)) == 200
    s.sendall(b"GET /health/live HTTP/1.1\r\nHo")                         # and a stalled one is still closed
    assert _closed_by_server_within(s, KEEP_ALIVE_LIMIT)


def test_header_bytes_trickled_after_an_idle_period_are_still_bounded(live):
    s = _connect(live)
    s.sendall(PIPELINED_HEALTH)
    assert _status(_read_one_response(s)) == 200
    time.sleep(WAIT)
    started = time.monotonic()
    try:
        for ch in b"GET /health/live HTTP/1.1\r\nX-Pad: " + b"a" * 200:      # never completes
            s.sendall(bytes([ch]))
            time.sleep(0.05)
            if time.monotonic() - started > KEEP_ALIVE_LIMIT:
                break
    except OSError:
        pass                                                               # closed under us: expected
    assert _closed_by_server_within(s, 2) and time.monotonic() - started < KEEP_ALIVE_LIMIT


# ---- the deadlines themselves, deterministically (no socket buffers involved) ----
class _UnflushableTransport:
    """A transport whose peer never reads: close() can never complete, only abort() ends the connection."""

    def __init__(self, loop):
        self.loop, self.closing, self.aborts = loop, False, 0
        self.protocol: Any = None  # set by the test once the protocol exists

    def get_extra_info(self, name, default=None):
        return default

    def get_write_buffer_size(self):
        return 1 << 20

    def write(self, data):
        pass

    def pause_reading(self):
        pass

    def resume_reading(self):
        pass

    def is_closing(self):
        return self.closing

    def close(self):
        self.closing = True                                                # ... and nothing else, ever

    def abort(self):
        self.aborts += 1
        self.closing = True
        self.loop.call_soon(self.protocol.connection_lost, None)


def _bare_protocol(seconds):
    from uvicorn.config import Config
    from uvicorn.server import ServerState

    async def app(scope, receive, send):  # never called: no complete request is sent
        raise AssertionError("unexpected request")

    loop = asyncio.new_event_loop()
    state = ServerState()
    protocol = protocol_with_header_timeout(seconds)(config=Config(app=app, lifespan="off", log_level="error"),
                                                     server_state=state, app_state={}, _loop=loop)
    transport = _UnflushableTransport(loop)
    transport.protocol = protocol
    protocol.connection_made(transport)
    return loop, state, protocol, transport


def _run(loop, seconds):
    loop.run_until_complete(asyncio.sleep(seconds))


def test_a_close_that_can_never_flush_is_aborted_and_released():
    """RC-2: idle deadline -> close() (cannot flush) -> flush deadline -> abort() -> no longer counted."""
    loop, state, protocol, transport = _bare_protocol(0.05)
    try:
        assert len(state.connections) == 1
        _run(loop, 0.08)
        assert transport.closing and transport.aborts == 0 and len(state.connections) == 1   # closed, stuck
        _run(loop, 0.1)
        assert transport.aborts == 1 and len(state.connections) == 0                         # aborted, released
    finally:
        loop.close()


def test_uvicorns_own_close_is_bounded_too():
    """Any close() - here uvicorn's keep-alive handler - starts the flush deadline."""
    loop, state, protocol, transport = _bare_protocol(0.05)
    try:
        protocol.timeout_keep_alive_handler()
        _run(loop, 0.12)
        assert transport.aborts == 1 and len(state.connections) == 0
    finally:
        loop.close()


def test_paused_writing_is_aborted_and_resumed_writing_is_not():
    """RC-1: writing paused longer than the deadline -> abort(); resumed in time -> nothing happens."""
    loop, state, protocol, transport = _bare_protocol(0.05)
    try:
        protocol._cancel("_peer_deadline")                                  # isolate the write deadline
        protocol.pause_writing()
        _run(loop, 0.03)
        protocol.resume_writing()                                           # the peer read: cancelled
        _run(loop, 0.06)
        assert transport.aborts == 0 and protocol.flow.write_paused is False
        protocol.pause_writing()
        _run(loop, 0.1)
        assert transport.aborts == 1 and len(state.connections) == 0 and protocol.flow.write_paused is False
    finally:
        loop.close()


def test_no_deadline_survives_or_starts_after_the_connection_is_lost():
    loop, state, protocol, transport = _bare_protocol(0.05)
    try:
        protocol.pause_writing()
        protocol.transport.close()                                          # peer, write and flush deadlines armed
        protocol.connection_lost(None)
        protocol.transport.close()                                          # uvicorn closes again: nothing new
        protocol.pause_writing()
        assert (protocol._peer_deadline, protocol._write_deadline, protocol._flush_deadline) == (None, None, None)
        _run(loop, 0.15)
        assert transport.aborts == 0                                        # nothing fired
    finally:
        loop.close()


def test_simultaneous_deadlines_abort_once():
    loop, state, protocol, transport = _bare_protocol(0.05)
    try:
        protocol.pause_writing()
        protocol.transport.close()                                          # write AND flush deadlines due together
        _run(loop, 0.15)
        assert transport.aborts == 1 and len(state.connections) == 0
    finally:
        loop.close()


def test_a_trickling_peer_never_earns_a_fresh_deadline():
    """Within one wait only the first byte of the next request restarts the deadline - once."""
    loop, state, protocol, transport = _bare_protocol(0.2)
    try:
        first = protocol._peer_deadline
        protocol.data_received(b"GET / HTTP/1.1\r\n")                       # idle -> headers: one fresh deadline
        second = protocol._peer_deadline
        assert second is not first and protocol.peer_phase() == "headers"
        for chunk in (b"Ho", b"st", b": t", b"\r\nX: 1\r\n"):
            protocol.data_received(chunk)
            assert protocol._peer_deadline is second                        # never restarted by bytes
    finally:
        loop.close()


def test_the_agent_pool_matches_the_http_concurrency(backend_key, wiring):
    """AI-11.2 audit F-04: every admitted request gets an agent worker at once (its timeout never runs while it
    waits in a smaller pool)."""
    with TestClient(create_app(settings=settings(max_concurrent_requests=6)), raise_server_exceptions=False) as c:
        orchestrator = service_of(c).runtime.handler._orchestrator
        assert orchestrator._pool._max_workers == 6
