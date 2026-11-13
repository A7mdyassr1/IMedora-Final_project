"""
Shared infrastructure for every AI tool.

A tool is a plain function `tool(provider, **args) -> ToolResult`. The
@tool decorator guarantees three things for all of them:

1. They always return a ToolResult - never raise to the caller. A real
   fault (e.g. the backend being down, once it exists) becomes
   `success=False` with an error message the agent can report honestly.
2. "No data" is NOT a failure. A missing device is `success=True` with
   `data["found"] == False`, so an agent can say "that device doesn't
   exist" instead of mistaking it for a crash or - worse - inventing an
   answer. This is what enforces the brief's "do not allow the LLM to
   fabricate database results".
3. Every call is logged (tool name, duration, outcome) - never the
   arguments' secrets, because tools take ids/filters, not credentials.
4. Every result carries an error_code (Phase AI-8.1): None when data came
   back, DATA_NOT_FOUND for a successful call that matched nothing, and an
   error category for failures - so a failure can never pass for an empty
   result.
"""
import functools
import json
import logging
import time
from datetime import date
from typing import Any, Callable, Dict, Iterable, Optional, Union

from pydantic import BaseModel, ValidationError

from ai.models.agent import ToolErrorCode, ToolResult

logger = logging.getLogger("imedora.ai.tools")


class ToolInputError(ValueError):
    """The arguments given to a tool are invalid (reported as INVALID_INPUT)."""


def has_data(data: Optional[Dict[str, Any]]) -> bool:
    """True when a successful tool result actually contains information."""
    if not data:
        return False
    if "found" in data:
        return bool(data["found"])
    if "count" in data:
        return data["count"] > 0
    if "statistics" in data:
        return bool(data["statistics"])
    return True


def error_code_for(exc: BaseException) -> ToolErrorCode:
    """Map an exception raised inside a tool to an error category."""
    if isinstance(exc, PermissionError):
        return ToolErrorCode.PERMISSION_DENIED
    if isinstance(exc, (ConnectionError, TimeoutError, NotImplementedError)):
        return ToolErrorCode.SERVICE_UNAVAILABLE
    if isinstance(exc, (ValidationError, json.JSONDecodeError)):  # bad data coming back, not bad input going in
        return ToolErrorCode.TOOL_EXECUTION_ERROR
    if isinstance(exc, ValueError):  # ToolInputError, bad ISO dates, bad enum-like options
        return ToolErrorCode.INVALID_INPUT
    if isinstance(exc, OSError):  # network/socket failures that aren't ConnectionError
        return ToolErrorCode.SERVICE_UNAVAILABLE
    return ToolErrorCode.TOOL_EXECUTION_ERROR


def to_date(value: Union[None, str, date]) -> Optional[date]:
    """Accept either a date or an ISO string (LLM tool-calls pass strings)."""
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _dump(obj: Any) -> Any:
    return obj.model_dump(mode="json") if isinstance(obj, BaseModel) else obj


def single(item: Optional[BaseModel], what: str = "record") -> Dict[str, Any]:
    """Shape for 'one thing or nothing'."""
    if item is None:
        return {"found": False, "item": None, "message": f"No {what} found."}
    return {"found": True, "item": _dump(item)}


def many(items: Iterable[BaseModel], what: str = "records") -> Dict[str, Any]:
    """Shape for 'a list' (possibly empty)."""
    dumped = [_dump(i) for i in items]
    return {"count": len(dumped), "items": dumped, "message": None if dumped else f"No {what} found."}


def stats(values: Dict[str, Any], **filters: Any) -> Dict[str, Any]:
    """Shape for statistics dicts - always echoes the filters that were applied."""
    return {"statistics": values, "filters_applied": {k: v for k, v in filters.items() if v is not None}}


def tool(category: str) -> Callable:
    """Decorator turning `fn(provider, ...) -> dict` into a safe, logged tool."""

    def decorator(fn: Callable[..., Dict[str, Any]]) -> Callable[..., ToolResult]:
        name = fn.__name__

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
            started = time.perf_counter()
            try:
                data = fn(*args, **kwargs)
                result = ToolResult(tool_name=name, success=True, data=data,
                                    error_code=None if has_data(data) else ToolErrorCode.DATA_NOT_FOUND)
            except Exception as exc:  # noqa: BLE001 - a tool must never raise to its caller
                result = ToolResult(tool_name=name, success=False, error=f"{type(exc).__name__}: {exc}",
                                    error_code=error_code_for(exc))
            logger.info(
                "tool=%s category=%s success=%s error_code=%s duration_ms=%.2f",
                name, category, result.success, result.error_code.value if result.error_code else None,
                (time.perf_counter() - started) * 1000,
            )
            return result

        wrapper.is_tool = True  # type: ignore[attr-defined]
        wrapper.tool_name = name  # type: ignore[attr-defined]
        wrapper.category = category  # type: ignore[attr-defined]
        return wrapper

    return decorator
