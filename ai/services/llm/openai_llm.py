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
- Inside a request with a deadline (ai/services/llm/limits.py) each attempt's timeout is the time left and the SDK's
  own retries are off (their Retry-After waits cannot be bounded); a transient failure gets at most ONE retry, only
  if it fits the time left (call_within_deadline). Outside a deadline, the SDK defaults apply.
- Answer length: `max_tokens` for OpenAI-compatible servers (LLM_BASE_URL set); for the hosted OpenAI API the same
  limit is sent as `max_completion_tokens` (its current models refuse `max_tokens`). Checked against this SDK's
  create() signature; whether a given hosted model accepts it was NOT verified (no hosted calls are made here).
- Every failure is logged with a fixed cause (common.classify_provider_exception) - never the provider's message.
"""
import logging
import re
import time
from typing import Any, Iterator, Optional, Tuple

from ai.services.llm.common import (
    BLOCKED, TRUNCATED, BaseLLMService, classify_provider_exception, completion_status, describe_api_error, safe_reason,
)
from ai.services.llm.errors import CAUSE_EMPTY_ANSWER, CAUSE_REFUSED, LLMError, LLMNotConfiguredError, LLMTruncatedError
from ai.services.llm.limits import bounded_attempts, call_within_deadline

logger = logging.getLogger("imedora.ai.llm")
TRUNCATED_REASONS = frozenset({"length"})
BLOCKED_REASONS = frozenset({"content_filter"})
SDK_MAX_RETRIES = 2   # the openai SDK default
TOKEN_LIMIT_FIELDS = ("max_tokens", "max_completion_tokens")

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
        base_url: Optional[str] = None, max_tokens: Optional[int] = None, token_limit_field: str = "max_tokens",
        temperature: Optional[float] = None,
    ):
        if not model or model == "mock-model":
            raise LLMNotConfiguredError("Set LLM_MODEL in .env to the OpenAI model name you want to use.")
        self.model, self._api_key, self.timeout = model, api_key, timeout
        self.base_url = base_url  # None = the OpenAI API; used to tell local servers from remote ones (no secret)
        if max_tokens is not None and max_tokens < 1:
            raise LLMNotConfiguredError("LLM_MAX_TOKENS must be at least 1.")
        self.max_tokens, self.temperature = max_tokens, temperature
        if token_limit_field not in TOKEN_LIMIT_FIELDS:
            raise LLMNotConfiguredError("token_limit_field must be max_tokens or max_completion_tokens.")
        self.token_limit_field = token_limit_field  # max_tokens (local servers) / max_completion_tokens (hosted API)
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
        if self.max_tokens is not None and not any(f in kwargs for f in TOKEN_LIMIT_FIELDS):
            params[self.token_limit_field] = self.max_tokens
        if self.temperature is not None:
            params["temperature"] = self.temperature
        return {**params, **kwargs}  # a caller's own limit wins (and then ours is not sent at all)

    def _call_client(self, time_left: Optional[float]) -> Tuple[Any, dict]:
        """The client (and extra request options) for ONE attempt: bounded by the time left when there is a deadline."""
        if time_left is None:
            return self._client, {}
        timeout, retries = bounded_attempts(time_left, self.timeout, SDK_MAX_RETRIES)
        with_options = getattr(self._client, "with_options", None)
        if callable(with_options):
            return with_options(timeout=timeout, max_retries=retries), {}
        return self._client, {"timeout": timeout}  # a client without with_options still gets the per-call timeout

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        started = time.perf_counter()
        def attempt(time_left: Optional[float]) -> Any:
            client, options = self._call_client(time_left)
            return client.chat.completions.create(**self._params(prompt, system, {**options, **kwargs}))

        try:
            response = call_within_deadline(attempt)
            choice = response.choices[0]
            text = strip_reasoning(choice.message.content or "")
            reason = getattr(choice, "finish_reason", None)
        except LLMError:
            raise  # e.g. the request was cancelled while waiting to retry: its own cause
        except Exception as exc:  # noqa: BLE001
            cause = classify_provider_exception(exc)
            self._log_failure(self.provider_name, self.model, cause, exc)
            raise LLMError(f"OpenAI request failed: {describe_api_error(exc, self._api_key)}", cause=cause) from None
        usage = getattr(response, "usage", None)
        self._log(self.provider_name, self.model, time.perf_counter() - started, usage)
        status = completion_status(reason, TRUNCATED_REASONS, BLOCKED_REASONS)
        if status == TRUNCATED:
            self._log_incomplete(self.provider_name, self.model, safe_reason(reason), usage)
            raise LLMTruncatedError("The model's answer was cut off at the output token limit.", partial_text=text)
        if status == BLOCKED:
            logger.warning("llm answer refused provider=%s model=%s finish_reason=%s", self.provider_name, self.model,
                           safe_reason(reason))
            raise LLMError(f"OpenAI stopped the answer early (finish_reason={safe_reason(reason)}).", cause=CAUSE_REFUSED)
        if not text.strip():
            logger.warning("llm empty answer provider=%s model=%s", self.provider_name, self.model)
            raise LLMError("OpenAI returned an empty answer.", cause=CAUSE_EMPTY_ANSWER)
        return text

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        try:
            for chunk in self._client.chat.completions.create(**self._params(prompt, system, kwargs), stream=True):
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"OpenAI streaming failed: {describe_api_error(exc, self._api_key)}") from None
