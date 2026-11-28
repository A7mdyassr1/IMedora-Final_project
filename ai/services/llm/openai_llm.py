"""OpenAI chat models via the official `openai` SDK (pip install openai). Model name always comes from LLM_MODEL.

Any service that speaks the OpenAI chat format works too (e.g. Gemini, local models): set LLM_BASE_URL.

Local servers (Ollama, llama.cpp `llama-server`, LM Studio):
- `max_tokens` bounds every answer. The factory passes LLM_MAX_TOKENS only when LLM_BASE_URL is set: the official
  API's newer models refuse `max_tokens`, local servers otherwise generate until the timeout.
- Reasoning ("thinking") models put `<think>...</think>` before the answer. It is removed: it is not the answer, it
  would reach users, and the JSON parser takes the first `{` it sees. A reply that is only an unfinished
  `<think>` block (cut off by the token limit) is an error, not an answer.

AI-12 Phase 2:
- finish_reason "length" (the answer stopped at max_tokens) raises LLMTruncatedError with the partial text - an
  incomplete answer or JSON plan is never returned as a normal answer. "content_filter" is an LLMError. A missing
  finish_reason (some servers send none) counts as complete.
"""
import re
import time
from typing import Any, Iterator, Optional

from ai.services.llm.common import BLOCKED, TRUNCATED, BaseLLMService, completion_status, describe_api_error, safe_reason
from ai.services.llm.errors import LLMError, LLMNotConfiguredError, LLMTruncatedError

TRUNCATED_REASONS = frozenset({"length"})
BLOCKED_REASONS = frozenset({"content_filter"})

_REASONING = re.compile(r"\A\s*<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def strip_reasoning(text: str) -> str:
    """Remove leading <think>...</think> blocks; an unclosed leading block leaves no answer."""
    previous = None
    while previous != text:
        previous, text = text, _REASONING.sub("", text, count=1)
    if text.lstrip().lower().startswith("<think>"):
        return ""
    return text


class OpenAILLMService(BaseLLMService):
    provider_name = "openai"

    def __init__(
        self, model: str, api_key: Optional[str] = None, timeout: float = 60.0, client: Any = None,
        base_url: Optional[str] = None, max_tokens: Optional[int] = None,
    ):
        if not model or model == "mock-model":
            raise LLMNotConfiguredError("Set LLM_MODEL in .env to the OpenAI model name you want to use.")
        self.model, self._api_key = model, api_key
        self.base_url = base_url  # None = the OpenAI API; used to tell local servers from remote ones (no secret)
        if max_tokens is not None and max_tokens < 1:
            raise LLMNotConfiguredError("LLM_MAX_TOKENS must be at least 1.")
        self.max_tokens = max_tokens
        if client is None:
            try:
                import openai
            except ImportError:
                raise LLMNotConfiguredError("LLM_PROVIDER=openai needs `pip install openai`.") from None
            try:
                client = openai.OpenAI(api_key=api_key, timeout=timeout, base_url=base_url)  # no key given -> SDK reads OPENAI_API_KEY
            except Exception as exc:  # noqa: BLE001
                raise LLMNotConfiguredError(f"Could not create the OpenAI client: {type(exc).__name__}") from None
        self._client = client

    def _params(self, prompt: str, system: Optional[str], kwargs: dict) -> dict:
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
        params = {"model": self.model, "messages": messages}
        if self.max_tokens is not None:
            params["max_tokens"] = self.max_tokens
        return {**params, **kwargs}  # a caller's own limit wins

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        started = time.perf_counter()
        try:
            response = self._client.chat.completions.create(**self._params(prompt, system, kwargs))
            choice = response.choices[0]
            text = strip_reasoning(choice.message.content or "")
            reason = getattr(choice, "finish_reason", None)
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"OpenAI request failed: {describe_api_error(exc, self._api_key)}") from None
        usage = getattr(response, "usage", None)
        self._log(self.provider_name, self.model, time.perf_counter() - started, usage)
        status = completion_status(reason, TRUNCATED_REASONS, BLOCKED_REASONS)
        if status == TRUNCATED:
            self._log_incomplete(self.provider_name, self.model, safe_reason(reason), usage)
            raise LLMTruncatedError("The model's answer was cut off at the output token limit.", partial_text=text)
        if status == BLOCKED:
            raise LLMError(f"OpenAI stopped the answer early (finish_reason={safe_reason(reason)}).")
        if not text.strip():
            raise LLMError("OpenAI returned an empty answer.")
        return text

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        try:
            for chunk in self._client.chat.completions.create(**self._params(prompt, system, kwargs), stream=True):
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"OpenAI streaming failed: {describe_api_error(exc, self._api_key)}") from None
