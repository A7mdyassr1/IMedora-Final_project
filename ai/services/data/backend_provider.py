"""BackendDataProvider - hospital data read back from the IMedora backend API (Decision 7).

The AI service never connects to PostgreSQL. For one chat request the backend gives it a read-only data token of
the requesting user (`X-IMedora-Data-Token`, see ai/service/app.py). This provider calls the backend's existing
GET endpoints with it, as that user, so every record it can see is one the backend's own scope rules
(app/core/access.py) allow that user to read. The backend is the authority; the ScopedDataProvider that wraps
this provider (ai/security/scoped_provider.py) still filters every record by the hospitals of the signed context
(defence in depth, never a substitute).

Safety rules:
- **Fixed destinations.** Only BACKEND_API_BASE_URL (http/https, no credentials, query or fragment) and only the
  GET routes in ROUTES below. Path ids must be UUIDs (anything else is "not found" without a call), so no
  caller-supplied text can change the path. Query values are encoded by httpx.
- **The token.** Sent only as `Authorization: Bearer` to that base URL, with `X-Correlation-ID` = the signed
  context's correlation id (the backend refuses any other). Never logged, never in a body, never in an error
  message; DataCredential cannot be printed or pickled.
- **Bounds.** Timeout per call (connect/read/write/pool), response size cap, page size 100 with a page cap, a
  call budget per request (the backend enforces its own as well), one retry only when the connection was never
  made. No redirects, no proxy settings from the environment.
- **Fail closed.** 401, 429, 5xx, timeouts, oversized or malformed replies -> BackendDataUnavailable (tools
  report SERVICE_UNAVAILABLE: "could not retrieve"). 403 and 404 -> None / [] (reported as not found; never says
  whether the record exists). A list that would be truncated for statistics is an error, never a wrong number.
- **Without a credential** (no token for this request: department users, or callbacks off in the backend) every
  method raises BackendDataUnavailable: no data is read, nothing is guessed.
"""
import json
import logging
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

import httpx

from ai.security.log_redaction import install_log_redaction
from ai.models.device import DeviceContext, DeviceProfile
from ai.models.inventory import InventoryContext
from ai.models.maintenance import MaintenanceEvent, MaintenanceSchedule
from ai.models.qa import QAContext
from ai.models.risk import RiskContext
from ai.models.ticket import TicketContext
from ai.services.data.base import DataProvider

logger = logging.getLogger("imedora.ai.data.backend")
install_log_redaction()  # httpx would log each callback URL, query values included (ai/security/log_redaction.py)

DATA_TOKEN_HEADER = "X-IMedora-Data-Token"
CORRELATION_HEADER = "X-Correlation-ID"
API_PREFIX = "/api/v1"
PAGE_SIZE = 100
MAX_TOKEN_LENGTH = 4096
_TOKEN_CHARS = re.compile(r"[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+")
_CID = re.compile(r"bk-[0-9a-f]{32}")
_ERROR_CODE = re.compile(r"[a-z_]{1,40}")
OPEN_STATUSES = ("open", "assigned", "in_progress", "waiting_for_parts")
RESOLVED_STATUSES = ("resolved", "closed")

# The only routes this provider calls (each one is on the backend's allowlist, app/core/ai_data_access.py).
ROUTES = frozenset({
    "/devices", "/devices/{id}", "/device-categories", "/maintenance-records",
    "/devices/{id}/maintenance-schedules", "/tickets", "/tickets/{id}", "/devices/{id}/tickets",
    "/devices/{id}/risk-assessments", "/risk-assessments/summary", "/devices/{id}/qa-records", "/qa-records",
    "/qa-records/due", "/qa-records/summary", "/inventory", "/part-usage",
})


class BackendDataUnavailable(ConnectionError):
    """The backend could not give an answer (unreachable, refused the token, over budget, malformed reply).
    The message is fixed text: no URL, token, status body or record data."""


class DataAccessNotGranted(BackendDataUnavailable):
    """The request came without a data token: nothing is broken, and trying again gives the same result."""
    reason_code = "DATA_ACCESS_DISABLED"  # ai/security/errors.py AuthErrorCode


class BackendProviderConfigError(ValueError):
    """BACKEND_API_BASE_URL or a limit is unusable. Names the setting, never its value."""


class _NotFound(Exception):
    pass


class DataCredential:
    """The Decision 7 data token of ONE request and the correlation id it is bound to. Cannot be printed,
    compared by value in logs, copied through pickle, or changed."""

    __slots__ = ("_token", "_cid")

    def __init__(self, token: str, correlation_id: str):
        if not isinstance(token, str) or not 0 < len(token) <= MAX_TOKEN_LENGTH or not _TOKEN_CHARS.fullmatch(token):
            raise ValueError("invalid data token")
        if not isinstance(correlation_id, str) or not _CID.fullmatch(correlation_id):
            raise ValueError("invalid correlation id")
        object.__setattr__(self, "_token", token)
        object.__setattr__(self, "_cid", correlation_id)

    @property
    def correlation_id(self) -> str:
        return self._cid

    def headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", CORRELATION_HEADER: self._cid}

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("DataCredential is immutable")

    def __repr__(self) -> str:
        return f"DataCredential(correlation_id={self._cid!r}, token=<redacted>)"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("DataCredential cannot be serialized")


def validate_base_url(url: Optional[str]) -> str:
    if not url or not isinstance(url, str):
        raise BackendProviderConfigError("BACKEND_API_BASE_URL is required when DATA_PROVIDER=backend.")
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise BackendProviderConfigError("BACKEND_API_BASE_URL is not a valid URL.") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BackendProviderConfigError("BACKEND_API_BASE_URL must be an http:// or https:// URL with a host.")
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise BackendProviderConfigError(
            "BACKEND_API_BASE_URL must be scheme://host[:port] only (no credentials, path, query or fragment).")
    host = parts.hostname if ":" not in parts.hostname else f"[{parts.hostname}]"
    return f"{parts.scheme}://{host}" + (f":{port}" if port else "")


def _uuid(value: Any) -> Optional[str]:
    """The canonical form of a UUID id, or None: a non-UUID id cannot exist in the backend."""
    if not isinstance(value, str):
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


def _text(value: Optional[str], name: str, max_length: int = 100) -> Optional[str]:
    if value is None:
        return None
    value = str(value).strip()
    if len(value) > max_length:
        raise ValueError(f"{name} is longer than {max_length} characters")
    return value


def _at(d: Optional[date]) -> Optional[str]:
    return None if d is None else f"{d.isoformat()}T00:00:00Z"


def _dt(value: Optional[str]) -> Optional[datetime]:
    return None if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))


def _same(a: Optional[str], b: Optional[str]) -> bool:
    return a is not None and b is not None and a.strip().casefold() == b.strip().casefold()


class BackendDataProvider(DataProvider):
    """Build one per process (ai/services/data/factory.py); bind it to a request with for_request()."""

    # The backend has no route for these: build_registry leaves their tools out, so the model is never offered them.
    unsupported_tools = frozenset({"get_devices_by_location"})

    def __init__(self, base_url: str, *, timeout_seconds: float = 5.0, max_response_bytes: int = 1_048_576,
                 max_pages: int = 10, max_calls: int = 60, retries: int = 1,
                 transport: Optional[httpx.BaseTransport] = None, _shared: Optional[dict] = None,
                 credential: Optional[DataCredential] = None):
        if _shared is None:
            if not 0.5 <= timeout_seconds <= 60:
                raise BackendProviderConfigError("BACKEND_API_TIMEOUT_SECONDS must be between 0.5 and 60.")
            if not 1024 <= max_response_bytes <= 16 * 1_048_576:
                raise BackendProviderConfigError("BACKEND_API_MAX_RESPONSE_BYTES must be between 1 KiB and 16 MiB.")
            if not 1 <= max_pages <= 50 or not 1 <= max_calls <= 200 or not 0 <= retries <= 2:
                raise BackendProviderConfigError("BACKEND_API_MAX_PAGES / MAX_CALLS / RETRIES out of range.")
            _shared = {
                "client": httpx.Client(base_url=validate_base_url(base_url), timeout=httpx.Timeout(timeout_seconds),
                                       follow_redirects=False, trust_env=False, transport=transport,
                                       limits=httpx.Limits(max_connections=20, max_keepalive_connections=10)),
                "max_bytes": max_response_bytes, "max_pages": max_pages, "max_calls": max_calls, "retries": retries,
            }
        self._shared = _shared
        self._credential = credential
        self._calls = 0
        self._lock = threading.Lock()

    # ---- per request ---------------------------------------------------------------------------------------
    def for_request(self, credential: Optional[DataCredential]) -> "BackendDataProvider":
        """A provider bound to ONE request's data token, with its own call budget. Without a credential every
        method fails closed (BackendDataUnavailable)."""
        if credential is not None and not isinstance(credential, DataCredential):
            raise TypeError("credential must be a DataCredential")
        return BackendDataProvider("", _shared=self._shared, credential=credential)

    def close(self) -> None:
        self._shared["client"].close()

    @property
    def calls_made(self) -> int:
        return self._calls

    # ---- HTTP ---------------------------------------------------------------------------------------------
    def _get(self, route: str, path_id: Optional[str] = None, params: Sequence[Tuple[str, Any]] = ()) -> Any:
        if route not in ROUTES:
            raise BackendDataUnavailable("This data is not available.")  # programming error: never a free path
        if self._credential is None:
            raise DataAccessNotGranted("No data access was granted for this request.")
        path = API_PREFIX + (route.replace("{id}", path_id) if path_id is not None else route)
        query = [(k, str(v).lower() if isinstance(v, bool) else str(v)) for k, v in params if v is not None]
        attempts = 1 + self._shared["retries"]
        from ai.services.llm.limits import current_deadline
        deadline = current_deadline()  # AI-12 Phase 2: the request's deadline while its tool runs, or None
        for attempt in range(attempts):
            if deadline is not None and (deadline.cancelled or deadline.remaining() <= 0):
                # no new backend request once the request was cancelled or its time is up (pages, retries...)
                raise BackendDataUnavailable("The request's time limit was reached.")
            with self._lock:
                if self._calls >= self._shared["max_calls"]:
                    logger.warning("backend data budget used cid=%s calls=%s", self._credential.correlation_id,
                                   self._calls)
                    raise BackendDataUnavailable("The data request limit for this question was reached.")
                self._calls += 1
            try:
                return self._send(route, path, query, deadline.remaining() if deadline is not None else None)
            except httpx.ConnectError:  # the request never reached the backend: bounded retry
                self._log_failure(route, "connect_error")
                if attempt + 1 < attempts:
                    time.sleep(0.2)
                    continue
                raise BackendDataUnavailable("The data service could not be reached.") from None
            except httpx.TimeoutException:
                self._log_failure(route, "timeout")
                raise BackendDataUnavailable("The data service did not answer in time.") from None
            except httpx.HTTPError:
                self._log_failure(route, "http_error")
                raise BackendDataUnavailable("The data service could not be reached.") from None
        raise BackendDataUnavailable("The data service could not be reached.")

    def _log_failure(self, route: str, outcome: str) -> None:
        logger.warning("backend data call failed cid=%s route=%s outcome=%s", self._credential.correlation_id,
                       route, outcome)

    def _send(self, route: str, path: str, query: List[Tuple[str, str]], time_left: Optional[float] = None) -> Any:
        client: httpx.Client = self._shared["client"]
        started = time.perf_counter()
        options: dict = {}
        if time_left is not None:  # never wait past the request's deadline (per-phase httpx timeout, like the client's)
            configured = client.timeout.read if client.timeout.read is not None else time_left
            options["timeout"] = httpx.Timeout(max(0.1, min(configured, time_left)))
        with client.stream("GET", path, params=query, headers=self._credential.headers(), **options) as response:
            status = response.status_code
            body = bytearray()
            if status == 200:
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > self._shared["max_bytes"]:
                        break
            else:
                for chunk in response.iter_bytes():  # error bodies are small; read only the error code
                    body.extend(chunk)
                    if len(body) > 4096:
                        break
        code = self._error_code(body) if status != 200 else None
        logger.info("backend data call cid=%s route=%s params=%s status=%s%s duration_ms=%.0f",
                    self._credential.correlation_id, route, ",".join(sorted({k for k, _ in query})) or "-", status,
                    f" code={code}" if code else "", (time.perf_counter() - started) * 1000)
        if status in (403, 404):
            if code in ("ai_route_not_allowed", "read_only_token"):
                logger.error("backend refused an AI data route (%s): the backend allowlist and this provider "
                             "disagree", code)
            raise _NotFound()
        if status == 401:
            raise BackendDataUnavailable("The data service refused this request.")
        if status == 429:
            raise BackendDataUnavailable("The data request limit for this question was reached.")
        if status != 200:
            raise BackendDataUnavailable("The data service could not answer.")
        if len(body) > self._shared["max_bytes"]:
            raise BackendDataUnavailable("The data service answer was too large.")
        try:
            return json.loads(bytes(body).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise BackendDataUnavailable("The data service answer could not be read.") from None

    @staticmethod
    def _error_code(body: bytes) -> Optional[str]:
        try:
            code = json.loads(bytes(body).decode("utf-8"))["error"]["code"]
        except (ValueError, UnicodeDecodeError, KeyError, TypeError):
            return None
        return code if isinstance(code, str) and _ERROR_CODE.fullmatch(code) else None

    def _one(self, route: str, path_id: str, params: Sequence[Tuple[str, Any]] = ()) -> Optional[dict]:
        try:
            body = self._get(route, path_id, params)
        except _NotFound:
            return None
        if not isinstance(body, dict):
            raise BackendDataUnavailable("The data service answer could not be read.")
        return body

    def _items(self, route: str, path_id: Optional[str] = None, params: Sequence[Tuple[str, Any]] = (),
               limit: Optional[int] = None, complete: bool = True) -> List[dict]:
        """Every item of a paginated list, up to the page cap. `complete`: a list the cap would cut is an error
        (statistics and "all X" questions); otherwise at most `limit` items are returned."""
        items: List[dict] = []
        page, want = 1, limit
        while True:
            size = PAGE_SIZE if want is None else max(1, min(PAGE_SIZE, want - len(items)))
            try:
                body = self._get(route, path_id, [*params, ("page", page), ("page_size", size)])
            except _NotFound:
                return []
            if not isinstance(body, dict) or not isinstance(body.get("items"), list) \
                    or not isinstance(body.get("total"), int):
                raise BackendDataUnavailable("The data service answer could not be read.")
            items.extend(i for i in body["items"] if isinstance(i, dict))
            if want is not None and len(items) >= want:
                return items[:want]
            if len(items) >= body["total"] or not body["items"]:
                return items
            if page >= self._shared["max_pages"]:
                if complete:
                    raise BackendDataUnavailable("There are too many records to answer this exactly.")
                return items
            page += 1

    # ---- mapping ----------------------------------------------------------------------------------------
    @staticmethod
    def _device_context(d: dict) -> DeviceContext:
        return DeviceContext(device_id=d["id"], device_code=d["device_code"], name=d["name"],
                             hospital_id=d["hospital_id"], hospital_name=d.get("hospital_name"),
                             organization_id=d.get("organization_id"), department_name=d.get("department_name"),
                             status=d["status"])

    @staticmethod
    def _device_profile(d: dict) -> DeviceProfile:
        return DeviceProfile(
            device_id=d["id"], device_code=d["device_code"], name=d["name"], serial_number=d.get("serial_number"),
            qr_identifier=d["qr_identifier"], hospital_id=d["hospital_id"], organization_id=d.get("organization_id"),
            manufacturer=d.get("manufacturer_name"), model_name=d.get("model_name"), category=d.get("category_name"),
            status=d["status"], criticality=d["criticality"], current_risk_level=d.get("current_risk_level"),
            hospital_name=d.get("hospital_name"), department_name=d.get("department_name"), location=d.get("location"),
            installation_date=d.get("installation_date"), warranty_expiry=d.get("warranty_expiry"),
            next_maintenance_due_date=d.get("next_maintenance_due_date"),
            data_as_of=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )

    @staticmethod
    def _maintenance_type(name: Optional[str], schedule_id: Any, ticket_id: Any) -> Optional[str]:
        """The backend's maintenance types are rows with free names; the AI knows preventive / corrective."""
        key = (name or "").strip().casefold()
        if key.startswith("prevent"):
            return "preventive"
        if key.startswith("correct"):
            return "corrective"
        if schedule_id and not ticket_id:
            return "preventive"
        if ticket_id and not schedule_id:
            return "corrective"
        return None

    def _events(self, records: Iterable[dict]) -> List[MaintenanceEvent]:
        try:
            return self._events_unchecked(records)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise BackendDataUnavailable("The data service answer could not be read.") from None

    def _events_unchecked(self, records: Iterable[dict]) -> List[MaintenanceEvent]:
        out = []
        for r in records:
            name = (r.get("maintenance_type") or {}).get("name")
            kind = self._maintenance_type(name, r.get("schedule_id"), r.get("ticket_id"))
            # A record of another type is kept: without it, a maintained device would look as if it never had maintenance.
            out.append(MaintenanceEvent(
                record_id=r["id"], device_id=r["device"]["id"], hospital_id=r["hospital_id"], maintenance_type=kind,
                type_name=None if kind else name,
                description=r["description"], performed_at=_dt(r["performed_at"]),
                performed_by=(r.get("performed_by") or {}).get("name"), ticket_id=r.get("ticket_id"),
                schedule_id=r.get("schedule_id"),
                parts_used=[p["part"]["name"] for p in r.get("parts") or [] if isinstance(p, dict)],
            ))
        return out

    def _schedule(self, s: dict) -> Optional[MaintenanceSchedule]:
        kind = self._maintenance_type((s.get("maintenance_type") or {}).get("name"), s["id"], None)
        if kind is None:
            return None
        return MaintenanceSchedule(schedule_id=s["id"], device_id=s["device"]["id"], hospital_id=s["hospital_id"],
                                   maintenance_type=kind, frequency_days=s["frequency_days"],
                                   next_due_date=s.get("next_due_date"), last_performed_date=s.get("last_performed_date"),
                                   is_active=bool(s.get("is_active", True)))

    @staticmethod
    def _ticket(t: dict) -> TicketContext:
        return TicketContext(
            ticket_id=t["id"], device_id=t["device"]["id"], hospital_id=t["hospital_id"],
            device_code=t["device"].get("device_code"), problem_description=t["description"], priority=t["priority"],
            status=t["status"], reported_by=(t.get("reported_by") or {}).get("name"), created_at=_dt(t["created_at"]),
            resolved_at=_dt(t.get("resolved_at")),
            assigned_technicians=[a["name"] for a in t.get("assignees") or [] if isinstance(a, dict) and a.get("name")],
        )

    @staticmethod
    def _risk(r: dict) -> RiskContext:
        return RiskContext(assessment_id=r["id"], device_id=r["device"]["id"], hospital_id=r["hospital_id"],
                           risk_level=r["risk_level"], assessed_at=_dt(r["assessed_at"]),
                           assessed_by=(r.get("assessed_by") or {}).get("name"), notes=r.get("notes"))

    @staticmethod
    def _qa(q: dict) -> QAContext:
        return QAContext(qa_id=q["id"], device_id=q["device"]["id"], hospital_id=q["hospital_id"],
                         record_type=q["record_type"], status=q["status"], performed_at=_dt(q["performed_at"]),
                         performed_by=(q.get("performed_by") or {}).get("name"), findings=q.get("findings"),
                         next_due_date=q.get("next_due_date"))

    @staticmethod
    def _inventory(i: dict) -> InventoryContext:
        return InventoryContext(part_id=i["part"]["id"], part_name=i["part"]["name"],
                                part_number=i["part"]["part_number"], hospital_id=i["hospital"]["id"],
                                hospital_name=i["hospital"].get("name"), quantity_on_hand=i["quantity_on_hand"],
                                reorder_threshold=i.get("reorder_threshold"))

    def _map(self, fn, rows: Iterable[dict]) -> list:
        try:
            return [fn(r) for r in rows]
        except (KeyError, TypeError, ValueError, AttributeError):
            raise BackendDataUnavailable("The data service answer could not be read.") from None

    def is_internal_id(self, value: str) -> bool:
        return _uuid(value) is not None

    # ---- devices ----------------------------------------------------------------------------------------
    def search_devices(self, query: str, limit: int = 20) -> List[DeviceContext]:
        q = _text(query, "query")
        if not q:
            return []
        rows = self._items("/devices", params=[("q", q)], limit=max(1, min(int(limit), PAGE_SIZE)), complete=False)
        return self._map(self._device_context, rows)

    def list_devices(self) -> List[DeviceContext]:
        return self._map(self._device_context, self._items("/devices"))  # the backend leaves archived devices out

    def get_device(self, device_id: str) -> Optional[DeviceProfile]:
        did = _uuid(device_id)
        if did is None:
            return None
        row = self._one("/devices/{id}", did)
        return None if row is None else self._map(self._device_profile, [row])[0]

    def get_device_profile(self, device_id: str) -> Optional[DeviceProfile]:
        return self.get_device(device_id)

    def get_devices_by_status(self, status: str) -> List[DeviceContext]:
        return self._map(self._device_context, self._items("/devices", params=[("status", status)]))

    def get_devices_by_risk(self, risk_level: str) -> List[DeviceContext]:
        return self._map(self._device_context, self._items("/devices", params=[("risk_level", risk_level)]))

    def get_devices_by_category(self, category: str) -> List[DeviceContext]:
        name = _text(category, "category")
        if not name:
            return []
        categories = [c for c in self._items("/device-categories", params=[("q", name)], limit=20, complete=False)
                      if _same(c.get("name"), name) and _uuid(c.get("id"))]
        rows: List[dict] = []
        for c in categories[:5]:
            rows.extend(self._items("/devices", params=[("category_id", _uuid(c["id"]))]))
        return self._map(self._device_context, rows)

    def get_devices_by_department(self, department: str) -> List[DeviceContext]:
        name = _text(department, "department")
        if not name:
            return []
        rows = self._items("/devices", params=[("q", name)])  # q also matches the department name
        return self._map(self._device_context, [d for d in rows if _same(d.get("department_name"), name)])

    def get_devices_by_location(self, location: str) -> List[DeviceContext]:
        # The backend has no location filter (Decision 7 proposal, "gaps"): reported as unavailable, never guessed.
        raise NotImplementedError("Searching devices by location is not available.")

    # ---- maintenance ------------------------------------------------------------------------------------
    def get_maintenance_history(self, device_id: str, date_from: Optional[date] = None, date_to: Optional[date] = None,
                                maintenance_type: Optional[str] = None,
                                technician: Optional[str] = None) -> List[MaintenanceEvent]:
        did = _uuid(device_id)
        if did is None:
            return []
        events = self._events(self._items("/maintenance-records", params=[
            ("device_id", did), ("performed_from", _at(date_from)),
            ("performed_to", _at(date_to + timedelta(days=1)) if date_to else None)]))
        if maintenance_type:
            events = [e for e in events if e.maintenance_type == maintenance_type]
        if technician:
            events = [e for e in events if _same(e.performed_by, technician)]
        return sorted(events, key=lambda e: e.performed_at, reverse=True)

    def get_last_maintenance(self, device_id: str) -> Optional[MaintenanceEvent]:
        history = self.get_maintenance_history(device_id)
        return history[0] if history else None

    def _schedules(self, device_id: str) -> List[MaintenanceSchedule]:
        did = _uuid(device_id)
        if did is None:
            return []
        rows = self._items("/devices/{id}/maintenance-schedules", did)
        return [s for s in self._map(self._schedule, rows) if s is not None and s.is_active]

    def get_next_maintenance(self, device_id: str) -> Optional[MaintenanceSchedule]:
        due = sorted((s for s in self._schedules(device_id) if s.next_due_date), key=lambda s: s.next_due_date)
        return due[0] if due else None

    def get_preventive_maintenance_status(self, device_id: str) -> Optional[MaintenanceSchedule]:
        due = sorted((s for s in self._schedules(device_id) if s.maintenance_type == "preventive" and s.next_due_date),
                     key=lambda s: s.next_due_date)
        return due[0] if due else None

    def get_corrective_maintenance_history(self, device_id: str) -> List[MaintenanceEvent]:
        return self.get_maintenance_history(device_id, maintenance_type="corrective")

    def get_maintenance_statistics(self, hospital_id: Optional[str] = None, department: Optional[str] = None,
                                   date_from: Optional[date] = None, date_to: Optional[date] = None) -> dict:
        hid = _uuid(hospital_id) if hospital_id is not None else None
        if hospital_id is not None and hid is None:
            raise ValueError("hospital_id is not a valid id")
        rows = self._items("/maintenance-records", params=[
            ("hospital_id", hid), ("performed_from", _at(date_from)),
            ("performed_to", _at(date_to + timedelta(days=1)) if date_to else None)])
        if department:
            rows = [r for r in rows if _same((r.get("device") or {}).get("department_name"), department)]
        events = self._events(rows)
        counts = {"total": len(events), "preventive": sum(e.maintenance_type == "preventive" for e in events),
                  "corrective": sum(e.maintenance_type == "corrective" for e in events)}
        other = len(events) - counts["preventive"] - counts["corrective"]
        return {**counts, "other_types": other} if other else counts

    # ---- tickets ------------------------------------------------------------------------------------------
    def search_tickets(self, query: str, limit: int = 20) -> List[TicketContext]:
        q = _text(query, "query")
        if not q:
            return []
        rows = self._items("/tickets", params=[("q", q)], limit=max(1, min(int(limit), PAGE_SIZE)), complete=False)
        return self._map(self._ticket, rows)

    def get_ticket(self, ticket_id: str) -> Optional[TicketContext]:
        tid = _uuid(ticket_id)
        if tid is None:
            return None
        row = self._one("/tickets/{id}", tid)
        return None if row is None else self._map(self._ticket, [row])[0]

    def get_device_tickets(self, device_id: str) -> List[TicketContext]:
        did = _uuid(device_id)
        return [] if did is None else self._map(self._ticket, self._items("/devices/{id}/tickets", did))

    def get_open_tickets(self, hospital_id: Optional[str] = None,
                         department: Optional[str] = None) -> List[TicketContext]:
        hid = self._hospital(hospital_id)
        rows = self._items("/tickets", params=[*(("status", s) for s in OPEN_STATUSES), ("hospital_id", hid)])
        if department:
            rows = [t for t in rows if _same((t.get("device") or {}).get("department_name"), department)]
        return self._map(self._ticket, rows)

    def get_resolved_tickets(self, hospital_id: Optional[str] = None,
                             date_from: Optional[date] = None) -> List[TicketContext]:
        hid = self._hospital(hospital_id)
        tickets = self._map(self._ticket, self._items(
            "/tickets", params=[*(("status", s) for s in RESOLVED_STATUSES), ("hospital_id", hid)]))
        if date_from:
            tickets = [t for t in tickets if t.resolved_at and t.resolved_at.date() >= date_from]
        return tickets

    def get_ticket_statistics(self, priority: Optional[str] = None, status: Optional[str] = None,
                              department: Optional[str] = None, date_from: Optional[date] = None,
                              date_to: Optional[date] = None) -> dict:
        rows = self._items("/tickets", params=[
            ("priority", priority), ("status", status), ("created_from", _at(date_from)),
            ("created_to", _at(date_to + timedelta(days=1)) if date_to else None)])
        if department:
            rows = [t for t in rows if _same((t.get("device") or {}).get("department_name"), department)]
        by_status: Dict[str, int] = {}
        for t in rows:
            by_status[t.get("status")] = by_status.get(t.get("status"), 0) + 1
        return {"total": len(rows), "by_status": by_status}

    # ---- risk ---------------------------------------------------------------------------------------------
    def get_risk_history(self, device_id: str) -> List[RiskContext]:
        did = _uuid(device_id)
        if did is None:
            return []
        history = self._map(self._risk, self._items("/devices/{id}/risk-assessments", did))
        return sorted(history, key=lambda r: r.assessed_at)

    def get_device_risk(self, device_id: str) -> Optional[RiskContext]:
        history = self.get_risk_history(device_id)
        return history[-1] if history else None

    def get_high_risk_devices(self) -> List[DeviceContext]:
        return self.get_devices_by_risk("high")

    def get_critical_risk_devices(self) -> List[DeviceContext]:
        return self.get_devices_by_risk("critical")

    def get_risk_statistics(self, hospital_id: Optional[str] = None) -> dict:
        body = self._summary("/risk-assessments/summary", hospital_id)
        by_level = body.get("by_level")
        if not isinstance(by_level, dict) or not all(isinstance(v, int) for v in by_level.values()):
            raise BackendDataUnavailable("The data service answer could not be read.")
        return dict(by_level)

    # ---- QA -----------------------------------------------------------------------------------------------
    def get_device_qa_history(self, device_id: str) -> List[QAContext]:
        did = _uuid(device_id)
        if did is None:
            return []
        records = self._map(self._qa, self._items("/devices/{id}/qa-records", did))
        return sorted(records, key=lambda q: q.performed_at, reverse=True)

    def get_calibration_history(self, device_id: str) -> List[QAContext]:
        did = _uuid(device_id)
        if did is None:
            return []
        records = self._map(self._qa, self._items("/devices/{id}/qa-records", did,
                                                  params=[("record_type", "calibration")]))
        return sorted(records, key=lambda q: q.performed_at, reverse=True)

    def get_failed_qa_records(self, hospital_id: Optional[str] = None) -> List[QAContext]:
        hid = self._hospital(hospital_id)
        return self._map(self._qa, self._items("/qa-records", params=[("status", "fail"), ("hospital_id", hid)]))

    def get_upcoming_calibrations(self, within_days: int = 30) -> List[QAContext]:
        days = int(within_days)
        if not 0 <= days <= 365:
            raise ValueError("within_days must be between 0 and 365")
        return self._map(self._qa, self._items("/qa-records/due", params=[
            ("within_days", days), ("record_type", "calibration"), ("include_overdue", False)]))

    def get_qa_statistics(self, hospital_id: Optional[str] = None) -> dict:
        body = self._summary("/qa-records/summary", hospital_id)
        if not isinstance(body.get("total"), int) or not isinstance(body.get("by_status"), dict):
            raise BackendDataUnavailable("The data service answer could not be read.")
        return {"total": body["total"], "by_status": dict(body["by_status"]), "by_type": dict(body.get("by_type") or {})}

    # ---- inventory ----------------------------------------------------------------------------------------
    def get_part_inventory(self, hospital_id: str, part_name: Optional[str] = None) -> List[InventoryContext]:
        hid = self._hospital(hospital_id, required=True)
        return self._map(self._inventory, self._items("/inventory", params=[
            ("hospital_id", hid), ("q", _text(part_name, "part_name") or None)]))

    def get_low_stock_parts(self, hospital_id: str) -> List[InventoryContext]:
        hid = self._hospital(hospital_id, required=True)
        return self._map(self._inventory, self._items("/inventory", params=[("hospital_id", hid),
                                                                            ("low_stock", True)]))

    def get_part_usage(self, part_id: str, date_from: Optional[date] = None) -> List[MaintenanceEvent]:
        pid = _uuid(part_id)
        if pid is None:
            return []
        usage = self._items("/part-usage", params=[("part_id", pid), ("performed_from", _at(date_from))])
        wanted = {u.get("maintenance_record_id") for u in usage}
        devices = sorted({d for d in (_uuid(u.get("device_id")) for u in usage) if d})
        if len(devices) > 10:
            raise BackendDataUnavailable("There are too many records to answer this exactly.")
        events: List[MaintenanceEvent] = []
        for did in devices:  # the usage lines carry no description or type: read them from the device's records
            events.extend(e for e in self.get_maintenance_history(did, date_from=date_from) if e.record_id in wanted)
        return sorted(events, key=lambda e: e.performed_at, reverse=True)

    def get_inventory_statistics(self, hospital_id: str) -> dict:
        rows = self.get_part_inventory(hospital_id)
        return {"total_parts_tracked": len(rows), "low_stock_count": sum(r.below_reorder_threshold for r in rows),
                "total_units_on_hand": sum(r.quantity_on_hand for r in rows)}

    # ---- helpers ------------------------------------------------------------------------------------------
    @staticmethod
    def _hospital(hospital_id: Optional[str], required: bool = False) -> Optional[str]:
        if hospital_id is None:
            if required:
                raise ValueError("hospital_id is required")
            return None
        hid = _uuid(hospital_id)
        if hid is None:
            raise ValueError("hospital_id is not a valid id")
        return hid

    def _summary(self, route: str, hospital_id: Optional[str]) -> dict:
        body = None
        try:
            body = self._get(route, None, [("hospital_id", self._hospital(hospital_id))])
        except _NotFound:
            pass
        if not isinstance(body, dict):
            raise BackendDataUnavailable("The data service answer could not be read.")
        return body
