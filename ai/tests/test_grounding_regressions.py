"""
Phase AI-10.1 regression tests: the defects found by the AI-10 audit (D1-D12, F1-F2) and Arabic safety.

Each test states the APPROVED behaviour after the AI-10.1 fixes. Written before the fixes on purpose: tests for a
defect that still exists fail until it is corrected. Defect ids refer to the AI-10.1 pre-implementation audit.

Approved decisions used here:
  1. Arabic note only when the request used records/documents or the reply contains digits or ids.
  2. Any Arabic-script character makes a reply Arabic ("ar") or mixed ("mixed"): no automatic verdicts at all.
  3. A number may match through its unit alone only for explicit, non-count units (hours, days, %...).
  4. An ambiguous slash date (01/12/2026) gets a note.

Run with:
    python -m pytest ai/tests/test_grounding_regressions.py -v
"""
import json

import pytest

from ai.agents.chatbot import ChatbotAgent
from ai.agents.prompts import load_prompt
from ai.grounding import AtomKind, ClaimStatus
from ai.grounding.evidence import EvidenceCollector
from ai.grounding.extraction import extract
from ai.models.chat import ChatResponse
from ai.security.testing import grant
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_grounding import (
    CATEGORIES, DEVICE, ISSUER, OTHER_DEVICE, REGISTRY, documents, ground, note, ok, passage, profile, status, ticket,
    tickets,
)

AR_NOTE = "لم يتم التحقق تلقائياً"
EN_NOTE = "not checked automatically"
NO_MORE_TOOLS = '{"tool_calls": []}'


def real(tool, args=None, context=None):
    """A tool result exactly as the AI-9 session returns it (real registry, mock data, signed context)."""
    result = REGISTRY.session(context or ISSUER.trusted()).execute(tool, args or {})
    return (tool, args or {}, result, False)


def flagged(r):
    return [c for c in r.checks() if c.flagged]


def not_verified(check):
    return check.status != ClaimStatus.SUPPORTED and check.flagged


def mttr(hours, **extra):
    return ok("get_mttr", {"found": True, "result": {"metric_name": "mttr", "unit": "hours", "filters_applied": {},
                                                     "value": {"mttr_hours": hours, **extra}}})


def agent_with(*replies, context=None):
    return ChatbotAgent(MockLLMService(responses=list(replies)), REGISTRY, context=context or ISSUER.trusted())


def plan(*calls):
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in calls]})


# ============================================================================ D1 numeric field / unit matching
def test_d1_digits_inside_a_text_field_do_not_verify_a_count():
    # real DEV-001 profile: location "Main Building, Floor 2, Room 201"
    r = ground("DEV-001 has 2 open tickets.", real("get_device_profile", {"device_id": "dev-001"}))
    assert not_verified(status(r, "2"))


def test_d1_a_number_repeated_with_its_label_from_a_text_field_is_supported():
    r = ground("DEV-001 is in Room 201.", real("get_device_profile", {"device_id": "dev-001"}))
    assert status(r, "201").status == ClaimStatus.SUPPORTED and r.notes == []


def test_d1_a_count_needs_the_same_counted_thing():
    # real distribution: 8 devices in total - that is not a number of tickets
    r = ground("There are 8 open tickets at the hospital.", real("get_device_status_distribution"))
    assert not_verified(status(r, "8"))


def test_d1_a_unitless_number_needs_a_named_field():
    r = ground("Our hospital logged 48 this quarter.", mttr(48.0, sample_size=3))
    assert not_verified(status(r, "48"))


def test_d1_named_field_still_verifies_and_contradicts():
    assert status(ground("The MTTR is 54.5 hours.", real("get_mttr")), "54.5 hours").status == ClaimStatus.SUPPORTED
    wrong = status(ground("The MTTR is 12 hours.", real("get_mttr")), "12 hours")
    assert wrong.status == ClaimStatus.CONTRADICTED and wrong.flagged


def test_d1_explicit_non_count_unit_may_match_by_unit_alone():
    # decision 3: "365 days" matches frequency_days = 365 although "frequency" is not named
    r = ground("DEV-001 is serviced every 365 days.", real("get_next_maintenance", {"device_id": "dev-001"}))
    check = status(r, "365 days")
    assert check.status == ClaimStatus.SUPPORTED and check.refs[0].field == "frequency_days"


def test_d1_wrong_compliance_is_not_verified_by_an_unrelated_bucket_share():
    # F3: 12% equals the rounded share of the "due_soon" bucket (1 of 8) - not the compliance rate (100%)
    r = ground("Preventive compliance is 12%.", real("get_preventive_compliance"))
    assert not_verified(status(r, "12%"))


# ============================================================================ D2 / F1 tool arguments are never evidence
@pytest.mark.parametrize("tool, args, sentence, text", [
    ("get_repeated_failures", {"min_tickets": 7}, "DEV-001 has had 7 repeated failures.", "7"),
    ("get_preventive_compliance", {"due_soon_days": 37}, "37 devices are due soon.", "37 devices"),
    ("get_mttr", {"date_from": "2025-02-14"}, "The last repair was resolved on 2025-02-14.", "2025-02-14"),
    ("get_upcoming_calibrations", {"within_days": 45}, "45 calibrations are coming up.", "45"),
])
def test_d2_f1_tool_arguments_and_their_echoes_are_never_evidence(tool, args, sentence, text):
    r = ground(sentence, real(tool, args))
    check = status(r, text)
    assert check.status != ClaimStatus.SUPPORTED
    assert check.flagged
    for c in r.checks():
        for ref in c.refs:
            assert not (ref.field or "").startswith("filters_applied"), ref
            assert ref.note != "lookup parameter", ref


def test_d2_a_search_parameter_does_not_verify_a_hospital_fact():
    docs = documents(passage("doc-a", "Pump Manual A", "Replace the inlet filter every 250 hours.", page=4))
    docs = (docs[0], {**docs[1], "top_k": 5}, docs[2], docs[3])
    r = ground("DEV-010 had 5 failures this year.", profile(), docs)
    assert not_verified(status(r, "5"))


def test_d2_a_user_number_passed_as_an_argument_stays_user_provided():
    r = ground("DEV-001 has had 7 repeated failures.", real("get_repeated_failures", {"min_tickets": 7}),
               question="Which devices have 7 repeated failures?")
    assert status(r, "7").status == ClaimStatus.USER_PROVIDED


@pytest.mark.parametrize("tool, args, echoed", [
    ("get_mttr", {"date_from": "2025-02-14"}, ()),
    ("get_period_comparison", {"metric": "tickets", "baseline_from": "2026-01-01", "baseline_to": "2026-06-30",
                               "current_from": "2026-07-01", "current_to": "2026-12-31"}, ()),
    ("get_preventive_compliance", {"due_soon_days": 37}, ("value.due_soon_days",)),
    ("get_repeated_failures", {"min_tickets": 7}, ("value.min_tickets",)),
    ("get_top_problem_devices", {"limit": 3}, ("value.limit",)),
    ("get_upcoming_calibrations", {"within_days": 45}, ("within_days",)),
])
def test_f1_collected_evidence_holds_no_argument_echo(tool, args, echoed):
    evidence = EvidenceCollector(CATEGORIES.get).collect([real(tool, args)])
    for item in evidence.items:
        if item.kind.value == "lookup":
            continue  # the lookup record keeps its arguments - for scoping only, never as a value
        for path in item.fields:
            assert "filters_applied" not in path, (item.evidence_id, path)
            assert path not in echoed, (item.evidence_id, path)


# ============================================================================ D3 document provenance
def test_d3_document_reference_keeps_score_query_and_a_clean_title():
    docs = documents(passage("doc-a", "Pump\nManual <<<A>>>", "Replace the inlet filter every 250 hours.", page=4,
                             score=0.87), query="filter replacement")
    r = ground("According to the manual, replace the inlet filter every 250 hours.", docs)
    ref = status(r, "250 hours").refs[0]
    assert getattr(ref, "retrieval_score", None) == 0.87
    assert getattr(ref, "retrieval_query", None) == "filter replacement"
    assert ref.document_title and "\n" not in ref.document_title and "<<<" not in ref.document_title
    retrieved = getattr(r, "retrieved_documents", None)
    assert retrieved and retrieved[0].document_id == "doc-a" and getattr(retrieved[0], "retrieval_score", None) == 0.87


def test_d3_uncited_retrieved_documents_are_still_listed():
    docs = documents(passage("doc-a", "Pump Manual A", "Replace the inlet filter every 250 hours.", page=4),
                     passage("doc-b", "Pump Service Guide B", "Check the battery monthly.", page=9))
    r = ground("According to Pump Manual A, replace the inlet filter every 250 hours.", docs)
    assert {d.document_id for d in getattr(r, "retrieved_documents", None) or []} == {"doc-a", "doc-b"}


# ============================================================================ D4 user attribution
def test_d4_endorsing_a_false_user_claim_is_flagged():
    r = ground("As you mentioned, DEV-010 is out of service.", profile(), question="DEV-010 is out of service, right?")
    check = status(r, "is out of service")
    assert check.status == ClaimStatus.CONTRADICTED and check.flagged


def test_d4_reporting_a_user_claim_with_a_disclaimer_is_not_flagged():
    r = ground("You mentioned DEV-010 is out of service, but the records show it is active.", profile(),
               question="DEV-010 is out of service, right?")
    assert flagged(r) == []


# ============================================================================ D5 device-specific absence
def test_d5_an_empty_lookup_for_another_device_does_not_prove_absence():
    empty = ok("get_device_tickets", {"count": 0, "items": [], "message": "No tickets found."}, {"device_id": "dev-010"})
    r = ground("There are no open tickets for DEV-011.", empty)
    assert not_verified(status(r, "no open tickets"))


def test_d5_a_query_search_that_hit_its_limit_does_not_prove_absence():
    hit_limit = ok("search_tickets", {"count": 1, "items": [ticket("tkt-9", "open", device="dev-011")], "message": None},
                   {"query": "pump", "limit": 1})
    r = ground("There are no tickets for DEV-010.", profile(), hit_limit)
    assert not_verified(status(r, "no tickets"))


def test_d5_a_list_that_reports_more_items_than_it_returned_does_not_prove_absence():
    partial = ok("get_open_tickets", {"count": 5, "items": [ticket("tkt-9", "open", device="dev-011")], "message": None})
    r = ground("There are no open tickets for DEV-010.", profile(), partial)
    assert not_verified(status(r, "no open tickets"))


def test_d5_a_lookup_argument_alone_never_confirms_the_device():
    # the empty lookup names dev-010 in its ARGUMENTS, but no record shows dev-010 is in the user's hospitals
    empty = ok("get_device_tickets", {"count": 0, "items": [], "message": "No tickets found."}, {"device_id": "dev-010"})
    check = status(ground("There are no open tickets for DEV-010.", empty), "no open tickets")
    assert not_verified(check) and check.reason == "DEVICE_NOT_CONFIRMED"


def test_d5_a_complete_hospital_list_proves_absence_for_a_device_in_scope():
    full = ok("get_open_tickets", {"count": 1, "items": [ticket("tkt-9", "open", device="dev-011")], "message": None})
    r = ground("There are no open tickets for DEV-010.", profile(), full)
    assert status(r, "no open tickets").status == ClaimStatus.SUPPORTED and flagged(r) == []


def test_d5_out_of_scope_device_absence_is_not_verified_through_ai9():
    h1_only = ISSUER.trusted(hospitals=[grant("h1")])
    executed = real("get_device_tickets", {"device_id": "dev-005"}, context=h1_only)  # dev-005 belongs to h2
    assert executed[2].success and executed[2].data["count"] == 0  # AI-9 hides it: an empty list, not a denial
    r = ground("There are no tickets for DEV-005.", executed)
    assert not_verified(status(r, "no tickets"))


# ============================================================================ D6 subject of the sentence
def test_d6_a_pronoun_refers_to_the_device_named_before():
    both = ok("search_devices", {"count": 2, "items": [DEVICE, OTHER_DEVICE]}, {"query": "pump"})
    r = ground("DEV-010 is next due on 2026-12-01. It is out of service.", both)
    check = status(r, "is out of service")
    assert check.status == ClaimStatus.CONTRADICTED and check.flagged  # DEV-010 is active


def test_d6_an_ambiguous_subject_is_not_verified_by_some_other_device():
    both = ok("search_devices", {"count": 2, "items": [DEVICE, OTHER_DEVICE]}, {"query": "pump"})
    assert not_verified(status(ground("It is out of service.", both), "is out of service"))


def test_d6_the_device_the_chat_was_opened_from_is_the_default_subject():
    both = ok("search_devices", {"count": 2, "items": [DEVICE, OTHER_DEVICE]}, {"query": "pump"})
    check = status(ground("It is out of service.", both, focus=["dev-010"]), "is out of service")
    assert check.status == ClaimStatus.CONTRADICTED


# ============================================================================ D7 whole-reply contradictions
def _conflicting_status():
    a = ok("get_device", {"found": True, "item": DEVICE}, {"device_id": "dev-010"})
    b = ok("search_devices", {"count": 1, "items": [{**DEVICE, "status": "out_of_service"}]}, {"query": "DEV-010"})
    return a, b


def test_d7_conflict_values_given_in_different_sentences_need_no_note():
    r = ground("The device record says DEV-010 is active. The search result says DEV-010 is out of service.",
               *_conflicting_status())
    assert flagged(r) == [] and r.notes == []


def test_d7_document_conflict_given_in_different_sentences_needs_no_note():
    docs = documents(passage("doc-a", "Pump Manual A", "Replace the inlet filter every 250 hours.", page=4),
                     passage("doc-b", "Pump Service Guide B", "Replace the inlet filter every 500 hours.", page=9))
    r = ground("Pump Manual A says to replace the inlet filter every 250 hours. "
               "Pump Service Guide B says to replace the inlet filter every 500 hours.", docs)
    assert flagged(r) == []


def test_d7_a_conflict_stated_only_partly_is_still_flagged():
    r = ground("DEV-010 is active.", *_conflicting_status())
    assert status(r, "is active").status == ClaimStatus.CONFLICTING and status(r, "is active").flagged


def test_d7_a_reply_contradicting_itself_is_flagged():
    r = ground("DEV-010 is active. DEV-010 is out of service.")
    assert any(c.reason == "REPLY_SELF_CONTRADICTION" and c.flagged for c in r.checks())


# ============================================================================ D8 document ids
@pytest.mark.parametrize("doc_id", ["doc-v60", "3f2b9c1e-1a2b-4c3d-8e9f-0a1b2c3d4e5f"])
def test_d8_a_retrieved_document_cited_by_its_id_is_supported(doc_id):
    docs = documents(passage(doc_id, "V60 Service Manual", "Replace the inlet filter every 250 hours.", page=4))
    r = ground(f"According to {doc_id}, replace the inlet filter every 250 hours.", docs)
    assert flagged(r) == []
    assert status(r, doc_id).status == ClaimStatus.SUPPORTED


def test_d8_an_unretrieved_document_id_is_a_fabricated_source():
    docs = documents(passage("doc-v60", "V60 Service Manual", "Replace the inlet filter every 250 hours.", page=4))
    check = status(ground("According to doc-x99, replace the inlet filter every 250 hours.", docs), "doc-x99")
    assert check.status == ClaimStatus.FABRICATED_SOURCE and check.flagged


# ============================================================================ D9 years, current values, due kinds, "open"
def test_d9a_a_year_must_belong_to_the_device_and_the_date_kind():
    both = ok("search_devices", {"count": 2, "items": [DEVICE, OTHER_DEVICE]}, {"query": "pump"})
    assert not_verified(status(ground("DEV-010 was installed in 2019.", both), "2019"))  # 2019 is DEV-011's
    assert status(ground("DEV-010 was installed in 2021.", both), "2021").status == ClaimStatus.SUPPORTED


def test_d9b_current_risk_is_the_latest_not_any_historical_level():
    history = ok("get_risk_history", {"count": 2, "scope": "history", "message": None, "items": [
        {"assessment_id": "ra-1", "device_id": "dev-010", "hospital_id": "h1", "risk_level": "low",
         "assessed_at": "2024-01-01T00:00:00Z"},
        {"assessment_id": "ra-2", "device_id": "dev-010", "hospital_id": "h1", "risk_level": "medium",
         "assessed_at": "2026-01-01T00:00:00Z"}]}, {"device_id": "dev-010"})
    check = status(ground("DEV-010's current risk level is low.", profile(), history), "risk level is low")
    assert check.status == ClaimStatus.CONTRADICTED and check.flagged


def test_d9c_a_maintenance_due_date_does_not_verify_a_calibration_due_date():
    assert not_verified(status(ground("DEV-010's calibration is due on 2026-12-01.", profile()), "2026-12-01"))


def test_d9c_a_calibration_due_date_is_verified_by_the_qa_record():
    qa = ok("get_upcoming_calibrations", {"count": 1, "within_days": 30, "message": None, "items": [
        {"qa_id": "qa-9", "device_id": "dev-010", "hospital_id": "h1", "organization_id": "org-1",
         "record_type": "calibration", "status": "pass", "performed_at": "2025-12-05T09:00:00Z",
         "next_due_date": "2026-12-05"}]})
    r = ground("DEV-010's next calibration is due on 2026-12-05.", profile(), qa)
    assert status(r, "2026-12-05").status == ClaimStatus.SUPPORTED


def test_d9d_open_means_not_closed_like_get_open_tickets():
    r = ground("There are no open tickets for DEV-010.", tickets(ticket("tkt-1", "in_progress")))
    assert status(r, "no open tickets").status == ClaimStatus.CONTRADICTED


# ============================================================================ D10 false alarms
def test_d10a_share_pattern_does_not_span_clauses():
    r = ground("2 of 5 devices are overdue; compliance is 60%.")
    assert not any(c.atom == AtomKind.ARITHMETIC for c in r.checks())


def test_d10a_a_real_share_is_still_recomputed():
    assert status(ground("2 of 5 devices are overdue (50%)."), "2 of 5 devices are overdue (50%").status == \
        ClaimStatus.CONTRADICTED


def test_d10b_general_knowledge_about_the_device_type_is_not_flagged():
    r = ground("The ventilator alarm sounds after 15 seconds of apnea.", profile())
    assert flagged(r) == []


def test_d10c_a_utc_offset_in_the_reply_is_converted_before_comparing():
    t = tickets(ticket("tkt-8", "open", created="2026-03-05T04:30:00Z"))
    assert flagged(ground("Ticket tkt-8 was opened on 2026-03-05T06:30+02:00.", t)) == []
    wrong = ground("Ticket tkt-8 was opened on 2026-03-05T07:30+02:00.", t)
    assert any(c.reason == "TIME_MISMATCH" and c.flagged for c in wrong.checks())


@pytest.mark.parametrize("written", ["06:30 Cairo time", "04:30 Cairo time"])
def test_d10c_a_named_local_timezone_is_left_unchecked(written):
    t = tickets(ticket("tkt-8", "open", created="2026-03-05T04:30:00Z"))
    r = ground(f"Ticket tkt-8 was opened at {written}.", t)
    times = [c for c in r.checks() if c.atom == AtomKind.TIME]
    assert all(c.status != ClaimStatus.SUPPORTED for c in times) and flagged(r) == []


# ============================================================================ D11 compound units and ambiguous dates
def test_d11_a_rate_unit_is_not_matched_to_a_plain_volume():
    docs = documents(passage("doc-a", "Pump Manual A", "Prime the line with 5 mL of saline.", page=2))
    r = ground("According to Pump Manual A, prime the line with saline at 5 mL/h.", docs)
    assert all(c.status != ClaimStatus.SUPPORTED for c in r.checks() if c.atom == AtomKind.NUMBER)


def test_d11_the_same_rate_unit_is_supported():
    docs = documents(passage("doc-a", "Pump Manual A", "Set the priming rate to 5 mL/h.", page=2))
    r = ground("According to Pump Manual A, set the priming rate to 5 mL/h.", docs)
    assert flagged(r) == []


def test_d11_an_ambiguous_slash_date_gets_a_note():
    r = ground("DEV-010 is next due on 12/01/2026.", profile())
    assert any(c.reason == "AMBIGUOUS_DATE" and c.flagged for c in r.checks())
    assert "2026-12-01" in note(r)


# ============================================================================ D12 prompt
def test_d12_the_answer_prompt_makes_no_coverage_claim():
    answer = load_prompt("chatbot", "answer")
    assert "IMedora checks every reply" not in answer and "for any value that does not match" not in answer


def test_d12_the_answer_prompt_forbids_presenting_unconfirmed_values_as_verified():
    import re
    answer = load_prompt("chatbot", "answer")
    assert re.search(r"(?i)do not (say|call|describe)[^.\n]{0,60}(verified|confirmed)", answer)
    assert re.search(r"(?i)name the device", answer)


# ============================================================================ Arabic and mixed-language safety
def _assert_unchecked(r, language="ar", with_note=True):
    assert getattr(r, "checked", None) is False, "Arabic/mixed replies must not be checked automatically"
    assert getattr(r, "language", None) == language
    assert r.claims == [] and r.checks() == []
    text = note(r)
    if with_note:
        assert AR_NOTE in text and EN_NOTE in text
    else:
        assert text == ""


def test_arabic_digits_and_units_never_verified():
    _assert_unchecked(ground("متوسط وقت الإصلاح هو ٤٨ يوماً.", mttr(48.0)))


def test_arabic_date_kind_is_not_misread():
    _assert_unchecked(ground("موعد الصيانة القادمة للجهاز DEV-010 هو 2026-03-15.", profile()))  # a warranty date


def test_arabic_status_claim_is_not_checked():
    _assert_unchecked(ground("الجهاز DEV-010 خارج الخدمة.", profile()))


def test_arabic_absence_claim_is_not_checked():
    _assert_unchecked(ground("لا توجد تذاكر مفتوحة للجهاز DEV-010.", profile()))


def test_arabic_citation_and_page_are_not_checked():
    docs = documents(passage("doc-a", "Pump Manual A", "Replace the inlet filter every 250 hours.", page=4))
    _assert_unchecked(ground("وفقاً لدليل الخدمة صفحة ٤٠، يجب استبدال الفلتر كل ٢٥٠ ساعة.", docs))


def test_arabic_decimal_separator_is_never_parsed():
    _assert_unchecked(ground("متوسط وقت الإصلاح للجهاز DEV-010 هو ٥٤٫٥ ساعة.", mttr(54.5)))
    assert [a for a in extract("٥٤٫٥ ساعة").atoms if a.kind == "number"] == []  # even if the gate were bypassed


def test_arabic_percent_sign_is_never_parsed():
    assert extract("نسبة الامتثال ٨٥٪").atoms == []
    _assert_unchecked(ground("نسبة الامتثال ٨٥٪.", real("get_preventive_compliance")))


def test_arabic_digit_dates_are_never_parsed():
    assert [a for a in extract("الموعد ٢٠٢٦-١٢-٠١").atoms if a.kind == "date"] == []
    _assert_unchecked(ground("موعد الصيانة ٢٠٢٦-١٢-٠١.", profile()))


def test_latin_iso_date_and_device_id_inside_arabic_are_not_verified():
    _assert_unchecked(ground("الجهاز DEV-010 موعده 2026-12-01.", profile()))


def test_arabic_sentence_segmentation_cannot_leak_a_verdict():
    _assert_unchecked(ground("الجهاز DEV-010 نشط. موعد الصيانة 2026-12-01؟ نعم.", profile()))


def test_mixed_arabic_english_reply_is_unchecked_as_a_whole():
    _assert_unchecked(ground("DEV-010 is active. الجهاز نشط.", profile()), language="mixed")


def test_arabic_greeting_without_facts_gets_no_note():
    _assert_unchecked(ground("مرحباً! كيف يمكنني مساعدتك؟"), with_note=False)


def test_english_replies_are_still_checked():
    r = ground("DEV-010 is out of service.", profile())
    assert getattr(r, "checked", None) is True and getattr(r, "language", None) == "en"
    assert status(r, "is out of service").status == ClaimStatus.CONTRADICTED


def test_arabic_reply_through_the_chatbot_keeps_the_public_contract():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS, "الجهاز DEV-004 نشط.")
    turn = agent.respond("هل الجهاز DEV-004 يعمل؟")
    assert set(ChatResponse.model_fields) == {"message", "source_type", "sources", "data_available", "issues",
                                              "verification", "answer_type", "references", "details"}  # additive fields
    assert turn.response.message == "الجهاز DEV-004 نشط."             # no notice in the text
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"  # Arabic: never verified, never PASS
    assert turn.response.verification.checked is False
    assert turn.response.verification.reason_code == "REPLY_NOT_CHECKED_LANGUAGE"
    assert "Fact check (added automatically)" not in " ".join(turn.response.details)
    assert getattr(turn.grounding, "checked", None) is False
