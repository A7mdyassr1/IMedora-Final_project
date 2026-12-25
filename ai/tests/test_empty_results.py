"""
An empty lookup never proves that no records exist (H-1, H-2), and true answers are not flagged (M-1).

Run with:
    python -m pytest ai/tests/test_empty_results.py -v
"""
import pytest

from ai.quality.gate import grounding_rules
from ai.quality.rules import outcome_of
from ai.services.data.mock_provider import MockDataProvider
from ai.tests.test_grounding import DEVICE, SCOPE, ground, ok
from ai.tools.registry import build_registry


@pytest.fixture
def registry():
    return build_registry(MockDataProvider(), allow_unscoped_calls=True)


def judge(reply, *executed):
    result = ground(reply, *executed)
    rules, _, _ = grounding_rules(result)
    return outcome_of(rules).value, sorted(rules), [(c.text, c.status.value, c.reason) for c in result.flagged]


def lookup(tool, args, *items, scope="filtered", filters=None):
    return ok(tool, {"count": len(items), "items": list(items), "message": None, "result_scope": scope,
                     "filters_applied": args if filters is None else filters}, args)


UNDER_MAINTENANCE = lookup("get_devices_by_status", {"status": "under_maintenance"})
UNKNOWN_DEPARTMENT = lookup("get_devices_by_department", {"department": "Nowhere"})
UNKNOWN_PART = lookup("get_part_inventory", {"hospital_id": "h1", "part_name": "zzz"}, filters={"part_name": "zzz"})
EVERY_DEVICE = lookup("search_devices", {}, scope="complete")
OPEN_TICKETS = lookup("get_open_tickets", {}, filters={"ticket state": "open"})
HIGH_RISK = lookup("get_high_risk_devices", {}, filters={"current risk": "high"})
MONITORS = [{**DEVICE, "device_id": f"dev-m{n}", "device_code": f"DEMO-MON-0{n}", "name": f"Demo Bedside Monitor {n}",
             "department_name": "Demo ICU", "status": "active"} for n in (1, 2)]


# ---- the five reproduced false answers ---------------------------------------------------------------------
@pytest.mark.parametrize("executed, reply", [
    (lookup("get_devices_by_department", {"department": "all"}), "There are no devices registered in the hospital."),
    (lookup("get_devices_by_category", {"category": "zzz"}), "No devices are currently registered."),
    (UNKNOWN_DEPARTMENT, "We have no devices."),
    (lookup("search_devices", {"query": "zzz"}, scope="incomplete"), "There are no devices in the system."),
    (UNKNOWN_PART, "The current stock of batteries is 0. This indicates that there are no batteries in stock."),
])
def test_the_reproduced_false_answers_never_pass(executed, reply):
    if executed[1] == {"department": "all"}:  # the old lookup: the backend was asked for a department called "all"
        executed = (executed[0], {"department": "All wards"}, executed[2], executed[3])
    outcome, rules, _ = judge(reply, executed)
    assert outcome != "PASS" and "QVL-GRD-014" in rules


@pytest.mark.parametrize("executed, reply", [
    (UNDER_MAINTENANCE, "There are no devices."), (UNDER_MAINTENANCE, "None are registered."),
    (UNDER_MAINTENANCE, "The device list is empty."), (UNDER_MAINTENANCE, "There appear to be no devices registered."),
    (UNDER_MAINTENANCE, "I could not find any devices."), (UNDER_MAINTENANCE, "Your hospital has no medical assets."),
    (UNDER_MAINTENANCE, "No devices are active or under maintenance."),
    (UNDER_MAINTENANCE, "There are no devices that are not under maintenance."),
    (UNDER_MAINTENANCE, "No devices are under maintenance, and no devices are registered."),
    (UNKNOWN_DEPARTMENT, "There are no devices in Nowhere."), (UNKNOWN_PART, "Batteries are out of stock."),
    (UNKNOWN_PART, "You have run out of batteries."), (OPEN_TICKETS, "There are no tickets."),
    (HIGH_RISK, "No devices have high or critical risk."), (EVERY_DEVICE, "There are no decommissioned devices."),
])
def test_a_wider_statement_than_the_lookup_never_passes(executed, reply):
    assert judge(reply, executed)[0] != "PASS"


@pytest.mark.parametrize("executed, reply", [
    (UNDER_MAINTENANCE, "No devices are under maintenance."),
    (UNDER_MAINTENANCE, "We do not have any devices under maintenance."),
    (OPEN_TICKETS, "There are no open tickets."), (HIGH_RISK, "There are no high-risk devices."),
    (EVERY_DEVICE, "There are no devices registered."), (EVERY_DEVICE, "No ventilators are registered."),
])
def test_a_true_absence_still_passes(executed, reply):
    assert judge(reply, executed) == ("PASS", [], [])


def test_records_that_were_found_contradict_there_are_none():
    everything = lookup("search_devices", {}, *MONITORS, scope="complete")
    assert judge("There are no devices registered.", everything)[0] == "BLOCK"


# ---- M-1: true answers about the real result shapes are not flagged ------------------------------------------
def test_digits_in_a_recorded_name_are_not_quantities():
    active = lookup("get_devices_by_status", {"status": "active"}, *MONITORS)
    reply = "The active devices are Demo Bedside Monitor 1 and Demo Bedside Monitor 2. There are 2 active devices."
    assert judge(reply, active)[0] == "PASS"
    assert judge(reply.replace("There are 2", "There are 3"), active)[0] == "BLOCK"  # a wrong count is still caught


def test_the_users_own_hospital_id_is_recognised_and_another_is_not():
    icu = lookup("get_devices_by_department", {"department": "Demo ICU"}, *MONITORS)
    own = SCOPE["hospital_ids"][0]
    assert own == "h1"
    reply = "DEMO-MON-01 at hospital {} is currently active."
    uuid = "bb6280c9-09d3-4fd0-926f-689db841e0e5"
    scoped = ok("get_devices_by_department", {**icu[2].data, "items": [{**m, "hospital_id": uuid} for m in MONITORS]},
                icu[1], scope={**SCOPE, "hospital_ids": [uuid]})
    assert judge(reply.format(uuid), scoped)[0] == "PASS"
    assert judge(reply.format(uuid.replace("b", "c")), scoped)[0] != "PASS"


STOCK = lookup("get_part_inventory", {"hospital_id": "h1", "part_name": "battery"},
               {"part_id": "part-1", "part_name": "Demo monitor battery", "part_number": "DEMO-BAT-001",
                "hospital_id": "h1", "organization_id": "org-1", "quantity_on_hand": 8, "reorder_threshold": 3},
               filters={"part_name": "battery"})


@pytest.mark.parametrize("reply, outcome", [
    ("The current stock of batteries is 8 units.", "PASS"), ("The current stock of batteries is 1 unit.", "BLOCK"),
    ("The current stock of batteries is 0.", "BLOCK"), ("There are no batteries in stock.", "BLOCK"),
])
def test_a_stated_stock_is_compared_with_the_recorded_quantity(reply, outcome):
    assert judge(reply, STOCK)[0] == outcome


def test_the_total_without_the_filter_is_not_the_filtered_count():
    empty = ok("get_devices_by_status", {"count": 0, "items": [], "message": "none", "result_scope": "filtered",
                                         "filters_applied": {"status": "out_of_service"},
                                         "devices_without_this_filter": 2}, {"status": "out_of_service"})
    said = "No devices are out of service. There are {} without this filter."
    assert judge(said.format("2 devices"), empty)[0] == "PASS"
    assert judge(said.format("5 devices"), empty)[0] == "BLOCK"
    assert judge("There are 2 devices out of service.", empty)[0] != "PASS"
    assert judge("There are 2 devices without this filter that are out of service.", empty)[0] != "PASS"
    assert judge("No devices are out of service. There are 2 devices in other statuses.", empty)[0] == "PASS"


def test_saying_that_absence_is_not_shown_is_not_an_absence_claim():
    reply = "No devices are under maintenance. This does not mean that there are no devices."
    assert judge(reply, UNDER_MAINTENANCE)[0] == "PASS"
    assert judge("This does not mean that there are no devices.", UNDER_MAINTENANCE)[0] != "PASS"


@pytest.mark.parametrize("level, outcome", [("medium", "PASS"), ("high", "BLOCK")])
def test_a_risk_level_of_the_device_is_checked_as_a_risk_level(level, outcome):
    one = ok("get_device_profile", {"found": True, "item": {**DEVICE, "current_risk_level": "medium"}},
             {"device_id": "dev-010"})
    assert judge(f"The current risk level for the device is {level}.", one)[0] == outcome


# ---- the tools: placeholders, coverage, spelling --------------------------------------------------------------
@pytest.mark.parametrize("value", ["all", "ANY", " * ", "الكل", "none", ""])
@pytest.mark.parametrize("tool, name", [("search_devices", "query"), ("get_devices_by_department", "department"),
                                        ("get_devices_by_category", "category"), ("get_devices_by_status", "status"),
                                        ("get_devices_by_risk", "risk_level")])
def test_a_placeholder_filter_lists_every_device(registry, tool, name, value):
    result = registry.call(tool, **{name: value})
    assert result.success and result.data["count"] == len(MockDataProvider().list_devices()) > 0
    assert result.data["result_scope"] == "complete" and result.data["filters_applied"] == {}


def test_a_real_filter_that_matches_nothing_says_so_and_gives_the_total(registry):
    data = registry.call("get_devices_by_department", department="Nowhere").data
    assert data["count"] == 0 and data["result_scope"] == "filtered"
    assert data["devices_without_this_filter"] > 0 and data["departments_with_devices"]
    assert "department = Nowhere" in data["message"] and "does not show" in data["message"]


def test_plural_category_and_part_names_are_found(registry):
    assert registry.call("get_devices_by_category", category="Ventilators").data["count"] > 0
    part = MockDataProvider().get_part_inventory("h1")[0].part_name
    found = registry.call("get_part_inventory", hospital_id="h1", part_name=part + "s").data
    assert found["count"] > 0 and found["filters_applied"] == {"part_name": part}


def test_an_unknown_part_is_neither_in_nor_out_of_stock(registry):
    data = registry.call("get_part_inventory", hospital_id="h1", part_name="zzz").data
    assert data["count"] == 0 and "in_stock" not in data and data["parts_recorded"]


def test_an_empty_low_stock_list_is_not_an_empty_store(registry):
    provider = MockDataProvider()
    provider.get_low_stock_parts = lambda hospital_id: []
    data = build_registry(provider, allow_unscoped_calls=True).call("get_low_stock_parts", hospital_id="h1").data
    assert data["count"] == 0 and data["stock_of_recorded_parts"]
    row = data["stock_of_recorded_parts"][0]
    executed = ok("get_low_stock_parts", data, {"hospital_id": "h1"})
    said = f"No low-stock parts were found. The stock of {row['part_name']} is {{}}."
    assert judge(said.format(row["quantity_on_hand"]), executed)[0] == "PASS"
    assert judge(said.format(row["quantity_on_hand"] + 1), executed)[0] != "PASS"


def test_searches_and_archived_devices_are_marked_incomplete(registry):
    assert registry.call("search_devices", query="zzz").data["result_scope"] == "incomplete"
    assert registry.call("get_devices_by_status", status="decommissioned").data["result_scope"] == "incomplete"
