"""Decision 7 - BackendDataProvider (ai/services/data/backend_provider.py): the AI reads hospital data back through
the backend API with the request's read-only data token.

No network: an httpx.MockTransport plays the backend, answering with the backend's real response shapes
(backend/app/schemas). The backend's own allowlist (backend/app/core/ai_data_access.py, standard library only) is
loaded from its file, so every request this provider makes is checked against the routes and query parameters the
backend will actually accept.
"""
import importlib.util
import json
import logging
import pickle
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import pytest
from fastapi.testclient import TestClient

from ai.integration.handler import build_request_handler
from ai.models.agent import ToolErrorCode
from ai.security.testing import LocalContextIssuer, grant
from ai.service.app import CHAT_PATH, CONTEXT_HEADER, DATA_TOKEN_HEADER, create_app
from ai.services.data.backend_provider import (
    BackendDataProvider, BackendDataUnavailable, BackendProviderConfigError, DataCredential, validate_base_url,
)
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_http_service import (  # noqa: F401  (fixtures)
    NO_MORE_TOOLS, backend_key, client, hermetic, make_token, plan, service_of, wiring,
)
from ai.tools.registry import build_registry

BACKEND_ALLOWLIST = Path(__file__).resolve().parents[2] / "backend" / "app" / "core" / "ai_data_access.py"
if not BACKEND_ALLOWLIST.exists():  # pragma: no cover - the AI package without the backend next to it
    pytest.skip("backend/app/core/ai_data_access.py is not present", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("imedora_backend_ai_data_access", BACKEND_ALLOWLIST)
backend_rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backend_rules)

BASE = "http://backend:8000"
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.SECRETSIGNATURE-ai-data-77"
CID = "bk-" + "a" * 32
ORG, H1, H2 = (str(uuid.uuid5(uuid.NAMESPACE_DNS, n)) for n in ("org", "h1", "h2"))
DEV1, DEV2, TICKET, PART, CAT = (str(uuid.uuid5(uuid.NAMESPACE_DNS, n)) for n in ("d1", "d2", "t1", "p1", "c1"))
NOW = "2026-11-20T10:00:00Z"


# ---- the fake backend (response shapes of backend/app/schemas) ----------------------------------------------
def device(did=DEV1, hospital=H1, **kw):
    return {"id": did, "organization_id": ORG, "hospital_id": hospital, "hospital_name": "Hospital One",
            "department_id": str(uuid.uuid4()), "department_name": "ICU", "location_id": None, "location": "Bed 4",
            "device_model_id": str(uuid.uuid4()), "model_name": "V60", "manufacturer_id": str(uuid.uuid4()),
            "manufacturer_name": "Philips", "category_id": CAT, "category_name": "Ventilator", "device_code": "DEV-1",
            "name": "ICU ventilator", "serial_number": "SN1", "qr_identifier": "QR-1", "status": "active",
            "criticality": "critical", "current_risk_level": "high", "installation_date": "2020-01-01",
            "warranty_expiry": None, "next_maintenance_due_date": "2026-12-01", "is_archived": False,
            "created_at": NOW, "updated_at": NOW, **kw}


def ref(did=DEV1):
    return {"id": did, "device_code": "DEV-1", "name": "ICU ventilator", "department_id": str(uuid.uuid4()),
            "department_name": "ICU", "is_archived": False, "current_risk_level": "high"}


PERSON = {"id": str(uuid.uuid4()), "name": "Sam Tech", "role": "technician"}


def record(kind="preventive", hospital=H1, did=DEV1, rid=None):
    return {"id": rid or str(uuid.uuid4()), "device": ref(did), "hospital_id": hospital,
            "maintenance_type": {"id": str(uuid.uuid4()), "name": kind}, "ticket_id": None, "ticket_number": None,
            "schedule_id": None, "performed_by": PERSON, "description": f"{kind} work", "performed_at": NOW,
            "parts": [{"id": str(uuid.uuid4()), "part": {"id": PART, "name": "Filter", "part_number": "F-1",
                                                          "unit": "pc"}, "quantity": 1, "created_at": NOW,
                       "updated_at": NOW}],
            "created_at": NOW, "updated_at": NOW}


RECORD_ID = str(uuid.uuid4())


def schedule(kind="preventive", due="2026-12-01"):
    return {"id": str(uuid.uuid4()), "device": ref(), "hospital_id": H1,
            "maintenance_type": {"id": str(uuid.uuid4()), "name": kind}, "frequency_days": 90, "next_due_date": due,
            "last_performed_date": "2026-09-01", "is_active": True, "is_overdue": False, "created_at": NOW,
            "updated_at": NOW}


def ticket(status="open", hospital=H1, tid=TICKET):
    return {"id": tid, "number": "TKT-1", "status": status, "priority": "high", "category": "malfunction",
            "description": "Alarm sounds", "device": {k: ref()[k] for k in ("id", "device_code", "name",
                                                                           "department_id", "department_name")},
            "hospital_id": hospital, "reported_by": PERSON, "assignees": [{**PERSON, "assigned_at": NOW}],
            "is_deleted": False, "created_at": NOW, "updated_at": NOW,
            "resolved_at": NOW if status in ("resolved", "closed") else None}


def risk(level="high", at=NOW):
    return {"id": str(uuid.uuid4()), "device": ref(), "hospital_id": H1, "risk_level": level, "notes": None,
            "assessed_at": at, "assessed_by": PERSON, "created_at": NOW, "updated_at": NOW}


def qa(record_type="calibration", status="pass"):
    return {"id": str(uuid.uuid4()), "device": ref(), "hospital_id": H1, "record_type": record_type,
            "status": status, "findings": None, "performed_at": NOW, "next_due_date": "2026-12-10",
            "performed_by": PERSON, "created_at": NOW, "updated_at": NOW}


def inventory(qty=2, threshold=5):
    return {"id": str(uuid.uuid4()), "hospital": {"id": H1, "name": "Hospital One", "code": "H1"},
            "part": {"id": PART, "name": "Filter", "part_number": "F-1", "unit": "pc"}, "quantity_on_hand": qty,
            "reorder_threshold": threshold, "is_low_stock": qty <= threshold, "created_at": NOW, "updated_at": NOW}


def page(items, total=None):
    return {"items": items, "total": len(items) if total is None else total, "page": 1, "page_size": 100}


def routes():
    usage = {"id": str(uuid.uuid4()), "part": {"id": PART, "name": "Filter", "part_number": "F-1", "unit": "pc"},
             "quantity": 1, "maintenance_record_id": RECORD_ID, "hospital_id": H1, "device_id": DEV1,
             "ticket_id": None, "ticket_number": None, "performed_at": NOW, "created_at": NOW}
    return {
        "/devices": lambda q: page([device()]),
        f"/devices/{DEV1}": lambda q: device(),
        "/device-categories": lambda q: page([{"id": CAT, "name": "Ventilator"}]),
        "/maintenance-records": lambda q: page([record("preventive", rid=RECORD_ID), record("corrective")]),
        f"/devices/{DEV1}/maintenance-schedules": lambda q: page([schedule(due="2027-01-01"), schedule()]),
        "/tickets": lambda q: page([ticket(q.get("status", "open"))]),
        f"/tickets/{TICKET}": lambda q: {**ticket(), "timeline": [], "attachments": []},
        f"/devices/{DEV1}/tickets": lambda q: page([ticket()]),
        f"/devices/{DEV1}/risk-assessments": lambda q: page([risk("high"), risk("low", "2025-01-01T00:00:00Z")]),
        "/risk-assessments/summary": lambda q: {"total": 3, "by_level": {"low": 1, "medium": 0, "high": 1,
                                                                         "critical": 0, "unassessed": 1},
                                                "hospital_id": H1, "include_archived": False},
        f"/devices/{DEV1}/qa-records": lambda q: page([qa(q.get("record_type", "inspection"))]),
        "/qa-records": lambda q: page([qa(status="fail")]),
        "/qa-records/due": lambda q: {**page([{**qa(), "due_status": "upcoming", "days_until_due": 9}]),
                                      "today": "2026-12-01", "within_days": 30, "include_overdue": False},
        "/qa-records/summary": lambda q: {"total": 2, "by_status": {"pass": 1, "fail": 1, "pending": 0},
                                          "by_type": {"inspection": 1, "calibration": 1, "compliance": 0},
                                          "hospital_id": H1, "include_archived": False},
        "/inventory": lambda q: page([inventory()]),
        "/part-usage": lambda q: page([usage]),
    }


class FakeBackend:
    def __init__(self, override=None):
        self.requests = []
        self.override = override

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.override is not None:
            result = self.override(request)
            if result is not None:
                return result
        path = request.url.path
        assert path.startswith("/api/v1/")
        handler = routes().get(path[len("/api/v1"):])
        if handler is None:
            return httpx.Response(404, json={"error": {"code": "not_found", "message": "x"}})
        return httpx.Response(200, json=handler(dict(parse_qsl(request.url.query.decode()))))


def provider(fake=None, credential=True, **kw):
    fake = fake if fake is not None else FakeBackend()
    root = BackendDataProvider(BASE, transport=httpx.MockTransport(fake), **kw)
    return root.for_request(DataCredential(TOKEN, CID) if credential else None), fake


ALL_CALLS = [
    ("search_devices", ("ventilator",)), ("list_devices", ()), ("get_device", (DEV1,)), ("get_device_profile", (DEV1,)),
    ("get_devices_by_status", ("active",)), ("get_devices_by_risk", ("high",)),
    ("get_devices_by_category", ("Ventilator",)), ("get_devices_by_department", ("ICU",)),
    ("get_maintenance_history", (DEV1, date(2026, 1, 1), date(2026, 12, 31))), ("get_last_maintenance", (DEV1,)),
    ("get_next_maintenance", (DEV1,)), ("get_preventive_maintenance_status", (DEV1,)),
    ("get_corrective_maintenance_history", (DEV1,)), ("get_maintenance_statistics", (H1, "ICU")),
    ("search_tickets", ("alarm",)), ("get_ticket", (TICKET,)), ("get_device_tickets", (DEV1,)),
    ("get_open_tickets", (H1,)), ("get_resolved_tickets", (H1, date(2026, 1, 1))),
    ("get_ticket_statistics", ("high", "open", None, date(2026, 1, 1), date(2026, 12, 31))),
    ("get_device_risk", (DEV1,)), ("get_risk_history", (DEV1,)), ("get_high_risk_devices", ()),
    ("get_critical_risk_devices", ()), ("get_risk_statistics", (H1,)), ("get_device_qa_history", (DEV1,)),
    ("get_calibration_history", (DEV1,)), ("get_failed_qa_records", (H1,)), ("get_upcoming_calibrations", (30,)),
    ("get_qa_statistics", (H1,)), ("get_part_inventory", (H1, "filter")), ("get_low_stock_parts", (H1,)),
    ("get_part_usage", (PART, date(2026, 1, 1))), ("get_inventory_statistics", (H1,)),
]


# ---- mapping --------------------------------------------------------------------------------------------
def test_every_interface_method_is_covered():
    from ai.services.data.base import DataProvider
    assert {n for n, _ in ALL_CALLS} | {"get_devices_by_location"} == set(DataProvider.__abstractmethods__)


@pytest.mark.parametrize("name, args", ALL_CALLS, ids=[n for n, _ in ALL_CALLS])
def test_each_method_maps_the_backend_records(name, args):
    p, _ = provider()
    result = getattr(p, name)(*args)
    assert result not in (None, [], {}), name
    for item in result if isinstance(result, list) else [result]:
        hospital = getattr(item, "hospital_id", None)
        assert hospital in (None, H1) or isinstance(item, (int, str)), (name, item)


def test_selected_values():
    p, _ = provider()
    profile = p.get_device(DEV1)
    assert (profile.manufacturer, profile.category, profile.criticality, profile.hospital_id) == \
        ("Philips", "Ventilator", "critical", H1)
    assert p.get_device_risk(DEV1).risk_level == "high"                       # the latest, not the oldest
    assert [r.risk_level for r in p.get_risk_history(DEV1)] == ["low", "high"]  # oldest first
    assert p.get_next_maintenance(DEV1).next_due_date == "2026-12-01"         # the soonest active schedule
    assert [e.maintenance_type for e in p.get_corrective_maintenance_history(DEV1)] == ["corrective"]
    assert p.get_maintenance_statistics(H1) == {"total": 2, "preventive": 1, "corrective": 1}
    assert p.get_inventory_statistics(H1) == {"total_parts_tracked": 1, "low_stock_count": 1, "total_units_on_hand": 2}
    assert [e.record_id for e in p.get_part_usage(PART)] == [RECORD_ID]
    assert p.get_risk_statistics(H1)["unassessed"] == 1
    ticket_ = p.get_ticket(TICKET)
    assert (ticket_.problem_description, ticket_.assigned_technicians) == ("Alarm sounds", ["Sam Tech"])


def test_location_is_reported_as_unavailable_not_guessed():
    p, fake = provider()
    with pytest.raises(NotImplementedError):
        p.get_devices_by_location("Bed 4")
    assert fake.requests == []


# ---- compatibility with the backend's real allowlist -------------------------------------------------------
def _template(path: str) -> str:
    rel = path[len("/api/v1"):]
    for real in backend_rules._ROUTES:
        if backend_rules._PATTERNS[real].fullmatch(rel):
            return real
    raise AssertionError(f"route not on the backend allowlist: {rel}")


def test_every_request_is_one_the_backend_allows():
    p, fake = provider()
    for name, args in ALL_CALLS:
        getattr(p, name)(*args)
    seen_routes = set()
    for r in fake.requests:
        assert r.method == "GET" and r.url.host == "backend" and r.url.port == 8000 and r.content == b""
        template = _template(r.url.path)
        seen_routes.add(template)
        names = {k for k, _ in parse_qsl(r.url.query.decode())}
        assert backend_rules.route_allowed("/api/v1", template, r.url.path, names), (template, names)
        assert r.headers["authorization"] == f"Bearer {TOKEN}"
        assert r.headers["x-correlation-id"] == CID
        assert DATA_TOKEN_HEADER.lower() not in r.headers and "cookie" not in r.headers
    assert seen_routes == set(backend_rules._ROUTES)                           # no allowed route is unused


@pytest.mark.parametrize("bad", ["../users", "dev-001", f"{DEV1}/../../users", "", None, 7])
def test_ids_that_cannot_be_uuids_never_reach_the_backend(bad):
    p, fake = provider()
    assert p.get_device(bad) is None and p.get_ticket(bad) is None
    assert p.get_device_tickets(bad) == [] and p.get_risk_history(bad) == [] and p.get_part_usage(bad) == []
    assert fake.requests == []


# ---- failures fail closed ---------------------------------------------------------------------------------
@pytest.mark.parametrize("status", [401, 429, 500, 502, 503, 400, 422, 302])
def test_refusals_and_errors_are_unavailable(status, caplog):
    fake = FakeBackend(lambda r: httpx.Response(status, headers={"location": "http://evil/"},
                                                json={"error": {"code": "x", "message": f"SECRET {TOKEN}"}}))
    p, _ = provider(fake)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(BackendDataUnavailable) as exc:
            p.get_device(DEV1)
    assert TOKEN not in str(exc.value) and BASE not in str(exc.value) and TOKEN not in caplog.text
    assert len(fake.requests) == 1                                           # no redirect followed, no retry


@pytest.mark.parametrize("status", [403, 404])
def test_403_and_404_are_not_found(status):
    p, _ = provider(FakeBackend(lambda r: httpx.Response(status, json={"error": {"code": "not_found"}})))
    assert p.get_device(DEV1) is None and p.get_device_tickets(DEV1) == [] and p.search_devices("x") == []


def test_timeouts_and_connection_failures(caplog):
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)
    p, fake = provider(FakeBackend(timeout))
    with pytest.raises(BackendDataUnavailable):
        p.get_device(DEV1)
    assert len(fake.requests) == 1                                           # a sent request is never repeated

    def refused(request):
        raise httpx.ConnectError("refused", request=request)
    p, fake = provider(FakeBackend(refused))
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(BackendDataUnavailable):
            p.get_device(DEV1)
    assert len(fake.requests) == 2                                           # one retry: it never connected
    assert TOKEN not in caplog.text


def test_oversized_and_malformed_answers_are_unavailable():
    p, _ = provider(FakeBackend(lambda r: httpx.Response(200, content=b"x" * 5000)), max_response_bytes=4096)
    with pytest.raises(BackendDataUnavailable):
        p.get_device(DEV1)
    p, _ = provider(FakeBackend(lambda r: httpx.Response(200, content=b"{not json")))
    with pytest.raises(BackendDataUnavailable):
        p.get_device(DEV1)
    p, _ = provider(FakeBackend(lambda r: httpx.Response(200, json={"id": DEV1})))        # fields missing
    with pytest.raises(BackendDataUnavailable):
        p.get_device(DEV1)


def test_the_call_budget_is_enforced_per_request():
    root = BackendDataProvider(BASE, transport=httpx.MockTransport(FakeBackend()), max_calls=2)
    first = root.for_request(DataCredential(TOKEN, CID))
    first.get_device(DEV1)
    first.get_device(DEV1)
    with pytest.raises(BackendDataUnavailable, match="limit"):
        first.get_device(DEV1)
    second = root.for_request(DataCredential(TOKEN, "bk-" + "b" * 32))      # a new request has its own budget
    assert second.get_device(DEV1) is not None


def test_without_a_credential_nothing_is_read():
    p, fake = provider(credential=False)
    with pytest.raises(BackendDataUnavailable):
        p.get_device(DEV1)
    assert fake.requests == []


def test_statistics_never_come_from_a_truncated_list():
    many = FakeBackend(lambda r: httpx.Response(200, json=page([record()], total=5000))
                       if r.url.path.endswith("/maintenance-records") else None)
    p, _ = provider(many, max_pages=2)
    with pytest.raises(BackendDataUnavailable, match="too many"):
        p.get_maintenance_statistics(H1)


# ---- the credential and the configuration ------------------------------------------------------------------
def test_the_credential_cannot_leak():
    c = DataCredential(TOKEN, CID)
    assert TOKEN not in repr(c) and TOKEN not in str(c) and TOKEN not in f"{c}"
    with pytest.raises(TypeError):
        pickle.dumps(c)
    with pytest.raises(AttributeError):
        c._token = "x"


@pytest.mark.parametrize("token, cid", [("", CID), ("a b.c.d", CID), ("x" * 5000 + ".a.b", CID), (TOKEN, "req-1"),
                                        (TOKEN, "bk-" + "a" * 31), (None, CID), (TOKEN, None), ("abc", CID)])
def test_unusable_credentials_are_refused(token, cid):
    with pytest.raises(ValueError):
        DataCredential(token, cid)


@pytest.mark.parametrize("url", [None, "", "ftp://backend", "backend:8000", "http://u:p@backend", "http://backend/api",
                                 "http://backend?x=1", "http://backend#f", "http://"])
def test_only_a_plain_base_url_is_accepted(url):
    with pytest.raises(BackendProviderConfigError) as exc:
        validate_base_url(url)
    assert "u:p" not in str(exc.value)


def test_base_url_normal_form():
    assert validate_base_url("http://backend:8000/") == "http://backend:8000"
    assert validate_base_url("https://api.imedora.local") == "https://api.imedora.local"


# ---- inside the AI: scope still applies, failures are safe tool results ------------------------------------
def _session(fake, credential=True, hospitals=(H1,)):
    issuer = LocalContextIssuer()
    trusted = issuer.trusted(organization_id=ORG, correlation_id=CID,
                             hospitals=[grant(h, organization_id=ORG) for h in hospitals])
    root = BackendDataProvider(BASE, transport=httpx.MockTransport(fake))
    registry = build_registry(root)
    return registry.session(trusted, data_credential=DataCredential(TOKEN, CID) if credential else None)


def test_the_hospital_filter_still_drops_records_the_backend_should_not_have_sent():
    leaky = FakeBackend(lambda r: httpx.Response(200, json=page([device(), device(DEV2, H2)]))
                        if r.url.path == "/api/v1/devices" else None)
    result = _session(leaky).execute("get_devices_by_status", {"status": "active"})
    assert result.success and [i["device_id"] for i in result.data["items"]] == [DEV1]


def test_tool_results_for_refusals_are_safe_and_honest():
    refused = _session(FakeBackend(lambda r: httpx.Response(401, json={"error": {"code": "unauthorized"}})))
    result = refused.execute("get_device", {"device_id": DEV1})
    assert (result.success, result.error_code) == (False, ToolErrorCode.SERVICE_UNAVAILABLE)
    assert TOKEN not in (result.error or "") and BASE not in (result.error or "")
    missing = _session(FakeBackend(lambda r: httpx.Response(404, json={"error": {"code": "not_found"}})))
    result = missing.execute("get_device", {"device_id": DEV1})
    assert result.success and result.data["found"] is False and result.error_code == ToolErrorCode.DATA_NOT_FOUND
    no_token = _session(FakeBackend(), credential=False).execute("get_device", {"device_id": DEV1})
    assert (no_token.success, no_token.error_code) == (False, ToolErrorCode.SERVICE_UNAVAILABLE)


def test_the_handler_binds_the_data_token_to_the_verified_correlation_id():
    fake = FakeBackend()
    issuer = LocalContextIssuer()
    answers = [plan(("get_device", {"device_id": DEV1})), NO_MORE_TOOLS]
    llm = MockLLMService(handler=lambda prompt, system: answers.pop(0) if "Decide which tools" in prompt and answers
                         else "The ventilator is active.")
    handler = build_request_handler(issuer.verifier(), llm=llm,
                                    provider=BackendDataProvider(BASE, transport=httpx.MockTransport(fake)))
    context = issuer.token(organization_id=ORG, correlation_id=CID, hospitals=[grant(H1, organization_id=ORG)])
    result = handler.handle({"question": "Status of the ventilator?"}, context, TOKEN)
    assert result.status.value == "SUCCESS", result
    assert fake.requests and all(r.headers["x-correlation-id"] == CID for r in fake.requests)
    assert TOKEN not in json.dumps(result.public_dict()) and TOKEN not in llm_text(llm)


def llm_text(llm) -> str:
    return " ".join((c["prompt"] or "") + (c["system"] or "") for c in llm.calls)


def test_an_unusable_data_token_is_dropped_and_data_stays_unavailable():
    fake = FakeBackend()
    issuer = LocalContextIssuer()
    handler = build_request_handler(issuer.verifier(), llm=MockLLMService(),
                                    provider=BackendDataProvider(BASE, transport=httpx.MockTransport(fake)))
    context = issuer.token(organization_id=ORG, correlation_id="req-not-a-backend-id",
                           hospitals=[grant(H1, organization_id=ORG)])
    handler.handle({"question": "Status?"}, context, TOKEN)            # cid does not bind: the token is dropped
    assert fake.requests == []


# ---- the HTTP entry point ---------------------------------------------------------------------------------
class Capture:
    def __init__(self):
        self.seen = []

    def handle(self, payload, token, data_token=None):
        self.seen.append(data_token)
        from ai.agents.orchestrator import OrchestrationResult
        from ai.models.agent import ExecutionStatus
        return OrchestrationResult(correlation_id="c", status=ExecutionStatus.SUCCESS, message="ok")


def test_the_http_service_passes_one_data_token_through(client, backend_key):
    capture = Capture()
    service_of(client).runtime.handler = capture
    r = client.post(CHAT_PATH, json={"question": "q"}, headers={CONTEXT_HEADER: make_token(backend_key),
                                                                DATA_TOKEN_HEADER: TOKEN})
    assert r.status_code == 200 and capture.seen == [TOKEN] and TOKEN not in r.text
    r = client.post(CHAT_PATH, json={"question": "q"}, headers={CONTEXT_HEADER: make_token(backend_key)})
    assert r.status_code == 200 and capture.seen == [TOKEN, None]


@pytest.mark.parametrize("headers", [[(DATA_TOKEN_HEADER, TOKEN), (DATA_TOKEN_HEADER, TOKEN)],
                                     [(DATA_TOKEN_HEADER, "x" * 5000)]])
def test_repeated_or_oversized_data_tokens_are_400(client, backend_key, headers, caplog):
    capture = Capture()
    service_of(client).runtime.handler = capture
    with caplog.at_level(logging.DEBUG):
        r = client.post(CHAT_PATH, json={"question": "q"},
                        headers=[(CONTEXT_HEADER, make_token(backend_key)), *headers])
    assert r.status_code == 400 and r.json()["error_code"] == "INVALID_DATA_TOKEN_HEADER" and capture.seen == []
    assert TOKEN not in caplog.text


def test_a_data_token_never_authenticates_on_its_own(client):
    r = client.post(CHAT_PATH, json={"question": "q"}, headers={DATA_TOKEN_HEADER: TOKEN})
    assert r.status_code == 401


def test_the_model_is_not_offered_tools_the_backend_cannot_answer():
    p, _ = provider()
    names = {s["name"] for s in build_registry(p).describe()}
    assert "get_devices_by_location" not in names and "search_devices" in names
    assert _session(FakeBackend()).execute("get_devices_by_location", {"location": "Bed 4"}).success is False
    from ai.agents.catalog import build_agent_registry
    build_agent_registry().validate_tools(build_registry(p))  # the chatbot's own list still names it: not a typo
    from ai.services.data.mock_provider import MockDataProvider
    assert "get_devices_by_location" in {s["name"] for s in build_registry(MockDataProvider()).describe()}


@pytest.mark.parametrize("credential, code", [(False, "DATA_ACCESS_DISABLED"), (True, "AGENT_EXECUTION_FAILED")])
def test_no_data_access_is_reported_differently_from_a_failing_backend(credential, code):
    import json
    from ai.agents.chatbot import ChatbotAgent
    from ai.services.llm.mock_llm import MockLLMService

    fake = FakeBackend()
    fake.__class__ = type("Down", (FakeBackend,), {"__call__": lambda self, request: httpx.Response(503)})
    session = _session(fake, credential=credential)
    llm = MockLLMService(responses=[json.dumps({"tool_calls": [{"tool": "search_devices", "arguments": {}}]}),
                                    json.dumps({"tool_calls": []})])
    result = ChatbotAgent(llm, session.registry, context=session.trusted, session=session).run("What devices do we have?")
    assert (result.success, result.status.value, result.error_code) == (False, "SERVICE_UNAVAILABLE", code)
