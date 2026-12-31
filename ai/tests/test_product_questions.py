"""
Questions about a product model that do not say "manual" (live finding, 2026-12-31).

Live: "How long will the internal battery keep the Perseus A500 ... running?" was answered "no information" although the
manual is indexed: the model planned no document search. Code now adds that search when the plan has none. It never
replaces the plan, never makes a call the user may not make, and the answer is verified as before.
"""
import pytest

from ai.agents.chatbot.routing import document_intent, product_question
from ai.models.verification import VerificationOutcome as O
from ai.security.permissions import KNOWLEDGE_READ
from ai.tests.test_ai12_planner_and_rag import NAMES, NO_MORE_TOOLS, agent_with, ctx, mini_rag, plan, registry  # noqa: F401

ASKED = "What is the interval for the breathing circuit connections of the Ventilator V500?"


def searches(turn):
    return [r for r in turn.tool_results if r.tool_name == "search_documents"]


@pytest.mark.parametrize("question", [
    "How long will the internal battery keep the Perseus A500 anesthesia machine running if mains power fails?",
    "How often should the internal battery of the LIFEPAK 20e defibrillator be replaced, and by whom?",
    "كم دقيقة على الأقل تعمل البطارية الداخلية لجهاز التخدير Perseus A500 عند انقطاع الكهرباء؟",
    "كل كم سنة يجب استبدال البطارية الداخلية لجهاز LIFEPAK 20e؟",
])
def test_a_question_about_a_product_model_is_recognised_but_does_not_force_the_route(question):
    assert product_question(question) and document_intent(question, NAMES) is None


@pytest.mark.parametrize("question", [
    "Which of our Perseus A500 machines are out of service?", "What is the status of DEV-010?",
    "Is maintenance due for the Perseus A500?", "كم جهاز Perseus A500 لدينا؟", "What happened in January 2024?",
    "Who works in Room 201?", "hello", "What does an infusion pump do?"])
def test_questions_about_records_or_without_a_model_are_not(question):
    assert not product_question(question)


def test_the_search_is_added_when_the_model_planned_nothing(registry, mini_rag):  # noqa: F811
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "Check the breathing circuit connections every 5 days.")
    turn = agent.respond(ASKED)
    assert len(searches(turn)) == 1 and searches(turn)[0].success
    assert turn.response.verification.outcome != O.PASS  # "5 days" is in no passage


def test_the_search_is_not_repeated_when_the_model_planned_it(registry, mini_rag):  # noqa: F811
    agent, _ = agent_with(registry, plan(("search_documents", {"query": "leak alarm"})), NO_MORE_TOOLS, "Check it.")
    assert len(searches(agent.respond(ASKED))) == 1


def test_no_search_without_permission_to_read_documents(registry, mini_rag):  # noqa: F811
    context = ctx(organization_permissions=[KNOWLEDGE_READ])  # everything but documents:read
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "I have no information about it.", context=context)
    assert searches(agent.respond(ASKED)) == []


def test_the_log_line_has_reason_codes_and_no_answer_text(registry, mini_rag, caplog):  # noqa: F811
    agent, _ = agent_with(registry, NO_MORE_TOOLS, 'According to the "Zephyr Secret Handbook", check it every 5 days.')
    with caplog.at_level("INFO"):
        turn = agent.respond(ASKED)
    assert turn.response.verification.outcome == O.BLOCK
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "'DOCUMENT_NOT_RETRIEVED': 1" in logged and "Zephyr" not in logged and "5 days" not in logged
