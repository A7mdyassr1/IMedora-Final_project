"""Claude via the official `anthropic` SDK (pip install anthropic). Model name always comes from LLM_MODEL."""
import time
from typing import Any, Iterator, Optional

from ai.services.llm.common import BaseLLMService, describe_api_error
from ai.services.llm.errors import LLMError, LLMNotConfiguredError


class AnthropicLLMService(BaseLLMService):
    provider_name = "anthropic"

    def __init__(
        self, model: str, api_key: Optional[str] = None, max_tokens: int = 1024, timeout: float = 60.0, client: Any = None,
    ):
        if not model or model == "mock-model":
            raise LLMNotConfiguredError("Set LLM_MODEL in .env to the Anthropic model name you want to use.")
        self.model, self.max_tokens, self._api_key = model, max_tokens, api_key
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

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        started = time.perf_counter()
        try:
            response = self._client.messages.create(**self._params(prompt, system, kwargs))
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic request failed: {describe_api_error(exc, self._api_key)}") from None
        text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        self._log(self.provider_name, self.model, time.perf_counter() - started, getattr(response, "usage", None))
        if not text.strip():
            raise LLMError("Anthropic returned an empty answer.")
        return text

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        try:
            with self._client.messages.stream(**self._params(prompt, system, kwargs)) as events:
                for chunk in events.text_stream:
                    yield chunk
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Anthropic streaming failed: {describe_api_error(exc, self._api_key)}") from None
