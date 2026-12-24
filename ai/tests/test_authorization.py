"""
Phase AI-9 tests: authorization engine, tool permission matrix and scope enforcement.

Run with:
    python -m pytest ai/tests/test_authorization.py -v

Mock world: organization org-1 owns h1 (Cairo Medical Center: dev-001..004 and dev-007)
and h2 (Alexandria General Hospital: dev-005, dev-006, dev-008).
"""
import ast
import inspect
import logging
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from ai.models.agent import ToolErrorCode, ToolResult
from ai.security.authorization import AuthorizationEngine
from ai.security.errors import AuthErrorCode
from ai.security.permissions import (
    CROSS_HOSPITAL_READ, DEVICE_READ, DOCUMENTS_READ, HOSPITAL_PERMISSIONS, KNOWLEDGE_READ, ORGANIZATION_PERMISSIONS,
    Scope,
)
from ai.security.scoped_provider import INTERFACE, ReferenceOnlyProvider, ScopedDataProvider, ScopeViolation
from ai.security.testing import LocalContextIssuer, grant
from ai.security.tool_policies import TOOL_POLICIES
from ai.services.data.mock_provider import MockDataProvider
from ai.tests.test_tools import SAMPLE_CALLS
from ai.tools.registry import ALL_TOOLS, build_registry

ISSUER = LocalContextIssuer()
ENGINE = AuthorizationEngine()
ORG_ALL = sorted(ORGANIZATION_PERMISSIONS)
ORG_NO_CROSS = sorted(ORGANIZATION_PERMISSIONS - {CROSS_HOSPITAL_READ})

EXTRA_SAMPLES = [
    ("get_mttr", {}), ("get_repeated_failures", {}), ("get_top_problem_devices", {}), ("get_ticket_distribution", {}),
    ("get_device_status_distribution", {}), ("get_risk_distribution", {}), ("get_preventive_compliance", {}),
    ("get_period_comparison", {"metric": "tickets", "baseline_from": "2026-08-01", "baseline_to": "2026-08-31",
                               "current_from": "2026-09-01", "current_to": "2026-09-30"}),
    ("list_knowledge_categories", {}), ("get_device_knowledge", {"category": "ventilator"}),
    ("search_device_knowledge", {"query": "alarm"}), ("search_documents", {"query": "check"}), ("list_documents", {}),
]
ALL_SAMPLES = SAMPLE_CALLS + EXTRA_SAMPLES


def ctx(**overrides):
    return ISSUER.trusted(**overrides)


def h1_only(**overrides):
    return ctx(hospitals=[grant("h1")], **overrides)


def decide(trusted, tool, **args):
    return ENGINE.authorize_tool(trusted, tool, TOOL_POLICIES.get(tool), args)


@pytest.fixture
def registry():
    return build_registry(MockDataProvider())


@pytest.fixture
def fake_rag(monkeypatch):
    doc = NS(device_category=None, document_id="manual-x", model_dump=lambda mode=None: {"document_id": "manual-x"})
    runtime = NS(store=NS(count=lambda: 0), documents={"manual-x": doc}, retriever=None)
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)


def strings_in(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from strings_in(k)
            yield from strings_in(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings_in(v)
    elif isinstance(value, str):
        yield value


# ---------------------------------------------------------------------
# B. Authorization engine
# ---------------------------------------------------------------------
def test_an_authorized_hospital_operation_is_allowed():
    d = decide(h1_only(), "get_device", device_id="dev-001")
    assert d.allowed and d.scope == Scope.HOSPITAL and d.hospital_ids == ("h1",) and d.organization_id == "org-1"


def test_a_missing_permission_is_denied():
    d = decide(ctx(hospitals=[grant("h1", ["ticket:read"])]), "get_device", device_id="dev-001")
    assert not d.allowed and d.code == AuthErrorCode.PERMISSION_DENIED


def test_a_hospital_outside_the_context_is_denied_even_when_the_llm_asks_for_it():
    d = decide(h1_only(), "get_part_inventory", hospital_id="h2")
    assert d.code == AuthErrorCode.HOSPITAL_SCOPE_DENIED


def test_an_authorized_hospital_without_the_permission_is_denied():
    trusted = ctx(hospitals=[grant("h1"), grant("h2", [DEVICE_READ])])
    assert decide(trusted, "get_part_inventory", hospital_id="h2").code == AuthErrorCode.PERMISSION_DENIED


def test_cross_hospital_queries_need_the_explicit_capability():
    without = ctx(organization_permissions=ORG_NO_CROSS)
    assert decide(without, "get_devices_by_status", status="active").code == AuthErrorCode.CROSS_HOSPITAL_ACCESS_DENIED
    allowed = decide(ctx(), "get_devices_by_status", status="active")
    assert allowed.allowed and allowed.scope == Scope.MULTI_HOSPITAL and allowed.hospital_ids == ("h1", "h2")


def test_provider_statistics_never_span_hospitals_even_with_the_capability():
    assert decide(ctx(), "get_qa_statistics").code == AuthErrorCode.CROSS_HOSPITAL_ACCESS_DENIED
    one = decide(ctx(active_hospital_id="h2"), "get_qa_statistics")
    assert one.allowed and one.hospital_ids == ("h2",)


def test_the_active_hospital_narrows_access_and_never_widens_it():
    d = decide(ctx(active_hospital_id="h2"), "get_devices_by_status", status="active")
    assert d.hospital_ids == ("h2",) and d.scope == Scope.HOSPITAL
    no_perm = ctx(hospitals=[grant("h1"), grant("h2", ["ticket:read"])], active_hospital_id="h2")
    assert decide(no_perm, "get_device", device_id="dev-001").code == AuthErrorCode.PERMISSION_DENIED


def test_a_single_eligible_hospital_needs_no_cross_hospital_capability():
    trusted = ctx(hospitals=[grant("h1"), grant("h2", ["ticket:read"])], organization_permissions=ORG_NO_CROSS)
    d = decide(trusted, "get_devices_by_status", status="active")
    assert d.allowed and d.hospital_ids == ("h1",)


def test_organization_level_tools_need_the_organization_permission():
    assert decide(ctx(organization_permissions=[]), "search_device_knowledge", query="x").code == AuthErrorCode.PERMISSION_DENIED
    d = decide(ctx(organization_permissions=[KNOWLEDGE_READ]), "search_device_knowledge", query="x")
    assert d.allowed and d.scope == Scope.ORGANIZATION and d.hospital_ids == ()
    assert decide(ctx(organization_permissions=[KNOWLEDGE_READ]), "search_documents", query="x").code == AuthErrorCode.PERMISSION_DENIED


def test_a_platform_role_grants_no_organization_or_hospital_access():
    owner = ctx(platform_role="platform_owner", hospitals=[], organization_permissions=[])
    for tool, args in (("get_device", {"device_id": "dev-001"}), ("get_mttr", {}), ("search_device_knowledge", {"query": "x"})):
        assert decide(owner, tool, **args).code == AuthErrorCode.PERMISSION_DENIED


def test_unenforceable_and_unknown_tools_are_never_authorized():
    assert decide(ctx(), "get_ticket_statistics").code == AuthErrorCode.TOOL_NOT_AUTHORIZED
    assert decide(ctx(), "make_up_data").code == AuthErrorCode.TOOL_NOT_AUTHORIZED


def test_a_malformed_hospital_selector_is_invalid_input():
    assert decide(ctx(), "get_part_inventory", hospital_id=["h1", "h2"]).code == AuthErrorCode.INVALID_TOOL_ARGUMENTS


def test_decisions_are_logged_with_the_correlation_id(caplog):
    trusted = h1_only()
    with caplog.at_level(logging.INFO, logger="imedora.ai.security"):
        decide(trusted, "get_part_inventory", hospital_id="h2")
    record = next(r for r in caplog.records if "tool_authorization" in r.getMessage())
    assert record.levelno == logging.WARNING and trusted.correlation_id in record.getMessage()
    assert "HOSPITAL_SCOPE_DENIED" in record.getMessage()


# ---------------------------------------------------------------------
# C. Tool permission matrix
# ---------------------------------------------------------------------
def test_every_tool_has_exactly_one_policy():
    names = {t.tool_name for t in ALL_TOOLS}
    assert len(names) == len(ALL_TOOLS) == 47
    assert set(TOOL_POLICIES) == names


def test_every_tool_with_a_hospital_argument_is_checked_against_the_context():
    # otherwise an LLM-supplied hospital_id would reach the tool without the engine's scope check
    for fn in ALL_TOOLS:
        params = inspect.signature(fn.__wrapped__).parameters
        policy = TOOL_POLICIES[fn.tool_name]
        assert ("hospital_id" in params) == (policy.hospital_param == "hospital_id"), fn.tool_name
        assert policy.hospital_param is None or policy.hospital_param in params


def test_policy_permissions_are_defined_and_at_the_right_level():
    for name, policy in TOOL_POLICIES.items():
        allowed = HOSPITAL_PERMISSIONS if policy.level == Scope.HOSPITAL else ORGANIZATION_PERMISSIONS
        assert policy.permission in allowed, name
        assert policy.access in {"resource", "list", "provider_aggregate", "computed_aggregate", "reference"}, name
        if policy.access == "provider_aggregate":
            assert not policy.multi_hospital, name


def test_a_registry_cannot_be_built_with_an_unclassified_tool(monkeypatch):
    monkeypatch.delitem(TOOL_POLICIES, "get_device")
    with pytest.raises(ValueError, match="no permission policy"):
        build_registry(MockDataProvider())


def test_sample_calls_cover_all_47_tools():
    assert {n for n, _ in ALL_SAMPLES} == set(TOOL_POLICIES)


# ---------------------------------------------------------------------
# C. Enforcement at every tool execution
# ---------------------------------------------------------------------
class Spy(MockDataProvider):
    def __init__(self):
        super().__init__()
        self.calls = []

    def get_part_inventory(self, hospital_id, part_name=None):
        self.calls.append(hospital_id)
        return super().get_part_inventory(hospital_id, part_name)

    def get_device(self, device_id):
        self.calls.append(device_id)
        return super().get_device(device_id)


def test_unscoped_calls_are_refused_by_default():
    spy = Spy()
    result = build_registry(spy).call("get_device", device_id="dev-001")
    assert not result.success and result.reason_code == "AUTH_CONTEXT_MISSING" and spy.calls == []


@pytest.mark.parametrize("trusted, code", [
    (None, "AUTH_CONTEXT_MISSING"),
    ("forged", "AUTH_CONTEXT_INVALID"),
])
def test_no_tool_runs_without_a_verified_context(trusted, code):
    spy = Spy()
    candidate = ISSUER.trusted().context if trusted == "forged" else trusted
    result = build_registry(spy).session(candidate).execute("get_device", {"device_id": "dev-001"})
    assert result.error_code == ToolErrorCode.PERMISSION_DENIED and result.reason_code == code and spy.calls == []


def test_an_expired_context_stops_tool_execution():
    spy = Spy()
    trusted = ctx()
    engine = AuthorizationEngine(clock=lambda: trusted.context.expires_at)
    result = build_registry(spy, engine=engine).session(trusted).execute("get_device", {"device_id": "dev-001"})
    assert result.reason_code == "AUTH_CONTEXT_EXPIRED" and spy.calls == []


def test_a_tool_outside_the_agents_set_is_not_authorized(registry):
    result = registry.session(ctx(), permitted_tools={"get_device"}).execute("get_part_inventory", {"hospital_id": "h1"})
    assert result.reason_code == "TOOL_NOT_AUTHORIZED"


def test_llm_supplied_scope_cannot_override_the_trusted_context():
    spy = Spy()
    result = build_registry(spy).session(h1_only()).execute("get_part_inventory", {"hospital_id": "h2"})
    assert result.reason_code == "HOSPITAL_SCOPE_DENIED" and spy.calls == []  # never reached the data source


def test_the_trusted_scope_fills_a_missing_hospital():
    spy = Spy()
    result = build_registry(spy).session(h1_only()).execute("get_part_inventory", {})
    assert result.success and spy.calls == ["h1"]
    assert {i["hospital_id"] for i in result.data["items"]} == {"h1"}
    assert result.scope == {"level": "HOSPITAL", "hospital_ids": ["h1"], "organization_id": "org-1"}


def test_lists_are_filtered_to_the_authorized_hospitals(registry):
    everything = registry.session(ctx()).execute("get_devices_by_status", {"status": "active"})
    mine = registry.session(h1_only()).execute("get_devices_by_status", {"status": "active"})
    assert {d["hospital_id"] for d in everything.data["items"]} == {"h1", "h2"}
    assert {d["hospital_id"] for d in mine.data["items"]} == {"h1"} and mine.data["count"] < everything.data["count"]


def test_another_hospitals_record_looks_exactly_like_a_missing_one(registry):
    session = registry.session(h1_only())
    other, missing = session.execute("get_device", {"device_id": "dev-005"}), session.execute("get_device", {"device_id": "dev-999"})
    assert other.data == missing.data and other.error_code == missing.error_code == ToolErrorCode.DATA_NOT_FOUND
    assert session.execute("get_maintenance_history", {"device_id": "dev-005"}).data["count"] == 0


def test_cross_hospital_analytics_only_count_authorized_hospitals(registry):
    both = registry.session(ctx()).execute("get_device_status_distribution", {}).data["result"]["value"]
    mine = registry.session(h1_only()).execute("get_device_status_distribution", {}).data["result"]["value"]
    assert both["total"] == 8 and mine["total"] == 5
    denied = registry.session(ctx(organization_permissions=ORG_NO_CROSS)).execute("get_device_status_distribution", {})
    assert denied.reason_code == "CROSS_HOSPITAL_ACCESS_DENIED"


def test_provider_statistics_run_for_the_single_hospital_in_scope(registry):
    result = registry.session(h1_only()).execute("get_qa_statistics", {})
    assert result.success and result.data["filters_applied"] == {"hospital_id": "h1"}


def test_ticket_statistics_are_denied_because_they_cannot_be_scoped(registry):
    assert registry.session(ctx()).execute("get_ticket_statistics", {}).reason_code == "TOOL_NOT_AUTHORIZED"


def test_invalid_arguments_are_still_rejected_under_a_valid_context(registry):
    session = registry.session(ctx())
    assert session.execute("search_devices", {"query": "x", "limit": -1}).reason_code == "INVALID_TOOL_ARGUMENTS"
    assert session.execute("search_devices", ["not", "a", "mapping"]).reason_code == "INVALID_TOOL_ARGUMENTS"
    assert session.execute("drop_database", {}).error_code == ToolErrorCode.INVALID_INPUT


def test_failures_do_not_leak_internal_details():
    class Down(MockDataProvider):
        def get_device(self, device_id):
            raise ConnectionError("could not connect to db-internal-7.hospital.local:5432 password=hunter2")

    result = build_registry(Down()).session(ctx()).execute("get_device", {"device_id": "dev-001"})
    assert result.error_code == ToolErrorCode.SERVICE_UNAVAILABLE
    assert result.error == "The data service could not be reached." and "db-internal" not in result.error


def test_every_tool_under_a_one_hospital_context_returns_nothing_from_another_hospital(fake_rag):
    registry = build_registry(MockDataProvider())
    session = registry.session(ctx(active_hospital_id="h1"))
    for name, args in ALL_SAMPLES:
        result = session.execute(name, args)
        assert isinstance(result, ToolResult), name
        if name == "get_ticket_statistics":
            assert result.reason_code == "TOOL_NOT_AUTHORIZED"
            continue
        assert result.success, (name, result.error)
        texts = list(strings_in(result.data))
        assert not any("Alexandria" in s for s in texts), name                 # h2's name never appears
        assert not any(s in {"h2", "dev-005", "dev-006", "dev-008"} for s in texts), name
        expected = [] if TOOL_POLICIES[name].level == Scope.ORGANIZATION else ["h1"]
        assert result.scope["hospital_ids"] == expected, name


# ---------------------------------------------------------------------
# C. Scope enforcement inside the data layer (defense in depth)
# ---------------------------------------------------------------------
def test_records_without_tenant_metadata_or_from_another_organization_are_withheld(caplog):
    class Odd(MockDataProvider):
        def get_device_tickets(self, device_id):
            real = super().get_device_tickets(device_id)[0]
            return [real, real.model_copy(update={"ticket_id": "t-x", "hospital_id": None}),
                    real.model_copy(update={"ticket_id": "t-y", "organization_id": "org-2"})]

    with caplog.at_level(logging.INFO, logger="imedora.ai.security"):
        result = build_registry(Odd()).session(ctx()).execute("get_device_tickets", {"device_id": "dev-001"})
    assert [t["ticket_id"] for t in result.data["items"]] == [result.data["items"][0]["ticket_id"]]
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "ORGANIZATION_SCOPE_MISMATCH" in logged and "without tenant metadata" in logged


def test_a_grant_for_a_hospital_owned_by_another_organization_sees_nothing():
    # if the backend ever granted h1 to an org-2 user, h1's records (org-1) are still withheld
    trusted = ISSUER.trusted(organization_id="org-2", hospitals=[grant("h1", organization_id="org-2")])
    result = build_registry(MockDataProvider()).session(trusted).execute("get_devices_by_status", {"status": "active"})
    assert result.data["count"] == 0


def test_the_scoped_provider_exposes_only_the_data_interface():
    scoped = ScopedDataProvider(MockDataProvider(), ["h1"], "org-1")
    with pytest.raises(AttributeError):
        scoped._hospital_name  # private helper of the wrapped provider
    assert len(INTERFACE) == 34
    with pytest.raises(ScopeViolation):
        scoped.get_ticket_statistics()
    with pytest.raises(ScopeViolation):
        ScopedDataProvider(MockDataProvider(), ["h1", "h2"], "org-1").get_qa_statistics()


def test_reference_tools_cannot_reach_hospital_data():
    with pytest.raises(ScopeViolation):
        ReferenceOnlyProvider().get_device("dev-001")


def test_no_production_module_opts_out_of_authorization():
    """No code outside the tests may CALL anything with allow_unscoped_calls=True (docstrings don't count)."""
    ai_root = Path(__file__).resolve().parents[1]
    offenders = []
    for path in ai_root.rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and any(
                    k.arg == "allow_unscoped_calls" and isinstance(k.value, ast.Constant) and k.value.value is True
                    for k in node.keywords):
                offenders.append(f"{path.relative_to(ai_root)}:{node.lineno}")
    assert offenders == []


# ---------------------------------------------------------------------
# Finalization Phase 1: every registered tool, through the one entry point (ToolSession.execute)
# ---------------------------------------------------------------------
class DataTripwire(MockDataProvider):
    """Records every call of the data interface (the only way a tool reads hospital data)."""

    def __init__(self):
        super().__init__()
        self.read = []

    def __getattribute__(self, name):
        if name in INTERFACE:
            object.__getattribute__(self, "read").append(name)
        return super().__getattribute__(name)


@pytest.mark.parametrize("name, args", ALL_SAMPLES, ids=[n for n, _ in ALL_SAMPLES])
def test_every_tool_is_denied_without_its_own_permission_and_reads_nothing(name, args, fake_rag):
    policy = TOOL_POLICIES[name]
    others = sorted(HOSPITAL_PERMISSIONS - {policy.permission})
    trusted = ctx(organization_permissions=sorted(set(ORG_ALL) - {policy.permission}),
                  hospitals=[grant("h1", others), grant("h2", others)])
    provider = DataTripwire()
    result = build_registry(provider).session(trusted).execute(name, args)
    assert not result.success and result.error_code == ToolErrorCode.PERMISSION_DENIED
    assert result.reason_code in ("PERMISSION_DENIED", "TOOL_NOT_AUTHORIZED") and provider.read == []


@pytest.mark.parametrize("arguments", [
    {"permissions": ["device:read"], "hospital_id": "h2"}, {"organization_id": "org-2"}, {"role": "admin"},
    {"cross_hospital": True, "active_hospital_id": "h2"},
])
def test_arguments_from_untrusted_text_cannot_grant_access(arguments):
    """A planner (or text planted in a record) that adds scope or permission fields gets no further."""
    provider = DataTripwire()
    session = build_registry(provider).session(ctx(hospitals=[grant("h1", ["device:read"])]))
    assert session.execute("search_devices", {"query": "x"}).success and provider.read  # the plain call is allowed
    provider.read.clear()
    result = session.execute("search_devices", {"query": "x", **arguments})
    assert not result.success and result.reason_code == "INVALID_TOOL_ARGUMENTS" and provider.read == []
