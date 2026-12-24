"""Claude via the official `anthropic` SDK (pip install anthropic). Model name always comes from LLM_MODEL.

AI-12 Phase 2: stop_reason "max_tokens" raises LLMTruncatedError (never a normal answer), "refusal" is an LLMError, a
missing stop_reason counts as complete. Inside a request with a deadline each attempt's timeout is the time left and
the SDK retries are off (their Retry-After waits cannot be bounded); a transient failure gets at most ONE retry that
fits the time left (ai/services/llm/limits.py). max_tokens is always sent (the API requires it). Every failure is
logged with a fixed cause, never the provider's message.
"""
import logging
import time
from typing import Any, Iterator, Optional, Tuple

from ai.services.llm.common import (
    BLOCKED, TRUNCATED, BaseLLMService, classify_provider_exception, completion_status, describe_api_error, safe_reason,
)
from ai.services.llm.errors import CAUSE_EMPTY_ANSWER, CAUSE_REFUSED, LLMError, LLMNotConfiguredError, LLMTruncatedError
from ai.services.llm.limits import bounded_attempts, call_within_deadline

logger = logging.getLogger("imedora.ai.llm")
TRUNCATED_REASONS = frozenset({"max_tokens", "model_context_window_exceeded"})
BLOCKED_REASONS = frozenset({"refusal"})
SDK_MAX_RETRIES = 2   # the anthropic SDK default


class AnthropicLLMService(BaseLLMService):
    provider_name = "anthropic"

    def __init__(
        self, model: str, api_key: Optional[str] = None, max_tokens: int = 1024, timeout: float = 60.0, client: Any = None,
    ):
        if not model or model == "mock-model":
            raise LLMNotConfiguredError("Set LLM_MODEL in .env to the Anthropic model name you want to use.")
        self.model, self.max_tokens, self._api_key, self.timeout = model, max_tokens, api_key, timeout
        if client is None:
            try:
                import anthropic
            except ImportError:
                raise LLMNotConfiguredError("LLM_PROVIDER=anthropic needs `pip install anthropic`.") from None
            try:
                client = anthropic.Anthropic(api_key=api_key, timeout=timeout)  # no key given -> SDK reads ANTHROPIC_API_KEY
            except Exception as exc:  # noqa: BLE001
                raise LLMNotConfiguredError(f"Could not create the Anthropic client: {type(exc).__name__}") from None
        self._client = client

    def _params(self, prompt: str, system: Optional[str], kwargs: dict) -> dict:
        params = {"model": self.model, "max_tokens": self.max_tokens, "messages": [{"role": "user", "content": prompt}]}
        if system:
            params["system"] = system
        params.update(kwargs)  # e.g. temperature=0, max_tokens=300
        return params

    def _call_client(self, time_left: Optional[float]) -> Tuple[Any, dict]:
        if time_left is None:
            return self._client, {}
        timeout, retries = bounded_attempts(time_left, self.timeout, SDK_MAX_RETRIES)
        with_options = getattr(self._client, "with_options", None)
        if callable(with_options):
            return with_options(timeout=timeout, max_retries=retries), {}
        return self._client, {"timeout": timeout}

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        started = time.perf_counter()
        def attempt(time_left: Optional[float]) -> Any:
            client, options = self._call_client(time_left)
            return client.messages.create(**self._params(prompt, system, {**options, **kwargs}))

        try:
            response = call_within_deadline(attempt)
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001
            cause = classify_provider_exception(exc)
            self._log_failure(self.provider_name, self.model, cause, exc)
            raise LLMError(f"Anthropic request failed: {describe_api_error(exc, self._api_key)}", cause=cause) from None
        text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        usage = getattr(response, "usage", None)
        self._log(self.provider_name, self.model, time.perf_counter() - started, usage)
        reason = getattr(response, "stop_reason", None)
        status = completion_status(reason, TRUNCATED_REASONS, BLOCKED_REASONS)
        if status == TRUNCATED:
            self._log_incomplete(self.provider_name, self.model, safe_reason(reason), usage)
            raise LLMTruncatedError("The model's answer was cut off at the output token limit.", partial_text=text)
        if status == BLOCKED:
            logger.warning("llm answer refused provider=%s model=%s stop_reason=%s", self.provider_name, self.model,
                           safe_reason(reason))
            raise LLMError(f"Anthropic stopped the answer early (stop_reason={safe_reason(reason)}).", cause=CAUSE_REFUSED)
        if not text.strip():
            logger.warning("llm empty answer provider=%s model=%s", self.provider_name, self.model)
            raise LLMError("Anthropic returned an empty answer.", cause=CAUSE_EMPTY_ANSWER)
        return text

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        try:
            with self._client.messages.stream(**self._params(prompt, system, kwargs)) as events:
                for chunk in events.text_stream:
                    yield chunk
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic streaming failed: {describe_api_error(exc, self._api_key)}") from None
