"""
Security & Reliability Finalization regression tests.

F1  model output (which can repeat hospital / patient data) never reaches log text or raised error messages.
A   inside a request deadline a transient provider failure gets at most ONE retry, only if the wait (Retry-After or a
    short backoff) and a minimum call fit in the time left; a cancel during the wait stops it.
C   the hosted OpenAI API gets the answer-length limit (max_completion_tokens); OpenAI-compatible servers max_tokens.
D   every LLM failure carries a fixed cause, logged as metadata only; clients still get a generic message.

No network: fake SDK clients and fake SDK exception types (classified by name and HTTP status, like the real ones).
"""
import json
import logging
import threading
import time
from types import SimpleNamespace as NS

import pytest

from ai.agents.base import AgentRequest
from ai.agents.catalog import build_agent_registry
from ai.agents.chatbot import ChatbotAgent, ToolPlan
from ai.agents.orchestrator import Orchestrator
from ai.config import AISettings
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm import errors as E
from ai.services.llm.budget import PromptBudgetExceeded
from ai.services.llm.common import classify_provider_exception, safe_output_error
from ai.services.llm.errors import LLMError, LLMNotConfiguredError, LLMOutputError, LLMTruncatedError
from ai.services.llm.factory import build_llm_service
from ai.services.llm.limits import (
    MAX_REQUEST_RETRIES, RequestCancelled, RequestDeadline, active_deadline, call_timeout, retry_after_seconds,
)
from ai.services.llm.mock_llm import MockLLMService
from ai.services.llm.openai_llm import OpenAILLMService
from ai.tools.registry import build_registry

LOCAL = "http://127.0.0.1:11434/v1"
SECRET_KEY = "sk-test-SECRET-0000"
PATIENT = "PATIENT Jane Doe MRN 4471"
ISSUER = LocalContextIssuer()


# --------------------------------------------------------------------- fake SDK exception types (named like the SDKs')
class APIConnectionError(Exception):
    pass


class APITimeoutError(APIConnectionError):
    pass


class APIStatusError(Exception):
    def __init__(self, status, headers=None, message=f"provider said: {PATIENT} key {SECRET_KEY}"):
        super().__init__(message)
        self.status_code, self.message = status, message
        self.response = NS(headers=headers or {})


class FakeClient:
    """chat.completions.create: raises the scripted exceptions in order, then answers."""

    def __init__(self, *failures, text="ok", reason="stop"):
        self.failures, self.text, self.reason, self.seen = list(failures), text, reason, []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **params):
        self.seen.append(params)
        if self.failures:
            raise self.failures.pop(0)
        return NS(choices=[NS(message=NS(content=self.text), finish_reason=self.reason)], usage=None)


def openai(client, **kw):
    return OpenAILLMService("qwen", api_key=SECRET_KEY, client=client, base_url=LOCAL, timeout=60, **kw)


@pytest.fixture
def within_deadline():
    """A request deadline of 10 s, as RequestBoundLLM sets it around a model call."""
    deadline = RequestDeadline(10)
    with call_timeout(10), active_deadline(deadline):
        yield deadline


# ===================================================================== F1: no model output in logs / error text
def test_a_rejected_structured_answer_never_carries_the_models_output():
    bad = json.dumps({"tool_calls": [{"tool": "get_device", "arguments": PATIENT}]})
    llm = MockLLMService(responses=[bad, bad])
    with pytest.raises(LLMOutputError) as caught:
        llm.generate_structured("Decide which tools", ToolPlan)
    assert "Jane" not in str(caught.value) and "tool_calls.0.arguments: dict_type" in str(caught.value)
    assert "Jane" in llm.calls[1]["prompt"]             # the model itself still gets the detail to correct itself


def test_the_planning_log_line_has_no_model_output(caplog):
    bad = json.dumps({"tool_calls": [{"tool": "get_device", "arguments": PATIENT}]})
    agent = ChatbotAgent(MockLLMService(responses=[bad, bad, "Answer."]), build_registry(MockDataProvider()),
                         context=ISSUER.trusted(), document_names=lambda: [])
    with caplog.at_level(logging.WARNING, logger="imedora.ai.agents.chatbot"):
        agent.respond("Which tickets are open?")
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "planning stopped cause=invalid_output" in logged and "Jane" not in logged


@pytest.mark.parametrize("exc, expected", [
    (json.JSONDecodeError("Expecting value", f"{PATIENT}", 3), "invalid JSON (Expecting value at position 3)"),
    (ValueError("no JSON object found in the reply"), "no JSON object found in the reply"),
    (ValueError(f"something else mentioning {PATIENT}"), "ValueError"),
])
def test_safe_output_error_only_keeps_fixed_wording(exc, expected):
    assert safe_output_error(exc) == expected


# ===================================================================== A: bounded retry inside the deadline
def test_outside_a_deadline_there_is_no_retry_of_ours():
    client = FakeClient(APIStatusError(429, {"retry-after": "0"}))
    with pytest.raises(LLMError):
        openai(client).generate("Q")
    assert len(client.seen) == 1                          # the SDK's own policy applies there, not this one


def test_a_rate_limit_with_a_short_retry_after_is_retried_once(within_deadline):
    client = FakeClient(APIStatusError(429, {"retry-after": "0.05"}))
    assert openai(client).generate("Q") == "ok" and len(client.seen) == 2
    assert client.seen[1]["timeout"] < client.seen[0]["timeout"] <= 10   # the retry gets the time actually left


def test_a_retry_that_would_not_fit_the_time_left_is_not_attempted(within_deadline):
    client = FakeClient(APIStatusError(429, {"retry-after": "30"}))
    with pytest.raises(LLMError) as caught:
        openai(client).generate("Q")
    assert len(client.seen) == 1 and caught.value.cause == E.CAUSE_RATE_LIMITED


def test_at_most_one_retry_even_when_every_attempt_fails(within_deadline):
    client = FakeClient(APIConnectionError("down"), APIConnectionError("down"), APIConnectionError("down"))
    with pytest.raises(LLMError) as caught:
        openai(client).generate("Q")
    assert len(client.seen) == 1 + MAX_REQUEST_RETRIES == 2 and caught.value.cause == E.CAUSE_UNREACHABLE


@pytest.mark.parametrize("failure, cause", [
    (APIStatusError(400), E.CAUSE_BAD_REQUEST), (APIStatusError(401), E.CAUSE_AUTH_OR_CONFIG),
    (APIStatusError(404), E.CAUSE_MODEL_NOT_FOUND), (APITimeoutError("slow"), E.CAUSE_TIMEOUT),
])
def test_permanent_failures_and_timeouts_are_not_retried(within_deadline, failure, cause):
    client = FakeClient(failure)
    with pytest.raises(LLMError) as caught:
        openai(client).generate("Q")
    assert len(client.seen) == 1 and caught.value.cause == cause


def test_a_cancel_during_the_retry_wait_stops_it_at_once():
    deadline = RequestDeadline(10)
    client = FakeClient(APIStatusError(503, {"retry-after": "5"}))
    threading.Timer(0.2, deadline.cancel).start()
    started = time.monotonic()
    with call_timeout(10), active_deadline(deadline):
        with pytest.raises(RequestCancelled) as caught:
            openai(client).generate("Q")
    assert time.monotonic() - started < 2 and len(client.seen) == 1 and caught.value.cause == E.CAUSE_DEADLINE


def test_the_anthropic_path_uses_the_same_bounded_retry(within_deadline):
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    calls = []

    def create(**params):
        calls.append(params)
        if len(calls) == 1:
            raise APIStatusError(529, {"retry-after-ms": "40"})
        return NS(content=[NS(type="text", text="ok")], stop_reason="end_turn", usage=None)
    svc = AnthropicLLMService("claude-x", api_key=SECRET_KEY, client=NS(messages=NS(create=create)))
    assert svc.generate("Q") == "ok" and len(calls) == 2


@pytest.mark.parametrize("headers, expected", [
    ({"retry-after-ms": "250"}, 0.25), ({"retry-after": "3"}, 3.0), ({"retry-after": "bogus"}, None), ({}, None),
])
def test_retry_after_parsing(headers, expected):
    assert retry_after_seconds(APIStatusError(429, headers)) == expected


def test_retry_after_as_an_http_date():
    from email.utils import formatdate
    value = retry_after_seconds(APIStatusError(429, {"retry-after": formatdate(time.time() + 5, usegmt=True)}))
    assert value is not None and 3 <= value <= 6


# ===================================================================== C: answer length for the hosted API
def test_the_hosted_api_gets_max_completion_tokens_and_local_servers_max_tokens():
    hosted = build_llm_service(AISettings(llm_provider="openai", llm_model="gpt", llm_api_key="k", llm_max_tokens=700))
    assert isinstance(hosted, OpenAILLMService)
    hosted._client = FakeClient()
    hosted.generate("Q")
    assert hosted._client.seen[0]["max_completion_tokens"] == 700 and "max_tokens" not in hosted._client.seen[0]
    local = build_llm_service(AISettings(llm_provider="openai", llm_model="qwen", llm_api_key="k",
                                         llm_base_url=LOCAL, llm_max_tokens=300))
    assert isinstance(local, OpenAILLMService)
    local._client = FakeClient()
    local.generate("Q")
    assert local._client.seen[0]["max_tokens"] == 300 and "max_completion_tokens" not in local._client.seen[0]


def test_a_callers_own_limit_wins_and_ours_is_then_not_sent():
    client = FakeClient()
    svc = OpenAILLMService("gpt", api_key="k", client=client, max_tokens=700, token_limit_field="max_completion_tokens")
    svc.generate("Q", max_tokens=50)
    assert client.seen[0]["max_tokens"] == 50 and "max_completion_tokens" not in client.seen[0]
    with pytest.raises(LLMNotConfiguredError):
        OpenAILLMService("gpt", api_key="k", client=client, token_limit_field="max_output")


def test_a_hosted_answer_cut_at_the_limit_is_still_detected():
    svc = OpenAILLMService("gpt", api_key="k", client=FakeClient(text="half", reason="length"), max_tokens=10,
                           token_limit_field="max_completion_tokens")
    with pytest.raises(LLMTruncatedError):
        svc.generate("Q")


# ===================================================================== D: failure causes
@pytest.mark.parametrize("exc, cause", [
    (APIStatusError(404), E.CAUSE_MODEL_NOT_FOUND), (APIConnectionError("x"), E.CAUSE_UNREACHABLE),
    (ConnectionRefusedError(), E.CAUSE_UNREACHABLE), (APITimeoutError("x"), E.CAUSE_TIMEOUT),
    (APIStatusError(408), E.CAUSE_TIMEOUT), (APIStatusError(429), E.CAUSE_RATE_LIMITED),
    (APIStatusError(401), E.CAUSE_AUTH_OR_CONFIG), (APIStatusError(403), E.CAUSE_AUTH_OR_CONFIG),
    (APIStatusError(400), E.CAUSE_BAD_REQUEST), (APIStatusError(503), E.CAUSE_SERVER_ERROR),
    (RuntimeError("x"), E.CAUSE_UNKNOWN),
])
def test_provider_failures_are_classified(exc, cause):
    assert classify_provider_exception(exc) == cause


def test_every_llm_error_kind_has_its_cause():
    assert LLMError("x").cause == E.CAUSE_UNKNOWN and LLMError("x", cause=E.CAUSE_TIMEOUT).cause == E.CAUSE_TIMEOUT
    assert LLMNotConfiguredError("x").cause == E.CAUSE_AUTH_OR_CONFIG
    assert LLMOutputError("x").cause == E.CAUSE_INVALID_OUTPUT
    assert LLMTruncatedError("x").cause == E.CAUSE_TRUNCATED
    assert RequestCancelled("x").cause == E.CAUSE_DEADLINE
    assert PromptBudgetExceeded("x").cause == E.CAUSE_PROMPT_BUDGET


@pytest.mark.parametrize("client, cause", [
    (FakeClient(text="x", reason="content_filter"), E.CAUSE_REFUSED),
    (FakeClient(text="   "), E.CAUSE_EMPTY_ANSWER),
    (FakeClient(text="half", reason="length"), E.CAUSE_TRUNCATED),
])
def test_answer_level_failures_have_their_cause(client, cause):
    with pytest.raises(LLMError) as caught:
        openai(client).generate("Q")
    assert caught.value.cause == cause


def test_the_failure_log_is_metadata_only(caplog):
    with caplog.at_level(logging.WARNING, logger="imedora.ai.llm"):
        with pytest.raises(LLMError):
            openai(FakeClient(APIStatusError(404))).generate(f"prompt about {PATIENT}")
    line = " ".join(r.getMessage() for r in caplog.records)
    assert "cause=model_not_found http_status=404 error=APIStatusError" in line
    assert "Jane" not in line and SECRET_KEY not in line and "provider said" not in line


def test_clients_still_get_a_generic_message_and_the_cause_is_logged(caplog):
    llm = openai(FakeClient(*[APIStatusError(429, message=f"rate limited for {PATIENT}") for _ in range(3)]))
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=30)
    with caplog.at_level(logging.WARNING):
        result = orchestrator.handle(AgentRequest(question="hello", context=ISSUER.trusted()))
    orchestrator.close()
    public = json.dumps(result.public_dict())
    assert result.status.value == "SERVICE_UNAVAILABLE"
    assert "Jane" not in public and "rate_limited" not in public and "429" not in public and SECRET_KEY not in public
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "cause=rate_limited" in logged and "Jane" not in logged
