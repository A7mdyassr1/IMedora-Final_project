"""
"What is a maintenance contract?" (ai/agents/chatbot/routing.py definition_question, agent.py GENERAL_TERM): the live demo
answered "A maintenance contract is not available in the current records." (2026-12-26), because the model was told that no
tool result exists. An earlier check passed that answer: it only looked for the word "contract". The checks here ask whether
a reply EXPLAINS the term: what kind of thing it is AND what it is for, with no claim that something is missing.

Run with:
    python -m pytest ai/tests/test_general_definitions.py -v
With the local model as well (Ollama on this computer, synthetic records only):
    IMEDORA_LOCAL_LLM_TESTS=1 python -m pytest ai/tests/test_general_definitions.py -v -s
"""
import os
import re

import pytest

from ai.agents.chatbot import ChatbotAgent, lookups
from ai.agents.chatbot.agent import GENERAL_TERM
from ai.agents.chatbot.routing import definition_question
from ai.models.verification import VerificationOutcome as O
from ai.tests.test_chatbot_lookups import NURSE, Backend, ask
from ai.tests.test_http_service import NO_MORE_TOOLS, plan

NO_TOOL = "TOOL RESULTS: none - no tool was called."

# ---- does a reply explain the term? ---------------------------------------------------------------------------
# A claim that information is missing, whatever else the reply says.
MISSING = re.compile(
    r"\bnot (?:available|found|recorded|a record|in the)\b|\bcould not be\b|\bunavailable\b|\bwithheld\b"
    r"|\bno (?:tool|records?|results?|information|data|specific|details|matching|contracts?)\b|\b(?:tool|search) results?\b"
    r"|لا (?:توجد|يوجد|تتوفر|يتوفر)|غير (?:متوفر|متاح|موجود|مسجل)|ليست? (?:متوفر|متاح|موجود)|لم (?:يتم|اجد|يعثر)|تعذر", re.I)
AGREEMENT = [r"\b(?:agreement|contract (?:between|with|that|in which)|arrangement)\b|اتفاق|عقد (?:بين|مع|يبرم|مبرم|مكتوب|رسمي)",
             r"\b(?:maintenance|repairs?|servicing|support|upkeep)\b.*\b(?:equipment|devices?|machines?)\b"
             r"|\b(?:equipment|devices?)\b.*\b(?:maintenance|repairs?|servicing|support)\b|(?:صيانه|اصلاح|خدمه|خدمات).*(?:جهاز|اجهزه|معدات)"
             r"|(?:جهاز|اجهزه|معدات).*(?:صيانه|اصلاح|خدمه)"]
MEANING = {  # every pattern of a term must be met: the kind of thing, then what it does or is for
    "contract": AGREEMENT,
    "preventive": [r"\b(?:inspect\w*|servic\w+|maintenance|tasks?|activit\w+|checks?|care|work|process|practice)\b|اجراءات|صيانه|فحص|اعمال|انشطه|عمليه",
                   r"\b(?:before|prevent\w*(?! maintenance)|avoid\w*|reduc\w*|minimi\w*|early)\b.{0,90}\b(?:fail\w*|break\w*|problems?|issues?|faults?|downtime|malfunctions?|occur|happen)\b"
                   r"|(?:قبل|منع|تجنب|تقليل|لتفادي|الحد من|يمنع|تفادي).{0,80}(?:عطل|اعطال|مشكل|مشاكل|فشل|توقف|حدوث|خلل)"],
    "calibration": [r"\b(?:compar\w+|adjust\w+|check\w*|verif\w+|set\w*|align\w*)\b|مقارنه|ضبط|تعديل|تحقق|التاكد|تصحيح|فحص|مطابق",
                    r"\b(?:accura\w+|measurements?|readings?|precis\w+)\b|دق|قياس|قراءات|قراءه"],
    "inspection": [r"\b(?:check\w*|examin\w+|review\w*|look\w*|assess\w*|evaluat\w*)\b|فحص|تحقق|التاكد|تقييم|مراجعه|معاينه",
                   r"\b(?:conditions?|safe\w*|damage|working|works?|function\w*|properly|wear|defects?|problems?|issues?|complian\w+|standards?)\b"
                   r"|حاله|سلام|امان|امن|تلف|يعمل|تعمل|عمل|عيوب|مشاكل|اعطال|صحيح|سليم"],
}


def explains(term, reply):
    from ai.agents.chatbot.routing import normalise_arabic
    text = " ".join(normalise_arabic(reply).casefold().split())
    return not MISSING.search(text) and all(re.search(p, text) for p in MEANING[term])


GOOD = [
    ("contract", "A maintenance contract is an agreement between a hospital and a service provider for the regular repair and servicing of medical equipment."),
    ("contract", "عقد الصيانة هو اتفاق بين المستشفى وشركة متخصصة لصيانة الأجهزة الطبية وإصلاحها."),
    ("preventive", "Preventive maintenance is planned inspection and servicing that finds problems before they cause a failure."),
    ("preventive", "الصيانة الوقائية هي إجراءات دورية تنفذ على الأجهزة قبل حدوث الأعطال."),
    ("calibration", "Calibration compares a device's readings with a known reference and adjusts them so that they are accurate."),
    ("calibration", "المعايرة هي مقارنة قراءات الجهاز بمرجع معروف وضبطه لضمان دقة القياس."),
    ("calibration", "المعايرة هي عملية تحقق من دقة الأجهزة الطبية لضمان أن قياساتها صحيحة وموثوقة."),  # local model
    ("inspection", "An inspection is an examination of a device to confirm that it is undamaged and safe to use."),
    ("inspection", "الفحص هو التحقق من حالة الجهاز والتأكد من سلامته."),
]
BAD = [  # the first eight were shown by the live demo or the local model
    ("contract", "A maintenance contract is not available in the current records."),
    ("contract", "A maintenance contract is not available in the current records. No tool results were retrieved for this query."),
    ("contract", "A maintenance contract is not a record in IMedora and could not be retrieved right now."),
    ("contract", "A maintenance contract is a formal agreement for the maintenance of medical equipment.\n\nNo tool results were retrieved."),
    ("contract", "لا توجد نتائج متاحة للبحث عن عقد الصيانة."),
    ("contract", "عقد الصيانة هو اتفاق يحدد متى يجب صيانة جهاز طبي.\n\nلا توجد معلومات عن عقد الصيانة في النظام حاليا."),
    ("contract", "This answer was withheld: the automatic verification could not confirm that it is safe to show."),
    ("preventive", "لا توجد معلومات متاحة عن الصيانة الوقائية في النظام."),
    ("contract", "Please ask the biomedical engineering team about your maintenance contract."),       # the word, no meaning
    ("contract", "A maintenance contract is a contract about maintenance."),
    ("preventive", "Preventive maintenance is a type of maintenance."),
    ("calibration", "Calibration is important for every medical device."),
    ("calibration", "An inspection is an examination of a device for damage."),                        # another term's meaning
    ("inspection", "الفحص مهم جدا."),
]


@pytest.mark.parametrize("term, reply", GOOD)
def test_the_check_accepts_an_explanation(term, reply):
    assert explains(term, reply)


@pytest.mark.parametrize("term, reply", BAD)
def test_the_check_rejects_a_reply_that_explains_nothing(term, reply):
    assert not explains(term, reply)


# ---- which questions are about a general term -----------------------------------------------------------------
QUESTIONS = {
    "contract": ["What is a maintenance contract?", "What is a service contract?", "ما هو عقد الصيانة؟", "ما هو عقد الخدمة؟"],
    "preventive": ["What is preventive maintenance?", "ما هي الصيانة الوقائية؟"],
    "calibration": ["What is calibration?", "ما هي المعايرة؟"],
    "inspection": ["What is an inspection?", "ما هو الفحص؟"],
}
DEFINITIONS = [q for qs in QUESTIONS.values() for q in qs]


@pytest.mark.parametrize("question", DEFINITIONS + [
    "what is maintenance contract", "What's calibration?", "Explain preventive maintenance.", "Can you explain what a service contract is?",
    "Define calibration", "What does calibration mean?", "What is the meaning of calibration?", "What is the purpose of an inspection?",
    "What is the difference between calibration and inspection?", "ما المقصود بالمعايرة؟", "ما معنى الصيانة الوقائية؟", "اشرح لي المعايرة",
    "ما الصيانة الوقائية؟", "ما الفرق بين المعايرة والفحص؟",
])
def test_a_general_term_is_recognised(question):
    assert definition_question(question)


HOSPITAL = [
    "What is our stock?", "What is the stock of batteries?", "What is the risk level?", "What is the status of DEMO-MON-01?",
    "What is our maintenance contract?", "What is the maintenance contract?", "What is the value of contract DEMO-LIVE-2026-01?",
    "What are the open tickets?", "What are overdue devices?", "What is the average cost of the battery?", "What is the next inspection?",
    "What devices do we have?", "How many devices do we have?", "What is the last calibration?", "What is this device?", "What is wrong?",
    "Explain the last maintenance", "What is the calibration result?", "What is DEMO-MON-01?", "What is scheduled this week?",
    "What are the inspection results?", "What is my role?", "What is available?",
    "ما هو مخزوننا؟", "ما هي حالة الأجهزة؟", "ما حالة الجهاز DEMO-MON-01؟", "ما هي بلاغات الصيانة المفتوحة؟", "ما هي الصيانة القادمة؟",
    "ما هو موعد المعايرة؟", "ما الصيانة المستحقة؟", "ما قيمة العقد DEMO-LIVE-2026-01؟", "كم عدد الأجهزة لدينا؟", "ما هو سجل الصيانة؟",
    "ما هي نتيجة الفحص؟", "ما هو هذا الجهاز؟", "ما هو عقدنا؟", "ما هي أجهزتنا؟",
    "What is preventive maintenance according to the WHO guideline?", "Hello", "",
]


@pytest.mark.parametrize("question", HOSPITAL)
def test_hospital_data_and_documents_are_not_taken_for_a_general_term(question):
    assert not definition_question(question)


# ---- through the agent ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("term, question", [(t, q) for t, qs in QUESTIONS.items() for q in qs])
@pytest.mark.parametrize("context", [{}, NURSE])
def test_the_model_is_asked_to_explain_and_is_not_told_that_something_is_missing(term, question, context):
    reply = next(r for t, r in GOOD if t == term and (r[0] < "~") == (question[0] < "~"))
    backend = Backend()
    turn, llm = ask(question, backend, NO_MORE_TOOLS, reply, **context)
    prompt = llm.calls[-1]["prompt"]
    assert GENERAL_TERM in prompt and NO_TOOL not in prompt
    assert turn.response.message == reply and not turn.response.data_available and backend.requests == []


def test_a_lookup_that_found_nothing_does_not_turn_a_definition_into_missing_data():
    miss = plan(("get_device_knowledge", {"category": "preventive maintenance"}))
    turn, llm = ask("What is preventive maintenance?", Backend(), miss, NO_MORE_TOOLS, GOOD[2][1])
    assert [r.tool_name for r in turn.tool_results] == ["get_device_knowledge"]  # the planner's choice is not changed
    assert GENERAL_TERM in llm.calls[-1]["prompt"] and "DATA_NOT_FOUND" not in llm.calls[-1]["prompt"].split(GENERAL_TERM)[1]
    assert turn.response.message == GOOD[2][1]


def test_a_lookup_with_data_is_still_given_to_the_model():
    found = plan(("get_device_knowledge", {"category": "infusion pump"}))
    turn, llm = ask("What is an infusion pump?", Backend(), found, NO_MORE_TOOLS, "An infusion pump delivers fluids at a set rate.")
    assert turn.tool_results[0].success and GENERAL_TERM not in llm.calls[-1]["prompt"]
    assert "TOOL RESULTS (data" in llm.calls[-1]["prompt"]


@pytest.mark.parametrize("question", ["What is our stock?", "What is the risk level?", "ما هو مخزوننا؟", "Hello"])
def test_without_a_lookup_a_hospital_question_keeps_the_old_instruction(question):
    _, llm = ask(question, Backend(), NO_MORE_TOOLS, "That is not available.")
    assert all(GENERAL_TERM not in c["prompt"] for c in llm.calls)
    assert not llm.calls or NO_TOOL in llm.calls[-1]["prompt"] or "TOOL RESULTS (data" in llm.calls[-1]["prompt"]


@pytest.mark.parametrize("question, arabic", [
    ("What is the value of contract DEMO-LIVE-2026-01?", False), ("What is contract DEMO-LIVE-2026-01?", False),
    ("What is our maintenance contract?", False), ("ما قيمة العقد DEMO-LIVE-2026-01؟", True), ("ما هو العقد DEMO-LIVE-2026-01؟", True)])
@pytest.mark.parametrize("context", [{}, NURSE])
def test_a_specific_contract_keeps_its_fixed_answer(question, arabic, context):
    backend = Backend()
    turn, llm = ask(question, backend, NO_MORE_TOOLS, "The contract is worth 10,000.", **context)
    assert turn.response.message == (lookups.CONTRACTS_NOT_READ_AR if arabic else lookups.CONTRACTS_NOT_READ)
    assert llm.calls == [] and backend.requests == []


@pytest.mark.parametrize("reply", ["Calibration is recorded for DEMO-MON-01 on 2026-11-02.", "According to the WHO manual, page 12, calibration is a comparison."])
def test_an_invented_record_or_source_in_an_explanation_is_still_caught(reply):
    turn, _ = ask("What is calibration?", Backend(), NO_MORE_TOOLS, reply, reply)
    assert turn.response.verification.outcome != O.PASS


# ---- the local model, on request ------------------------------------------------------------------------------
@pytest.mark.skipif(os.environ.get("IMEDORA_LOCAL_LLM_TESTS") != "1", reason="set IMEDORA_LOCAL_LLM_TESTS=1 (needs Ollama)")
@pytest.mark.parametrize("term, question", [(t, q) for t, qs in QUESTIONS.items() for q in qs])
def test_the_local_model_explains_the_term(term, question):
    from ai.services.llm.openai_llm import OpenAILLMService
    from ai.tests import test_chatbot_lookups as world

    llm = OpenAILLMService("qwen3:4b-instruct-2507-q4_K_M", "local", 120, base_url="http://127.0.0.1:11434/v1",
                           max_tokens=1024, temperature=0.2, token_limit_field="max_tokens")
    registry = world.build_registry(world.BackendDataProvider(world.BASE, transport=world.httpx.MockTransport(Backend()), retries=0))
    trusted = world.LocalContextIssuer().trusted(organization_id=world.ORG, correlation_id=world.CID,
                                                 hospitals=[world.grant(world.H1, organization_id=world.ORG)])
    session = registry.session(trusted, data_credential=world.DataCredential(world.TOKEN, world.CID))
    message = ChatbotAgent(llm, registry, context=trusted, session=session).respond(question).response.message
    print(f"\n{question}\n  {message}")
    assert explains(term, message), message
