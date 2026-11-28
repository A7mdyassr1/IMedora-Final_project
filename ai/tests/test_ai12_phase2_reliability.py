"""
AI-12 Phase 2 regression tests: context-window budget, structural tool-result bounding, truncated-response handling
and per-request deadline / cancellation.

Every model here is a test double (no network): a scripted BaseLLMService, MockLLMService, or the OpenAI/Anthropic
services on fake clients. Tools are the real registry and ToolSession on MockDataProvider data.
"""
import json
import threading
import time
from types import SimpleNamespace as NS

import pytest

from ai.agents.base import AgentRequest
from ai.agents.catalog import build_agent_registry
from ai.agents.chatbot import ChatbotAgent, ToolPlan
from ai.agents.chatbot.agent import INCOMPLETE_REPLY_NOTE, INCOMPLETE_REPLY_NOTE_AR, SHORTER_REPLY_INSTRUCTION
from ai.agents.orchestrator import Orchestrator
from ai.models.agent import ExecutionStatus
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.common import BaseLLMService
from ai.services.llm.errors import LLMError, LLMTruncatedError
from ai.services.llm.limits import (
    MIN_SECONDS_FOR_MODEL_CALL, RequestBoundLLM, RequestCancelled, RequestDeadline, bounded_attempts, call_timeout,
    current_call_timeout,
)
from ai.services.llm.openai_llm import OpenAILLMService
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'
LOCAL = "http://127.0.0.1:11434/v1"


def ctx(**overrides):
    return ISSUER.trusted(**overrides)


def plan(*items):
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in items]})


class Cut:
    """A scripted reply the provider reports as cut off at the output limit."""

    def __init__(self, partial=""):
        self.partial = partial


class Scripted(BaseLLMService):
    """Replies in order; Cut -> LLMTruncatedError; callables get (call number, prompt). Records every call with the
    per-call timeout that was in force. Uses the SHARED structured-output code (BaseLLMService)."""
    provider_name = "scripted"

    def __init__(self, *replies, on_call=None):
        self.replies, self.calls, self.on_call = list(replies), [], on_call

    def generate(self, prompt, system=None, **kwargs):
        self.calls.append({"prompt": prompt, "system": system, "timeout": current_call_timeout()})
        if self.on_call:
            self.on_call(len(self.calls), prompt)
        reply = self.replies.pop(0) if self.replies else (NO_MORE_TOOLS if "Decide which tools" in prompt else "Answer.")
        if isinstance(reply, Cut):
            raise LLMTruncatedError("cut off", partial_text=reply.partial)
        if isinstance(reply, Exception):
            raise reply
        return reply(len(self.calls), prompt) if callable(reply) else reply

    def stream(self, prompt, system=None, **kwargs):
        yield self.generate(prompt, system)


class CountingProvider(MockDataProvider):
    """Mock data with a hook on the open-tickets lookup (to count tool work and to act in the middle of it)."""

    def __init__(self, hook=None):
        super().__init__()
        self.ticket_lookups, self.hook = 0, hook

    def get_open_tickets(self, *args, **kwargs):
        self.ticket_lookups += 1
        if self.hook:
            self.hook()
        return super().get_open_tickets(*args, **kwargs)


def agent_for(llm, provider=None, deadline=None, **options):
    registry = build_registry(provider or MockDataProvider())
    trusted = ctx()
    session = registry.session(trusted, None, deadline=deadline)
    bound = RequestBoundLLM(llm, deadline) if deadline is not None else llm
    options.setdefault("document_names", lambda: [])
    return ChatbotAgent(bound, registry, session=session, **options)


# ================================================================== Step 3: truncated responses
class FakeChoice:
    def __init__(self, text, reason):
        self.message, self.finish_reason = NS(content=text), reason


class FakeOpenAI:
    def __init__(self, text="answer", reason="stop", with_options=False):
        self.seen, self.text, self.reason, self.options = [], text, reason, []
        self.chat = NS(completions=NS(create=self._create))
        if with_options:
            self.with_options = self._with_options

    def _with_options(self, **options):
        self.options.append(options)
        return self

    def _create(self, **params):
        self.seen.append(params)
        choice = FakeChoice(self.text, self.reason) if self.reason != "absent" else NS(message=NS(content=self.text))
        return NS(choices=[choice], usage=NS(prompt_tokens=3, completion_tokens=2))


def test_a_completed_response_is_returned():
    assert OpenAILLMService("qwen", client=FakeOpenAI("done", "stop"), base_url=LOCAL).generate("Q") == "done"


def test_finish_reason_length_is_a_truncation_with_the_partial_text():
    svc = OpenAILLMService("qwen", client=FakeOpenAI("half an ans", "length"), base_url=LOCAL)
    with pytest.raises(LLMTruncatedError) as caught:
        svc.generate("Q")
    assert caught.value.partial_text == "half an ans"


@pytest.mark.parametrize("reason", ["content_filter", "CONTENT_FILTER"])
def test_a_filtered_response_is_an_error_not_a_truncation(reason):
    svc = OpenAILLMService("qwen", client=FakeOpenAI("x", reason), base_url=LOCAL)
    with pytest.raises(LLMError) as caught:
        svc.generate("Q")
    assert not isinstance(caught.value, LLMTruncatedError) and "content_filter" in str(caught.value)


@pytest.mark.parametrize("reason", ["absent", None, "eos", "something_new"])
def test_missing_or_unknown_completion_metadata_counts_as_complete(reason):
    assert OpenAILLMService("qwen", client=FakeOpenAI("ok", reason), base_url=LOCAL).generate("Q") == "ok"


@pytest.mark.parametrize("reason, outcome", [("end_turn", "ok"), ("stop_sequence", "ok"), (None, "ok"),
                                             ("max_tokens", "truncated"), ("refusal", "error")])
def test_anthropic_uses_its_own_stop_reasons(reason, outcome):
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    response = NS(content=[NS(type="text", text="ok")], stop_reason=reason, usage=None)
    client = NS(messages=NS(create=lambda **p: response))
    svc = AnthropicLLMService("claude-x", api_key="k", client=client)
    if outcome == "ok":
        assert svc.generate("Q") == "ok"
    else:
        with pytest.raises(LLMTruncatedError if outcome == "truncated" else LLMError) as caught:
            svc.generate("Q")
        assert (outcome == "truncated") is isinstance(caught.value, LLMTruncatedError)


def test_a_truncated_plan_is_never_parsed_and_gets_one_shorter_retry():
    llm = Scripted(Cut('{"tool_calls": [{"tool": "get_open_tickets", "arguments": {}}]}'), NO_MORE_TOOLS)
    assert llm.generate_structured("Decide which tools", ToolPlan).tool_calls == []   # the retry's answer, not the cut
    assert len(llm.calls) == 2
    assert "cut off by the length limit" in llm.calls[1]["prompt"] and "get_open_tickets" not in llm.calls[1]["prompt"]


def test_planning_stops_after_two_cut_off_plans_and_runs_no_tool():
    provider = CountingProvider()
    partial = plan(("get_open_tickets", {}))                                  # looks complete, but was cut off
    llm = Scripted(Cut(partial), Cut(partial), "I could not look that up.")
    turn = agent_for(llm, provider=provider).respond("Which tickets are open?")
    assert provider.ticket_lookups == 0 and turn.tool_results == [] and len(llm.calls) == 3   # bounded: 2 + answer


def test_a_truncated_answer_is_retried_once_with_a_shorter_request():
    llm = Scripted(NO_MORE_TOOLS, Cut("Partial"), "A complete short answer.")
    turn = agent_for(llm).respond("hello")
    assert turn.response.message == "A complete short answer." and turn.incomplete is False
    assert llm.calls[2]["prompt"].endswith(SHORTER_REPLY_INSTRUCTION)


def test_an_answer_cut_off_twice_is_returned_as_explicitly_incomplete():
    llm = Scripted(NO_MORE_TOOLS, Cut("First half"), Cut("A shorter but still cut"), "never used")
    turn = agent_for(llm).respond("hello")
    assert len(llm.calls) == 3                                               # 1 plan + 2 answer attempts, no more
    assert turn.incomplete is True and turn.response.message.startswith("A shorter but still cut")
    assert turn.response.message.endswith(INCOMPLETE_REPLY_NOTE)


def test_a_partial_answer_is_never_a_clean_fact_check():
    from ai.agents.chatbot.agent import INCOMPLETE_GROUNDING_WARNING
    turn = agent_for(Scripted(NO_MORE_TOOLS, Cut("General guidance only"), Cut("General guidance only"))).respond("hello")
    assert turn.incomplete and turn.grounding is not None
    assert INCOMPLETE_GROUNDING_WARNING in turn.grounding.warnings          # internal record says: incomplete
    assert turn.response.message.endswith(INCOMPLETE_REPLY_NOTE)            # and so does the reply, last
    assert "verified" not in turn.response.message.lower().replace("not been verified", "")


def test_a_refused_or_filtered_answer_fails_safely_without_provider_text():
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    response = NS(content=[NS(type="text", text="I can't help with that")], stop_reason="refusal", usage=None)
    anthropic = AnthropicLLMService("claude-x", api_key="k", client=NS(messages=NS(create=lambda **p: response)))
    for llm in (anthropic, OpenAILLMService("qwen", client=FakeOpenAI("blocked text", "content_filter"), base_url=LOCAL)):
        orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=30)
        result = orchestrator.handle(AgentRequest(question="hello", context=ctx()))
        public = json.dumps(result.public_dict())
        assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.response is None
        assert "blocked text" not in public and "can't help" not in public and "refusal" not in public
        orchestrator.close()


def test_an_arabic_incomplete_answer_gets_the_bilingual_note():
    llm = Scripted(NO_MORE_TOOLS, Cut("الجواب"), Cut("الجواب"))
    turn = agent_for(llm).respond("مرحبا")
    assert f"{INCOMPLETE_REPLY_NOTE_AR}\n{INCOMPLETE_REPLY_NOTE}" in turn.response.message


def test_an_empty_cut_off_answer_is_an_error_not_an_answer():
    result = agent_for(Scripted(NO_MORE_TOOLS, Cut(""), Cut(""))).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.success is False


# ================================================================== Step 4: deadline and cancellation
class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_the_deadline_counts_down_and_can_be_cancelled():
    clock = FakeClock()
    d = RequestDeadline(30, clock=clock)
    assert d.remaining() == 30
    clock.now += 10
    assert d.remaining() == 20
    d.check("x")
    d.cancel()
    assert d.cancelled and d.remaining() == 0
    with pytest.raises(RequestCancelled, match="cancelled before x"):
        d.check("x")
    with pytest.raises(ValueError):
        RequestDeadline(0)


def test_model_call_time_is_bounded_by_the_remaining_deadline():
    # ONE attempt inside a deadline: SDK retries wait for a server's Retry-After (openai up to 120 s, anthropic
    # unbounded), so no number of retries is guaranteed to fit the time left
    assert bounded_attempts(100, 60, 2) == (60, 0)
    assert bounded_attempts(10_000, 60, 2) == (60, 0)
    assert bounded_attempts(20, 60, 2) == (20, 0)
    client = FakeOpenAI("ok", "stop", with_options=True)
    svc = OpenAILLMService("qwen", client=client, base_url=LOCAL, timeout=60)
    svc.generate("Q")
    assert client.options == []                                               # no request deadline: SDK defaults
    with call_timeout(25):
        svc.generate("Q")
    assert client.options == [{"timeout": 25, "max_retries": 0}]
    plain = FakeOpenAI("ok", "stop")
    with call_timeout(7):
        OpenAILLMService("qwen", client=plain, base_url=LOCAL, timeout=60).generate("Q")
    assert plain.seen[-1]["timeout"] == 7


def test_cancellation_before_the_first_model_call():
    deadline, llm, provider = RequestDeadline(60), Scripted(), CountingProvider()
    deadline.cancel()
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and "cancelled" in result.error
    assert llm.calls == [] and provider.ticket_lookups == 0


def test_cancellation_between_planning_and_the_tool_call():
    deadline, provider = RequestDeadline(60), CountingProvider()
    llm = Scripted(lambda n, p: (deadline.cancel(), plan(("get_open_tickets", {})))[1])
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 0 and len(llm.calls) == 1


def test_cancellation_between_the_tool_call_and_the_answer():
    deadline = RequestDeadline(60)
    provider = CountingProvider(hook=deadline.cancel)
    llm = Scripted(plan(("get_open_tickets", {})), "never: second plan", "never: answer")
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 1 and len(llm.calls) == 1             # no follow-up planner, no answer


def test_cancellation_before_the_fact_check(monkeypatch):
    deadline, grounded = RequestDeadline(60), []
    monkeypatch.setattr(ChatbotAgent, "_ground", lambda self, *a, **k: grounded.append(1))
    llm = Scripted(NO_MORE_TOOLS, lambda n, p: (deadline.cancel(), "An answer.")[1])
    result = agent_for(llm, deadline=deadline).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and grounded == []


def test_deadline_expiry_during_a_model_call_stops_the_next_one():
    clock = FakeClock()
    deadline = RequestDeadline(30, clock=clock)
    llm = Scripted(lambda n, p: (setattr(clock, "now", clock.now + 40), NO_MORE_TOOLS)[1])
    result = agent_for(llm, deadline=deadline).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and "time limit" in result.error
    assert len(llm.calls) == 1 and llm.calls[0]["timeout"] == 30            # the call itself was bounded to 30 s


def test_deadline_expiry_during_a_tool_call_stops_the_next_model_call():
    clock = FakeClock()
    deadline = RequestDeadline(30, clock=clock)
    provider = CountingProvider(hook=lambda: setattr(clock, "now", clock.now + 40))
    llm = Scripted(plan(("get_open_tickets", {})), "never")
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 1 and len(llm.calls) == 1


def test_no_model_call_starts_with_less_than_the_minimum_time_left():
    clock = FakeClock()
    deadline = RequestDeadline(MIN_SECONDS_FOR_MODEL_CALL / 2, clock=clock)
    inner = Scripted()
    with pytest.raises(RequestCancelled):
        RequestBoundLLM(inner, deadline).generate("Q")
    assert inner.calls == []


class SlowWhenAsked(BaseLLMService):
    """Like a real client: a call takes `seconds` unless its (deadline-bounded) timeout expires first."""
    provider_name = "slow"

    def __init__(self, seconds, slow_marker="SLOW"):
        self.seconds, self.marker, self.calls, self.lock = seconds, slow_marker, [], threading.Lock()

    def generate(self, prompt, system=None, **kwargs):
        with self.lock:
            self.calls.append(prompt)
        if self.marker in prompt:
            limit = current_call_timeout()
            time.sleep(min(self.seconds, limit if limit is not None else self.seconds))
            if limit is not None and limit < self.seconds:
                raise LLMError("OpenAI request failed: APITimeoutError")
        return NO_MORE_TOOLS if "Decide which tools" in prompt else "Answer."

    def stream(self, prompt, system=None, **kwargs):
        yield self.generate(prompt, system)


def test_after_an_orchestrator_timeout_no_follow_up_call_is_made():
    llm = SlowWhenAsked(seconds=6.0)
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=1.5)
    started = time.monotonic()
    result = orchestrator.handle(AgentRequest(question="SLOW please answer", context=ctx()))
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and time.monotonic() - started < 3
    time.sleep(1.5)                                                           # the in-flight call ends at its timeout
    assert len(llm.calls) == 1                                                # and nothing follows it
    orchestrator.close()


def test_a_failure_caused_by_the_deadline_is_reported_as_a_timeout():
    from ai.agents.orchestrator.orchestrator import TIMEOUT_MESSAGE

    class FailsAtTheDeadline(SlowWhenAsked):     # the in-flight call ends at its timeout = the time left
        def generate(self, prompt, system=None, **kwargs):
            self.calls.append(prompt)
            time.sleep(current_call_timeout() or 0)
            raise LLMError("OpenAI request failed: APITimeoutError")
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), FailsAtTheDeadline(0),
                                timeout_seconds=1.5)
    result = orchestrator.handle(AgentRequest(question="hello", context=ctx()))
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.error_message == TIMEOUT_MESSAGE
    fast = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()),
                        Scripted(LLMError("OpenAI request failed: refused")), timeout_seconds=30)
    early = fast.handle(AgentRequest(question="hello", context=ctx()))
    assert early.status == ExecutionStatus.SERVICE_UNAVAILABLE and early.error_message != TIMEOUT_MESSAGE
    orchestrator.close()
    fast.close()


def test_one_timed_out_request_does_not_affect_another():
    llm = SlowWhenAsked(seconds=6.0)
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=2.0,
                                max_workers=2)
    results = {}

    def ask(name, question):
        results[name] = orchestrator.handle(AgentRequest(question=question, context=ctx()))
    threads = [threading.Thread(target=ask, args=("slow", "SLOW question")),
               threading.Thread(target=ask, args=("fast", "a normal question"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert results["slow"].status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert results["fast"].status == ExecutionStatus.SUCCESS and results["fast"].message == "Answer."
    orchestrator.close()


def test_a_tool_sees_its_request_deadline_only_while_it_runs():
    from ai.services.llm.limits import current_deadline
    deadline, seen = RequestDeadline(60), []
    provider = CountingProvider(hook=lambda: seen.append(current_deadline()))
    session = build_registry(provider).session(ctx(), None, deadline=deadline)
    session.execute("get_open_tickets", {})
    assert seen == [deadline] and current_deadline() is None


def test_the_backend_provider_starts_no_new_request_after_cancellation():
    import httpx
    from ai.services.data.backend_provider import BackendDataUnavailable
    from ai.services.llm.limits import active_deadline
    from ai.tests.test_backend_data_provider import FakeBackend, device, page, provider
    deadline = RequestDeadline(60)

    def first_page_then_cancel(request):
        deadline.cancel()                         # e.g. the orchestrator gave up while page 1 was in flight
        return httpx.Response(200, json=page([device()], total=250))
    backend_provider, fake = provider(FakeBackend(override=first_page_then_cancel))
    with active_deadline(deadline):
        with pytest.raises(BackendDataUnavailable, match="time limit"):
            backend_provider.get_devices_by_status("active")
    assert len(fake.requests) == 1                # page 2 (and any retry) was never requested


def test_backend_requests_are_bounded_by_the_time_left():
    import httpx
    from ai.services.llm.limits import active_deadline
    from ai.tests.test_backend_data_provider import FakeBackend, provider
    clock = FakeClock()
    timeouts = []

    def record(request):
        timeouts.append(request.extensions.get("timeout", {}).get("read"))
        return None                               # normal answer from the fake backend
    backend_provider, _ = provider(FakeBackend(override=record))
    with active_deadline(RequestDeadline(2.5, clock=clock)):
        backend_provider.get_devices_by_status("active")
    backend_provider.get_devices_by_status("active")                       # outside a request: the client default
    assert timeouts[0] == 2.5 and timeouts[-1] == 5.0


def test_the_per_call_timeout_is_private_to_each_thread():
    seen = {}

    def other():
        seen["other"] = current_call_timeout()
    with call_timeout(12):
        t = threading.Thread(target=other)
        t.start()
        t.join()
        seen["here"] = current_call_timeout()
    assert seen == {"other": None, "here": 12} and current_call_timeout() is None


def test_the_request_slot_is_released_when_the_agent_times_out(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ai.runtime import environment
    from ai.service.app import create_app
    from ai.tests.test_http_service import ask, make_token, settings, slot_free
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    (tmp_path / "cwd").mkdir()
    (tmp_path / "pkg").mkdir()
    monkeypatch.chdir(tmp_path / "cwd")
    monkeypatch.setattr(environment, "PACKAGE_DIR", tmp_path / "pkg")
    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "backend_public.pem"
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(pem))
    monkeypatch.setenv("AI_AUTH_ISSUER", "imedora-backend")
    llm = SlowWhenAsked(seconds=6.0, slow_marker="dev-001")
    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", lambda: llm)
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: MockDataProvider())
    app = create_app(settings=settings(max_concurrent_requests=1, agent_timeout_seconds=1.5,
                                       request_timeout_seconds=10))
    with TestClient(app, raise_server_exceptions=False) as client:
        slow = ask(client, make_token(key))                                   # "Status of dev-001?" -> slow
        assert (slow.status_code, slow.json()["status"]) == (503, "SERVICE_UNAVAILABLE")
        assert slot_free(app)                                                  # released when the agent timed out
        time.sleep(1.0)                                                        # the in-flight call ends (bounded)
        fast = ask(client, make_token(key), body={"question": "hello"})
        assert fast.status_code == 200 and fast.json()["status"] == "SUCCESS"
        assert slot_free(app)
    assert sum("dev-001" in c for c in llm.calls) == 1                         # no follow-up call for the slow one
