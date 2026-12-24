"""Arabic document routing (Phase 2 live finding, 2026-12-10).

Live: "حسب الدليل، كيف يتم فحص جهاز التخدير قبل الاستخدام؟" was not routed to the document search, while
"دليل الاستخدام" was: "الدليل" on its own ("the manual") was not a keyword, because "دليل" also means "evidence".
It is now routed - but "الدليل على ..." ("the evidence for ...") and indefinite "دليل" stay unrouted.

Routing only decides that the existing `search_documents` tool runs; the answer is verified exactly as before, so an
Arabic answer stays REVIEW_REQUIRED (QVL-GRD-010).
"""
import pytest

from ai.agents.chatbot.routing import ROUTE_KEYWORD, document_intent
from ai.models.chat import SourceType
from ai.models.verification import VerificationOutcome as O
from ai.tests.test_ai12_planner_and_rag import NAMES, NO_MORE_TOOLS, agent_with, mini_rag, registry  # noqa: F401


@pytest.mark.parametrize("question", [
    # the phrasings named in the Phase 2 completion brief (already routed; kept as regression cover)
    "فين دليل استخدام الجهاز؟",
    "عايز أعرف تعليمات تشغيل الجهاز من الملفات.",
    "هل فيه مستند بيشرح الصيانة الوقائية؟",
    "ابحث في المستندات عن مواصفات الجهاز.",
    # "the manual" on its own - not routed before this change
    "حسب الدليل، كيف يتم فحص جهاز التخدير قبل الاستخدام؟",
    "حسب الدليل كيف يتم فحص جهاز التخدير قبل الاستخدام",          # without punctuation
    "وفقا للدليل كيف أنظف المضخة؟",
    "وفقًا للدليل، كيف أنظف المضخة؟",                              # with tanween (removed by normalisation)
    "ماذا يقول الدليل عن معايرة الجهاز؟",
    "في الدليل، ما خطوات التشغيل؟",
    "راجع الدليل وقل لي كيف أعقم الجهاز",
    "بالدليل فيه جدول صيانة؟",
    "والدليل بيقول إيه عن البطارية؟",
])
def test_arabic_document_questions_are_routed(question):
    assert document_intent(question, NAMES) == ROUTE_KEYWORD


@pytest.mark.parametrize("question", [
    "ما الدليل على أن الجهاز معطل؟",          # "the evidence for": not a document
    "ما الدليل علي ذلك؟",                       # same, written with ي
    "عندي دليل إن الجهاز بايظ",               # indefinite "دليل" = evidence
    "لا يوجد دليل على العطل",
    "الدليلي",                                   # not the word
    "كيف حالك؟",
    "ما حالة تذاكري؟",
    "الجهاز لا يعمل، ماذا أفعل؟",
    "أين قسم الأشعة؟",
    "شكرا جزيلا",
    "اشرح إزاي مهندس الأجهزة الطبية يحدد أولويات الصيانة الوقائية للأجهزة الطبية داخل المستشفى.",
])
def test_ordinary_arabic_chat_is_not_routed(question):
    assert document_intent(question, NAMES) is None


@pytest.mark.parametrize("question", [
    "What does the manual say about cleaning?",
    "According to the SOP, how is the ventilator tested?",
])
def test_english_routing_is_unchanged(question):
    assert document_intent(question, NAMES) == ROUTE_KEYWORD


def test_english_general_question_still_not_routed():
    assert document_intent("How do I switch the ventilator to manual mode?", NAMES) is None


def test_a_routed_arabic_question_searches_and_stays_review_required(registry, mini_rag):  # noqa: F811
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "حسب الوثيقة، يجب فحص الجهاز قبل الاستخدام.")
    turn = agent.respond("حسب الدليل، ماذا يحدث عندما يكتشف IPM problem؟")
    searches = [r for r in turn.tool_results if r.tool_name == "search_documents"]
    assert len(searches) == 1 and searches[0].success          # routed: the search ran before planning
    assert turn.response.source_type == SourceType.rag_document
    v = turn.response.verification
    assert v.outcome == O.REVIEW_REQUIRED and v.checked is False and "QVL-GRD-010" in v.rule_ids
