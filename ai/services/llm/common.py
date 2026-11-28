"""
Shared behaviour for every LLM implementation.

A provider only has to implement `generate` and `stream`; structured (JSON)
output is built on top of `generate` here, so it behaves the same everywhere:
ask for JSON matching the schema, validate it, and if it is wrong give the
model ONE chance to correct it before raising LLMOutputError.

AI-12: a schema with `accepts_json_array = True` (a ClassVar) also takes a bare JSON array as the reply - small
local models often answer a "list of tool calls" schema with just the list. The schema's own validator says
what the array means; it is never turned into an empty result.
"""
import json
import logging
import re
from typing import Any, Dict, Type, TypeVar

from pydantic import BaseModel

from ai.services.llm.base import LLMService
from ai.services.llm.errors import LLMOutputError

logger = logging.getLogger("imedora.ai.llm")
T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json_value(text: str, allow_array: bool = False) -> Any:
    """Pull one JSON object - or, with `allow_array`, one JSON array - out of a model reply (tolerates code fences
    and text around it). Without `allow_array` the behaviour is exactly extract_json_object's."""
    allowed = (dict, list) if allow_array else (dict,)
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        # Text around the JSON: decode from the first '{' (and, for arrays, the first '['), earliest first.
        starts = sorted(p for p in (cleaned.find("{"), cleaned.find("[") if allow_array else -1) if p != -1)
        if not starts:
            raise ValueError("no JSON object found in the reply") from None
        value, error = None, None
        for start in starts:
            try:
                value, _ = json.JSONDecoder().raw_decode(cleaned[start:])
            except json.JSONDecodeError as exc:
                error = exc
                continue
            if isinstance(value, allowed):
                break
        else:
            if error is not None and not isinstance(value, allowed):
                raise error
    if not isinstance(value, allowed):
        raise ValueError(("expected a JSON object or array, got " if allow_array else "expected a JSON object, got ")
                         + type(value).__name__)
    return value


def extract_json_object(text: str) -> Dict[str, Any]:
    """Pull one JSON object out of a model reply (tolerates code fences and text around it)."""
    return extract_json_value(text)


def describe_api_error(exc: Exception, api_key: str = None) -> str:
    """What to show when a provider call fails.

    API errors (they carry an HTTP status) include the provider's own explanation, e.g. "credit balance
    too low" or "model not found", with the API key removed. Any other exception shows only its type,
    because its text could contain request data.
    """
    status, message = getattr(exc, "status_code", None), getattr(exc, "message", None)
    if status is None or not isinstance(message, str):
        return type(exc).__name__
    text = " ".join(message.split())
    if api_key:
        text = text.replace(api_key, "***")
    return f"{type(exc).__name__} (HTTP {status}): {text[:300]}"


class BaseLLMService(LLMService):
    provider_name = "base"

    def generate_structured(
        self, prompt: str, schema: Type[T], system: str = None, max_attempts: int = 2, **kwargs: Any
    ) -> T:
        instruction = (
            f"{prompt}\n\nRespond with ONE JSON object that matches this JSON Schema. "
            "Output only the JSON: no explanation and no code fences.\n\nJSON Schema:\n"
            + json.dumps(schema.model_json_schema(), indent=2)
        )
        last_error, last_text = "", ""
        # A schema may accept a bare JSON array as its whole reply (ToolPlan: a list of tool calls); the schema's
        # own validation then decides what the array means. Every other schema still requires an object.
        allow_array = getattr(schema, "accepts_json_array", False) is True
        for attempt in range(max(1, max_attempts)):
            current = instruction if attempt == 0 else (
                f"{instruction}\n\nYour previous answer was not valid ({last_error}).\n"
                f"Previous answer:\n{last_text}\n\nReturn only the corrected JSON object."
            )
            last_text = self.generate(current, system, **kwargs)
            try:
                return schema.model_validate(extract_json_value(last_text, allow_array=allow_array))
            except ValueError as exc:  # JSON errors and pydantic ValidationError are both ValueErrors
                last_error = str(exc).replace("\n", " ")[:300]
        raise LLMOutputError(
            f"The model did not return valid {schema.__name__} JSON after {max(1, max_attempts)} attempt(s): {last_error}"
        )

    @staticmethod
    def _log(provider: str, model: str, duration_s: float, usage: Any = None) -> None:
        """Metadata only - never the prompt or the answer (they may contain hospital data)."""
        logger.info(
            "llm provider=%s model=%s duration_ms=%.0f input_tokens=%s output_tokens=%s",
            provider, model, duration_s * 1000,
            getattr(usage, "input_tokens", getattr(usage, "prompt_tokens", None)),
            getattr(usage, "output_tokens", getattr(usage, "completion_tokens", None)),
        )
