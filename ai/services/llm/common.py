"""
Shared behaviour for every LLM implementation.

A provider only has to implement `generate` and `stream`; structured (JSON)
output is built on top of `generate` here, so it behaves the same everywhere:
ask for JSON matching the schema, validate it, and if it is wrong give the
model ONE chance to correct it before raising LLMOutputError.

AI-12: a schema with `accepts_json_array = True` (a ClassVar) also takes a bare JSON array as the reply - small
local models often answer a "list of tool calls" schema with just the list. The schema's own validator says
what the array means; it is never turned into an empty result.

AI-12 Phase 2: a reply the provider reports as cut off at the output limit (LLMTruncatedError) is never parsed; it
uses the one existing retry, with a request for a shorter complete object. `completion_status` maps each provider's
own finish-reason vocabulary to complete / truncated / blocked.
"""
import json
import logging
import re
from typing import Any, Dict, Type, TypeVar

from pydantic import BaseModel, ValidationError

from ai.services.llm.base import LLMService
from ai.services.llm.budget import PromptBudgetExceeded
from ai.services.llm.health import PROVIDER_HEALTH
from ai.services.llm.errors import (
    CAUSE_AUTH_OR_CONFIG, CAUSE_BAD_REQUEST, CAUSE_MODEL_NOT_FOUND, CAUSE_RATE_LIMITED, CAUSE_SERVER_ERROR,
    CAUSE_TIMEOUT, CAUSE_UNKNOWN, CAUSE_UNREACHABLE, LLMOutputError, LLMTruncatedError,
)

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


def classify_provider_exception(exc: BaseException) -> str:
    """A fixed failure cause (ai/services/llm/errors.py) for an exception raised by a provider SDK call. Uses only the
    exception type and HTTP status - never its message - so the result is always safe to log."""
    name = type(exc).__name__
    if "Timeout" in name:
        return CAUSE_TIMEOUT
    if "Connection" in name or isinstance(exc, ConnectionError):
        return CAUSE_UNREACHABLE
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int) or isinstance(status, bool):
        return CAUSE_UNKNOWN
    if status == 404:
        return CAUSE_MODEL_NOT_FOUND
    if status in (401, 403):
        return CAUSE_AUTH_OR_CONFIG
    if status == 429:
        return CAUSE_RATE_LIMITED
    if status == 408:
        return CAUSE_TIMEOUT
    if status in (400, 413, 422):
        return CAUSE_BAD_REQUEST
    if status >= 500:
        return CAUSE_SERVER_ERROR
    return CAUSE_UNKNOWN


_SAFE_VALUE_ERRORS = ("no JSON object found", "expected a JSON object", "the reply was cut off",
                      "the retry did not fit")


def safe_output_error(exc: BaseException) -> str:
    """Why a structured answer was rejected, WITHOUT the answer's content: pydantic's own message repeats the input
    (`input_value=...`), which is model output and may repeat hospital data from the prompt. Field paths and error
    types only."""
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e.get('loc', ())) or '(root)'}: {e.get('type')}"
                 for e in exc.errors(include_input=False, include_url=False)[:5]]
        return f"{exc.error_count()} validation error(s): " + "; ".join(parts)
    if isinstance(exc, json.JSONDecodeError):
        return f"invalid JSON ({exc.msg} at position {exc.pos})"
    text = str(exc)
    return text[:120] if text.startswith(_SAFE_VALUE_ERRORS) else type(exc).__name__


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


# AI-12 Phase 2 - how a provider says why an answer ended. Each provider passes its OWN vocabulary; a value nobody
# listed is treated as complete (providers and local servers differ, and most send nothing) and logged.
COMPLETE, TRUNCATED, BLOCKED = "complete", "truncated", "blocked"
KNOWN_COMPLETE_REASONS = frozenset({"stop", "end_turn", "stop_sequence", "eos", "tool_calls", "function_call",
                                    "tool_use"})
_SAFE_REASON = re.compile(r"[a-z_]{1,40}")
RETRY_ECHO_CHARS = 1200   # how much of an invalid structured answer is shown back to the model in the retry


def safe_reason(reason: Any) -> str:
    text = str(reason).strip().lower() if reason is not None else "none"
    return text if _SAFE_REASON.fullmatch(text) else "unrecognised"


def completion_status(reason: Any, truncated: frozenset, blocked: frozenset = frozenset()) -> str:
    """COMPLETE / TRUNCATED / BLOCKED for a provider's finish reason. Missing metadata (None) counts as complete."""
    if reason is None:
        return COMPLETE
    value = safe_reason(reason)
    if value in truncated:
        return TRUNCATED
    if value in blocked:
        return BLOCKED
    if value not in KNOWN_COMPLETE_REASONS:
        logger.info("llm unrecognised finish reason=%s treated as complete", value)
    return COMPLETE


def structured_instruction(prompt: str, schema: Type[BaseModel]) -> str:
    """The exact first-attempt prompt generate_structured sends (callers measure it against the context budget)."""
    return (f"{prompt}\n\nRespond with ONE JSON object that matches this JSON Schema. "
            "Output only the JSON: no explanation and no code fences.\n\nJSON Schema:\n"
            + json.dumps(schema.model_json_schema(), indent=2))


class BaseLLMService(LLMService):
    provider_name = "base"

    def generate_structured(
        self, prompt: str, schema: Type[T], system: str = None, max_attempts: int = 2, **kwargs: Any
    ) -> T:
        instruction = structured_instruction(prompt, schema)
        last_error, last_text, cut_off = "", "", False
        safe_error = ""  # the same reason without any of the model's output: what the raised error may carry
        # A schema may accept a bare JSON array as its whole reply (ToolPlan: a list of tool calls); the schema's
        # own validation then decides what the array means. Every other schema still requires an object.
        allow_array = getattr(schema, "accepts_json_array", False) is True
        for attempt in range(max(1, max_attempts)):
            if attempt == 0:
                current = instruction
            elif cut_off:  # AI-12 Phase 2: never parse a cut-off reply; ask once for a shorter complete one
                current = (f"{instruction}\n\nYour previous answer was cut off by the length limit before it was "
                           "complete. Return a shorter, complete JSON object.")
            else:
                current = (f"{instruction}\n\nYour previous answer was not valid ({last_error}).\n"
                           f"Previous answer:\n{last_text[:RETRY_ECHO_CHARS]}\n\nReturn only the corrected JSON object.")
            try:
                last_text = self.generate(current, system, **kwargs)
            except PromptBudgetExceeded:
                if attempt == 0:
                    raise
                # A retry that would not fit the context window is not sent (the guard refused it): this ends like
                # any other invalid structured answer, so the caller stops gracefully instead of failing.
                last_error = safe_error = "the retry did not fit the model's context window"
                break
            except LLMTruncatedError:
                # An incomplete JSON reply is never parsed: a cut-off array/object could otherwise still decode
                # (e.g. its first complete element) and pass as a smaller plan.
                last_error, last_text, cut_off = "the reply was cut off by the output length limit", "", True
                safe_error = last_error
                continue
            cut_off = False
            try:
                return schema.model_validate(extract_json_value(last_text, allow_array=allow_array))
            except ValueError as exc:  # JSON errors and pydantic ValidationError are both ValueErrors
                last_error = str(exc).replace("\n", " ")[:300]  # shown to the MODEL in the retry prompt only
                safe_error = safe_output_error(exc)
        raise LLMOutputError(
            f"The model did not return valid {schema.__name__} JSON after {max(1, max_attempts)} attempt(s): {safe_error}"
        )

    def close(self) -> None:
        """Release the SDK client's connections (process shutdown). Safe to call twice; a client without close()
        (a test fake) is left alone."""
        close = getattr(getattr(self, "_client", None), "close", None)
        if callable(close):
            close()

    @staticmethod
    def _log_failure(provider: str, model: str, cause: str, exc: BaseException) -> None:
        """Metadata only: provider, model, the fixed cause, the HTTP status and the exception type - never the
        provider's message (it can echo request content), the prompt, the answer or a key."""
        PROVIDER_HEALTH.record_failure(provider, cause)
        status = getattr(exc, "status_code", None)
        logger.warning("llm call failed provider=%s model=%s cause=%s http_status=%s error=%s", provider, model, cause,
                       status if isinstance(status, int) else "-", type(exc).__name__)

    @staticmethod
    def _log_incomplete(provider: str, model: str, reason: str, usage: Any = None) -> None:
        """Metadata only: an answer stopped before it was complete."""
        logger.warning("llm answer incomplete provider=%s model=%s finish_reason=%s output_tokens=%s", provider, model,
                       reason, getattr(usage, "output_tokens", getattr(usage, "completion_tokens", None)))

    @staticmethod
    def _log(provider: str, model: str, duration_s: float, usage: Any = None) -> None:
        """Metadata only - never the prompt or the answer (they may contain hospital data). Also records that the
        provider answered (ai/services/llm/health.py: passive availability, GET /health/provider)."""
        PROVIDER_HEALTH.record_success(provider)
        logger.info(
            "llm provider=%s model=%s duration_ms=%.0f input_tokens=%s output_tokens=%s",
            provider, model, duration_s * 1000,
            getattr(usage, "input_tokens", getattr(usage, "prompt_tokens", None)),
            getattr(usage, "output_tokens", getattr(usage, "completion_tokens", None)),
        )
