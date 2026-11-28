"""
AI-12 Phase 1 regression tests: planner structured-output robustness, RAG search-filter reliability,
deterministic document routing and unique sources.

Background (E2E-1, local Qwen3-4B on Ollama): the model often answered the ToolPlan schema with a bare JSON array,
which was rejected; it added `device_category: "all"` and `min_score: 0.5` to document searches, which then found
nothing; and it rarely chose search_documents for document questions. The LLM here is always a scripted
MockLLMService (or OpenAILLMService on a fake client); tools are the real registry and ToolSession.
"""
import json

import pytest
from pydantic import BaseModel

from ai.agents.chatbot import ChatbotAgent, ToolPlan
from ai.models.agent import ToolErrorCode
from ai.security.permissions import (
    CROSS_HOSPITAL_READ, HOSPITAL_PERMISSIONS, KNOWLEDGE_READ, TICKET_READ,
)
from ai.security.testing import LocalContextIssuer, grant
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.common import BaseLLMService, extract_json_object, extract_json_value
from ai.services.llm.errors import LLMOutputError
from ai.services.llm.mock_llm import MockLLMService
from ai.services.llm.openai_llm import OpenAILLMService
from ai.services.rag import factory as rag_factory
from ai.services.rag.embeddings import MockEmbeddingService
from ai.services.rag.ingest import IngestionPipeline, load_registry
from ai.services.rag.retriever import RAGRetriever
from ai.services.rag.vector_store import LocalVectorStore
from ai.tests.test_llm import FakeOpenAI
from ai.tools.rag_tools.rag_tools import (
    APPLICATION_MIN_SCORE, NO_MATCH, NO_MATCH_WITH_OR_WITHOUT_FILTERS, normalise_filter, search_key,
)
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'
RAG_PATCH = "ai.tools.rag_tools.rag_tools.get_rag_runtime"


def ctx(**overrides):
    return ISSUER.trusted(**overrides)


def calls(*items):
    return [{"tool": t, "arguments": a} for t, a in items]


def plan(*items):
    return json.dumps({"tool_calls": calls(*items)})


def planning_calls(llm):
    return [c for c in llm.calls if "Decide which tools" in c["prompt"]]


@pytest.fixture
def registry():
    return build_registry(MockDataProvider())


def agent_with(registry, *replies, context=None, **options):
    llm = MockLLMService(responses=list(replies))
    return ChatbotAgent(llm, registry, context=context or ctx(), **options), llm


# ---------------------------------------------------------------------- a small real index (mock embeddings)
VENT = "Ventilator leak alarm: check the breathing circuit connections and the exhalation valve for cracks."
CT = "CT scanner calibration: run the air calibration every morning and scan the quality assurance phantom."
SOP = ("Inspection and preventive maintenance: when IPM identifies a problem, set the device aside for repair. "
       "Higher priority devices not inspected in previous IPM periods should be located and inspected first.")


@pytest.fixture
def mini_rag(tmp_path, monkeypatch):
    d = tmp_path / "data"
    (d / "manuals" / "ventilator").mkdir(parents=True)
    (d / "manuals" / "ct-scanner").mkdir(parents=True)
    (d / "sops").mkdir()
    (d / "manuals" / "ventilator" / "vent_manual.txt").write_text(VENT, encoding="utf-8")
    (d / "manuals" / "ct-scanner" / "ct_manual.md").write_text(CT, encoding="utf-8")
    (d / "sops" / "maintenance_programme.txt").write_text(SOP, encoding="utf-8")
    processed = d / "processed"
    embedder, store = MockEmbeddingService(256), LocalVectorStore(processed)
    IngestionPipeline(d, processed, embedder, store).run()
    runtime = rag_factory.RagRuntime(RAGRetriever(embedder, store), store, load_registry(processed))
    monkeypatch.setattr(RAG_PATCH, lambda: runtime)
    return runtime


class RecordingRetriever:
    """Stands in for the retriever to count retrieval attempts and see their arguments."""

    def __init__(self, results_by_attempt):
        self.results, self.seen = list(results_by_attempt), []

    def retrieve(self, query, top_k=5, device_category=None, manufacturer=None, model=None, min_score=0.0):
        self.seen.append(dict(query=query, top_k=top_k, device_category=device_category, manufacturer=manufacturer,
                              model=model, min_score=min_score))
        return self.results.pop(0) if self.results else []


@pytest.fixture
def recording(monkeypatch, mini_rag):
    """The mini index's store and documents, with a retriever whose answers the test scripts."""
    def install(*results):
        retriever = RecordingRetriever(results)
        runtime = rag_factory.RagRuntime(retriever, mini_rag.store, mini_rag.documents)
        monkeypatch.setattr(RAG_PATCH, lambda: runtime)
        return retriever
    return install


def chunk_hit(mini_rag, text_part):
    return next(h for h in mini_rag.retriever.retrieve(text_part, 5) if text_part.split()[0] in h.text)


# ======================================================================= Step 1: planner structured output
def test_valid_object_plan_runs_its_calls(registry):
    agent, llm = agent_with(registry, plan(("get_open_tickets", {})), NO_MORE_TOOLS, "Answer.")
    turn = agent.respond("Which tickets are open in h1?")
    assert [r.tool_name for r in turn.tool_results] == ["get_open_tickets"]
    assert len(planning_calls(llm)) == 2  # round 1 + round 2 ("anything else?"), no retry


def test_bare_array_plan_is_accepted_without_a_retry(registry):
    agent, llm = agent_with(registry, json.dumps(calls(("get_open_tickets", {}))), "[]", "Answer.")
    turn = agent.respond("Which tickets are open in h1?")
    assert [r.tool_name for r in turn.tool_results] == ["get_open_tickets"]
    assert not any("previous answer was not valid" in c["prompt"] for c in llm.calls)
    assert len(planning_calls(llm)) == 2


def test_bare_array_with_several_calls_keeps_every_call_in_order(registry):
    reply = "Here is the plan:\n" + json.dumps(calls(("get_open_tickets", {}), ("get_low_stock_parts", {})))
    agent, _ = agent_with(registry, reply, "[]", "Answer.")
    assert [r.tool_name for r in agent.respond("Open tickets and low stock?").tool_results] == [
        "get_open_tickets", "get_low_stock_parts"]  # not only the first object of the array


def test_fenced_array_is_accepted():
    value = extract_json_value('```json\n[{"tool": "get_open_tickets", "arguments": {}}]\n```', allow_array=True)
    assert ToolPlan.model_validate(value).tool_calls[0].tool == "get_open_tickets"


def test_empty_array_is_a_valid_empty_plan(registry):
    agent, llm = agent_with(registry, "[]", "Hello! How can I help?")
    turn = agent.respond("hello")
    assert turn.tool_results == [] and len(planning_calls(llm)) == 1
    assert not any("previous answer was not valid" in c["prompt"] for c in llm.calls)


def test_malformed_json_is_retried_once_then_planning_stops(registry):
    agent, llm = agent_with(registry, '{"tool_calls": [', "not json at all", "I could not look that up.")
    turn = agent.respond("Which tickets are open?")
    assert turn.tool_results == []
    assert len(planning_calls(llm)) == 2 and "previous answer was not valid" in planning_calls(llm)[1]["prompt"]


@pytest.mark.parametrize("bad", [
    '[{"arguments": {}}]',                                   # entry without a tool name
    '["get_open_tickets"]',                                  # entry that is not an object
    '[{"tool": "get_open_tickets", "arguments": "h1"}]',     # arguments that are not an object
    '{"tool": "get_open_tickets", "arguments": {}}',         # a lone call object: not "no tools needed"
    '{"calls": []}',                                         # an object without tool_calls
])
def test_structurally_malformed_plans_are_rejected_not_read_as_empty(bad):
    with pytest.raises(LLMOutputError):
        MockLLMService(responses=[bad, bad]).generate_structured("Decide which tools", ToolPlan)
    with pytest.raises(ValueError):
        ToolPlan.model_validate(json.loads(bad))


def test_a_malformed_entry_gets_the_normal_retry_and_the_corrected_plan_runs(registry):
    agent, llm = agent_with(registry, '[{"arguments": {}}]', json.dumps(calls(("get_open_tickets", {}))), "[]",
                            "Answer.")
    turn = agent.respond("Which tickets are open?")
    assert [r.tool_name for r in turn.tool_results] == ["get_open_tickets"]
    assert "previous answer was not valid" in planning_calls(llm)[1]["prompt"]


def test_unknown_tool_in_an_array_is_refused_by_the_session_not_dropped(registry):
    agent, _ = agent_with(registry, json.dumps(calls(("delete_all_devices", {}))), "[]", "Answer.")
    turn = agent.respond("Delete everything")
    (result,) = turn.tool_results
    assert result.success is False and result.error_code == ToolErrorCode.INVALID_INPUT
    assert any(i.tool_name == "delete_all_devices" for i in turn.response.issues)


def test_invalid_arguments_in_an_array_are_refused_by_validation(registry):
    agent, _ = agent_with(registry, json.dumps(calls(("get_device_profile", {"device_id": "x" * 500}))), "[]",
                          "Answer.")
    (result,) = agent.respond("Profile?").tool_results
    assert result.success is False and result.error_code == ToolErrorCode.INVALID_INPUT


def test_mixed_valid_and_invalid_entries_run_the_valid_ones_and_report_the_rest(registry):
    reply = json.dumps(calls(("get_open_tickets", {}), ("no_such_tool", {}),
                             ("get_device_profile", {"device_id": "dev-001", "colour": "red"})))
    agent, _ = agent_with(registry, reply, "[]", "Answer.")
    turn = agent.respond("Tickets and DEV-001?")
    by_tool = {r.tool_name: r for r in turn.tool_results}
    assert by_tool["get_open_tickets"].success is True
    assert by_tool["no_such_tool"].error_code == ToolErrorCode.INVALID_INPUT
    assert by_tool["get_device_profile"].error_code == ToolErrorCode.INVALID_INPUT  # unknown argument
    assert {i.tool_name for i in turn.response.issues} >= {"no_such_tool", "get_device_profile"}


def test_a_permission_denied_tool_in_an_array_is_still_refused(registry):
    no_tickets = sorted(HOSPITAL_PERMISSIONS - {TICKET_READ})
    context = ctx(hospitals=[grant("h1", no_tickets)], active_hospital_id="h1")
    agent, _ = agent_with(registry, json.dumps(calls(("get_open_tickets", {"hospital_id": "h1"}))), "[]", "Answer.",
                          context=context)
    turn = agent.respond("Which tickets are open?")
    assert all(r.tool_name != "get_open_tickets" or r.success is False for r in turn.tool_results)
    denied = [r for r in turn.tool_results if r.tool_name == "get_open_tickets"]
    assert denied and denied[0].error_code == ToolErrorCode.PERMISSION_DENIED


def test_other_schemas_still_require_an_object():
    class Verdict(BaseModel):
        ok: bool = True

    with pytest.raises(LLMOutputError):  # an array is NOT accepted for a schema that did not opt in
        MockLLMService(responses=["[]", "[true]"]).generate_structured("Q", Verdict)
    with pytest.raises(ValueError, match="expected a JSON object, got list"):
        extract_json_object("[1, 2]")
    assert extract_json_object('Sure: {"ok": false} done') == {"ok": False}            # unchanged
    assert extract_json_object('see [1] then {"ok": true}') == {"ok": True}           # '[' text ignored as before


def test_openai_compatible_provider_parses_a_bare_array_plan():
    svc = OpenAILLMService("qwen3", client=FakeOpenAI(text='[{"tool": "get_open_tickets", "arguments": {}}]'),
                           base_url="http://127.0.0.1:11434/v1")
    assert [c.tool for c in svc.generate_structured("Decide which tools", ToolPlan).tool_calls] == ["get_open_tickets"]


def test_every_provider_shares_the_same_structured_output_code():
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    for cls in (OpenAILLMService, AnthropicLLMService, MockLLMService):
        assert issubclass(cls, BaseLLMService)
    for cls in (OpenAILLMService, AnthropicLLMService):  # none re-implements parsing
        assert "generate_structured" not in vars(cls)
    assert "accepts_json_array" not in ToolPlan.model_json_schema().get("properties", {})  # not shown to the model


# ======================================================================= Step 2: RAG filter reliability
@pytest.mark.parametrize("value", ["all", "ALL", " All ", "any", "*", "  *  ", "none", "null", "N/A", "الكل", "",
                                   "   ", None])
def test_placeholder_and_empty_filters_mean_no_filter(value):
    assert normalise_filter(value) is None


@pytest.mark.parametrize("value, kept", [("lifepak", "lifepak"), ("  CT   Scanner ", "CT Scanner"),
                                         ("all-in-one", "all-in-one"), ("anything", "anything")])
def test_real_filter_values_are_kept(value, kept):
    assert normalise_filter(value) == kept


def test_placeholder_category_does_not_suppress_results(mini_rag):
    reg = build_registry(MockDataProvider(), allow_unscoped_calls=True)
    res = reg.call("search_documents", query="when IPM identifies a problem", device_category="all")
    assert res.data["count"] >= 1 and res.data["filters_applied"] == {}
    assert res.data["retrieval"] == {"attempt": "original", "fallback_used": False,
                                     "placeholder_filters_ignored": ["device_category"]}
    assert res.data["items"][0]["document_id"] == "sops-maintenance_programme"


def test_a_model_min_score_does_not_cut_results_but_the_application_floor_stays(recording, mini_rag):
    hit = chunk_hit(mini_rag, "IPM identifies a problem")
    retriever = recording([hit])
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call(
        "search_documents", query="IPM problem", min_score=0.5)
    assert res.data["count"] == 1 and res.data["retrieval"]["min_score_ignored"] == 0.5
    assert [s["min_score"] for s in retriever.seen] == [APPLICATION_MIN_SCORE]


def test_an_invalid_min_score_is_still_rejected_by_validation(mini_rag):
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call(
        "search_documents", query="IPM", min_score=2)
    assert res.success is False and res.error_code == ToolErrorCode.INVALID_INPUT  # contract unchanged


def test_zero_filtered_hits_then_one_unfiltered_retry_succeeds(recording, mini_rag):
    hit = chunk_hit(mini_rag, "IPM identifies a problem")
    retriever = recording([], [hit])
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call(
        "search_documents", query="IPM problem", device_category="who", manufacturer="WHO")
    assert [s["device_category"] for s in retriever.seen] == ["who", None]
    assert [s["manufacturer"] for s in retriever.seen] == ["WHO", None]
    assert res.data["count"] == 1 and res.data["filters_applied"] == {}
    assert res.data["retrieval"] == {"attempt": "fallback_without_filters", "fallback_used": True,
                                     "filters_requested": {"device_category": "who", "manufacturer": "WHO"}}
    assert "come from one search of all indexed documents" in res.data["message"]


def test_zero_hits_after_the_retry_is_honest_and_bounded_to_one_retry(recording):
    retriever = recording([], [], [])
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call(
        "search_documents", query="IPM problem", model="X-1")
    assert len(retriever.seen) == 2                                    # original + exactly one fallback
    assert res.success is True and res.error_code == ToolErrorCode.DATA_NOT_FOUND
    assert res.data["message"] == NO_MATCH_WITH_OR_WITHOUT_FILTERS
    assert "does not show that a document is missing" in res.data["message"]


def test_no_filters_and_no_hits_means_no_retry(recording):
    retriever = recording([], [])
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call("search_documents", query="IPM")
    assert len(retriever.seen) == 1 and res.data["message"] == NO_MATCH
    assert res.data["retrieval"] == {"attempt": "original", "fallback_used": False}


def test_document_access_is_still_decided_before_any_retrieval(recording):
    retriever = recording([])
    no_documents = ctx(organization_permissions=[KNOWLEDGE_READ, CROSS_HOSPITAL_READ])
    session = build_registry(MockDataProvider()).session(no_documents)
    res = session.execute("search_documents", {"query": "IPM", "device_category": "all"})
    assert res.success is False and res.error_code == ToolErrorCode.PERMISSION_DENIED
    assert retriever.seen == []                                        # neither the search nor a fallback ran


def test_empty_index_message_is_unchanged(tmp_path, monkeypatch):
    store = LocalVectorStore()
    monkeypatch.setattr(RAG_PATCH, lambda: rag_factory.RagRuntime(RAGRetriever(MockEmbeddingService(64), store),
                                                                   store, {}))
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call("search_documents", query="x",
                                                                             device_category="all")
    assert res.data["count"] == 0 and "ai.services.rag.ingest" in res.data["message"]


def test_search_key_ignores_case_spacing_placeholders_and_min_score():
    a = search_key({"query": "What does the SOP say?"})
    assert a == search_key({"query": "  what does the   SOP say? ", "device_category": "ALL", "min_score": 0.5,
                            "top_k": 5})
    assert a != search_key({"query": "What does the SOP say?", "device_category": "ventilator"})
    assert a != search_key({"query": "What does the SOP say?", "top_k": 3})
    assert search_key({"top_k": 3}) is None and search_key({"query": "q", "top_k": "x"}) is None
