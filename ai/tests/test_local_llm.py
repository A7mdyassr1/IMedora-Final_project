"""Local OpenAI-compatible inference path: token limit, reasoning removal, locality, and the connection check."""
import pytest
from pydantic import BaseModel

from ai.config import AISettings
from ai.services.llm import check as llm_check
from ai.services.llm.errors import LLMError
from ai.services.llm.factory import build_llm_service
from ai.services.llm.locality import llm_locality
from ai.services.llm.mock_llm import MockLLMService
from ai.services.llm.openai_llm import OpenAILLMService, strip_reasoning
from ai.tests.test_llm import FakeOpenAI

LOCAL = "http://127.0.0.1:11434/v1"


def test_factory_bounds_answers_for_local_servers_and_the_hosted_api():
    # Security & Reliability Finalization: the hosted API is bounded too (it was not before), with the parameter its
    # current models accept; OpenAI-compatible servers keep max_tokens.
    local = build_llm_service(AISettings(llm_provider="openai", llm_model="qwen", llm_api_key="local-placeholder",
                                         llm_base_url=LOCAL, llm_max_tokens=512))
    hosted = build_llm_service(AISettings(llm_provider="openai", llm_model="gpt", llm_api_key="k"))
    assert isinstance(local, OpenAILLMService) and isinstance(hosted, OpenAILLMService)
    assert (local.max_tokens, local.token_limit_field, local.base_url, llm_locality(local)) == (
        512, "max_tokens", LOCAL, "local")
    assert (hosted.max_tokens, hosted.token_limit_field, hosted.base_url, llm_locality(hosted)) == (
        1024, "max_completion_tokens", None, "remote")


def test_max_tokens_is_sent_and_a_callers_own_limit_wins():
    client = FakeOpenAI(text="answer")
    svc = OpenAILLMService("qwen", client=client, base_url=LOCAL, max_tokens=256)
    svc.generate("Q")
    svc.generate("Q", max_tokens=32)
    assert [c["max_tokens"] for c in client.seen] == [256, 32]


@pytest.mark.parametrize("raw, answer", [
    ("<think>plan {not json}</think>\n{\"a\": 1}", "{\"a\": 1}"),
    ("<think>a</think><think>b</think> Hello", "Hello"),
    ("  <THINK>x</THINK>Hi", "Hi"),
    ("No reasoning here", "No reasoning here"),
    ("Answer that mentions <think> later", "Answer that mentions <think> later"),
    ("<think>cut off by the token limit", ""),
])
def test_reasoning_blocks_are_removed(raw, answer):
    assert strip_reasoning(raw) == answer


def test_structured_output_works_through_a_thinking_models_reply():
    class Plan(BaseModel):
        a: int

    svc = OpenAILLMService("qwen3", client=FakeOpenAI(text="<think>maybe {\"a\": 2}?</think>{\"a\": 1}"), base_url=LOCAL)
    assert svc.generate_structured("Q", Plan).a == 1


def test_a_reply_that_is_only_unfinished_reasoning_is_an_error():
    svc = OpenAILLMService("qwen3", client=FakeOpenAI(text="<think>still thinking"), base_url=LOCAL)
    with pytest.raises(LLMError, match="empty answer"):
        svc.generate("Q")


def test_invalid_token_limit_is_refused():
    with pytest.raises(Exception, match="LLM_MAX_TOKENS"):
        OpenAILLMService("qwen", client=FakeOpenAI(), base_url=LOCAL, max_tokens=0)


# ---- connection check ----
def _run(llm, **kw):
    lines = []
    code = llm_check.check(llm, out=lines.append, **kw)
    return code, "\n".join(lines)


def test_check_calls_a_local_server_once_and_reports_safely():
    client = FakeOpenAI(text="ready")
    svc = OpenAILLMService("qwen", api_key="sk-secret-value", client=client, base_url="http://user:pw@127.0.0.1:11434/v1")
    code, text = _run(svc)
    assert code == 0 and len(client.seen) == 1 and "OK in" in text and "'ready'" in text
    assert "sk-secret-value" not in text and "pw" not in text and "endpoint=http://127.0.0.1:11434" in text


def test_check_refuses_mock_and_remote_without_calling():
    assert _run(MockLLMService())[0] == 2
    client = FakeOpenAI(text="ready")
    remote = OpenAILLMService("gpt", api_key="k", client=client)
    code, text = _run(remote)
    assert code == 2 and "could be billed" in text and client.seen == []
    assert _run(remote, allow_remote=True)[0] == 0 and len(client.seen) == 1


def test_check_reports_a_failed_call():
    svc = OpenAILLMService("qwen", client=FakeOpenAI(error=ConnectionError("refused")), base_url=LOCAL)
    code, text = _run(svc)
    assert code == 1 and "FAILED" in text
