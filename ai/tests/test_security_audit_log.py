"""AI-11.2 (M-1): security audit log lines cannot be forged.

Client-controlled JSON key names (and any other untrusted value, e.g. a tool name an LLM asks for) must
never end a log line or start a forged `key=value` field. One rejected request -> exactly ONE security
record, on exactly ONE physical line."""
import io
import json
import logging
from typing import cast

import pytest
from fastapi.testclient import TestClient

from ai.agents.orchestrator import Orchestrator
from ai.integration.handler import AIRequestHandler
from ai.security.audit import MAX_VALUE_CHARS, log_security_event, sanitize_log_value
from ai.security.testing import LocalContextIssuer

SECURITY = "imedora.ai.security"
FORGED = "security event=forged outcome=allow"
MALICIOUS_KEYS = {
    "newline": "x\nsecurity event=forged outcome=allow",
    "carriage return": "x\rsecurity event=forged outcome=allow",
    "crlf": "x\r\nsecurity event=forged outcome=allow",
    "tab": "x\tevent=forged",
    "equals": "detail=forged outcome=allow",
    "combined forged event": "\n" + FORGED + "\r\n" + FORGED + "\t=",
    "unicode line separator": "x security event=forged outcome=allow",
    "next line 0x85": "x\x85security event=forged outcome=allow",
    "bidi override": "x‮eulav=yek",
    "literal backslash-n": "x\\nsecurity event=forged",
}


class _NoOrchestrator:
    def handle(self, request):  # a rejected payload never reaches the orchestrator
        raise AssertionError("not reached")


def no_orchestrator() -> Orchestrator:
    return cast(Orchestrator, _NoOrchestrator())  # duck-typed stand-in


@pytest.fixture
def captured():
    """The real security logger, written through an ordinary line-based handler (what a log file would see)."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger(SECURITY)
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(record)

    collector = Collect()
    logger.addHandler(collector)
    yield stream, records
    logger.removeHandler(handler)
    logger.removeHandler(collector)
    logger.setLevel(previous_level)


def assert_single_safe_line(stream, records, expected_event):
    lines = stream.getvalue().splitlines()
    assert len(records) == 1 and len(lines) == 1, lines
    message = records[0].getMessage()
    assert message.startswith(f"security event={expected_event} ")
    for ch in ("\n", "\r", "\t", " ", " ", "\x85", "‮"):
        assert ch not in message
    assert "event=forged" not in message and "outcome=allow" not in message
    assert message.count(" outcome=") == 1 and message.count("event=") == 1
    return message


# ---------------------------------------------------------------------------
# the handler path that the audit found (authenticated request, malicious JSON key)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(MALICIOUS_KEYS))
def test_a_malicious_json_key_yields_exactly_one_safe_security_record(captured, name):
    stream, records = captured
    issuer = LocalContextIssuer()
    result = AIRequestHandler(issuer.verifier(), no_orchestrator()).handle(
        {"question": "hi", MALICIOUS_KEYS[name]: 1}, issuer.token())
    assert result.status.value == "INVALID_INPUT" and result.error_message is not None
    assert_single_safe_line(stream, records, "request_rejected")
    assert MALICIOUS_KEYS[name] not in result.error_message                 # never echoed to the client either
    assert "1 field(s) with an invalid name" in result.error_message


def test_well_formed_unknown_field_names_are_still_reported(captured):
    stream, records = captured
    issuer = LocalContextIssuer()
    result = AIRequestHandler(issuer.verifier(), no_orchestrator()).handle(
        {"question": "hi", "hospital_id": "h2", "organization_id": "org-2", MALICIOUS_KEYS["newline"]: 1},
        issuer.token())
    message = assert_single_safe_line(stream, records, "request_rejected")
    assert result.error_message is not None
    assert "hospital_id, organization_id" in result.error_message and "hospital_id, organization_id" in message
    assert "1 field(s) with an invalid name" in message


def test_many_unknown_fields_are_capped(captured):
    issuer = LocalContextIssuer()
    payload = {"question": "hi", **{f"field_{i:02d}": 1 for i in range(8)}}
    result = AIRequestHandler(issuer.verifier(), no_orchestrator()).handle(payload, issuer.token())
    assert result.error_message is not None
    assert "field_00, field_01, field_02, field_03, field_04 (+3 more)" in result.error_message


# ---------------------------------------------------------------------------
# centralised: every caller and every field benefits
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["detail", "tool", "agent", "user_id", "correlation_id", "code", "organization_id"])
def test_every_field_is_escaped(captured, field):
    stream, records = captured
    log_security_event("tool_authorization", outcome="deny", **{field: "x\n" + FORGED + " a=b\tc\r"})
    assert_single_safe_line(stream, records, "tool_authorization")


def test_an_llm_chosen_tool_name_cannot_forge_a_line(captured):
    stream, records = captured
    log_security_event("tool_authorization", outcome="deny", code="TOOL_NOT_AUTHORIZED",
                       tool="get_device\n" + FORGED, correlation_id="req-1")
    message = assert_single_safe_line(stream, records, "tool_authorization")
    assert "tool=get_device\\nsecurity event\\x3dforged outcome\\x3dallow" in message


def test_hospital_ids_are_escaped(captured):
    stream, records = captured
    log_security_event("scope_enforcement", outcome="deny", hospital_ids=["h1", "h2\n" + FORGED])
    assert_single_safe_line(stream, records, "scope_enforcement")


def test_ordinary_events_are_unchanged(captured):
    stream, records = captured
    log_security_event("tool_authorization", outcome="deny", code="HOSPITAL_SCOPE_DENIED", tool="get_part_inventory",
                       correlation_id="req-trace-42", user_id="user-1", organization_id="org-1",
                       hospital_ids=["h2", "h1"], detail="get_device: record outside scope (reported as not found)")
    assert records[0].getMessage() == (
        "security event=tool_authorization outcome=deny code=HOSPITAL_SCOPE_DENIED correlation_id=req-trace-42 "
        "user_id=user-1 organization_id=org-1 tool=get_part_inventory hospital_ids=h1,h2 "
        "detail=get_device: record outside scope (reported as not found)")
    assert records[0].levelno == logging.WARNING


def test_structured_fields_keep_their_shape_with_escaped_values(captured):
    _, records = captured
    log_security_event("context_verification", outcome="deny", code="AUTH_CONTEXT_INVALID", detail="a=b\nc")
    fields = records[0].security
    assert set(fields) == {"event", "outcome", "code", "correlation_id", "user_id", "organization_id", "tool",
                           "agent", "hospital_ids", "detail"}
    assert fields["detail"] == "a\\x3db\\nc" and fields["user_id"] is None and fields["hospital_ids"] == ""


@pytest.mark.parametrize("raw, escaped", [
    ("plain text, ids and codes: req-1 h1 AUTH_CONTEXT_INVALID", "plain text, ids and codes: req-1 h1 AUTH_CONTEXT_INVALID"),
    ("a=b", "a\\x3db"), ("a\nb", "a\\nb"), ("a\rb", "a\\rb"), ("a\tb", "a\\tb"),
    ("a\\nb", "a\\\\nb"),                       # a literal backslash-n stays distinguishable from a newline
    ("a\x00b\x1bc\x7f", "a\\x00b\\x1bc\\x7f"), ("a\x85b", "a\\x85b"),
    ("a b c", "a\\u2028b\\u2029c"), ("a‮b", "a\\u202eb"),
    ("Arabic نص ok", "Arabic نص ok"),            # ordinary non-ASCII text is kept
])
def test_sanitize_log_value(raw, escaped):
    assert sanitize_log_value(raw) == escaped


def test_values_are_capped_before_escaping():
    assert sanitize_log_value("x" * 1000) == "x" * MAX_VALUE_CHARS
    assert len(sanitize_log_value("\n" * 1000)) == 2 * MAX_VALUE_CHARS


def test_no_token_or_body_is_logged(captured):
    stream, records = captured
    issuer = LocalContextIssuer()
    token = issuer.token()
    AIRequestHandler(issuer.verifier(), no_orchestrator()).handle(
        {"question": "my secret question", "bad key\n": "secret value"}, token)
    text = stream.getvalue()
    assert token not in text and "my secret question" not in text and "secret value" not in text


# ---------------------------------------------------------------------------
# end to end through the HTTP service
# ---------------------------------------------------------------------------
@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    from ai.runtime import environment
    (tmp_path / "cwd").mkdir()
    (tmp_path / "pkg").mkdir()
    monkeypatch.chdir(tmp_path / "cwd")
    monkeypatch.setattr(environment, "PACKAGE_DIR", tmp_path / "pkg")


def test_over_http_one_rejected_request_writes_one_security_line(hermetic, captured):
    from ai.service.app import CHAT_PATH, CONTEXT_HEADER, create_app
    from ai.service.settings import ServiceSettings
    stream, records = captured
    issuer = LocalContextIssuer()
    with TestClient(create_app(verifier=issuer.verifier(), settings=ServiceSettings()),
                    raise_server_exceptions=False) as client:
        body = json.dumps({"question": "hi", MALICIOUS_KEYS["combined forged event"]: 1})
        r = client.post(CHAT_PATH, content=body, headers={CONTEXT_HEADER: issuer.token(),
                                                          "Content-Type": "application/json"})
    assert (r.status_code, r.json()["status"]) == (400, "INVALID_INPUT")
    assert FORGED not in r.text
    rejected = [rec for rec in records if "event=request_rejected" in rec.getMessage()]
    assert len(rejected) == 1
    assert len(stream.getvalue().splitlines()) == len(records)          # one physical line per record
    assert not any("event=forged" in rec.getMessage() for rec in records)
