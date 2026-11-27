"""Decision 7: what the AI service may read back from this API with a read-only data token.

The AI service never connects to PostgreSQL. For one chat request the backend mints a read-only token of the
requesting user (app/core/security.create_ai_token) and sends it to the AI service in `X-IMedora-Data-Token`.
The AI service calls back `GET /api/v1/...` with `Authorization: Bearer <token>` and `X-Correlation-ID: <cid>`.
Every such callback passes `get_current_user` (app/api/deps.py), which applies, in this order:

1. the token itself: signature, expiry, `aud = imedora-ai-data`, `jti`, `cid`, password stamp, active
   user/organization/hospital (401 otherwise);
2. GET only (403 `read_only_token`);
3. no data token for department users (403 `ai_route_not_allowed`): their signed AI context grants no hospital
   data, so their data token is never minted and never accepted;
4. the route TEMPLATE must be on the list below, the request path must be exactly that route, and every query
   parameter must be on that route's list
   (403 `ai_route_not_allowed`);
5. `X-Correlation-ID` must equal the token's `cid` (401);
6. the token's `jti` must be one this process issued and has not revoked, with call budget left
   (401 unknown/revoked, 429 `ai_budget_exceeded`) - checked and counted atomically;
7. then the endpoint's normal scope rules (scope_for(user)): out-of-scope ids are 404, exactly as for the user.

The ledger lives in this process. A callback reaching another worker process finds no record of the `jti`
and is refused (fail closed), so the backend must run ONE worker process while AI data callbacks are on
(the Dockerfile does). Revocation happens when the chat request that minted the token ends.

Routes approved in the Decision 7 proposal but NOT enabled here because no provider method uses them:
`/devices/{device_id}/history`, `/devices/{device_id}/maintenance-records`, `/maintenance-types`,
`/maintenance-schedules`. Enable one only together with a provider method and a test.
"""
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, Optional

DATA_TOKEN_AUDIENCE = "imedora-ai-data"
DATA_TOKEN_HEADER = "X-IMedora-Data-Token"
CORRELATION_HEADER = "X-Correlation-ID"
JTI_PATTERN = re.compile(r"[0-9a-f]{32}")
CID_PATTERN = re.compile(r"bk-[0-9a-f]{32}")

_PAGE = frozenset({"page", "page_size"})

# Route template (FastAPI's route.path, with the /api/v1 prefix) -> allowed query parameter names.
_ROUTES: Dict[str, FrozenSet[str]] = {
    "/devices": _PAGE | {"q", "status", "risk_level", "category_id"},
    "/devices/{device_id}": frozenset(),
    "/device-categories": _PAGE | {"q"},
    "/maintenance-records": _PAGE | {"device_id", "hospital_id", "performed_from", "performed_to"},
    "/devices/{device_id}/maintenance-schedules": _PAGE,
    "/tickets": _PAGE | {"q", "status", "priority", "hospital_id", "created_from", "created_to"},
    "/tickets/{ticket_id}": frozenset(),
    "/devices/{device_id}/tickets": _PAGE,
    "/devices/{device_id}/risk-assessments": _PAGE,
    "/risk-assessments/summary": frozenset({"hospital_id"}),
    "/devices/{device_id}/qa-records": _PAGE | {"record_type"},
    "/qa-records": _PAGE | {"status", "hospital_id"},
    "/qa-records/due": _PAGE | {"within_days", "record_type", "include_overdue"},
    "/qa-records/summary": frozenset({"hospital_id"}),
    "/inventory": _PAGE | {"hospital_id", "q", "low_stock"},
    "/part-usage": _PAGE | {"part_id", "performed_from"},
}


def allowed_routes(api_prefix: str) -> Dict[str, FrozenSet[str]]:
    return {api_prefix + path: params for path, params in _ROUTES.items()}


_PARAM = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
_PATTERNS = {path: re.compile(_PARAM.sub("[^/]+", re.escape(path).replace(r"\{", "{").replace(r"\}", "}")))
             for path in _ROUTES}


def route_allowed(api_prefix: str, template: Optional[str], request_path: str, query_keys) -> bool:
    """True when the matched route `template` is allowed, the request's own path is exactly
    `api_prefix + that template` (so a same-named route mounted elsewhere never matches), and every query
    parameter name is on the route's list. FastAPI 0.162 gives the template relative to the API prefix;
    older versions included the prefix, so both spellings are accepted."""
    if not isinstance(template, str) or not isinstance(request_path, str):
        return False
    if template.startswith(api_prefix + "/"):
        template = template[len(api_prefix):]
    params = _ROUTES.get(template)
    if params is None or not request_path.startswith(api_prefix + "/"):
        return False
    if not _PATTERNS[template].fullmatch(request_path[len(api_prefix):]):
        return False
    return all(k in params for k in query_keys)


class BudgetExceeded(Exception):
    pass


class UnknownToken(Exception):
    pass


class LedgerFull(Exception):
    pass


@dataclass
class _Entry:
    user_id: str
    cid: str
    expires_at: float
    remaining: int
    budget: int
    revoked: bool = False


class AiTokenLedger:
    """Issued data tokens of THIS process: identity binding, call budget and revocation. Thread-safe; every
    check-and-count happens under one lock, so concurrent callbacks can never spend more than the budget."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, max_entries: int = 10_000):
        self._lock = threading.Lock()
        self._entries: Dict[str, _Entry] = {}
        self._clock = clock
        self._max = max_entries

    def register(self, jti: str, user_id: str, cid: str, ttl_seconds: float, budget: int) -> None:
        with self._lock:
            now = self._clock()
            self._purge(now)
            if len(self._entries) >= self._max:
                raise LedgerFull("too many live data tokens")  # never grow without bound
            if jti in self._entries:
                raise UnknownToken("duplicate jti")
            self._entries[jti] = _Entry(user_id=user_id, cid=cid, expires_at=now + ttl_seconds, remaining=budget,
                                        budget=budget)

    def spend(self, jti: str, user_id: str, cid: str) -> int:
        """Counts one call. Returns the calls left. UnknownToken: never issued here, revoked, expired, or bound to
        another user/correlation id. BudgetExceeded: no call left."""
        with self._lock:
            now = self._clock()
            entry = self._entries.get(jti)
            if entry is None or entry.revoked or entry.expires_at <= now:
                raise UnknownToken("unknown, revoked or expired jti")
            if entry.user_id != user_id or entry.cid != cid:
                raise UnknownToken("jti bound to another identity")
            if entry.remaining <= 0:
                raise BudgetExceeded("budget exhausted")
            entry.remaining -= 1
            return entry.remaining

    def calls_made(self, jti: str) -> int:
        with self._lock:
            entry = self._entries.get(jti)
            return 0 if entry is None else entry.budget - entry.remaining

    def revoke(self, jti: str) -> None:
        with self._lock:
            entry = self._entries.get(jti)
            if entry is not None:
                entry.revoked = True
            self._purge(self._clock())

    def _purge(self, now: float) -> None:
        for key in [k for k, e in self._entries.items() if e.expires_at <= now]:
            del self._entries[key]

    def __len__(self) -> int:
        with self._lock:
            self._purge(self._clock())
            return len(self._entries)


_ledger = AiTokenLedger()


def get_ledger() -> AiTokenLedger:
    return _ledger
