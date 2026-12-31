"""
Deterministic stand-in for a real model (default provider).

Offline and free. It does NOT understand anything: by default it just says
that no real model is configured. Tests (and later the agents' tests) can
script it:

    MockLLMService(responses=["first reply", "second reply"])   # consumed in order
    MockLLMService(handler=lambda prompt, system: "...")        # computed from the prompt

Every call is recorded in `.calls`.
"""
from typing import Any, Callable, Dict, Iterator, List, Optional, Type

from pydantic import BaseModel, ValidationError

from ai.services.llm.common import BaseLLMService, T
from ai.services.llm.errors import LLMNotConfiguredError


class MockLLMService(BaseLLMService):
    provider_name = "mock"

    def __new__(cls, *args: Any, **kwargs: Any):
        from ai.runtime.guard import refuse_mock_construction
        refuse_mock_construction("llm", cls)  # AI-11.1: no mock exists when AI_ENVIRONMENT=production
        return super().__new__(cls)

    def __init__(self, responses: Optional[List[str]] = None, handler: Optional[Callable[[str, Optional[str]], str]] = None):
        self._responses = list(responses or [])
        self._handler = handler
        self.calls: List[Dict[str, Any]] = []

    @property
    def scripted(self) -> bool:
        return bool(self._responses) or self._handler is not None

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        self.calls.append({"prompt": prompt, "system": system, "kwargs": kwargs})
        if self._responses:
            return self._responses.pop(0)
        if self._handler:
            return self._handler(prompt, system)
        return f"[mock-llm] No real language model is configured. ({len(prompt)} characters received.)"

    def generate_structured(self, prompt: str, schema: Type[T], system: Optional[str] = None, **kwargs: Any) -> T:
        if not self.scripted:
            try:
                return schema()  # works only when every field has a default
            except ValidationError:
                raise LLMNotConfiguredError(
                    f"The mock LLM cannot produce {schema.__name__}: script a response, or configure a real provider."
                ) from None
        return super().generate_structured(prompt, schema, system, **kwargs)

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        words = self.generate(prompt, system, **kwargs).split(" ")
        for i, word in enumerate(words):
            yield word if i == len(words) - 1 else word + " "
