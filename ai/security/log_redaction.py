"""Query strings never reach a log line, whatever the entry point and log level.

httpx logs every request at INFO as `HTTP Request: GET <full URL> "HTTP/1.1 200 OK"`. For the Decision 7 backend
callbacks the URL's query carries search text and filters (`?q=...`). `ai.service.__main__` lowers httpx to WARNING,
but any other way of running the code (tests, another runner, a debugging session at DEBUG) would log them. This
filter, installed on the `httpx` logger when the backend data provider or the HTTP service is imported, removes the
query from URL arguments and from preformatted messages. Method, scheme, host, path and status stay.
"""
import logging
import re
from typing import Any

_URL_WITH_QUERY = re.compile(r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s?\"'#]*)\?[^\s\"'#]*")
REDACTED = "?[query removed]"
LOGGERS = ("httpx",)


def redact_query(value: Any) -> Any:
    query = getattr(value, "query", None)
    copy_with = getattr(value, "copy_with", None)
    if callable(copy_with) and isinstance(query, (bytes, str)):   # httpx.URL
        return copy_with(query=None) if query else value
    if isinstance(value, str) and "?" in value:
        return _URL_WITH_QUERY.sub(lambda m: m.group(1) + REDACTED, value)
    return value


class QueryStringRedactor(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_query(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: redact_query(v) for k, v in record.args.items()}
        if isinstance(record.msg, str):
            record.msg = redact_query(record.msg)
        return True


def install_log_redaction() -> None:
    """Idempotent: one redactor per logger."""
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, QueryStringRedactor) for f in logger.filters):
            logger.addFilter(QueryStringRedactor())
