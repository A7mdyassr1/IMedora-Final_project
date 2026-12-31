"""Access-log privacy: no query values, tokens, headers or bodies in any request log line
(app/core/request_logging.py). Runs without a database (unauthenticated requests stop at 401)."""
import logging
import re

import pytest
from fastapi.testclient import TestClient

from app.core.request_logging import REDACTED, AccessLogRedactionFilter, redact_query
from app.main import create_app

SECRET_Q = "PATIENT-SECRET-SEARCH-81"
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.TOKEN-SECRET-82"


@pytest.fixture
def client():
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _lines(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "app.access"]


def test_a_request_line_has_id_method_template_status_and_timing_only(client, caplog):
    with caplog.at_level(logging.INFO):
        r = client.get(f"/api/v1/devices/3f9a1c2b-0000-0000-0000-000000000000?q={SECRET_Q}&page_size=5",
                       headers={"Authorization": f"Bearer {TOKEN}", "X-Request-ID": "client-chosen"})
    assert r.status_code == 401
    rid = r.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", rid)                         # server-generated, never the client's
    [line] = _lines(caplog)
    assert re.fullmatch(rf"request id={rid} method=GET route=/api/v1/devices/\{{device_id\}} status=401 "
                        r"duration_ms=\d+", line), line
    text = caplog.text
    assert SECRET_Q not in text and TOKEN not in text and "client-chosen" not in text
    assert "3f9a1c2b-0000" not in line                                # the template, not the concrete path


def test_health_and_unmatched_routes(client, caplog):
    with caplog.at_level(logging.INFO):
        client.get("/health")
        client.get(f"/no/such/{SECRET_Q}?x={SECRET_Q}")
    health, missing = _lines(caplog)
    assert "route=/health status=200" in health
    assert "route=unmatched status=404" in missing and SECRET_Q not in caplog.text


def test_post_bodies_are_never_logged(client, caplog):
    with caplog.at_level(logging.DEBUG):
        client.post("/api/v1/auth/login", json={"identifier": "someone@x.test", "password": "BODY-SECRET-83"})
    assert "BODY-SECRET-83" not in caplog.text and "someone@x.test" not in caplog.text
    assert any("route=/api/v1/auth/login" in line for line in _lines(caplog))


@pytest.mark.parametrize("raw, expected", [
    ("/api/v1/devices?q=secret&page_size=5", f"/api/v1/devices?q={REDACTED}&page_size={REDACTED}"),
    ("/api/v1/tickets?status=open&status=assigned", f"/api/v1/tickets?status={REDACTED}&status={REDACTED}"),
    ("/api/v1/devices", "/api/v1/devices"),
    ("/x?%0Aforged%3Dline=1", f"/x?[invalid]={REDACTED}"),
    ("/x?justtext", f"/x?justtext={REDACTED}"),
])
def test_query_values_are_redacted(raw, expected):
    assert redact_query(raw) == expected


def test_uvicorn_access_records_are_redacted():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1:5000", "GET", f"/api/v1/devices?q={SECRET_Q}", "1.1", 200), None)
    assert AccessLogRedactionFilter().filter(record) is True
    message = record.getMessage()
    assert SECRET_Q not in message and f"/api/v1/devices?q={REDACTED}" in message


def test_the_filter_is_installed_on_uvicorns_access_logger(client):
    assert any(isinstance(f, AccessLogRedactionFilter) for f in logging.getLogger("uvicorn.access").filters)


@pytest.fixture
def boom_client():
    """Built in a fixture: create_app() installs the log handlers, which must happen before caplog attaches."""
    app = create_app()

    @app.get("/boom/{item}")
    def boom(item: str):
        raise RuntimeError("x")

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_unhandled_errors_log_the_route_template_not_the_path(boom_client, caplog):
    with caplog.at_level(logging.ERROR):
        assert boom_client.get(f"/boom/{SECRET_Q}?q={SECRET_Q}").status_code == 500
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert "Unhandled exception on GET /boom/{item}" in errors
    assert all(SECRET_Q not in m for m in errors)


def test_http_client_libraries_never_log_urls_at_info(client):
    # httpx logs every request's full URL (query included) at INFO; the API keeps them at WARNING.
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name
