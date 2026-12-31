"""
Records the assistant could not read must never become "there is no such device" (live finding, 2026-12-31).

Live, in Arabic, as a nurse: the device lookup was refused, a document search found unrelated passages, and the reply said
that the device GRAD-DEV-02 does not exist. It does. The reply is now a fixed message, and the model is not asked.
"""
import pytest

from ai.agents.chatbot import lookups
from ai.security.permissions import DOCUMENTS_READ, KNOWLEDGE_READ
from ai.services.data.backend_provider import DataAccessNotGranted
from ai.tests.test_ai12_planner_and_rag import NO_MORE_TOOLS, agent_with, ctx, mini_rag, plan, registry  # noqa: F401

NURSE = dict(organization_permissions=[KNOWLEDGE_READ, DOCUMENTS_READ])
SEARCH = ("search_documents", {"query": "exhalation valve leak"})
AR = "كم صمام زفير متبقٍ في المخزون، وما هي أعطال الجهاز GRAD-DEV-02؟"
EN = "What faults did GRAD-DEV-02 have, and is an exhalation valve left?"
FALSE_DENIAL = "There is no device with the code GRAD-DEV-02."


@pytest.mark.parametrize("question", [AR, EN])
def test_a_refused_lookup_with_unrelated_passages_is_not_answered_by_the_model(registry, mini_rag, question):  # noqa: F811
    agent, _ = agent_with(registry, plan(("search_devices", {"query": "GRAD-DEV-02"}), SEARCH), NO_MORE_TOOLS, FALSE_DENIAL,
                          context=ctx(**NURSE))
    response = agent.respond(question).response
    assert response.message in [text for pair in lookups.RECORDS_NOT_PERMITTED.values() for text in pair]
    assert not response.data_available and response.references == [] and response.sources == []


def test_general_knowledge_does_not_answer_what_is_in_stock(registry, mini_rag):  # noqa: F811
    knowledge = ("search_device_knowledge", {"query": "ventilator"})
    agent, _ = agent_with(registry, plan(("search_devices", {"query": "GRAD-DEV-02"}), knowledge), NO_MORE_TOOLS,
                          "There is no exhalation valve in stock.", context=ctx(**NURSE))
    assert agent.respond(AR).response.message == lookups.RECORDS_NOT_PERMITTED[lookups.STOCK_TOOLS][1]


def test_switched_off_records_are_reported_as_switched_off(registry, mini_rag, monkeypatch):  # noqa: F811
    def closed(*args, **kwargs):
        raise DataAccessNotGranted("no data token")
    for name in [n for n in dir(registry.provider) if n.startswith(("get_", "list_", "search_", "find_"))]:
        monkeypatch.setattr(registry.provider, name, closed, raising=False)
    agent, _ = agent_with(registry, plan(("search_devices", {"query": "GRAD-DEV-02"}), SEARCH), NO_MORE_TOOLS, FALSE_DENIAL)
    result = agent.run(EN)
    assert not result.success and result.error_code == "DATA_ACCESS_DISABLED"


@pytest.mark.parametrize("question", [
    "What should I check when the ventilator has a leak?",                      # no record is asked for
    "According to the manual, what do I check on GRAD-DEV-02 for a leak?"])     # the manual is asked for
def test_a_document_question_is_still_answered_from_the_documents(registry, mini_rag, question):  # noqa: F811
    agent, _ = agent_with(registry, plan(("search_devices", {"query": "ventilator"}), SEARCH), NO_MORE_TOOLS,
                          "Check the breathing circuit connections and the exhalation valve for cracks.", context=ctx(**NURSE))
    response = agent.respond(question).response
    assert response.data_available and "exhalation valve" in response.message


def test_a_record_that_was_read_and_not_found_is_still_reported(registry, mini_rag):  # noqa: F811
    agent, _ = agent_with(registry, plan(("search_devices", {"query": "GRAD-DEV-99"}), SEARCH), NO_MORE_TOOLS,
                          "I found no device with the code GRAD-DEV-99.")
    message = agent.respond("What faults did GRAD-DEV-99 have?").response.message
    assert message not in [text for pair in lookups.RECORDS_NOT_PERMITTED.values() for text in pair]
