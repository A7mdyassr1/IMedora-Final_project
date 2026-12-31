"""
Phase AI-10.3 regression tests: final grounding hardening.

  1. Per-device claim binding - "DEV-010 and DEV-011 are active" is checked for EACH device; one match never
     validates the others, and one device's record never validates another device's claim.
  2. Conversation context - a device named earlier keeps its identity; if its records were not returned for this
     request, the claim is UNVERIFIABLE (never silently re-bound to the opened device); several devices -> AMBIGUOUS.
  3. Units - checked against the attribute's dimension: missing, incompatible and unsupported units are rejected,
     exact conversions accepted, counts need no unit.
  4. Hospital counts - hospitals resolved only through records of the user's trusted (AI-9) scope; unknown or
     unauthorized places, unverifiable filters and incomplete lists never produce a verified count.

Run with:
    python -m pytest ai/tests/test_grounding_ai103.py -v
"""
import json

import pytest

from ai.agents.chatbot import ChatbotAgent
from ai.grounding import ClaimStatus
from ai.models.chat import ChatMessage, ChatRole
from ai.security.testing import grant
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_grounding import DEVICE, ISSUER, OTHER_DEVICE, REGISTRY, ground, ok, status

FACT_CHECK = "Fact check (added automatically):"
H1_ONLY = ISSUER.trusted(hospitals=[grant("h1")])
THIRD_DEVICE = {**DEVICE, "device_id": "dev-012", "device_code": "DEV-012", "qr_identifier": "QR-H1-DEV-012",
                "name": "Syringe Pump", "status": "active", "next_maintenance_due_date": "2026-11-20"}


def real(tool, args=None, context=None):
    result = REGISTRY.session(context or ISSUER.trusted()).execute(tool, args or {})
    return (tool, args or {}, result, False)


def devices(*items):  # DEV-010 active, due 2026-12-01 | DEV-011 out_of_service, due 2027-02-02 | DEV-012 active
    return ok("search_devices", {"count": len(items), "items": list(items)}, {"query": "pump"})


def flagged(r):
    return [c for c in r.checks() if c.flagged]


def refused(check, *statuses):
    return check.status != ClaimStatus.SUPPORTED and check.flagged and (not statuses or check.status in statuses)


# ============================================================================ 1. per-device claim binding
def test_1_a_joint_status_claim_is_checked_for_each_device():
    r = ground("DEV-010 and DEV-011 are active.", devices(DEVICE, OTHER_DEVICE))
    check = status(r, "are active")
    assert refused(check, ClaimStatus.CONTRADICTED) and "dev-011" in check.explanation.lower()


def test_1_a_joint_claim_true_for_every_device_is_verified_by_each_devices_own_record():
    r = ground("DEV-010 and DEV-012 are active.", devices(DEVICE, OTHER_DEVICE, THIRD_DEVICE))
    check = status(r, "are active")
    assert check.status == ClaimStatus.SUPPORTED and flagged(r) == []
    assert {ref.record_id for ref in check.refs} == {"dev-010", "dev-012"}  # never DEV-011's record


@pytest.mark.parametrize("sentence, ok_", [
    ("DEV-010, DEV-012 and DEV-011 are active.", False),
    ("DEV-010, DEV-012 and DEV-011 are not decommissioned.", True),
    ("DEV-010 and DEV-012 are active, and DEV-011 is out of service.", True),
])
def test_1_three_devices(sentence, ok_):
    r = ground(sentence, devices(DEVICE, OTHER_DEVICE, THIRD_DEVICE))
    assert (flagged(r) == []) == ok_, [(c.text, c.status.value, c.explanation) for c in r.checks()]


def test_1_separate_clauses_bind_their_own_device():
    good = ground("DEV-010 is active and DEV-011 is out of service.", devices(DEVICE, OTHER_DEVICE))
    assert flagged(good) == []
    swapped = ground("DEV-010 is out of service and DEV-011 is active.", devices(DEVICE, OTHER_DEVICE))
    assert all(refused(status(swapped, t)) for t in ("is out of service", "is active"))


def test_1_a_joint_date_claim_is_checked_for_each_device():
    check = status(ground("DEV-010 and DEV-011 are next due on 2026-12-01.", devices(DEVICE, OTHER_DEVICE)),
                   "2026-12-01")
    assert refused(check) and "dev-011" in check.explanation.lower()  # 2026-12-01 is only DEV-010's


def test_1_a_joint_number_claim_is_checked_for_each_record():
    parts = real("get_part_inventory", {"hospital_id": "h1"})  # HEPA Filter 3 | Battery Pack 2
    r = ground("The HEPA Filter and the Battery Pack have 3 units on hand.", parts)
    check = status(r, "3 units")
    assert refused(check) and "battery" in check.explanation.lower()


def test_1_a_device_without_a_record_makes_the_joint_claim_unverified():
    check = status(ground("DEV-010 and DEV-099 are active.", devices(DEVICE)), "are active")
    assert refused(check) and "dev-099" in check.explanation.lower()


def test_1_conflicting_records_of_one_device_are_not_hidden_by_another_device():
    a = ok("get_device", {"found": True, "item": DEVICE}, {"device_id": "dev-010"})
    b = ok("search_devices", {"count": 2, "items": [{**DEVICE, "status": "out_of_service"}, THIRD_DEVICE]}, {"query": "x"})
    check = status(ground("DEV-010 and DEV-012 are active.", a, b), "are active")
    assert refused(check, ClaimStatus.CONFLICTING)


# ============================================================================ 2. conversation context
def test_2_an_earlier_device_without_records_is_not_replaced_by_the_opened_device():
    r = ground("It is active.", devices(DEVICE), focus=["dev-010"],
               history=[("user", "Tell me about DEV-005.")], question="Is it active?")
    check = status(r, "is active")
    assert refused(check, ClaimStatus.UNVERIFIABLE) and check.reason == "SUBJECT_NOT_RETRIEVED"
    assert "dev-005" in check.explanation.lower()


def test_2_a_device_named_earlier_in_the_reply_without_records_is_not_replaced():
    check = status(ground("DEV-099 needs a check. It is active.", devices(DEVICE), focus=["dev-010"]), "is active")
    assert refused(check, ClaimStatus.UNVERIFIABLE)


def test_2_several_devices_in_the_earlier_turn_make_it_ambiguous():
    r = ground("It is out of service.", devices(DEVICE, OTHER_DEVICE),
               history=[("user", "Compare DEV-010 and DEV-011.")], question="Is it out of service?")
    assert refused(status(r, "is out of service"), ClaimStatus.AMBIGUOUS)


def test_2_precedence_is_unchanged_question_before_history_before_opened_device():
    history = [("user", "Tell me about DEV-010.")]
    r = ground("It is out of service.", devices(DEVICE, OTHER_DEVICE), history=history, question="And DEV-011?",
               focus=["dev-010"])
    assert status(r, "is out of service").status == ClaimStatus.SUPPORTED and flagged(r) == []


def _turn(context, plan_calls, reply, question, history=(), device_id=None):
    plan = json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in plan_calls]})
    agent = ChatbotAgent(MockLLMService(responses=[plan, '{"tool_calls": []}', reply]), REGISTRY, context=context)
    return agent.respond(question, device_id=device_id, history=list(history))


def test_2_consecutive_chatbot_requests_keep_the_device():
    ctx = ISSUER.trusted()
    due3 = REGISTRY.session(ctx).execute("get_device_profile", {"device_id": "dev-003"}).data["item"]
    first = _turn(ctx, [("get_device_profile", {"device_id": "dev-003"})], "DEV-003 is active.", "Is DEV-003 active?")
    history = [ChatMessage(role=ChatRole.user, content="Is DEV-003 active?"),
               ChatMessage(role=ChatRole.assistant, content=first.response.message)]
    second = _turn(ctx, [("get_device_profile", {"device_id": "dev-003"})],
                   f"It is next due on {due3['next_maintenance_due_date']}.", "When is it due?", history)
    assert status(second.grounding, due3["next_maintenance_due_date"]).status == ClaimStatus.SUPPORTED
    # the next request opened from DEV-001 but did not fetch DEV-003 again: "it" is still DEV-003 - not verifiable
    dev1 = REGISTRY.session(ctx).execute("get_device_profile", {"device_id": "dev-001"}).data["item"]
    third = _turn(ctx, [("get_device_profile", {"device_id": "dev-001"})],
                  f"It is next due on {dev1['next_maintenance_due_date']}.", "When is it due?", history,
                  device_id="dev-001")
    check = status(third.grounding, dev1["next_maintenance_due_date"])
    assert refused(check, ClaimStatus.UNVERIFIABLE) and FACT_CHECK in " ".join(third.response.details)
    assert third.response.verification.outcome.value == "REVIEW_REQUIRED"


def test_2_a_device_hidden_by_ai9_is_never_bound_and_nothing_crosses_tenants():
    history = [ChatMessage(role=ChatRole.user, content="What about DEV-005?")]  # dev-005 belongs to h2
    turn = _turn(H1_ONLY, [("get_device_profile", {"device_id": "dev-005"}), ("get_device_profile", {"device_id": "dev-001"})],
                 "It is active.", "Is it active?", history, device_id="dev-001")
    assert refused(status(turn.grounding, "is active"), ClaimStatus.UNVERIFIABLE)
    refs = [ref for c in turn.grounding.checks() for ref in c.refs if ref.hospital_id]
    assert all(ref.hospital_id == "h1" for ref in refs)


# ============================================================================ 3. units
@pytest.mark.parametrize("sentence, text, match", [
    ("The MTTR is 54.5 hours.", "54.5 hours", "exact"),
    ("The MTTR is 3270 minutes.", "3270 minutes", "converted"),
    ("The MTTR is 2.27 days.", "2.27 days", "converted"),
])
def test_3_the_attribute_dimension_and_exact_conversions_are_accepted(sentence, text, match):
    check = status(ground(sentence, real("get_mttr")), text)
    assert check.status == ClaimStatus.SUPPORTED and check.match == match


@pytest.mark.parametrize("sentence, text, reason", [
    ("The MTTR is 54.5.", "54.5", "MISSING_UNIT"),
    ("The MTTR is 12 kg.", "12 kg", "INCOMPATIBLE_UNIT"),
    ("The MTTR is 54.5 kg.", "54.5 kg", None),
    ("The MTTR is 0.08 months.", "0.08 months", "INCOMPATIBLE_UNIT"),  # months are never converted to hours
    ("The MTTR is 54.5 fortnights.", "54.5", "UNSUPPORTED_UNIT"),
])
def test_3_missing_incompatible_and_unsupported_units_are_rejected(sentence, text, reason):
    check = status(ground(sentence, real("get_mttr")), text)
    assert refused(check) and (reason is None or check.reason == reason), (check.status, check.reason)


def test_3_a_count_attribute_needs_no_unit_and_rejects_a_measured_one():
    parts = real("get_low_stock_parts", {"hospital_id": "h1"})
    assert status(ground("The HEPA Filter reorder threshold is 5.", parts), "5").status == ClaimStatus.SUPPORTED
    check = status(ground("The HEPA Filter reorder threshold is 5 kg.", parts), "5 kg")
    assert refused(check) and check.reason == "INCOMPATIBLE_UNIT"


def test_3_a_field_without_a_unit_is_not_matched_to_a_measured_claim():
    stats = real("get_maintenance_statistics", context=H1_ONLY)  # corrective: 3 (a count)
    check = status(ground("There were 3 hours of corrective maintenance.", stats), "3 hours")
    assert refused(check) and check.reason == "INCOMPATIBLE_UNIT"


# ============================================================================ 4. hospital counts
def test_4_a_hospital_is_resolved_only_through_records_of_the_trusted_scope():
    # a record naming "Alexandria General Hospital" (h2) inside a response whose trusted scope is h1 only
    leaked = {**THIRD_DEVICE, "hospital_id": "h2", "hospital_name": "Alexandria General Hospital"}
    listing = ok("get_devices_by_status", {"count": 2, "items": [{**DEVICE, "hospital_name": "Cairo Medical Center"},
                                                                 leaked]}, {"status": "active"})
    check = status(ground("There is 1 active device at Alexandria General Hospital.", listing), "1")
    assert refused(check, ClaimStatus.UNVERIFIABLE)


def test_4_an_unknown_place_without_a_hospital_suffix_is_not_counted():
    active_h1 = real("get_devices_by_status", {"status": "active"}, context=H1_ONLY)
    check = status(ground("There are 3 active devices in Alexandria General.", active_h1), "3")
    assert refused(check, ClaimStatus.UNVERIFIABLE)


def test_4_a_department_filter_on_records_without_departments_is_unverifiable():
    check = status(ground("There are 2 open tickets in the ICU.", real("get_open_tickets")), "2")
    assert refused(check, ClaimStatus.UNVERIFIABLE) and check.reason == "FILTER_NOT_VERIFIABLE"


def test_4_ticket_statuses_beyond_open_are_counted_correctly():
    evidence = (real("get_resolved_tickets"), real("get_devices_by_department", {"department": "ICU"}))
    r = ground("There is 1 resolved ticket at Cairo Medical Center.", *evidence)
    assert status(r, "1").status == ClaimStatus.SUPPORTED and flagged(r) == []
    in_progress = ground("There is 1 in progress ticket at Cairo Medical Center.", real("get_open_tickets"),
                         real("get_devices_by_department", {"department": "ICU"}))
    assert status(in_progress, "1").status == ClaimStatus.SUPPORTED  # the open list covers "in progress"
    wrong = status(ground("There are 3 in progress tickets at Cairo Medical Center.", real("get_open_tickets"),
                          real("get_devices_by_department", {"department": "ICU"})), "3")
    assert refused(wrong, ClaimStatus.CONTRADICTED)


def test_4_a_risk_qualifier_needs_a_risk_filtered_list():
    icu = real("get_devices_by_department", {"department": "ICU"})
    assert refused(status(ground("There is 1 critical device in the ICU.", icu), "1"), ClaimStatus.UNVERIFIABLE)
    critical = real("get_critical_risk_devices")  # DEV-001 (ICU) and DEV-007 (Emergency)
    r = ground("There is 1 critical device in the ICU.", critical)
    assert status(r, "1").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_4_analytics_totals_are_never_combined_with_an_incomplete_list():
    r = ground("There are 8 devices in the ICU.", real("get_device_status_distribution"),
               real("search_devices", {"query": "ventilator"}))
    assert refused(status(r, "8 devices"), ClaimStatus.UNVERIFIABLE)


def test_4_a_search_result_count_is_not_a_hospital_count():
    search = real("search_devices", {"query": "ventilator"})  # 1 result - a search, not every device
    assert refused(status(ground("There is 1 device.", search), "1 device"))
    found = ground("The search found 1 device.", search)
    assert status(found, "1 device").status == ClaimStatus.SUPPORTED and flagged(found) == []


def test_4_complete_list_and_cross_tenant_rules_still_hold():
    icu = real("get_devices_by_department", {"department": "ICU"})
    assert status(ground("There are 2 devices in the ICU.", icu), "2 devices").status == ClaimStatus.SUPPORTED
    active_h1 = real("get_devices_by_status", {"status": "active"}, context=H1_ONLY)
    other = status(ground("There are 3 active devices at Alexandria General Hospital.", active_h1), "3")
    assert refused(other) and "Alexandria" in other.explanation
