"""
Phase AI-10.4 regression tests: the two false-VERIFIED defects found by the AI-10.3 audit, and the final answer.

  Task 1 - joint numeric claims: "together/combined/in total" is a SUM across the named devices, "each" is checked per
           device, and a plain joint count ("DEV-010 and DEV-011 have 2 open tickets") is AMBIGUOUS - never silently
           read either way. Counts come only from complete lists of the trusted scope; analytics totals and searches
           are never combined in.
  Task 2 - claim grading: identifying the subject (DEV-010) is not verifying the claim. A qualifier IMedora does not
           record ("operational", "broken", "new") is UNVERIFIABLE - the sentence is never graded as verified.
  Task 3 - the final user-visible answer, through the backend entry point: every flagged claim is marked in the note,
           with its real status; the model's text is kept as written; the public contract is unchanged.

Run with:
    python -m pytest ai/tests/test_grounding_ai104.py -v
"""
import json

import pytest

from ai.agents.catalog import build_agent_registry
from ai.agents.orchestrator import Orchestrator
from ai.agents.chatbot import ChatbotAgent
from ai.grounding import ClaimStatus, render_note
from ai.integration.handler import AIRequestHandler
from ai.security.testing import grant
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_grounding import DEVICE, ISSUER, OTHER_DEVICE, REGISTRY, ground, ok, profile, status, ticket
from ai.tools.registry import build_registry
from ai.quality.gate import BLOCKED_MESSAGE

FACT_CHECK = "Fact check (added automatically):"
H1_ONLY = ISSUER.trusted(hospitals=[grant("h1")])
DEV11 = {**OTHER_DEVICE, "status": "active"}
DEV12 = {**DEVICE, "device_id": "dev-012", "device_code": "DEV-012", "qr_identifier": "QR-H1-DEV-012"}


def real(tool, args=None, context=None):
    result = REGISTRY.session(context or ISSUER.trusted()).execute(tool, args or {})
    return (tool, args or {}, result, False)


def devices(*items):  # device records confirming the devices exist in the user's scope
    return ok("search_devices", {"count": len(items), "items": list(items)}, {"query": "pump"})


def open_tickets(**per_device):  # a COMPLETE hospital-wide open-tickets list: open_tickets(**{"dev-010": 2})
    items = [ticket(f"tkt-{dev[-3:]}{i}", "open", device=dev) for dev, n in per_device.items() for i in range(n)]
    return ok("get_open_tickets", {"count": len(items), "items": items, "message": None})


def number(r):
    checks = [c for c in r.checks() if c.atom.value == "number"]
    assert len(checks) == 1, [(c.text, c.status.value) for c in r.checks()]
    return checks[0]


def refused(check, *statuses):
    return check.status != ClaimStatus.SUPPORTED and check.flagged and (not statuses or check.status in statuses)


# ============================================================================ Task 1 - joint numeric claims
@pytest.mark.parametrize("word", ["Together", "Combined", "In total"])
@pytest.mark.parametrize("counts, claimed, holds", [
    ({"dev-010": 1, "dev-011": 1}, 2, True),    # 1 + 1 = 2
    ({"dev-010": 2, "dev-011": 0}, 2, True),    # 2 + 0 = 2 (no open ticket for DEV-011 in the complete list)
    ({"dev-010": 2, "dev-011": 2}, 2, False),   # 2 + 2 = 4, not 2  <- the AI-10.3 false VERIFIED
    ({"dev-010": 2, "dev-011": 2}, 4, True),
    ({"dev-010": 1, "dev-011": 1}, 3, False),   # an incorrect total
])
def test_t1_an_aggregate_claim_is_the_sum_across_the_devices(word, counts, claimed, holds):
    sentence = f"{word}, DEV-010 and DEV-011 have {claimed} open tickets."
    check = number(ground(sentence, devices(DEVICE, DEV11), open_tickets(**counts)))
    if holds:
        assert check.status == ClaimStatus.SUPPORTED and not check.flagged, check.explanation
    else:
        assert refused(check, ClaimStatus.CONTRADICTED) and str(sum(counts.values())) in check.explanation


@pytest.mark.parametrize("counts, holds", [
    ({"dev-010": 2, "dev-011": 2}, True),
    ({"dev-010": 1, "dev-011": 1}, False),
    ({"dev-010": 2, "dev-011": 0}, False),
])
def test_t1_an_each_claim_is_checked_for_every_device(counts, holds):
    check = number(ground("Each of DEV-010 and DEV-011 has 2 open tickets.", devices(DEVICE, DEV11),
                          open_tickets(**counts)))
    if holds:
        assert check.status == ClaimStatus.SUPPORTED and not check.flagged
    else:
        assert refused(check, ClaimStatus.CONTRADICTED)


@pytest.mark.parametrize("counts", [{"dev-010": 1, "dev-011": 1}, {"dev-010": 2, "dev-011": 2},
                                    {"dev-010": 2, "dev-011": 0}])
def test_t1_a_plain_joint_count_is_ambiguous(counts):
    check = number(ground("DEV-010 and DEV-011 have 2 open tickets.", devices(DEVICE, DEV11), open_tickets(**counts)))
    assert refused(check, ClaimStatus.AMBIGUOUS) and check.reason == "AMBIGUOUS_AGGREGATE"


def test_t1_three_device_aggregate():
    evidence = (devices(DEVICE, DEV11, DEV12), open_tickets(**{"dev-010": 1, "dev-011": 1, "dev-012": 1}))
    assert number(ground("Together, DEV-010, DEV-011 and DEV-012 have 3 open tickets.", *evidence)).status \
        == ClaimStatus.SUPPORTED
    assert refused(number(ground("Together, DEV-010, DEV-011 and DEV-012 have 2 open tickets.", *evidence)),
                   ClaimStatus.CONTRADICTED)


def test_t1_a_device_without_a_record_makes_the_aggregate_unverifiable():
    check = number(ground("Together, DEV-010 and DEV-099 have 2 open tickets.", devices(DEVICE),
                          open_tickets(**{"dev-010": 2})))
    assert refused(check, ClaimStatus.UNVERIFIABLE) and "dev-099" in check.explanation.lower()


def test_t1_conflicting_ticket_records_are_not_summed_silently():
    listing = open_tickets(**{"dev-010": 1, "dev-011": 1})
    other = ok("get_device_tickets", {"count": 1, "items": [ticket("tkt-0100", "resolved", device="dev-010")],
                                      "message": None}, {"device_id": "dev-010"})
    check = number(ground("Together, DEV-010 and DEV-011 have 2 open tickets.", devices(DEVICE, DEV11), listing, other))
    assert refused(check, ClaimStatus.CONFLICTING)


@pytest.mark.parametrize("source", ["search", "analytics"])
def test_t1_incomplete_lists_and_analytics_totals_are_never_summed(source):
    evidence = {"search": ok("search_tickets", {"count": 2, "items": [ticket("tkt-1", "open", device="dev-010"),
                                                                       ticket("tkt-2", "open", device="dev-011")]},
                             {"query": "pump"}),
                "analytics": real("get_ticket_distribution")}[source]
    check = number(ground("Together, DEV-010 and DEV-011 have 2 open tickets.", devices(DEVICE, DEV11), evidence))
    assert refused(check, ClaimStatus.UNVERIFIABLE)


def test_t1_real_data_aggregate_through_ai9():
    evidence = (real("get_open_tickets"), real("get_device_profile", {"device_id": "dev-004"}),
                real("get_device_profile", {"device_id": "dev-007"}))  # one open ticket each (in progress / parts)
    assert number(ground("Together, DEV-004 and DEV-007 have 2 open tickets.", *evidence)).status == ClaimStatus.SUPPORTED
    assert refused(number(ground("Together, DEV-004 and DEV-007 have 1 open ticket.", *evidence)), ClaimStatus.CONTRADICTED)


def test_t1_cross_tenant_device_is_never_counted():
    evidence = (real("get_open_tickets", context=H1_ONLY), real("get_device_profile", {"device_id": "dev-004"}, H1_ONLY),
                real("get_device_profile", {"device_id": "dev-005"}, H1_ONLY))  # dev-005 is h2: AI-9 hides it
    check = number(ground("Together, DEV-004 and DEV-005 have 1 open ticket.", *evidence))
    assert refused(check, ClaimStatus.UNVERIFIABLE) and "dev-005" in check.explanation.lower()


# ============================================================================ Task 2 - qualifiers and claim grading
@pytest.mark.parametrize("record_status", ["active", "out_of_service"])
@pytest.mark.parametrize("qualifier", ["operational", "broken", "new", "critical"])
def test_t2_an_unknown_qualifier_is_never_graded_verified(record_status, qualifier):
    r = ground(f"DEV-010 is {qualifier}.", profile(status=record_status))
    assert r.claims and r.claims[0].status != ClaimStatus.SUPPORTED
    check = status(r, qualifier)
    assert refused(check, ClaimStatus.UNVERIFIABLE) and check.reason == "UNKNOWN_QUALIFIER"
    assert r.summary().get("supported", 0) == 0  # identifying DEV-010 is not counted as a supported claim


def test_t2_an_unknown_qualifier_about_the_opened_device_is_flagged():
    r = ground("The device is operational.", profile(), focus=["dev-010"])
    assert refused(status(r, "operational"), ClaimStatus.UNVERIFIABLE)


@pytest.mark.parametrize("record_status, expected", [("active", ClaimStatus.CONTRADICTED),
                                                     ("out_of_service", ClaimStatus.SUPPORTED)])
def test_t2_known_statuses_keep_their_verdicts(record_status, expected):
    r = ground("DEV-010 is out of service.", profile(status=record_status))
    assert status(r, "is out of service").status == expected and r.claims[0].status == expected


def test_t2_subject_identification_is_reported_separately_from_claims():
    r = ground("DEV-010 is active.", profile())
    assert r.claims[0].status == ClaimStatus.SUPPORTED and r.notes == []
    summary = r.summary()
    assert summary.get("supported") == 1 and summary.get("subject_identified") == 1


@pytest.mark.parametrize("sentence", ["DEV-010 was not found.", "That device is not available.",
                                      "Infusion pumps are common in ICUs."])
def test_t2_statements_without_a_record_qualifier_are_not_flagged(sentence):
    looked = ok("get_device_profile", {"found": False, "item": None, "message": "No device found."},
                {"device_id": "dev-010"})
    assert ground(sentence, looked).notes == []


# ============================================================================ Task 3 - final user-visible answer
def _answer(reply, plan_calls, context=None):
    plan = json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in plan_calls]})
    llm = MockLLMService(responses=[plan, '{"tool_calls": []}', reply])
    handler = AIRequestHandler(ISSUER.verifier(), Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm))
    token = ISSUER.token(hospitals=[grant("h1")]) if context == "h1" else ISSUER.token()
    return handler.handle({"question": "Status?"}, token).public_dict()


def _internal_note(reply, plan_calls):
    """QVL v1 withholds a contradicted reply (BLOCK); its AI-10 note is still produced and is checked here."""
    plan = json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in plan_calls]})
    llm = MockLLMService(responses=[plan, '{"tool_calls": []}', reply])
    turn = ChatbotAgent(llm, build_registry(MockDataProvider()), context=ISSUER.trusted()).respond("Status?")
    return render_note(turn.grounding) or ""


def _note_lines(message):
    note = message.split(FACT_CHECK, 1)[1] if FACT_CHECK in message else ""
    return [line for line in note.splitlines() if line.startswith("- ")]


def test_t3_a_correct_answer_is_returned_exactly_as_written():
    out = _answer("DEV-004 is under maintenance.", [("get_device_profile", {"device_id": "dev-004"})])
    assert out["message"] == "DEV-004 is under maintenance." and out["response"]["message"] == out["message"]


@pytest.mark.parametrize("reply, wording", [
    ("DEV-004 is active.", "does not match the evidence"),                       # contradicted
    ("DEV-004 is operational.", "could not be verified"),                        # unknown qualifier
    ("DEV-004 and DEV-007 have 2 open tickets.", "is ambiguous"),                # joint count
    ("Together, DEV-004 and DEV-007 have 1 open ticket.", "does not match the evidence"),  # wrong aggregate
])
def test_t3_every_flagged_claim_is_marked_in_the_final_answer_with_its_real_status(reply, wording):
    out = _answer(reply, [("get_open_tickets", {}), ("get_device_profile", {"device_id": "dev-004"}),
                          ("get_device_profile", {"device_id": "dev-007"})])
    message = out["message"]
    if wording == "does not match the evidence":  # QVL v1: contradicted -> withheld, never shown with a warning
        assert out["response"]["verification"]["outcome"] == "BLOCK" and message == BLOCKED_MESSAGE
        lines = _note_lines(_internal_note(reply, [("get_open_tickets", {}),
                                                   ("get_device_profile", {"device_id": "dev-004"}),
                                                   ("get_device_profile", {"device_id": "dev-007"})]))
    else:
        assert out["response"]["verification"]["outcome"] == "REVIEW_REQUIRED"
        assert message == reply                     # the model's text is kept as written (no rewriting, no notice)
        lines = _note_lines("\n".join(out["response"]["details"]))
    assert lines and any(wording in line for line in lines), lines
    assert not any("verified:" in line and "could not" not in line for line in lines)


def test_t3_several_flagged_claims_each_get_a_line():
    reply = "DEV-004 is active. DEV-007 is operational. DEV-004 and DEV-007 have 2 open tickets."
    calls = [("get_open_tickets", {}), ("get_device_profile", {"device_id": "dev-004"}),
             ("get_device_profile", {"device_id": "dev-007"})]
    out = _answer(reply, calls)
    assert out["response"]["verification"]["outcome"] == "BLOCK" and out["message"] == BLOCKED_MESSAGE  # QVL v1
    lines = _note_lines(_internal_note(reply, calls))
    assert len(lines) == 3, lines
    assert any("does not match" in l for l in lines) and any("could not be verified" in l for l in lines) \
        and any("is ambiguous" in l for l in lines)


def test_t3_the_public_contract_is_unchanged_and_tenants_stay_isolated():
    out = _answer("Together, DEV-004 and DEV-005 have 1 open ticket.",
                  [("get_open_tickets", {}), ("get_device_profile", {"device_id": "dev-004"}),
                   ("get_device_profile", {"device_id": "dev-005"})], context="h1")
    assert set(out) == {"correlation_id", "status", "agent_name", "message", "response", "error_code", "error_message"}
    assert set(out["response"]) == {"message", "source_type", "sources", "data_available", "issues", "verification",
                                    "answer_type", "references", "details"}
    assert any("could not be verified" in line for line in _note_lines("\n".join(out["response"]["details"])))
