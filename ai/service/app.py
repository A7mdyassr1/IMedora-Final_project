"""FastAPI application: the backend -> AI HTTP entry point (Phase AI-11.2).

    POST /internal/v1/chat   header  X-IMedora-Context: <AI-9 v1 signed context token>
                             header  X-IMedora-Data-Token: <read-only data token> (optional, Decision 7)
                             body    {"question": ..., "device_id"?: ..., "history"?: [...], "agent"?: ...}
                             reply   OrchestrationResult.public_dict()  (unchanged AI-9 contract)
    GET  /health/live        {"status": "alive"} - the process answers
    GET  /health/ready       {"status": "ready"} / 503 {"status": "not_ready"} - startup guard passed,
                             verifier configured, replay storage has room, not shutting down
    GET  /health/provider    always 200: the model provider's availability as OBSERVED from recent calls
                             (ai/services/llm/health.py) - never a model call, never part of readiness

Order of a chat request - nothing reaches agents, tools or data before step 4 succeeds:
  0. readiness; exactly one context header; admission: the token is fully verified from the header
     (401 otherwise); then a concurrency slot (503 when none is free) BEFORE any body byte is read; then
     the token is claimed - consumed - so a request holding a slot has always used its token up,
  1. Content-Type, 2. body size (Content-Length and the bytes actually read) within a read deadline (408),
  3. JSON parsing, 4. AIRequestHandler.handle(payload, token): AI-9 verification under current/previous
     keys, redeeming the claim exactly once (ai/runtime/trust.py), then payload checks (scope fields such as
     hospital_id/organization_id are rejected), then the orchestrator with the TRUSTED scope only.

Startup (lifespan) runs the AI-11.1 guarded startup: production refuses mocks, an injected verifier,
missing keys... and the process does not start. Errors never include tracebacks, settings, tokens or
request content; /docs and /openapi.json are disabled.
"""
import asyncio
import contextvars
import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Optional
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from ai.agents.orchestrator import OrchestrationResult
from ai.models.agent import ExecutionStatus
from ai.runtime.log_context import REQUEST_ID
from ai.runtime.trust import ReplayCapacityExceeded
from ai.security.audit import log_security_event
from ai.security.errors import AuthorizationError
from ai.security.log_redaction import install_log_redaction
from ai.service.settings import ServiceSettings, load_service_settings

if TYPE_CHECKING:
    from ai.runtime.startup import StartupResult

CONTEXT_HEADER = "X-IMedora-Context"
DATA_TOKEN_HEADER = "X-IMedora-Data-Token"   # Decision 7: the backend's read-only data token for this request
MAX_DATA_TOKEN_LENGTH = 4096
CORRELATION_HEADER = "X-Correlation-ID"
REQUEST_ID_HEADER = "X-Request-ID"
CHAT_PATH = "/internal/v1/chat"

logger = logging.getLogger("imedora.ai.http")
install_log_redaction()  # no query string in any httpx log line, whatever the entry point

_AUTH_CODES = {"AUTH_CONTEXT_MISSING", "AUTH_CONTEXT_INVALID", "AUTH_CONTEXT_EXPIRED"}
_STATUS_HTTP = {
    ExecutionStatus.SUCCESS: 200, ExecutionStatus.NOT_FOUND: 200, ExecutionStatus.DATA_CONFLICT: 200,
    ExecutionStatus.INVALID_INPUT: 400, ExecutionStatus.TOOL_ERROR: 502, ExecutionStatus.SERVICE_UNAVAILABLE: 503,
}
_HTTP_ERROR_MESSAGES = {
    "SERVICE_NOT_READY": "The assistant service is not ready.",
    "UNSUPPORTED_MEDIA_TYPE": "The request must be JSON (Content-Type: application/json).",
    "PAYLOAD_TOO_LARGE": "The request is too large.",
    "REQUEST_BODY_TIMEOUT": "The request body was not received in time.",
    "CLIENT_DISCONNECTED": "The request body was incomplete.",
    "INVALID_JSON": "The request body is not valid JSON.",
    "INVALID_CONTEXT_HEADER": "Exactly one sign-in context header is required.",
    "INVALID_DATA_TOKEN_HEADER": "At most one data access header, of a valid form, is accepted.",
    "SERVICE_BUSY": "The assistant is busy. Please retry shortly.",
    "REQUEST_TIMEOUT": "The assistant took too long to answer.",
    "INTERNAL_ERROR": "The request could not be processed.",
    "NOT_FOUND": "Not found.",
    "METHOD_NOT_ALLOWED": "Method not allowed.",
}


def _log_route(request: Request) -> str:
    """What the access log records as the request target - never the percent-DECODED path (it is client text:
    `%20status=200` would forge a field). A matched route logs its template; anything else logs the raw
    (still-encoded) path, re-quoted so that spaces, '=', quotes and control characters cannot appear, and capped."""
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if isinstance(template, str):
        return template
    raw = request.scope.get("raw_path") or b""
    return "unmatched:" + quote(raw.decode("latin-1"), safe="/%-._~")[:200]


def http_status_for(result: OrchestrationResult) -> int:
    if result.status is ExecutionStatus.DENIED:
        return 401 if result.error_code in _AUTH_CODES else 403
    return _STATUS_HTTP.get(result.status, 500)


def _error(http_status: int, code: str, status: ExecutionStatus, headers: Optional[dict] = None) -> JSONResponse:
    body = OrchestrationResult(status=status, error_code=code, error_message=_HTTP_ERROR_MESSAGES[code]).public_dict()
    return JSONResponse(body, status_code=http_status, headers=headers)


class _Service:
    """Per-app runtime state (no module-level globals)."""

    def __init__(self, settings: ServiceSettings):
        self.settings = settings
        self.runtime: Optional["StartupResult"] = None  # set once started
        self.ready = False
        self.slots = threading.BoundedSemaphore(settings.max_concurrent_requests)
        self.executor = ThreadPoolExecutor(max_workers=settings.max_concurrent_requests,
                                           thread_name_prefix="imedora-http")


def create_app(verifier: Any = None, settings: Optional[ServiceSettings] = None) -> FastAPI:
    """`verifier` is for development/test only; in production the guarded startup refuses it."""
    service_settings = settings or load_service_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from ai.runtime.startup import start_ai_runtime
        service = _Service(service_settings)
        app.state.service = service
        # Fail fast: any configuration/guard error propagates and the server does not start.
        service.runtime = await asyncio.get_running_loop().run_in_executor(
            None, lambda: start_ai_runtime(verifier, timeout_seconds=service_settings.agent_timeout_seconds,
                                           # one agent worker per admitted request (AI-11.2 audit F-04)
                                           agent_workers=service_settings.max_concurrent_requests))
        service.ready = True
        logger.info("http service ready max_concurrent=%s max_body_bytes=%s",
                    service_settings.max_concurrent_requests, service_settings.max_body_bytes)
        try:
            yield
        finally:
            # uvicorn runs this after its graceful shutdown: it has stopped accepting connections and waited (up to
            # AI_HTTP_SHUTDOWN_GRACE_SECONDS) for the requests in flight. Whatever still runs is cancelled now.
            from ai.runtime.startup import close_runtime
            service.ready = False
            service.executor.shutdown(wait=False, cancel_futures=True)
            close_runtime(service.runtime)
            logger.info("http service stopped")

    app = FastAPI(title="IMedora AI", docs_url=None, redoc_url=None, openapi_url=None, debug=False,
                  lifespan=lifespan)

    @app.middleware("http")
    async def request_envelope(request: Request, call_next):
        request_id = uuid.uuid4().hex  # server-generated; client-supplied ids are never echoed
        request.state.request_id = request_id
        started = time.perf_counter()
        bound = REQUEST_ID.set(request_id)  # every log line of this request carries it (ai/runtime/log_context.py)
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - last line of defence: no traceback leaves the process
            logger.error("http unhandled request_id=%s error=%s", request_id, type(exc).__name__)
            response = _error(500, "INTERNAL_ERROR", ExecutionStatus.SERVICE_UNAVAILABLE)
        finally:
            REQUEST_ID.reset(bound)
        response.headers[REQUEST_ID_HEADER] = request_id
        logger.info("http request_id=%s method=%s route=%s status=%s duration_ms=%.0f correlation_id=%s",
                    request_id, request.method, _log_route(request), response.status_code,
                    (time.perf_counter() - started) * 1000, response.headers.get(CORRELATION_HEADER, "-"))
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_errors(request: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "INTERNAL_ERROR")
        return _error(exc.status_code if code != "INTERNAL_ERROR" else 500, code, ExecutionStatus.INVALID_INPUT)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logger.error("http error request_id=%s error=%s", getattr(request.state, "request_id", "-"), type(exc).__name__)
        return _error(500, "INTERNAL_ERROR", ExecutionStatus.SERVICE_UNAVAILABLE)

    @app.get("/health/live")
    async def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready(request: Request):
        service: Optional[_Service] = getattr(request.app.state, "service", None)
        ok = bool(service and service.ready and service.runtime is not None
                  and (service.runtime.replay_cache is None or service.runtime.replay_cache.has_capacity()))
        return JSONResponse({"status": "ready" if ok else "not_ready"}, status_code=200 if ok else 503)

    @app.get("/health/provider")
    async def provider_health():
        from ai.services.llm.health import PROVIDER_HEALTH
        return PROVIDER_HEALTH.snapshot()

    @app.post(CHAT_PATH)
    async def chat(request: Request):
        service: Optional[_Service] = getattr(request.app.state, "service", None)
        if not (service and service.ready and service.runtime is not None):
            return _error(503, "SERVICE_NOT_READY", ExecutionStatus.SERVICE_UNAVAILABLE)

        tokens = request.headers.getlist(CONTEXT_HEADER)
        if len(tokens) > 1:
            return _error(400, "INVALID_CONTEXT_HEADER", ExecutionStatus.INVALID_INPUT)
        token = tokens[0] if tokens else None

        # M-2: authenticate from the HEADER before a concurrency slot is spent or a body byte is read. admit() runs
        # every check verify() runs (canonical form, AI-9 signature/issuer/audience/expiry, not already used).
        # An unauthenticated peer therefore can never hold a slot or make the service buffer a body.
        verifier = getattr(service.runtime, "verifier", None)
        if verifier is None or not all(hasattr(verifier, m) for m in ("admit", "claim", "discard")):
            return _error(503, "SERVICE_NOT_READY", ExecutionStatus.SERVICE_UNAVAILABLE)
        try:
            admission = verifier.admit(token)
        except AuthorizationError as exc:
            return _denied(exc, "admission")

        # Decision 7: the optional read-only data token, read only after the context is authenticated. It is
        # passed to the handler (which binds it to the verified correlation id) and never logged or echoed.
        data_tokens = request.headers.getlist(DATA_TOKEN_HEADER)
        if len(data_tokens) > 1 or (data_tokens and not 0 < len(data_tokens[0]) <= MAX_DATA_TOKEN_LENGTH):
            return _error(400, "INVALID_DATA_TOKEN_HEADER", ExecutionStatus.INVALID_INPUT)
        data_token = data_tokens[0] if data_tokens else None

        # The concurrency slot is taken BEFORE any body byte is read or parsed: at most
        # max_concurrent_requests bodies are ever buffered, and only for authenticated requests.
        # Busy: nothing was consumed and nothing is held - the caller may retry with the same token.
        if not service.slots.acquire(blocking=False):
            return _error(503, "SERVICE_BUSY", ExecutionStatus.SERVICE_UNAVAILABLE, headers={"Retry-After": "1"})
        owned = True  # exactly one owner releases the slot: this coroutine, or the worker once handed off
        try:
            # Review M-1: the token is used up the moment its request holds a slot - a request that then fails
            # (415, 413, 408, invalid JSON, client gone...) cannot be repeated with the same token to hold a slot
            # again. Synchronous with admit() and acquire() (no await in between). The handler's verify() redeems
            # this claim exactly once; a concurrent request with the same token is refused here as a replay.
            try:
                verifier.claim(admission)
            except AuthorizationError as exc:
                return _denied(exc, "claim")
            except ReplayCapacityExceeded:
                log_security_event("replay_cache_full", outcome="error", detail="request refused (fail closed)")
                return _error(503, "SERVICE_BUSY", ExecutionStatus.SERVICE_UNAVAILABLE, headers={"Retry-After": "5"})
            limit = service.settings.max_body_bytes
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return _error(415, "UNSUPPORTED_MEDIA_TYPE", ExecutionStatus.INVALID_INPUT)
            declared = request.headers.get("content-length")
            if declared is not None:
                if not (declared.isascii() and declared.isdigit()):
                    return _error(400, "INVALID_JSON", ExecutionStatus.INVALID_INPUT)
                if int(declared) > limit:
                    return _error(413, "PAYLOAD_TOO_LARGE", ExecutionStatus.INVALID_INPUT)

            async def read_body() -> Optional[bytes]:
                body = bytearray()
                async for chunk in request.stream():   # enforced on the bytes actually received, too
                    body.extend(chunk)
                    if len(body) > limit:
                        return None
                return bytes(body)

            try:  # a client that trickles its body cannot hold a slot for longer than this
                raw = await asyncio.wait_for(read_body(), service.settings.body_read_timeout_seconds)
            except asyncio.TimeoutError:
                return _error(408, "REQUEST_BODY_TIMEOUT", ExecutionStatus.INVALID_INPUT)
            except ClientDisconnect:  # incomplete body: the client went away mid-request (slot released below)
                return _error(400, "CLIENT_DISCONNECTED", ExecutionStatus.INVALID_INPUT)
            if raw is None:
                return _error(413, "PAYLOAD_TOO_LARGE", ExecutionStatus.INVALID_INPUT)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError, RecursionError):
                return _error(400, "INVALID_JSON", ExecutionStatus.INVALID_INPUT)
            handler = service.runtime.handler

            def work():
                try:
                    # without a data token the call is unchanged (handlers that predate Decision 7 keep working)
                    if data_token is None:
                        return handler.handle(payload, token)
                    return handler.handle(payload, token, data_token)
                finally:
                    _release(service, verifier, admission)  # when the handler returns, not when the HTTP wait gives up

            # run_in_executor does not carry context variables: run the work in a copy of this request's context
            future = asyncio.get_running_loop().run_in_executor(service.executor, contextvars.copy_context().run, work)
            owned = False  # handed off: from here the worker releases the slot
            try:
                result: OrchestrationResult = await asyncio.wait_for(asyncio.shield(future),
                                                                     service.settings.request_timeout_seconds)
            except asyncio.TimeoutError:
                logger.warning("http timeout request_id=%s", request.state.request_id)
                return _error(503, "REQUEST_TIMEOUT", ExecutionStatus.SERVICE_UNAVAILABLE)
            except ReplayCapacityExceeded:
                log_security_event("replay_cache_full", outcome="error", detail="request refused (fail closed)")
                return _error(503, "SERVICE_BUSY", ExecutionStatus.SERVICE_UNAVAILABLE, headers={"Retry-After": "5"})
            headers = {CORRELATION_HEADER: result.correlation_id} if result.correlation_id else None
            return JSONResponse(result.public_dict(), status_code=http_status_for(result), headers=headers)
        finally:
            if owned:  # every early return, parse failure, cancellation (client gone) or exception before hand-off
                _release(service, verifier, admission)

    return app


def _denied(exc: AuthorizationError, stage: str) -> JSONResponse:
    log_security_event("context_verification", outcome="deny", code=exc.code.value, detail=f"{stage}: {exc.detail}")
    denied = OrchestrationResult(status=ExecutionStatus.DENIED, error_code=exc.code.value,
                                 error_message=exc.public_message)
    return JSONResponse(denied.public_dict(), status_code=401)


def _release(service: "_Service", verifier: Any, admission: Any) -> None:
    """End of a request that held a slot: drop its claim if the handler never redeemed it (the token stays used),
    then free the slot - always, even if the first step fails."""
    try:
        verifier.discard(admission)
    finally:
        service.slots.release()


app = create_app()  # `uvicorn ai.service.app:app` - nothing starts until the server runs the lifespan
