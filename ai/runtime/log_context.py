"""Process log output (Deployment Preparation): one format for every logger, a request id on every line, and
exceptions logged without their messages.

    AI_LOG_FORMAT   text (default) | json - read from the process environment only.

- Every record logged while a request is handled carries that request's server-generated id (`request_id`,
  "-" outside a request), including records from the HTTP worker and agent threads: the service and the
  orchestrator run each request's work in a copy of its context (contextvars). The id is the one returned to the
  caller in X-Request-ID, and the HTTP summary line of the request maps it to the verified correlation id.
- Exceptions are logged as their type and the code locations (file, line, function) only. An exception's message
  can repeat request data (a value that failed validation, a provider's reply...), so it is never written - the
  metadata-only logging policy of the service holds for tracebacks too.
- JSON: one object per line - ts (UTC, ISO 8601), level, logger, request_id, message, and when present
  exception (as above) and startup (the startup diagnostics, ai/runtime/startup.py).

Standard library only.
"""
import json
import logging
import os
import time
import traceback
from contextvars import ContextVar
from typing import Any, Dict, Optional

from ai.runtime.errors import ConfigurationError

LOG_FORMAT_VARIABLE = "AI_LOG_FORMAT"
LOG_FORMATS = ("text", "json")
NO_REQUEST = "-"
TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"

REQUEST_ID: ContextVar[str] = ContextVar("imedora_request_id", default=NO_REQUEST)


def resolve_log_format(environ: Optional[Dict[str, str]] = None) -> str:
    """AI_LOG_FORMAT, case-insensitive; unset means text. Anything else is refused (a typo must not silently
    change what operators' log pipelines receive)."""
    raw = ((os.environ if environ is None else environ).get(LOG_FORMAT_VARIABLE) or "").strip().lower()
    if not raw:
        return "text"
    if raw not in LOG_FORMATS:
        raise ConfigurationError("INVALID_SETTINGS", f"{LOG_FORMAT_VARIABLE} must be text or json (value not shown).")
    return raw


class RequestContextFilter(logging.Filter):
    """Adds `request_id` to every record that passes the handler (set by the HTTP service per request)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = REQUEST_ID.get()
        return True


def safe_exception(exc_info: Any) -> str:
    """Type and code locations of an exception - never its message (or the messages of chained exceptions)."""
    etype, _, tb = exc_info
    frames = [f'  File "{f.filename}", line {f.lineno}, in {f.name}' for f in traceback.extract_tb(tb)]
    name = getattr(etype, "__name__", "Exception")
    return "\n".join(["Traceback (most recent call last):", *frames, f"{name} (message not logged)"])


class SafeTextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(TEXT_FORMAT)

    def formatException(self, ei: Any) -> str:  # noqa: N802 - logging API
        return safe_exception(ei)


class JsonFormatter(logging.Formatter):
    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        entry: Dict[str, Any] = {
            "ts": f"{self.formatTime(record, '%Y-%m-%dT%H:%M:%S')}.{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", NO_REQUEST),
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = safe_exception(record.exc_info)
        startup = getattr(record, "startup", None)
        if isinstance(startup, dict):
            entry["startup"] = startup
        return json.dumps(entry, ensure_ascii=False, default=str)


def build_handler(log_format: str) -> logging.Handler:
    handler = logging.StreamHandler()
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(JsonFormatter() if log_format == "json" else SafeTextFormatter())
    return handler
