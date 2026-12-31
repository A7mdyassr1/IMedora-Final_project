"""Request logging without query values, tokens or bodies.

Query strings carry user text (`q` searches, filters chosen by the AI service's callbacks, ...) and must never
reach a log. Two parts:

- RequestLogMiddleware: one line per HTTP request - a server-generated request id (also returned as
  `X-Request-ID`), method, ROUTE TEMPLATE (e.g. `/api/v1/devices/{device_id}`, never the concrete path), status
  and duration. No query string, header or body is read for logging.
- AccessLogRedactionFilter: uvicorn's own access log (`uvicorn.access`) prints the path WITH the query string;
  the filter replaces every query value with `[redacted]` (parameter names are kept when they are plain
  identifiers). Containers turn uvicorn's access log off (`--no-access-log`, backend/Dockerfile) because the
  middleware line replaces it; the filter protects every other way of running the API.
"""
import logging
import re
import time
import uuid
from typing import Optional
from urllib.parse import parse_qsl

REQUEST_ID_HEADER = "X-Request-ID"
REDACTED = "[redacted]"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,39}")

logger = logging.getLogger("app.access")


def redact_query(path_with_query: str) -> str:
    """`/api/v1/devices?q=secret&page=2` -> `/api/v1/devices?q=[redacted]&page=[redacted]`."""
    if not isinstance(path_with_query, str) or "?" not in path_with_query:
        return path_with_query
    path, query = path_with_query.split("?", 1)
    names = [k if _NAME.fullmatch(k) else "[invalid]" for k, _ in parse_qsl(query, keep_blank_values=True)]
    if not names:
        return f"{path}?{REDACTED}"
    return path + "?" + "&".join(f"{n}={REDACTED}" for n in names)


class AccessLogRedactionFilter(logging.Filter):
    """For uvicorn.access records: args = (client, method, path_with_query, http_version, status)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = args[:2] + (redact_query(args[2]),) + args[3:]
        return True


def route_template(scope: dict, api_prefix: str) -> Optional[str]:
    """The matched route's template with the API prefix (FastAPI 0.162 gives it relative to the prefix)."""
    template = getattr(scope.get("route"), "path", None)
    if not isinstance(template, str):
        return None
    path = scope.get("path") or ""
    if api_prefix and path.startswith(api_prefix + "/") and not template.startswith(api_prefix + "/"):
        return api_prefix + template
    return template


class RequestLogMiddleware:
    """Pure ASGI: one log line per HTTP request, and an X-Request-ID response header (never the client's)."""

    def __init__(self, app, api_prefix: str = ""):
        self.app = app
        self.api_prefix = api_prefix

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        started = time.perf_counter()
        status = {"code": 500}

        async def send_with_id(message):
            if message.get("type") == "http.response.start":
                status["code"] = message.get("status", 500)
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            method = scope.get("method", "?")
            logger.info("request id=%s method=%s route=%s status=%s duration_ms=%.0f", request_id,
                        method if method.isalpha() else "?", route_template(scope, self.api_prefix) or "unmatched",
                        status["code"], (time.perf_counter() - started) * 1000)
