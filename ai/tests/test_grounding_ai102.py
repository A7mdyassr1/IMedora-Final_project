"""
Phase AI-10.2 regression tests: the three limitations left open by AI-10.1.

  Task 1 - subject resolution (D6): "it" is the device named before (in this reply, the question or an earlier turn),
           else the device the chat was opened from; when several devices disagree the claim is ambiguous - for
           statuses, dates AND numbers.
  Task 2 - units: a measured value (hours, days, %...) is verified only when the reply states its unit.
  Task 3 - hospital counts ("There are 12 ventilators in the ICU"): verified only against a complete list covering
           exactly what the sentence counts, inside the user's trusted scope (AI-9); never across tenants.

Real tool output (AI-9 session, mock data) is used wherever a tool provides the case. Run with:
    python -m pytest ai/tests/test_grounding_ai102.py -v
"""
import json

import pytest

from ai.agents.chatbot import ChatbotAgent
from ai.grounding import ClaimStatus
from ai.models.chat import ChatMessage, ChatRole
from ai.security.testing import grant
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_grounding import DEVICE, ISSUER, OTHER_DEVICE, REGISTRY, ground, note, ok, status

FACT_CHECK = "Fact check (added automatically):"
H1_ONLY = ISSUER.trusted(hospitals=[grant("h1")])


def real(tool, args=None, context=None):
    result = REGISTRY.session(context or ISSUER.trusted()).execute(tool, args or {})
    return (tool, args or {}, result, False)


def both_devices():  # DEV-010: active, next due 2026-12-01 | DEV-011: out_of_service, next due 2027-02-02
    return ok("search_devices", {"count": 2, "items": [DEVICE, OTHER_DEVICE]}, {"query": "pump"})


def flagged(r):
    return [c for c in r.checks() if c.flagged]


def ambiguous(check):
    return check.status != ClaimStatus.SUPPORTED and check.flagged and check.reason == "AMBIGUOUS_SUBJECT"


# ============================================================================ Task 1 - subject resolution
def test_t1_a_pronoun_date_refers_to_the_device_named_before():
    # "It" is DEV-010; 2027-02-02 is DEV-011's due date, so it is reported as belonging to another record
    r = ground("DEV-010 is active. It is next due on 2027-02-02.", both_devices())
    check = status(r, "2027-02-02")
    assert check.status == ClaimStatus.MISATTRIBUTED and check.reason == "WRONG_RECORD" and check.flagged
    assert [ref.record_id for ref in check.refs] == ["dev-011"]
    own = status(ground("DEV-010 is active. It is next due on 2026-12-01.", both_devices()), "2026-12-01")
    assert own.status == ClaimStatus.SUPPORTED and own.refs[0].record_id == "dev-010"


def test_t1_a_pronoun_number_refers_to_the_record_named_before():
    parts = real("get_part_inventory", {"hospital_id": "h1"})  # HEPA Filter 3 | Tubing 18 | Battery Pack 2
    r = ground("The HEPA Filter is low on stock. It has 18 units on hand.", parts)
    check = status(r, "18 units")
    assert check.status == ClaimStatus.CONTRADICTED and check.flagged  # the HEPA Filter has 3


@pytest.mark.parametrize("sentence, text", [
    ("It is out of service.", "is out of service"),        # status
    ("It is next due on 2027-02-02.", "2027-02-02"),         # date
])
def test_t1_ambiguous_status_and_date_are_flagged(sentence, text):
    assert ambiguous(status(ground(sentence, both_devices()), text))


def test_t1_it_after_two_named_devices_is_ambiguous():
    r = ground("DEV-010 and DEV-011 are listed. It is next due on 2027-02-02.", both_devices())
    assert ambiguous(status(r, "2027-02-02"))


def test_t1_ambiguous_number_is_flagged():
    parts = real("get_part_inventory", {"hospital_id": "h1"})
    assert ambiguous(status(ground("It has 18 units on hand.", parts), "18 units"))


def test_t1_a_named_record_still_verifies_its_own_number():
    parts = real("get_part_inventory", {"hospital_id": "h1"})
    r = ground("The HEPA Filter has 3 units on hand.", parts)
    assert status(r, "3 units").status == ClaimStatus.SUPPORTED and flagged(r) == []


@pytest.mark.parametrize("sentence, text, expected", [
    ("It is next due on 2027-02-02.", "2027-02-02", ClaimStatus.MISATTRIBUTED),  # DEV-011's date; DEV-010 opened
    ("It is out of service.", "is out of service", ClaimStatus.CONTRADICTED),    # DEV-010 is active
])
def test_t1_the_opened_device_is_used_when_no_device_was_named_before(sentence, text, expected):
    check = status(ground(sentence, both_devices(), focus=["dev-010"]), text)
    assert check.status == expected and check.flagged
    assert ground(sentence.replace("2027-02-02", "2026-12-01").replace("out of service", "active"),
                  both_devices(), focus=["dev-010"]).notes == []  # DEV-010's own values pass


def test_t1_a_device_named_before_outranks_the_opened_device():
    r = ground("DEV-011 is out of service. It is next due on 2027-02-02.", both_devices(), focus=["dev-010"])
    assert status(r, "2027-02-02").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_t1_the_device_named_in_the_question_carries_over():
    r = ground("It is next due on 2027-02-02.", both_devices(), question="When is DEV-011 due?")
    assert status(r, "2027-02-02").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_t1_the_question_outranks_the_opened_device():
    r = ground("It is out of service.", both_devices(), question="And DEV-011?", focus=["dev-010"])
    assert status(r, "is out of service").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_t1_device_context_is_kept_across_consecutive_questions():
    history = [("user", "Tell me about DEV-011."), ("assistant", "DEV-011 is out of service.")]
    r = ground("It is next due on 2027-02-02.", both_devices(), history=history, question="When is it due?")
    assert status(r, "2027-02-02").status == ClaimStatus.SUPPORTED and flagged(r) == []
    wrong = ground("It is next due on 2026-12-01.", both_devices(), history=history, question="When is it due?")
    assert status(wrong, "2026-12-01").flagged  # that is DEV-010's date, not DEV-011's


def test_t1_the_latest_turn_naming_a_device_wins():
    history = [("user", "Tell me about DEV-011."), ("assistant", "DEV-011 is out of service."),
               ("user", "And DEV-010?"), ("assistant", "DEV-010 is active.")]
    r = ground("It is next due on 2026-12-01.", both_devices(), history=history, question="When is it due?")
    assert status(r, "2026-12-01").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_t1_consecutive_questions_through_the_chatbot():
    dev3 = REGISTRY.session(ISSUER.trusted()).execute("get_device_profile", {"device_id": "dev-003"})
    due = dev3.data["item"]["next_maintenance_due_date"]
    plan = json.dumps({"tool_calls": [{"tool": "get_device_profile", "arguments": {"device_id": "dev-001"}},
                                      {"tool": "get_device_profile", "arguments": {"device_id": "dev-003"}}]})
    history = [ChatMessage(role=ChatRole.user, content="How is DEV-003 doing?"),
               ChatMessage(role=ChatRole.assistant, content="DEV-003 is active.")]
    agent = ChatbotAgent(MockLLMService(responses=[plan, '{"tool_calls": []}', f"It is next due on {due}."]),
                         REGISTRY, context=ISSUER.trusted())
    turn = agent.respond("When is it due?", history=history)
    assert status(turn.grounding, due).status == ClaimStatus.SUPPORTED
    assert FACT_CHECK not in turn.response.message


# ============================================================================ Task 2 - units
def test_t2_a_measured_value_without_its_unit_is_flagged():
    check = status(ground("The MTTR is 54.5.", real("get_mttr")), "54.5")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged and check.reason == "MISSING_UNIT"
    assert "hour" in check.explanation


def test_t2_a_percentage_without_the_percent_sign_is_flagged():
    check = status(ground("Preventive compliance is 100.", real("get_preventive_compliance")), "100")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged and check.reason == "MISSING_UNIT"


def test_t2_a_wrong_value_without_a_unit_is_still_flagged():
    check = status(ground("The MTTR is 12.", real("get_mttr")), "12")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged


@pytest.mark.parametrize("sentence, text, match", [
    ("The MTTR is 54.5 hours.", "54.5 hours", "exact"),
    ("The MTTR is 2.27 days.", "2.27 days", "converted"),
    ("Preventive compliance is 100%.", "100%", "exact"),
])
def test_t2_an_explicit_compatible_unit_is_verified(sentence, text, match):
    tool = "get_preventive_compliance" if "compliance" in sentence else "get_mttr"
    check = status(ground(sentence, real(tool)), text)
    assert check.status == ClaimStatus.SUPPORTED and check.match == match


@pytest.mark.parametrize("sentence, text", [("The MTTR is 54.5 kg.", "54.5 kg"), ("The MTTR is 54.5%.", "54.5%")])
def test_t2_an_incompatible_unit_is_never_compared(sentence, text):
    check = status(ground(sentence, real("get_mttr")), text)
    assert check.status != ClaimStatus.SUPPORTED and check.flagged


def test_t2_a_count_needs_no_unit_its_definition_is_a_count():
    parts = real("get_low_stock_parts", {"hospital_id": "h1"})
    r = ground("The HEPA Filter reorder threshold is 5.", parts)
    assert status(r, "5").status == ClaimStatus.SUPPORTED and flagged(r) == []


# ============================================================================ Task 3 - hospital counts
def test_t3_a_correct_department_count_is_verified():
    icu = real("get_devices_by_department", {"department": "ICU"})
    for sentence, text in [("There are 2 devices in the ICU.", "2 devices"),
                           ("There is 1 ventilator in the ICU.", "1")]:
        r = ground(sentence, icu)
        assert status(r, text).status == ClaimStatus.SUPPORTED and flagged(r) == [], sentence


def test_t3_a_wrong_count_is_contradicted():
    check = status(ground("There are 12 ventilators in the ICU.", real("get_devices_by_department", {"department": "ICU"})),
                   "12")
    assert check.status == ClaimStatus.CONTRADICTED and check.flagged and "1" in check.explanation


@pytest.mark.parametrize("evidence", ["search", "distribution", "nothing"])
def test_t3_a_count_without_a_complete_list_is_not_accepted(evidence):
    executed = {"search": [real("search_devices", {"query": "ventilator"})],  # a search is never a complete list
                "distribution": [real("get_device_status_distribution")],  # totals, but no ventilator breakdown
                "nothing": []}[evidence]
    check = status(ground("There are 12 ventilators in the ICU.", *executed), "12")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged


def test_t3_a_list_narrower_than_the_claim_is_not_a_count_of_it():
    # the ICU list says nothing about ventilators outside the ICU
    check = status(ground("There is 1 ventilator across all departments.",
                          real("get_devices_by_department", {"department": "ICU"})), "1")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged


def test_t3_a_hospital_count_counts_only_that_hospital():
    active = real("get_devices_by_status", {"status": "active"})  # h1: 3 active, h2: 3 active (user sees both)
    r = ground("There are 3 active devices at Cairo Medical Center.", active)
    assert status(r, "3").status == ClaimStatus.SUPPORTED and flagged(r) == []
    wrong = status(ground("There are 6 active devices at Cairo Medical Center.", active), "6")
    assert wrong.status == ClaimStatus.CONTRADICTED and wrong.flagged  # 6 is both hospitals together


def test_t3_another_tenants_hospital_is_never_counted():
    active_h1 = real("get_devices_by_status", {"status": "active"}, context=H1_ONLY)  # AI-9: h1 records only
    assert {i["hospital_id"] for i in active_h1[2].data["items"]} == {"h1"}
    other = status(ground("There are 3 active devices at Alexandria General Hospital.", active_h1), "3")
    assert other.status != ClaimStatus.SUPPORTED and other.flagged
    org_total = status(ground("There are 6 active devices.", active_h1), "6")
    assert org_total.status == ClaimStatus.CONTRADICTED and org_total.flagged  # this user's scope holds 3


def test_t3_our_hospital_is_ambiguous_when_the_user_has_several():
    check = status(ground("There are 6 active devices in our hospital.", real("get_devices_by_status", {"status": "active"})),
                   "6")
    assert check.status != ClaimStatus.SUPPORTED and check.flagged and check.reason == "AMBIGUOUS_SCOPE"
    one = ground("There are 3 active devices in our hospital.",
                 real("get_devices_by_status", {"status": "active"}, context=H1_ONLY))
    assert status(one, "3").status == ClaimStatus.SUPPORTED and flagged(one) == []


def test_t3_general_statements_about_device_types_are_not_flagged():
    r = ground("ICUs typically have 10 ventilators.", real("get_devices_by_department", {"department": "ICU"}))
    assert flagged(r) == []


def test_t3_existing_list_counts_keep_working():
    r = ground("There are 5 devices in the Main Building.", real("get_devices_by_location", {"location": "Main Building"}))
    assert status(r, "5 devices").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_t3_cross_tenant_count_through_the_chatbot_and_ai9():
    plan = json.dumps({"tool_calls": [{"tool": "get_devices_by_status", "arguments": {"status": "active"}}]})
    agent = ChatbotAgent(MockLLMService(responses=[plan, '{"tool_calls": []}',
                                                   "There are 3 active devices at Alexandria General Hospital."]),
                         REGISTRY, context=H1_ONLY)
    turn = agent.respond("How many active devices does Alexandria General Hospital have?")
    assert FACT_CHECK in " ".join(turn.response.details) and turn.response.verification.outcome.value == "REVIEW_REQUIRED"
    assert all(r.scope["hospital_ids"] == ["h1"] for r in turn.tool_results if r.scope)
    assert "Alexandria" in note(turn.grounding)
