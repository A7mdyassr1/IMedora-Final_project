"""`python -m ai.service`: run the HTTP service with uvicorn (Phase AI-11.2).

One worker on purpose: the replay cache is process-local (ai/runtime/trust.py). No Server header,
no proxy-header trust, bounded graceful shutdown, bounded connections (AI_HTTP_MAX_CONNECTIONS), and a
deadline for request headers (AI_HTTP_HEADER_TIMEOUT_SECONDS, ai/service/protocol.py). Host/port from AI_HTTP_HOST / AI_HTTP_PORT.
"""
import logging
import sys

import uvicorn

from ai.runtime.errors import RuntimeConfigurationError
from ai.runtime.log_context import build_handler, resolve_log_format
from ai.service.protocol import protocol_with_header_timeout
from ai.service.settings import load_service_settings

logger = logging.getLogger("imedora.ai.http")


def configure_logging() -> None:
    """One handler on the root logger for everything, uvicorn's own loggers included (log_config=None below):
    AI_LOG_FORMAT text|json, a request id on every line, exceptions without their messages
    (ai/runtime/log_context.py). The IMedora loggers (imedora.ai.runtime / .http / .security / .llm) carry metadata
    only (see their modules) and are emitted at INFO."""
    logging.basicConfig(level=logging.WARNING, handlers=[build_handler(resolve_log_format())])
    logging.getLogger("imedora").setLevel(logging.INFO)
    # Decision 7: httpx would log each backend callback's full URL (query values included) at INFO.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def main() -> None:
    try:
        configure_logging()
        settings = load_service_settings()
    except RuntimeConfigurationError as exc:  # its messages name settings, never values
        print(f"imedora-ai: configuration refused code={exc.code}: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if settings.shutdown_grace_seconds < settings.request_timeout_seconds:
        logger.warning("http shutdown_grace_seconds=%s is shorter than request_timeout_seconds=%.0f: a request still "
                       "running at shutdown can be cut off", settings.shutdown_grace_seconds,
                       settings.request_timeout_seconds)
    uvicorn.run("ai.service.app:app", host=settings.host, port=settings.port, workers=1, proxy_headers=False,
                server_header=False, date_header=False, timeout_graceful_shutdown=settings.shutdown_grace_seconds,
                access_log=False, log_level="info", log_config=None,
                # Connection-level bounds (AI-11.2 remediation): uvicorn answers 503 beyond limit_concurrency;
                # per connection it buffers at most its flow-control high-water mark before the app reads.
                limit_concurrency=settings.max_connections, backlog=128, timeout_keep_alive=5,
                # M-2 / H-1: bound every wait on the peer - request input, unread output, close (protocol.py).
                http=protocol_with_header_timeout(settings.header_timeout_seconds),
                # No WebSocket route exists; an upgrade would hand the socket to a protocol without those bounds.
                ws="none")


if __name__ == "__main__":
    main()
