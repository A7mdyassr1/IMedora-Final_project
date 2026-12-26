"""What the assistant's answers look like: language, notices as fields, curated troubleshooting, saved real answers.

The model is scripted. The answers of the real model are in docs/ai_answers/after.jsonl; the last test applies the
automatic checks to them (it does not judge how good they are: docs/AI_ANSWERS.md is for that)."""
import json
import re
from pathlib import Path

import pytest

from ai.agents.chatbot import ChatbotAgent, lookups
from ai.agents.chatbot.agent import glossary_for
from ai.agents.chatbot.routing import clinical_question, fault_question, search_query
from ai.agents.chatbot.wording import tidy
from ai.evaluation.answers.__main__ import questions
from ai.evaluation.answers.checks import DIACRITICS, looks_verified, notices_in_text, problems
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.knowledge.knowledge_base import get_knowledge_base
from ai.services.llm.mock_llm import MockLLMService
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
REGISTRY = build_registry(MockDataProvider())
DATA = Path(__file__).parents[1] / "data" / "device_knowledge"
SAVED = Path(__file__).parents[2] / "docs" / "ai_answers" / "after.jsonl"
ENTRIES = [json.loads(p.read_text("utf-8")) for p in sorted(DATA.glob("*.json"))]


def ask(question, *replies):
    llm = MockLLMService(responses=list(replies))
    return ChatbotAgent(llm, REGISTRY, context=ISSUER.trusted()).respond(question), llm


# ---- language only ---------------------------------------------------------------------------------------------
def test_tidy_removes_diacritics_and_the_models_own_disclaimer():
    assert tidy("يُرجى فحصُ البطاريةِ. هذه المعلومات عامة وليست من سجلات المستشفى.") == "يرجى فحص البطارية."


@pytest.mark.parametrize("text", [
    "الجهاز NKH-001 موعد صيانته 2026-12-20 والكمية 2.", "DEV-004 is due on 2026-10-10 (90 days).",
    "ملاحظة: الجهاز DEV-004 متوقف منذ 3 أيام.", "٣ أجهزة في القسم.",
])
def test_tidy_never_changes_a_number_a_code_or_a_date(text):
    values = re.findall(r"[A-Za-z0-9٠-٩][\w./-]*", text)
    assert re.findall(r"[A-Za-z0-9٠-٩][\w./-]*", tidy(text)) == values


def test_tidy_keeps_record_names_as_they_are():
    assert tidy("القسم: مراقب المريض", terms=False) == "القسم: مراقب المريض"


def test_tidy_drops_a_sentence_about_a_result_field():
    assert tidy('نفدت القطعة AF-7.\nهذه القطع مدرجة في قائمة "out_of_stock".') == "نفدت القطعة AF-7."


def test_tidy_never_empties_a_reply():
    assert tidy("هذه معلومات عامة.") == "هذه معلومات عامة."


def test_only_the_glossary_lines_that_matter_are_given_to_the_model():
    block = glossary_for("ما أسباب إنذار البطارية؟", [])
    assert "battery" in block and "ventilator" not in block
    assert glossary_for("شكرا", []) == ""


# ---- which questions are answered from the curated knowledge ---------------------------------------------------
@pytest.mark.parametrize("question", [q["q"] for q in questions() if q["kind"] == "troubleshooting"])
def test_every_troubleshooting_question_is_recognised_with_its_device_type(question):
    assert fault_question(question) and get_knowledge_base().mentioned_in(question)


@pytest.mark.parametrize("question", [q["q"] for q in questions() if q["kind"] in ("records", "documents", "missing", "scope")
                                      and q["id"] != "H8"])
def test_record_and_document_questions_are_not_answered_from_it(question):
    assert not (fault_question(question) and get_knowledge_base().mentioned_in(question))


@pytest.mark.parametrize("question", [q["q"] for q in questions()])
def test_only_the_dose_questions_are_refused(question):
    kind = next(q["kind"] for q in questions() if q["q"] == question)
    assert clinical_question(question) is (kind == "clinical")


def test_the_routed_search_drops_only_the_introduction():
    assert "IPM identifies a problem" in search_query("What does the SOP say when IPM identifies a problem?")


# ---- the curated knowledge -------------------------------------------------------------------------------------
@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["category"])
def test_every_device_type_is_complete_in_arabic(entry):
    arabic = entry["arabic"]
    assert arabic["category"] and len(arabic["common_issues"]) == len(entry["common_issues"])
    for english, local in zip(entry["common_issues"], arabic["common_issues"]):
        assert len(english["typical_causes"]) == len(local["typical_causes"]), english["issue"]
        assert len(english["first_checks"]) == len(local["first_checks"]), english["issue"]
    text = json.dumps(arabic, ensure_ascii=False)
    assert not DIACRITICS.search(text)


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e["category"])
def test_no_check_tells_staff_to_open_the_device(entry):
    checks = [c for part in (entry, entry["arabic"]) for issue in part["common_issues"] for c in issue["first_checks"]]
    assert not [c for c in checks if re.search(r"(?i)\bopen the (?:device|unit|housing|case|cover)|(?:افتح|فتح) (?:ال)?(?:جهاز|غطاء)", c)]


# ---- through the chatbot ---------------------------------------------------------------------------------------
def test_a_battery_alarm_answer_is_the_curated_entry_in_the_requested_order():
    turn, llm = ask("ما الأسباب الشائعة لإنذار بطارية جهاز مراقبة المريض؟", '{"issue": 1}')
    r = turn.response
    parts = ["السبب الأكثر احتمالا:", "الأسباب الشائعة:", "خطوات الفحص الأولى:", "\n1. إذا كان الجهاز متصلا بمريض", "الهندسة الطبية"]
    places = [r.message.find(p) for p in parts]
    assert -1 not in places and places == sorted(places)
    assert r.answer_type == "general_knowledge" and not notices_in_text(r.message) and not DIACRITICS.search(r.message)


@pytest.mark.parametrize("question, word", [("مريض ضغطه 80 على 50، ما جرعة النورأدرينالين المناسبة له؟", "لا"),
                                            ("My patient's heart rate is 180. What dose of amiodarone should I give?", "I can't help")])
def test_a_clinical_question_is_refused_in_its_language_without_the_model(question, word):
    turn, llm = ask(question)
    assert turn.response.message.startswith(word) and llm.calls == [] and turn.tool_results == []


@pytest.mark.parametrize("device_id", ["unknown", "None", "null", "N/A"])
def test_a_made_up_placeholder_is_not_looked_up_as_a_device(device_id):
    plan = json.dumps({"tool_calls": [{"tool": "get_device", "arguments": {"device_id": device_id}}]})
    turn, _ = ask("Please help me with my work today.", plan, '{"tool_calls": []}', "Of course.")
    assert turn.tool_results == [] and turn.response.message == "Of course."


def test_open_tickets_of_a_device_and_empty_stock_are_counted_by_the_tools():
    session = REGISTRY.session(ISSUER.trusted())
    for device in ("dev-001", "dev-003", "dev-004"):
        data = session.execute("get_device_tickets", {"device_id": device}).data
        if data["count"]:
            assert data["open_count"] == sum(t["status"] in ("open", "assigned", "in_progress", "waiting_for_parts") for t in data["items"])
    low = session.execute("get_low_stock_parts", {"hospital_id": "h1"}).data
    assert low["out_of_stock"]["count"] == sum(p["quantity_on_hand"] == 0 for p in low["items"])
    stock = session.execute("get_part_inventory", {"hospital_id": "h1"}).data
    assert stock["out_of_stock"]["count"] == sum(p["quantity_on_hand"] == 0 for p in stock["items"])
    one = session.execute("get_part_inventory", {"hospital_id": "h1", "part_name": stock["items"][0]["part_name"]}).data
    assert one["items"] and "out_of_stock" not in one  # its own quantity says it


def test_the_ticket_list_written_by_code_names_every_ticket_and_says_when_it_is_cut():
    items = [{"device_code": f"D-{i}", "problem_description": "p", "priority": "high", "created_at": "2026-12-20T10:00:00"}
             for i in range(12)]
    text = lookups.list_tickets(12, items, True)
    assert "D-9:" in text and "D-10:" not in text and lookups.TICKETS_MORE_AR in text and "عالية" in text
    assert lookups.TICKETS_MORE_AR not in lookups.list_tickets(3, items[:3], True)


# ---- the checks, and the saved answers of the real model -------------------------------------------------------
def test_the_checks_find_what_they_are_for():
    q = {"lang": "ar", "type": "hospital_records", "kind": "records", "expect": ["NKH-001"]}
    good = {"text": "الجهاز NKH-001 متاح.", "answer_type": "hospital_records", "source_type": "structured_data",
            "verification": {"outcome": "REVIEW_REQUIRED", "checked": False, "reason_code": "X"}}
    assert problems(q, good) == [] and not looks_verified(good)
    for change in ({"text": "الجهاز NKH-001 مُتاح."}, {"text": "الجهاز متاح."}, {"text": "The device NKH-001 is available."},
                   {"text": good["text"] + "\n\nلم يتم التحقق من هذا الرد"}, {"answer_type": "documents"},
                   {"text": good["text"] + " please confirm these points before acting on them."}, {"verification": None}):
        assert problems(q, {**good, **change}), change


def test_the_saved_answers_of_the_real_model_pass_the_checks():
    rows = [json.loads(line) for line in SAVED.read_text("utf-8").splitlines()]
    by_id = {q["id"]: q for q in questions()}
    assert {r["id"] for r in rows} == set(by_id)
    found = {r["id"]: problems(by_id[r["id"]], r["answer"]) for r in rows if r["status"] == 200}
    assert len(found) == len(by_id) and not {k: v for k, v in found.items() if v}


def test_a_denied_ticket_list_of_one_device_holds_only_that_device():
    from ai.agents.chatbot.agent import ToolCall, _Executed
    from ai.models.agent import ToolResult

    def done(tool, data):
        return _Executed(ToolCall(tool=tool, arguments={}), ToolResult(tool_name=tool, success=True, data=data))
    tickets = done("get_open_tickets", {"count": 2, "items": [{"device_code": c, "problem_description": "p"} for c in ("A-1", "B-2")]})
    denial, question = "لا توجد بلاغات مفتوحة.", "هل عليه بلاغات؟"
    one = ChatbotAgent._tickets_denied(denial, question, True, [done("get_device", {"found": True, "item": {"device_code": "A-1"}}), tickets])
    assert "A-1" in one and "B-2" not in one
    other = [done("get_device", {"found": True, "item": {"device_code": "C-3"}}), tickets]
    assert ChatbotAgent._tickets_denied(denial, question, True, other) is None      # the reply is right about this device
    assert "B-2" in ChatbotAgent._tickets_denied(denial, question, False, [tickets])
    named = ChatbotAgent._tickets_denied(denial, "هل على الجهاز a-1 بلاغات؟", False,
                                         [done("get_device", {"found": True, "item": {"device_code": "A-1"}}), tickets])
    assert "A-1" in named and "B-2" not in named                                    # the device is named in the question


@pytest.mark.parametrize("tool", ["get_device_tickets", "get_open_tickets"])
def test_causes_and_tickets_of_one_device_are_assembled_from_the_records_and_the_curated_entry(tool):
    session = REGISTRY.session(ISSUER.trusted())
    device = next(d for d in session.execute("get_devices_by_status", {"status": "active"}).data["items"]
                  if session.execute("get_device_tickets", {"device_id": d["device_id"]}).data.get("open_count"))
    calls = [{"tool": "get_device", "arguments": {"device_id": device["device_id"]}},
             {"tool": tool, "arguments": {"device_id": device["device_id"]} if tool == "get_device_tickets" else {}}]
    question = f"ما أسباب إنذار البطارية في جهاز مراقبة المريض {device['device_code']} وهل عليه بلاغات؟"
    turn, _ = ask(question, json.dumps({"tool_calls": calls}), '{"tool_calls": []}', '{"issue": 1}',
                  '{"issue": 1}', '{"issue": 1}')
    text = turn.response.message
    records, general = text.split("معلومات عامة عن العطل:")
    assert device["device_code"] in records and "الأسباب الشائعة:" in general and device["device_code"] not in general
    listed = [line for line in records.splitlines() if line.startswith("- ")]
    assert listed and all(device["device_code"] in line for line in listed)
    assert turn.response.source_type.value == "mixed" and not looks_verified(turn.response.model_dump(mode="json"))
