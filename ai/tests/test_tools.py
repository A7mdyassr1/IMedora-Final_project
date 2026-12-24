"""
Phase AI-3 tests: tools + registry.

Run with:
    python -m pytest ai/tests/test_tools.py -v
"""
import pytest

from ai.models.agent import ToolResult
from ai.services.data.mock_provider import MockDataProvider
from ai.tools.registry import ALL_TOOLS, build_registry


@pytest.fixture
def registry():
    return build_registry(MockDataProvider(), allow_unscoped_calls=True)


# ---------------------------------------------------------------------
# Registry integrity
# ---------------------------------------------------------------------
NON_PROVIDER_CATEGORIES = {"analytics", "knowledge", "rag"}  # tools that don't mirror a DataProvider method


def _provider_tool_names(registry):
    return {n for n in registry.names() if registry.get(n).category not in NON_PROVIDER_CATEGORIES}


def test_registry_exposes_one_tool_per_provider_method(registry):
    assert len(_provider_tool_names(registry)) == 34
    assert len(registry.by_category("analytics")) == 8  # Phase AI-4
    assert len(registry.by_category("knowledge")) == 3  # Phase AI-5
    assert len(registry.by_category("rag")) == 2  # Phase AI-6
    assert len(ALL_TOOLS) == len(registry.names()) == 34 + 8 + 3 + 2


def test_every_tool_has_a_description_and_category(registry):
    for spec in registry.describe():
        assert spec["description"], f"{spec['name']} has no description"
        assert spec["category"] in {"device", "maintenance", "ticket", "risk", "qa", "inventory", "analytics", "knowledge", "rag"}


def test_describe_lists_required_parameters(registry):
    described = {s["name"]: s for s in registry.describe()}
    assert described["get_device"]["required"] == ["device_id"]
    assert described["search_devices"]["required"] == ["query"]  # limit has a default
    assert described["get_open_tickets"]["required"] == []


def test_expected_tool_names_from_the_project_brief_all_exist(registry):
    required = [
        "search_devices", "get_device", "get_device_profile", "get_devices_by_status", "get_devices_by_risk",
        "get_devices_by_category", "get_devices_by_department", "get_devices_by_location",
        "get_maintenance_history", "get_last_maintenance", "get_next_maintenance",
        "get_preventive_maintenance_status", "get_corrective_maintenance_history", "get_maintenance_statistics",
        "search_tickets", "get_ticket", "get_device_tickets", "get_open_tickets", "get_resolved_tickets",
        "get_ticket_statistics",
        "get_device_risk", "get_risk_history", "get_high_risk_devices", "get_critical_risk_devices",
        "get_risk_statistics",
        "get_device_qa_history", "get_calibration_history", "get_failed_qa_records", "get_upcoming_calibrations",
        "get_qa_statistics",
        "get_part_inventory", "get_low_stock_parts", "get_part_usage", "get_inventory_statistics",
    ]
    for name in required:
        assert registry.has(name), f"missing tool: {name}"


def test_unknown_tool_is_a_failed_result_not_an_exception(registry):
    result = registry.call("make_up_data")
    assert result.success is False
    assert "Unknown tool" in result.error


# ---------------------------------------------------------------------
# Every tool runs and returns a ToolResult
# ---------------------------------------------------------------------
SAMPLE_CALLS = [
    ("search_devices", {"query": "vent"}), ("get_device", {"device_id": "dev-001"}),
    ("get_device_profile", {"device_id": "dev-001"}), ("get_devices_by_status", {"status": "active"}),
    ("get_devices_by_risk", {"risk_level": "critical"}), ("get_devices_by_category", {"category": "Ventilator"}),
    ("get_devices_by_department", {"department": "ICU"}), ("get_devices_by_location", {"location": "Floor 2"}),
    ("get_maintenance_history", {"device_id": "dev-001"}), ("get_last_maintenance", {"device_id": "dev-001"}),
    ("get_next_maintenance", {"device_id": "dev-001"}), ("get_preventive_maintenance_status", {"device_id": "dev-001"}),
    ("get_corrective_maintenance_history", {"device_id": "dev-001"}), ("get_maintenance_statistics", {}),
    ("search_tickets", {"query": "battery"}), ("get_ticket", {"ticket_id": "tkt-001"}),
    ("get_device_tickets", {"device_id": "dev-001"}), ("get_open_tickets", {}), ("get_resolved_tickets", {}),
    ("get_ticket_statistics", {}), ("get_device_risk", {"device_id": "dev-001"}),
    ("get_risk_history", {"device_id": "dev-001"}), ("get_high_risk_devices", {}),
    ("get_critical_risk_devices", {}), ("get_risk_statistics", {}), ("get_device_qa_history", {"device_id": "dev-001"}),
    ("get_calibration_history", {"device_id": "dev-001"}), ("get_failed_qa_records", {}),
    ("get_upcoming_calibrations", {}), ("get_qa_statistics", {}), ("get_part_inventory", {"hospital_id": "h1"}),
    ("get_low_stock_parts", {"hospital_id": "h1"}), ("get_part_usage", {"part_id": "part-sensor"}),
    ("get_inventory_statistics", {"hospital_id": "h1"}),
]


def test_sample_calls_cover_every_tool(registry):
    assert {name for name, _ in SAMPLE_CALLS} == _provider_tool_names(registry)


@pytest.mark.parametrize("name,kwargs", SAMPLE_CALLS)
def test_every_tool_succeeds_and_returns_structured_data(registry, name, kwargs):
    result = registry.call(name, **kwargs)
    assert isinstance(result, ToolResult)
    assert result.tool_name == name
    assert result.success is True, result.error
    assert isinstance(result.data, dict)


# ---------------------------------------------------------------------
# Anti-fabrication semantics
# ---------------------------------------------------------------------
def test_missing_device_is_found_false_not_a_failure(registry):
    result = registry.call("get_device", device_id="no-such-device")
    assert result.success is True
    assert result.data["found"] is False
    assert result.data["item"] is None


def test_empty_list_says_so_explicitly(registry):
    result = registry.call("get_maintenance_history", device_id="dev-006")  # no history in the dataset
    assert result.success is True
    assert result.data["count"] == 0
    assert "No maintenance records found" in result.data["message"]


def test_known_device_data_comes_straight_from_the_provider(registry):
    item = registry.call("get_device", device_id="dev-001").data["item"]
    assert item["device_code"] == "DEV-001"
    assert item["status"] == "active"
    assert item["current_risk_level"] == "critical"


def test_current_risk_and_risk_history_are_distinct(registry):
    current = registry.call("get_device_risk", device_id="dev-001").data
    history = registry.call("get_risk_history", device_id="dev-001").data
    assert current["scope"] == "current"
    assert history["scope"] == "history"
    assert current["item"]["risk_level"] == "critical"
    assert [a["risk_level"] for a in history["items"]] == ["high", "critical"]


def test_unassessed_device_risk_is_not_inferred(registry):
    result = registry.call("get_device_risk", device_id="no-such-device")
    assert result.data["found"] is False


def test_inventory_in_stock_flag_reflects_real_quantities(registry):
    assert registry.call("get_part_inventory", hospital_id="h1").data["in_stock"] is True
    # hospital with no inventory rows at all -> not "in stock", and says so
    nothing = registry.call("get_part_inventory", hospital_id="h-unknown").data
    assert nothing["in_stock"] is False
    assert nothing["count"] == 0


# ---------------------------------------------------------------------
# Filters: strings from an LLM work, and applied filters are echoed back
# ---------------------------------------------------------------------
def test_date_filters_accept_iso_strings(registry):
    result = registry.call("get_maintenance_history", device_id="dev-001", date_from="2026-05-01")
    assert result.data["count"] == 1


def test_statistics_echo_the_filters_that_were_applied(registry):
    result = registry.call("get_maintenance_statistics", department="ICU")
    assert result.data["filters_applied"] == {"department": "ICU"}
    assert result.data["statistics"]["total"] == 3


def test_ticket_statistics_filtering_by_priority(registry):
    result = registry.call("get_ticket_statistics", priority="critical")
    assert result.data["statistics"]["total"] == 2


def test_maintenance_history_filter_by_technician(registry):
    result = registry.call("get_maintenance_history", device_id="dev-001", technician="Mostafa Hassan")
    assert result.data["count"] == 2


# ---------------------------------------------------------------------
# A real fault becomes a failed ToolResult - never an exception
# ---------------------------------------------------------------------
class ExplodingProvider(MockDataProvider):
    def get_device(self, device_id):
        raise ConnectionError("backend unreachable")


def test_provider_exception_becomes_failed_toolresult():
    registry = build_registry(ExplodingProvider(), allow_unscoped_calls=True)
    result = registry.call("get_device", device_id="dev-001")
    assert result.success is False
    assert "ConnectionError" in result.error
    assert "backend unreachable" in result.error


def test_bad_date_string_becomes_failed_toolresult(registry):
    result = registry.call("get_maintenance_history", device_id="dev-001", date_from="not-a-date")
    assert result.success is False
    assert result.error


# ---------------------------------------------------------------------
# Phase AI-8.1: error categories - a failure never looks like an empty result
# ---------------------------------------------------------------------
from pydantic import ValidationError  # noqa: E402

from ai.models.agent import ToolErrorCode  # noqa: E402
from ai.models.device import DeviceProfile  # noqa: E402


def test_results_with_data_have_no_error_code(registry):
    assert registry.call("get_device", device_id="dev-001").error_code is None


def test_not_found_and_empty_lists_are_data_not_found_but_still_successful(registry):
    for result in (registry.call("get_device", device_id="dev-999"),
                   registry.call("get_maintenance_history", device_id="dev-006")):
        assert result.success is True and result.error_code == ToolErrorCode.DATA_NOT_FOUND


def _raising(exc):
    class P(MockDataProvider):
        def get_device(self, device_id):
            raise exc
    return build_registry(P(), allow_unscoped_calls=True)


@pytest.mark.parametrize("exc, code", [
    (ConnectionError("down"), ToolErrorCode.SERVICE_UNAVAILABLE),
    (TimeoutError("slow"), ToolErrorCode.SERVICE_UNAVAILABLE),
    (NotImplementedError("no backend"), ToolErrorCode.SERVICE_UNAVAILABLE),
    (PermissionError("not yours"), ToolErrorCode.PERMISSION_DENIED),
    (KeyError("bug"), ToolErrorCode.TOOL_EXECUTION_ERROR),
    (RuntimeError("bug"), ToolErrorCode.TOOL_EXECUTION_ERROR),
])
def test_provider_failures_are_categorised(exc, code):
    result = _raising(exc).call("get_device", device_id="dev-001")
    assert result.success is False and result.error_code == code


def test_malformed_data_from_the_provider_is_an_execution_error_not_bad_input():
    try:
        DeviceProfile(device_id="x")  # missing required fields
    except ValidationError as exc:
        validation_error = exc
    result = _raising(validation_error).call("get_device", device_id="dev-001")
    assert result.error_code == ToolErrorCode.TOOL_EXECUTION_ERROR


def test_unknown_tool_is_invalid_input(registry):
    assert registry.call("make_up_data").error_code == ToolErrorCode.INVALID_INPUT


# ---------------------------------------------------------------------
# Phase AI-8.1: argument validation happens before any tool runs
# ---------------------------------------------------------------------
class CountingProvider(MockDataProvider):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def search_devices(self, query, limit=20):
        self.calls += 1
        return super().search_devices(query, limit)


@pytest.mark.parametrize("kwargs, message", [
    ({"query": "vent", "limit": -1}, "limit must be between 1 and 100"),
    ({"query": "vent", "limit": 0}, "limit must be between 1 and 100"),
    ({"query": "vent", "limit": 10_000}, "limit must be between 1 and 100"),
    ({"query": "vent", "limit": "abc"}, "limit must be a whole number"),
    ({"query": "vent", "limit": 2.5}, "limit must be a whole number"),
    ({"query": "vent", "limit": True}, "limit must be a whole number"),
    ({"query": "vent", "limit": [5]}, "limit must be a single value"),
    ({"query": "x" * 201}, "query is too long"),
    ({"query": 42}, "query must be text"),
    ({"query": None}, "missing required argument(s) query"),
    ({}, "missing required argument(s) query"),
    ({"query": "vent", "provider": "other"}, "unknown argument(s) provider"),
])
def test_invalid_arguments_are_rejected_before_the_tool_runs(kwargs, message):
    provider = CountingProvider()
    result = build_registry(provider, allow_unscoped_calls=True).call("search_devices", **kwargs)
    assert result.success is False and result.error_code == ToolErrorCode.INVALID_INPUT
    assert message in result.error
    assert provider.calls == 0


@pytest.mark.parametrize("limit", ["5", 5.0, "  5 "])
def test_numbers_given_as_text_or_whole_floats_are_accepted(limit):
    provider = CountingProvider()
    result = build_registry(provider, allow_unscoped_calls=True).call("search_devices", query="vent", limit=limit)
    assert result.success is True and provider.calls == 1


@pytest.mark.parametrize("name, kwargs, message", [
    ("get_device", {"device_id": "../../etc/passwd"}, "device_id is not a valid id"),
    ("get_device", {"device_id": ""}, "device_id is not a valid id"),
    ("get_device", {"device_id": "dev 001"}, "device_id is not a valid id"),
    ("get_device", {"device_id": "d" * 129}, "device_id is not a valid id"),
    ("get_devices_by_status", {"status": "broken"}, "status must be one of"),
    ("get_devices_by_risk", {"risk_level": "extreme"}, "risk_level must be one of"),
    ("get_ticket_statistics", {"priority": "urgent"}, "priority must be one of"),
    ("get_maintenance_history", {"device_id": "dev-001", "maintenance_type": "calibration"}, "maintenance_type must be one of"),
    ("get_maintenance_history", {"device_id": "dev-001", "date_from": "31-12-2026"}, "date_from must be a date"),
    ("search_documents", {"query": "x", "top_k": 50}, "top_k must be between 1 and 20"),
    ("search_documents", {"query": "x", "min_score": 2}, "min_score must be between 0.0 and 1.0"),
    ("search_documents", {"query": "x", "min_score": "nan"}, "min_score must be a finite number"),
    ("get_upcoming_calibrations", {"within_days": -30}, "within_days must be between 1 and 3650"),
])
def test_ids_enums_dates_and_ranges_are_validated(registry, name, kwargs, message):
    result = registry.call(name, **kwargs)
    assert result.error_code == ToolErrorCode.INVALID_INPUT and message in result.error


def test_enum_values_are_case_insensitive(registry):
    result = registry.call("get_devices_by_status", status="ACTIVE")
    assert result.success and result.data["count"] > 0


def test_an_invalid_status_is_no_longer_reported_as_an_empty_list(registry):
    # before AI-8.1 a typo returned success=True with "No devices ... found" - indistinguishable from a real zero
    result = registry.call("get_devices_by_status", status="activ")
    assert result.success is False and result.data is None


def test_an_argument_called_name_cannot_collide_with_the_registry(registry):
    result = registry.call("get_device", name="x", device_id="dev-001")
    assert result.error_code == ToolErrorCode.INVALID_INPUT and "unknown argument(s) name" in result.error
