"""
Per-request limits (AI-12 Phase 2): a deadline / cancellation signal and the context budget, enforced around every
model call of ONE request.

Why: the orchestrator waits `timeout_seconds` for an agent and then answers "took too long"; Python threads cannot be
killed, so before this the abandoned agent kept planning, calling tools and asking the model (E2E-1: four more model
calls and a tool call after the 503). Now:

- RequestDeadline: created by the orchestrator per request; `cancel()` is called when the orchestrator stops
  waiting. Every new model call (RequestBoundLLM) and every tool call (ToolSession.execute) checks it first and
  raises RequestCancelled - no follow-up planner, answer or tool work starts after the deadline or a cancel.
- Each model call's HTTP timeout is bounded by the time left (`call_timeout`, a ContextVar: set in the agent's
  own thread, so one request can never shorten or cancel another's calls). Providers read it with
  `current_call_timeout()`. Inside a request deadline the SDK's own retries are DISABLED: between attempts the SDKs
  wait for a server's Retry-After (openai: up to 120 s; anthropic: any value), which no deadline can bound. A failed
  attempt is reported (the request answers "unavailable") unless ONE bounded retry fits (`call_within_deadline`):
  only for a transient failure (connection error, HTTP 408/409/429/5xx - never after a timeout), and only when the
  server's Retry-After (or a 0.5 s backoff) plus a minimum call still fit in the time left; the wait ends at once if
  the request is cancelled. Outside a request deadline (scripts, the connection check) the SDK defaults apply.
- RequestBoundLLM also refuses (PromptBudgetExceeded) any prompt the ContextBudget says would not fit.

Limitations, stated plainly:
- A model call that is ALREADY running cannot be interrupted from another thread. It ends when its HTTP timeout
  (bounded by the deadline) expires and the client closes the connection. httpx applies that timeout to each phase
  (connect, write, each read), so a server that keeps trickling bytes could hold a call longer; a normal
  non-streaming reply arrives at once.
- Whether the server stops generating when the connection closes is the server's behaviour: Ollama 0.40.19 was
  observed cancelling the task (2026-11-28: "srv stop: cancel task"); that is not a guarantee of this module.
- A tool call that is already running is not interrupted either; while it runs its request's deadline is
  available (`current_deadline()`), and the backend data provider checks it before each HTTP request it makes
  and bounds that request's timeout by the time left.
"""
import email.utils
import logging
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Iterator, Optional, Type

from ai.services.llm.base import LLMService
from ai.services.llm.common import BaseLLMService, T, structured_instruction
from ai.services.llm.errors import CAUSE_DEADLINE, CAUSE_PROMPT_BUDGET, LLMError

logger = logging.getLogger("imedora.ai.llm")
MIN_SECONDS_FOR_MODEL_CALL = 1.0   # less time than this left: a new model call is not started
MAX_REQUEST_RETRIES = 1            # inside a deadline: at most ONE retry of a transient failure
RETRY_BACKOFF_SECONDS = 0.5        # the wait when the server sends no Retry-After
RETRYABLE_STATUS = frozenset({408, 409, 429})  # and every 5xx (e.g. Anthropic 529 overloaded), as the SDKs do

_CALL_TIMEOUT: ContextVar[Optional[float]] = ContextVar("imedora_llm_call_timeout", default=None)
_ACTIVE_DEADLINE: ContextVar[Optional["RequestDeadline"]] = ContextVar("imedora_request_deadline", default=None)


class RequestCancelled(LLMError):
    """The request's deadline passed or the request was cancelled: no further model or tool call is started."""
    cause = CAUSE_DEADLINE


class RequestDeadline:
    """A per-request deadline that can also be cancelled early. Thread-safe; never shared between requests."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic):
        if seconds <= 0:
            raise ValueError("the deadline must be in the future")
        self._clock = clock
        self._ends = clock() + seconds
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def wait(self, seconds: float) -> bool:
        """Sleep up to `seconds`, waking at once if the request is cancelled. True when it was cancelled."""
        return self._cancelled.wait(max(0.0, seconds))

    def remaining(self) -> float:
        return 0.0 if self.cancelled else max(0.0, self._ends - self._clock())

    def check(self, stage: str, min_remaining: float = 0.0) -> None:
        """Raise RequestCancelled unless the request may still start `stage`."""
        if self.cancelled:
            raise RequestCancelled(f"The request was cancelled before {stage}.")
        if self.remaining() <= min_remaining:
            raise RequestCancelled(f"The request's time limit was reached before {stage}.")


def current_deadline() -> Optional[RequestDeadline]:
    """The deadline of the request whose TOOL is running in this thread/context (set by ToolSession.execute), or
    None. A data provider that makes several network calls inside one tool call checks it before each one."""
    return _ACTIVE_DEADLINE.get()


@contextmanager
def active_deadline(deadline: Optional[RequestDeadline]) -> Iterator[None]:
    token = _ACTIVE_DEADLINE.set(deadline)
    try:
        yield
    finally:
        _ACTIVE_DEADLINE.reset(token)


def current_call_timeout() -> Optional[float]:
    """Seconds the model call being made in THIS thread/context may take, or None (no request deadline)."""
    return _CALL_TIMEOUT.get()


@contextmanager
def call_timeout(seconds: float) -> Iterator[None]:
    token = _CALL_TIMEOUT.set(seconds)
    try:
        yield
    finally:
        _CALL_TIMEOUT.reset(token)


def bounded_attempts(limit: float, per_attempt: float, max_retries: int) -> "tuple[float, int]":
    """(timeout, retries) for one model call that must end within `limit` seconds: ONE attempt, timeout =
    min(configured timeout, time left). Retries are 0 - the SDKs' waits between attempts honour a server's
    Retry-After (openai up to 120 s, anthropic unbounded), so no number of retries is guaranteed to fit.
    `max_retries` is the provider's SDK default, kept in the signature for the call sites' clarity."""
    del max_retries  # never more than one attempt inside a deadline (see above)
    return max(0.1, min(per_attempt, limit)), 0


def retry_after_seconds(exc: Any) -> Optional[float]:
    """The server's Retry-After (retry-after-ms, retry-after seconds or an HTTP date) from a provider error, or None."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if not headers:
        return None
    try:
        ms = headers.get("retry-after-ms")
        if ms is not None:
            return max(0.0, float(ms) / 1000.0)
        value = headers.get("retry-after")
    except (AttributeError, TypeError, ValueError):
        return None
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        pass
    try:
        when = email.utils.parsedate_to_datetime(str(value))
    except (TypeError, ValueError, IndexError):
        return None
    return max(0.0, when.timestamp() - time.time())


def is_transient(exc: Any) -> bool:
    """Worth ONE retry: the connection failed or the server said "try again" (408/409/429/5xx). A timed-out attempt
    is not retried: it already used the time it was given."""
    name = type(exc).__name__
    if "Timeout" in name:
        return False
    if "Connection" in name or isinstance(exc, ConnectionError):
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status in RETRYABLE_STATUS or status >= 500)


def call_within_deadline(call: Callable[[Optional[float]], T], clock: Callable[[], float] = time.monotonic) -> T:
    """Run `call(time_left)` - one provider request whose timeout is `time_left` - and, inside a request deadline,
    retry a transient failure ONCE when the wait and a minimum call still fit in the time left. Outside a deadline
    `call(None)` runs once and the SDK's own retry policy applies. Never waits past the deadline."""
    limit = current_call_timeout()
    if limit is None:
        return call(None)
    started, retries = clock(), 0
    while True:
        try:
            return call(max(0.1, limit - (clock() - started)))
        except Exception as exc:  # noqa: BLE001 - classified here, re-raised unchanged
            if retries >= MAX_REQUEST_RETRIES or not is_transient(exc):
                raise
            hint = retry_after_seconds(exc)
            wait = RETRY_BACKOFF_SECONDS if hint is None else hint
            left = limit - (clock() - started)
            if wait + MIN_SECONDS_FOR_MODEL_CALL > left:
                logger.info("llm retry skipped: wait=%.1fs does not fit the %.1fs left", wait, max(0.0, left))
                raise
            deadline = current_deadline()
            if deadline is not None:
                if deadline.wait(wait):
                    raise RequestCancelled("The request was cancelled while waiting to retry a model call.") from None
                deadline.check("a model call retry", MIN_SECONDS_FOR_MODEL_CALL)
            else:
                time.sleep(wait)
            retries += 1
            logger.info("llm retry after transient failure error=%s waited=%.1fs", type(exc).__name__, wait)


class RequestBoundLLM(BaseLLMService):
    """The LLM one request's agent sees: deadline-checked, timeout-bounded and budget-checked; otherwise the shared
    service unchanged (same provider, model and locality - the proofreading agent's local-only rule still works)."""

    def __init__(self, llm: LLMService, deadline: Optional[RequestDeadline] = None, budget: Any = None):
        self._llm, self.deadline, self.budget = llm, deadline, budget
        self.provider_name = getattr(llm, "provider_name", type(llm).__name__)
        self.model = getattr(llm, "model", None)
        self.base_url = getattr(llm, "base_url", None)

    def __getattr__(self, name: str) -> Any:  # anything else (max_tokens, scripted, calls...) comes from the service
        if name.startswith("__") or name == "_llm":
            raise AttributeError(name)
        return getattr(self._llm, name)

    def _before_call(self, prompt: str, system: Optional[str]) -> Optional[float]:
        if self.deadline is not None:
            self.deadline.check("a model call", MIN_SECONDS_FOR_MODEL_CALL)
        if self.budget is not None:
            try:
                self.budget.ensure(prompt, system, "the model prompt")
            except LLMError as exc:  # PromptBudgetExceeded: an operational signal (context-budget rejections)
                if exc.cause == CAUSE_PROMPT_BUDGET:
                    logger.warning("llm prompt refused cause=prompt_budget prompt_limit_tokens=%s",
                                   self.budget.prompt_limit)
                raise
        return self.deadline.remaining() if self.deadline is not None else None

    def generate(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> str:
        limit = self._before_call(prompt, system)
        if limit is None:
            return self._llm.generate(prompt, system, **kwargs)
        with call_timeout(limit), active_deadline(self.deadline):  # the provider's bounded retry can see a cancel
            return self._llm.generate(prompt, system, **kwargs)

    def generate_structured(self, prompt: str, schema: Type[T], system: Any = None, max_attempts: int = 2,
                            **kwargs: Any) -> T:
        if type(self._llm).generate_structured is BaseLLMService.generate_structured:
            # the shared implementation, with every attempt (first and retry) going through self.generate above
            return BaseLLMService.generate_structured(self, prompt, schema, system, max_attempts, **kwargs)
        if max_attempts != 2:
            kwargs["max_attempts"] = max_attempts
        # a service with its own structured output (test doubles, the unscripted mock): check once, then delegate
        limit = self._before_call(structured_instruction(prompt, schema), system)
        if limit is None:
            return self._llm.generate_structured(prompt, schema, system=system, **kwargs)
        with call_timeout(limit), active_deadline(self.deadline):
            return self._llm.generate_structured(prompt, schema, system=system, **kwargs)

    def stream(self, prompt: str, system: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        self._before_call(prompt, system)
        return self._llm.stream(prompt, system, **kwargs)
