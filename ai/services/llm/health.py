"""Model-provider availability as OBSERVED from the calls this process made (Deployment Preparation).

Passive: nothing here calls the provider - a health check must never start a model generation (cost, quota, load,
and a slow provider would make the check itself time out). The providers record each call's outcome
(ai/services/llm/common.py); GET /health/provider reports the summary. It never affects readiness: the service
stays ready (it answers, with a generic "unavailable" message) while the provider is down.

    status   unknown    no model call yet since the process started
             available  the last call reached the provider and got an answer (even one that was then rejected as
                        truncated, refused or malformed - the provider itself was reachable)
             degraded   the last call(s) failed for an availability reason (AVAILABILITY_CAUSES)

Only fixed strings and numbers are kept: the provider name, a failure cause code (ai/services/llm/errors.py),
counts and ages - never a message, a model reply or a key.
"""
import threading
import time
from typing import Any, Callable, Dict, Optional

from ai.services.llm.errors import (
    CAUSE_AUTH_OR_CONFIG, CAUSE_MODEL_NOT_FOUND, CAUSE_RATE_LIMITED, CAUSE_SERVER_ERROR, CAUSE_TIMEOUT,
    CAUSE_UNREACHABLE,
)

# Failures that say "the provider cannot serve us right now" - not ones caused by one request (bad_request,
# invalid_output, prompt_budget...).
AVAILABILITY_CAUSES = frozenset({CAUSE_UNREACHABLE, CAUSE_TIMEOUT, CAUSE_SERVER_ERROR, CAUSE_RATE_LIMITED,
                                 CAUSE_AUTH_OR_CONFIG, CAUSE_MODEL_NOT_FOUND})


class ProviderHealth:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._provider: Optional[str] = None
            self._last_success: Optional[float] = None
            self._last_failure: Optional[float] = None
            self._last_cause: Optional[str] = None
            self._consecutive_failures = 0
            self._calls = 0
            self._failures = 0

    def record_success(self, provider: str) -> None:
        with self._lock:
            self._provider, self._last_success = provider, self._clock()
            self._consecutive_failures = 0
            self._calls += 1

    def record_failure(self, provider: str, cause: str) -> None:
        with self._lock:
            self._provider = provider
            self._calls += 1
            if cause not in AVAILABILITY_CAUSES:
                return  # the provider answered; this request's input or the reply was the problem
            self._last_failure, self._last_cause = self._clock(), cause
            self._consecutive_failures += 1
            self._failures += 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            now = self._clock()
            if self._calls == 0:
                status = "unknown"
            elif self._consecutive_failures:
                status = "degraded"
            else:
                status = "available"

            def age(t: Optional[float]) -> Optional[int]:
                return None if t is None else int(now - t)

            return {"status": status, "provider": self._provider, "calls": self._calls,
                    "availability_failures": self._failures, "consecutive_failures": self._consecutive_failures,
                    "last_success_seconds_ago": age(self._last_success),
                    "last_failure_cause": self._last_cause, "last_failure_seconds_ago": age(self._last_failure)}


PROVIDER_HEALTH = ProviderHealth()  # one per process (the service runs one worker process)
