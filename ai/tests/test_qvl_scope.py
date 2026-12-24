"""
QVL v1: scope and provenance of the evidence behind a reply (defense in depth over AI-9).

Synthetic records only. Run with:
    python -m pytest ai/tests/test_qvl_scope.py -v
"""
import logging

import pytest

from ai.models.agent import ToolResult
from ai.quality.scope import HOSPITAL_DATA, REFERENCE, check_scope, evidence_class
from ai.security.testing import LocalContextIssuer, grant
from ai.security.tool_policies import TOOL_POLICIES
from ai.services.data.mock_provider import MockDataProvider
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
TRUSTED = ISSUER.trusted()                       # org-1, hospitals h1 and h2
H1_ONLY = ISSUER.trusted(hospitals=[grant("h1")])
MULTI = {"level": "MULTI_HOSPITAL", "hospital_ids": ["h1", "h2"], "organization_id": "org-1"}
H1 = {"level": "HOSPITAL", "hospital_ids": ["h1"], "organization_id": "org-1"}
ORG = {"level": "ORGANIZATION", "hospital_ids": [], "organization_id": "org-1"}
SECRET = "SN-QVL-SECRET-0042"                    # a record value that must never reach a log


def device(**overrides):
    return {"device_id": "dev-001", "device_code": "DEV-001", "serial_number": SECRET, "hospital_id": "h1",
            "organization_id": "org-1", "status": "active", **overrides}


def result(tool="get_device", data=None, scope=None, success=True):
    if data is None:
        data = {"found": True, "item": device()}
    return ToolResult(tool_name=tool, success=success, data=data, scope=MULTI if scope is None else scope)


def rules(*results, trusted=TRUSTED):
    return check_scope(list(results), trusted).rule_ids


# ------------------------------------------------------------------ classification
def test_every_tool_is_hospital_data_or_reference_from_its_policy_never_from_its_data():
    assert {evidence_class(t) for t in TOOL_POLICIES} == {HOSPITAL_DATA, REFERENCE}
    assert {t for t in TOOL_POLICIES if evidence_class(t) == REFERENCE} == {
        "list_knowledge_categories", "get_device_knowledge", "search_device_knowledge", "search_documents",
        "list_documents"}
    assert evidence_class("not_a_tool") is None


# ------------------------------------------------------------------ in scope
def test_in_scope_records_pass():
    report = check_scope([result(), result("get_device_tickets", {"count": 1, "items": [device()]})], TRUSTED)
    assert report.ok and report.hospital_results == 2 and report.records_checked == 2


def test_a_record_without_organization_id_is_established_through_its_authorized_hospital():
    assert rules(result(data={"found": True, "item": device(organization_id=None)})) == set()


def test_failed_and_empty_results_are_not_evidence():
    assert rules(result(success=False, data={}, scope={}), result(data={"found": False, "item": None})) == set()


def test_reference_material_is_explicitly_not_hospital_data():
    docs = result("search_documents", {"count": 1, "items": [{"document_id": "d1", "text": "Replace the filter."}]}, ORG)
    report = check_scope([docs], TRUSTED)
    assert report.ok and report.reference_results == 1 and report.hospital_results == 0


def test_aggregates_rely_on_the_trusted_call_scope_and_their_filters_must_be_in_it():
    stats = {"statistics": {"total": 4}, "filters_applied": {"hospital_id": "h1"}}
    assert rules(result("get_inventory_statistics", stats, H1)) == set()
    assert rules(result("get_inventory_statistics", {**stats, "filters_applied": {"hospital_id": "h9"}}, H1)) \
        == {"QVL-SCP-002"}


# ------------------------------------------------------------------ violations -> BLOCK rules
@pytest.mark.parametrize("item, expected", [
    (device(hospital_id="h9"), "QVL-SCP-002"),           # another hospital
    (device(organization_id="org-2"), "QVL-SCP-001"),    # another organization
    (device(hospital_id=None), "QVL-SCP-003"),           # no tenant: never inferred from the call scope
    (device(hospital_id=""), "QVL-SCP-003"),
    (device(hospital_id=7), "QVL-SCP-003"),              # malformed
    (device(organization_id=["org-1"]), "QVL-SCP-003"),
])
def test_record_provenance_violations(item, expected):
    assert rules(result(data={"found": True, "item": item})) == {expected}


def test_a_record_without_a_hospital_fails_even_when_the_call_had_exactly_one_hospital():
    item = device()
    del item["hospital_id"]
    assert rules(result(data={"found": True, "item": item}, scope=H1)) == {"QVL-SCP-003"}


def test_one_foreign_record_in_a_list_blocks_the_whole_reply():
    items = [device(), device(device_id="dev-x", hospital_id="h2"), device(device_id="dev-y", hospital_id="h7")]
    assert rules(result("get_open_tickets", {"count": 3, "items": items})) == {"QVL-SCP-002"}


@pytest.mark.parametrize("scope, expected", [
    (None, "QVL-SCP-003"),
    ({"level": "MULTI_HOSPITAL", "hospital_ids": ["h1"]}, "QVL-SCP-003"),                       # no organization
    ({**MULTI, "organization_id": "org-2"}, "QVL-SCP-001"),
    ({**MULTI, "hospital_ids": "h1"}, "QVL-SCP-003"),                                          # not a list
    ({**MULTI, "hospital_ids": []}, "QVL-SCP-003"),                                            # hospital data, no hospital
    ({**MULTI, "hospital_ids": ["h1", "h9"]}, "QVL-SCP-002"),                                  # not authorized
    ({**MULTI, "level": "ORGANIZATION"}, "QVL-SCP-003"),
])
def test_call_scope_violations(scope, expected):
    r = result()
    r.scope = scope
    assert rules(r) == {expected}


def test_call_scope_is_checked_against_the_signed_context_not_the_result():
    assert rules(result(scope=MULTI), trusted=H1_ONLY) == {"QVL-SCP-002"}


def test_a_single_hospital_tool_spanning_two_hospitals_is_blocked():
    assert not TOOL_POLICIES["get_inventory_statistics"].multi_hospital
    assert rules(result("get_inventory_statistics", {"statistics": {"total": 1}}, MULTI)) == {"QVL-SCP-002"}


def test_reference_material_carrying_hospital_data_is_blocked():
    leaked = {"count": 1, "items": [{"document_id": "d1", "text": "x", "hospital_id": "h2"}]}
    assert rules(result("search_documents", leaked, ORG), trusted=H1_ONLY) == {"QVL-SCP-002"}
    assert rules(result("search_documents", {"count": 0, "items": []}, {**ORG, "hospital_ids": ["h1"]})) \
        == {"QVL-SCP-003"}


def test_unknown_tool_is_unclassifiable():
    assert rules(result("export_everything")) == {"QVL-SCP-004"}


def test_no_verified_context_fails_closed():
    assert rules(result(), trusted=None) == {"QVL-SCP-005"}


def test_a_crash_inside_the_check_fails_closed(monkeypatch):
    monkeypatch.setattr("ai.quality.scope._check_result", lambda *a: 1 / 0)
    assert rules(result()) == {"QVL-SCP-005"}


def test_deeply_nested_data_is_unverifiable():
    nested = {"found": True, "item": device()}
    cursor = nested["item"]
    for _ in range(20):
        cursor["child"] = {}
        cursor = cursor["child"]
    assert rules(result(data=nested)) == {"QVL-SCP-003"}


# ------------------------------------------------------------------ audit
def test_a_violation_is_one_security_event_with_codes_and_counts_only(caplog):
    caplog.set_level(logging.INFO)
    check_scope([result(data={"found": True, "item": device(hospital_id="h9")})], TRUSTED, correlation_id="req-qvl-1")
    events = [r for r in caplog.records if r.name == "imedora.ai.security" and "qvl_scope_violation" in r.getMessage()]
    assert len(events) == 1 and events[0].levelno == logging.ERROR
    line = events[0].getMessage()
    assert "code=QVL-SCP-002" in line and "correlation_id=req-qvl-1" in line and "outcome=block" in line
    assert SECRET not in caplog.text and "h9" not in caplog.text and "dev-001" not in caplog.text


def test_no_event_when_everything_is_in_scope(caplog):
    caplog.set_level(logging.INFO)
    check_scope([result()], TRUSTED)
    assert "qvl_scope_violation" not in caplog.text


# ------------------------------------------------------------------ real AI-9 results never falsely block
SAMPLE_ARGS = {"device_id": "dev-001", "ticket_id": "t-001", "query": "monitor", "risk_level": "high",
               "category": "Monitor", "department": "ICU", "location": "ICU", "part_id": "p-001", "part_name": "battery"}


@pytest.mark.parametrize("trusted", [TRUSTED, H1_ONLY], ids=["h1+h2", "h1"])
def test_every_real_tool_result_on_the_mock_data_passes(trusted):
    registry = build_registry(MockDataProvider())
    session = registry.session(trusted)
    results = []
    for name in sorted(TOOL_POLICIES):
        params = repr(registry.get(name).parameters)
        args = {k: v for k, v in SAMPLE_ARGS.items() if repr(k) in params}
        if name == "get_devices_by_status":
            args["status"] = "active"
        if "'hospital_id'" in params and not TOOL_POLICIES[name].multi_hospital:
            args["hospital_id"] = "h1"
        results.append(session.execute(name, args))
    report = check_scope(results, trusted)
    assert sum(r.success and r.data is not None for r in results) >= 30
    assert report.ok, report.rule_ids
    assert report.records_checked > 10 and report.reference_results >= 3
