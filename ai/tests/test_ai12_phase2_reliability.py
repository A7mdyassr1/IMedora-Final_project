"""
AI-12 Phase 2 regression tests: context-window budget, structural tool-result bounding, truncated-response handling
and per-request deadline / cancellation.

Every model here is a test double (no network): a scripted BaseLLMService, MockLLMService, or the OpenAI/Anthropic
services on fake clients. Tools are the real registry and ToolSession on MockDataProvider data.
"""
import json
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
    """Replies in order; Cut -> LLMTruncatedError; callables get (call number, prompt). Records every call. Uses the
    SHARED structured-output code (BaseLLMService)."""
    provider_name = "scripted"

    def __init__(self, *replies, on_call=None):
        self.replies, self.calls, self.on_call = list(replies), [], on_call

    def generate(self, prompt, system=None, **kwargs):
        self.calls.append({"prompt": prompt, "system": system})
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


def agent_for(llm, provider=None, **options):
    registry = build_registry(provider or MockDataProvider())
    trusted = ctx()
    session = registry.session(trusted, None)
    options.setdefault("document_names", lambda: [])
    return ChatbotAgent(llm, registry, session=session, **options)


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
