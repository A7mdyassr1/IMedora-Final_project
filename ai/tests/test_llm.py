"""
Phase AI-7 tests: LLM services (mock, Anthropic, OpenAI adapters) + JSON output handling.

Run with:
    python -m pytest ai/tests/test_llm.py -v

The real providers are tested with FAKE clients (no network, no API key). That proves how we
build requests and read replies; it does not prove a real API call works - see the note in the docs.
"""
import logging
import sys
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from ai.config import AISettings
from ai.services.llm.anthropic_llm import AnthropicLLMService
from ai.services.llm.common import extract_json_object
from ai.services.llm.errors import LLMError, LLMNotConfiguredError, LLMOutputError
from ai.services.llm.factory import build_llm_service
from ai.services.llm.mock_llm import MockLLMService
from ai.services.llm.openai_llm import OpenAILLMService


class Verdict(BaseModel):
    intent: str
    confidence: float


class AllDefaults(BaseModel):
    note: str = "none"


# ---------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    '{"intent": "x", "confidence": 1}',
    '```json\n{"intent": "x", "confidence": 1}\n```',
    'Sure! Here you go: {"intent": "x", "confidence": 1} Hope that helps.',
])
def test_json_is_extracted_from_messy_replies(text):
    assert extract_json_object(text) == {"intent": "x", "confidence": 1}


@pytest.mark.parametrize("text", ["no json here", "[1, 2, 3]", ""])
def test_non_object_replies_are_rejected(text):
    with pytest.raises(ValueError):
        extract_json_object(text)


# ---------------------------------------------------------------------
# structured output (shared by every provider)
# ---------------------------------------------------------------------
def test_structured_output_parses_valid_json_first_try():
    llm = MockLLMService(responses=['{"intent": "DEVICE_QUERY", "confidence": 0.9}'])
    v = llm.generate_structured("classify", Verdict, system="be exact")
    assert v == Verdict(intent="DEVICE_QUERY", confidence=0.9) and len(llm.calls) == 1
    assert "JSON Schema" in llm.calls[0]["prompt"] and llm.calls[0]["system"] == "be exact"


def test_one_repair_attempt_then_success():
    llm = MockLLMService(responses=["I think it is a device question", '{"intent": "DEVICE_QUERY", "confidence": 1}'])
    assert llm.generate_structured("classify", Verdict).intent == "DEVICE_QUERY"
    assert len(llm.calls) == 2 and "previous answer was not valid" in llm.calls[1]["prompt"]


def test_wrong_shape_counts_as_invalid_and_eventually_raises():
    llm = MockLLMService(responses=['{"intent": "x"}', '{"intent": "x"}'])
    with pytest.raises(LLMOutputError, match="Verdict"):
        llm.generate_structured("classify", Verdict)
    assert len(llm.calls) == 2


# ---------------------------------------------------------------------
# mock LLM
# ---------------------------------------------------------------------
def test_mock_is_honest_about_not_being_a_real_model():
    out = MockLLMService().generate("hello there")
    assert "No real language model" in out


def test_mock_scripts_handlers_and_call_recording():
    llm = MockLLMService(responses=["one", "two"])
    assert [llm.generate("a"), llm.generate("b"), llm.generate("c")][:2] == ["one", "two"]
    assert [c["prompt"] for c in llm.calls] == ["a", "b", "c"]
    assert MockLLMService(handler=lambda p, s: p.upper()).generate("abc") == "ABC"


def test_mock_structured_default_and_not_configured_error():
    assert MockLLMService().generate_structured("x", AllDefaults) == AllDefaults()
    with pytest.raises(LLMNotConfiguredError):
        MockLLMService().generate_structured("x", Verdict)


def test_mock_stream_rebuilds_the_same_text():
    llm = MockLLMService(responses=["alpha beta gamma"])
    assert "".join(llm.stream("x")) == "alpha beta gamma"


# ---------------------------------------------------------------------
# Anthropic adapter (fake client)
# ---------------------------------------------------------------------
class FakeAnthropic:
    def __init__(self, reply=None, error=None, chunks=()):
        self.seen, self.reply, self.error, self.chunks = [], reply, error, chunks
        self.messages = NS(create=self._create, stream=self._stream)

    def _create(self, **params):
        self.seen.append(params)
        if self.error:
            raise self.error
        return NS(content=self.reply, usage=NS(input_tokens=11, output_tokens=7))

    def _stream(self, **params):
        self.seen.append(params)
        chunks, error = self.chunks, self.error

        class Ctx:
            def __enter__(self_inner):
                if error:
                    raise error
                return NS(text_stream=iter(chunks))

            def __exit__(self_inner, *a):
                return False
        return Ctx()


def anthropic_service(**client_kw):
    client = FakeAnthropic(**client_kw)
    return AnthropicLLMService("some-model", api_key="sk-secret-123", max_tokens=300, client=client), client


def test_anthropic_request_shape_and_text_blocks_only():
    svc, client = anthropic_service(reply=[NS(type="thinking", text="hmm"), NS(type="text", text="Hello "), NS(type="text", text="world")])
    assert svc.generate("Hi", system="Be brief", temperature=0) == "Hello world"
    assert client.seen[0] == {"model": "some-model", "max_tokens": 300, "temperature": 0, "system": "Be brief",
                              "messages": [{"role": "user", "content": "Hi"}]}


def test_anthropic_without_system_omits_it_and_per_call_max_tokens_wins():
    svc, client = anthropic_service(reply=[NS(type="text", text="ok")])
    svc.generate("Hi", max_tokens=50)
    assert "system" not in client.seen[0] and client.seen[0]["max_tokens"] == 50


def test_anthropic_errors_become_llmerror_without_leaking_secrets():
    svc, _ = anthropic_service(error=RuntimeError("401 bad key sk-secret-123 for prompt: patient data"))
    with pytest.raises(LLMError) as exc:
        svc.generate("patient data")
    assert "sk-secret-123" not in str(exc.value) and "patient data" not in str(exc.value)
    assert "RuntimeError" in str(exc.value)


class FakeAPIError(Exception):
    """Looks like the SDK's API errors: has an HTTP status and the provider's own message."""
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code, self.message = status_code, message


def test_api_errors_show_the_providers_reason_with_the_key_removed():
    svc, _ = anthropic_service(error=FakeAPIError(400, "Your credit balance is too low. key=sk-secret-123"))
    with pytest.raises(LLMError) as exc:
        svc.generate("patient data")
    msg = str(exc.value)
    assert "HTTP 400" in msg and "credit balance is too low" in msg
    assert "sk-secret-123" not in msg and "patient data" not in msg


def test_openai_api_errors_also_show_the_reason():
    with pytest.raises(LLMError, match="HTTP 404.*model not found"):
        OpenAILLMService("m", client=FakeOpenAI(error=FakeAPIError(404, "model not found"))).generate("Q")


def test_anthropic_empty_answer_is_an_error():
    svc, _ = anthropic_service(reply=[NS(type="text", text="   ")])
    with pytest.raises(LLMError, match="empty"):
        svc.generate("Hi")


def test_anthropic_streaming_and_stream_errors():
    svc, _ = anthropic_service(chunks=["Hel", "lo"])
    assert "".join(svc.stream("Hi")) == "Hello"
    bad, _ = anthropic_service(error=ConnectionError("down"))
    with pytest.raises(LLMError, match="streaming failed"):
        list(bad.stream("Hi"))


def test_anthropic_structured_output_works_through_the_adapter():
    svc, _ = anthropic_service(reply=[NS(type="text", text='```json\n{"intent": "RISK_QUERY", "confidence": 0.5}\n```')])
    assert svc.generate_structured("classify", Verdict).intent == "RISK_QUERY"


def test_requests_log_metadata_but_never_the_prompt(caplog):
    svc, _ = anthropic_service(reply=[NS(type="text", text="the secret answer")])
    with caplog.at_level(logging.INFO, logger="imedora.ai.llm"):
        svc.generate("the secret question")
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "provider=anthropic" in text and "input_tokens=11" in text
    assert "secret question" not in text and "secret answer" not in text and "sk-secret" not in text


def test_model_name_is_required_never_defaulted():
    for model in ("", "mock-model"):
        with pytest.raises(LLMNotConfiguredError, match="LLM_MODEL"):
            AnthropicLLMService(model, client=object())
        with pytest.raises(LLMNotConfiguredError, match="LLM_MODEL"):
            OpenAILLMService(model, client=object())


def test_missing_sdk_gives_an_install_hint(monkeypatch):
    monkeypatch.setitem(sys.modules, "anthropic", None)  # makes `import anthropic` raise ImportError
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(LLMNotConfiguredError, match="pip install anthropic"):
        AnthropicLLMService("m")
    with pytest.raises(LLMNotConfiguredError, match="pip install openai"):
        OpenAILLMService("m")


# ---------------------------------------------------------------------
# OpenAI adapter (fake client)
# ---------------------------------------------------------------------
class FakeOpenAI:
    def __init__(self, text="hi", error=None, chunks=()):
        self.seen, self.text, self.error, self.chunks = [], text, error, chunks
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **params):
        self.seen.append(params)
        if self.error:
            raise self.error
        if params.get("stream"):
            return iter([NS(choices=[NS(delta=NS(content=c))]) for c in self.chunks] + [NS(choices=[])])
        return NS(choices=[NS(message=NS(content=self.text))], usage=NS(prompt_tokens=3, completion_tokens=2))


def test_openai_request_shape_and_reply():
    client = FakeOpenAI(text="answer")
    svc = OpenAILLMService("some-model", client=client)
    assert svc.generate("Q", system="S", temperature=0) == "answer"
    assert client.seen[0] == {"model": "some-model", "temperature": 0,
                              "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "Q"}]}
    assert "max_tokens" not in client.seen[0]  # never sent unless asked for


def test_openai_stream_error_and_empty_handling():
    assert "".join(OpenAILLMService("m", client=FakeOpenAI(chunks=["a", "b"])).stream("Q")) == "ab"
    with pytest.raises(LLMError, match="OpenAI request failed"):
        OpenAILLMService("m", client=FakeOpenAI(error=TimeoutError("slow"))).generate("Q")
    with pytest.raises(LLMError, match="empty"):
        OpenAILLMService("m", client=FakeOpenAI(text="")).generate("Q")


# ---------------------------------------------------------------------
# factory + settings
# ---------------------------------------------------------------------
def test_default_settings_give_the_mock():
    assert isinstance(build_llm_service(AISettings(_env_file=None)), MockLLMService)


def test_factory_builds_the_configured_provider(monkeypatch):
    made = {}

    class FakeSDK:
        def __init__(self, **kw):
            made.update(kw)
            self.messages = NS()
    monkeypatch.setitem(sys.modules, "anthropic", NS(Anthropic=FakeSDK))
    svc = build_llm_service(AISettings(_env_file=None, llm_provider="anthropic", llm_model="some-model", llm_api_key="k", llm_timeout_seconds=5))
    assert isinstance(svc, AnthropicLLMService) and svc.model == "some-model"
    assert made == {"api_key": "k", "timeout": 5}


def test_factory_without_a_model_name_explains_what_to_set():
    with pytest.raises(LLMNotConfiguredError, match="LLM_MODEL"):
        build_llm_service(AISettings(_env_file=None, llm_provider="openai"))


def test_openai_compatible_services_work_through_base_url(monkeypatch):
    """Gemini and similar services use the OpenAI client with a different address."""
    made = {}

    class FakeSDK:
        def __init__(self, **kw):
            made.update(kw)
    monkeypatch.setitem(sys.modules, "openai", NS(OpenAI=FakeSDK))
    svc = build_llm_service(AISettings(
        _env_file=None, llm_provider="openai", llm_model="some-model", llm_api_key="k",
        llm_base_url="https://example.test/v1beta/openai/"))
    assert isinstance(svc, OpenAILLMService)
    assert made["base_url"] == "https://example.test/v1beta/openai/" and made["api_key"] == "k"
