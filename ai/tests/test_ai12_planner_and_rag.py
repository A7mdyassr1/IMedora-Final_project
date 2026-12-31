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

from ai.agents.chatbot import ChatbotAgent, ToolPlan, classify_sources
from ai.agents.chatbot.agent import (
    EXCERPT_SCOPE_NOTE, EXCERPT_SCOPE_NOTE_AR, NO_DOCUMENT_EVIDENCE_NOTE, NO_DOCUMENT_EVIDENCE_NOTE_AR,
)
from ai.agents.chatbot.routing import (
    ROUTE_KEYWORD, ROUTE_TITLE, claims_document_silence, document_intent, search_query,
)
from ai.models.agent import ExecutionStatus, ToolErrorCode, ToolResult
from ai.models.chat import SourceType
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
    options.setdefault("document_names", lambda: [])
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
    turn = agent.respond("What needs attention first?")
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


# ======================================================================= Step 3: deterministic routing
NAMES = ["Anesthesia", "LIFEPAK 20e", "MAGNETOM", "Patient Monitoring", "Decommissioning medical devices",
         "Medical equipment maintenance programme overview"]


@pytest.mark.parametrize("question", [
    "What does the SOP say about decommissioning a device?",
    "According to the manual, how often should the ventilator be serviced?",
    "Is there a hospital policy on alarm limits?",
    "Which guidelines cover electrical safety testing?",
    "What do the indexed documents say about IPM?",
    "Check the user guide for the battery test.",
    "What does WHO recommend for inspection intervals?",
    "Explain the standard operating procedure for cleaning infusion pumps.",
])
def test_english_document_questions_are_routed(question):
    assert document_intent(question, NAMES) == ROUTE_KEYWORD


@pytest.mark.parametrize("question", [
    "وفقًا لوثيقة منظمة الصحة العالمية، ماذا يحدث عندما يكتشف الفحص مشكلة؟",
    "ماذا يقول دليل المستخدم عن اختبار البطارية؟",
    "حسب الإرشادات، كيف أنظف جهاز التنفس الصناعي؟",
    "هل توجد سياسة للمستشفى بخصوص حدود الإنذار؟",
    "ما هي إجراءات التشغيل القياسية لإخراج جهاز من الخدمة؟",
    "ماذا تقول الوثائق عن الصيانة الوقائية؟",
    "ماذا يقول الـ SOP عن المعايرة؟",
])
def test_arabic_document_questions_are_routed(question):
    assert document_intent(question, NAMES) == ROUTE_KEYWORD


@pytest.mark.parametrize("question", [
    "What does the Medical equipment maintenance programme overview say about IPM?",
    "Summarise 'Decommissioning medical devices' for me.",
])
def test_questions_naming_an_indexed_document_title_are_routed(question):
    assert document_intent(question, NAMES) == ROUTE_TITLE


@pytest.mark.parametrize("question", [
    "Explain how a biomedical engineer should prioritize preventive maintenance for medical equipment in a hospital.",
    "اشرح إزاي مهندس الأجهزة الطبية يحدد أولويات الصيانة الوقائية للأجهزة الطبية داخل المستشفى.",
    "How do I switch the ventilator to manual mode?",
    "How should I document a repair in the ticket?",
    "Who is responsible for calibration?",
    "How do I set the LIFEPAK 20e energy?",           # a short product name is not a document reference
    "Is the anesthesia machine due for maintenance?",
    "hello",
    "شكراً",
    "توثيقه مهم؟",                                    # "documenting it" - a verb, not a document
    "استنادًا إلى الخبرة، ما أهم أعطال المضخات؟",
    "",
])
def test_general_and_conversational_questions_are_not_routed(question):
    assert document_intent(question, NAMES) is None


def test_the_search_query_is_the_question_within_the_tool_limit():
    assert search_query("  What   does the SOP say? ") == "What does the SOP say?"
    long = "word " * 100
    q = search_query(long)
    assert len(q) <= 200 and not q.endswith(" ") and long.startswith(q)


def _searches(turn):
    return [r for r in turn.tool_results if r.tool_name == "search_documents"]


def test_an_english_document_question_searches_before_planning(registry, mini_rag):
    agent, llm = agent_with(registry, NO_MORE_TOOLS, "The SOP says to inspect higher priority devices first.")
    turn = agent.respond("What does the SOP say when IPM identifies a problem?")
    (search,) = _searches(turn)
    assert search.success and search.data["count"] >= 1
    assert turn.response.source_type == SourceType.rag_document
    assert "sops-maintenance_programme" in turn.response.sources
    first_plan = planning_calls(llm)[0]["prompt"]
    assert "EARLIER TOOL RESULTS" in first_plan                           # the planner already sees the search
    answer_prompt = llm.calls[-1]["prompt"]
    assert "document search made by IMedora for this question" in answer_prompt
    assert "IPM identifies a problem" in answer_prompt                      # the passage reaches the answer step
    assert turn.grounding is not None and turn.grounding.retrieved_documents  # and the grounding check
    assert NO_DOCUMENT_EVIDENCE_NOTE not in " ".join([turn.response.message, *turn.response.details])


def test_an_arabic_document_question_searches_before_planning(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "حسب الوثيقة ...")
    turn = agent.respond("ماذا تقول الوثائق عن IPM problem؟")
    (search,) = _searches(turn)
    assert search.data["count"] >= 1 and turn.response.sources


def test_a_title_reference_is_routed_with_the_indexed_names(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "Answer.", document_names=lambda: ["maintenance programme guide"])
    turn = agent.respond("Summarise the maintenance programme guide please")
    assert len(_searches(turn)) == 1


def test_a_general_maintenance_question_is_not_forced_to_search(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "General guidance: prioritise by risk.")
    turn = agent.respond("Explain how to prioritize preventive maintenance for medical equipment.")
    assert _searches(turn) == [] and NO_DOCUMENT_EVIDENCE_NOTE not in turn.response.message


def test_the_model_asking_for_the_same_search_does_not_search_twice(registry, mini_rag):
    question = "What does the SOP say when IPM identifies a problem?"
    same = json.dumps(calls(("search_documents", {"query": question.upper(), "device_category": "all",
                                                  "min_score": 0.5})))
    agent, _ = agent_with(registry, same, "Answer.")
    assert len(_searches(agent.respond(question))) == 1


def test_the_model_can_still_run_a_different_search(registry, mini_rag):
    other = plan(("search_documents", {"query": "ventilator leak alarm"}))
    agent, _ = agent_with(registry, other, NO_MORE_TOOLS, "Answer.")
    turn = agent.respond("What does the SOP say when IPM identifies a problem?")
    assert len(_searches(turn)) == 2


def test_a_document_question_without_evidence_says_so_in_code(registry, recording):
    recording([])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "The WHO document is not indexed.")
    turn = agent.respond("What does the SOP say about decommissioning?")
    assert turn.response.details == [NO_DOCUMENT_EVIDENCE_NOTE] and "Document check" not in turn.response.message
    assert turn.response.answer_type != "documents"               # never presented as taken from a document
    assert _searches(turn)[0].data["message"] == NO_MATCH


def test_an_arabic_document_question_without_evidence_gets_the_arabic_note(registry, recording):
    recording([])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "لا توجد نتائج.")
    turn = agent.respond("ماذا تقول الوثائق عن المعايرة؟")
    assert turn.response.details == [NO_DOCUMENT_EVIDENCE_NOTE_AR] and turn.response.message == "لا توجد نتائج."


def test_a_failed_document_search_is_reported_not_guessed(registry, monkeypatch):
    def broken():
        raise RuntimeError("index corrupted")
    monkeypatch.setattr(RAG_PATCH, broken)
    agent, llm = agent_with(registry, NO_MORE_TOOLS, "should not be used")
    result = agent.run("What does the SOP say about decommissioning?")
    assert result.status == ExecutionStatus.TOOL_ERROR and result.success is False
    assert "will not guess" in result.output and "index corrupted" not in result.output
    assert len(llm.calls) == 1                                          # planning only: the model never answers


def test_routing_skips_users_without_document_access_and_still_says_no_evidence(registry, recording):
    retriever = recording([])
    no_documents = ctx(organization_permissions=[KNOWLEDGE_READ, CROSS_HOSPITAL_READ])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "I can only give general guidance.", context=no_documents)
    turn = agent.respond("What does the SOP say about decommissioning?")
    assert _searches(turn) == [] and retriever.seen == []           # no refused call, no retrieval
    assert turn.response.details == [NO_DOCUMENT_EVIDENCE_NOTE] and "Document check" not in turn.response.message
    assert turn.response.answer_type != "documents"               # never presented as taken from a document


def test_routing_can_be_switched_off(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "Answer.", route_documents=False)
    assert _searches(agent.respond("What does the SOP say when IPM identifies a problem?")) == []


def test_a_model_chosen_search_without_hits_also_gets_the_note(registry, recording):
    recording([], [])
    agent, _ = agent_with(registry, plan(("search_documents", {"query": "x", "device_category": "all"})),
                          NO_MORE_TOOLS, "Nothing found.")
    turn = agent.respond("Explain how alarms work.")  # not a document question: the model chose the search
    assert turn.response.details == [NO_DOCUMENT_EVIDENCE_NOTE] and "Document check" not in turn.response.message
    assert turn.response.answer_type != "documents"               # never presented as taken from a document


@pytest.mark.parametrize("reply", [
    'The WHO document "Medical equipment maintenance programme overview" does not specify what should happen.',
    "The manual doesn't mention a calibration interval.",
    "This is not covered in the document.",
    "No guidance is provided in the document on this point.",
    'الوثيقة "Medical equipment maintenance programme overview" لا تحتوي على تفاصيل محددة، ولا تذكر الأجهزة.',
])
def test_replies_claiming_a_document_is_silent_are_detected(reply):
    assert claims_document_silence(reply)


@pytest.mark.parametrize("reply", [
    "The SOP says the device can be set aside for later repair (page 39).",
    "The retrieved passages do not cover this question.",            # the honest wording: no note
    "The device does not contain mercury.",
    "It does not provide a manual mode.",
    "DEV-001 does not have a maintenance schedule.",
    "لا يحتوي الجهاز على زئبق.",
    "",
])
def test_other_replies_are_not_flagged(reply):
    assert not claims_document_silence(reply)


def test_a_reply_claiming_the_document_is_silent_gets_the_excerpt_note(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "The SOP does not specify what to do when IPM finds a problem.")
    turn = agent.respond("What does the SOP say when IPM identifies a problem?")
    passages = _searches(turn)[0].data["count"]
    assert turn.response.details == [EXCERPT_SCOPE_NOTE.format(passages=passages)]
    assert "Document check" not in turn.response.message


def test_an_arabic_reply_claiming_silence_gets_the_arabic_excerpt_note(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "الوثيقة لا تذكر ما يجب فعله.")
    turn = agent.respond("ماذا تقول الوثائق عن IPM problem؟")
    passages = _searches(turn)[0].data["count"]
    assert turn.response.details == [EXCERPT_SCOPE_NOTE_AR.format(passages=passages)]
    assert turn.response.message == "الوثيقة لا تذكر ما يجب فعله."
    # QVL v1: an Arabic reply cannot be checked -> REVIEW_REQUIRED
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"
    assert turn.response.verification.rule_ids == ["QVL-GRD-010"] and turn.response.verification.checked is False


def test_a_grounded_reply_gets_no_document_note(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "The SOP says to inspect higher priority devices first.")
    response = agent.respond("What does the SOP say when IPM identifies a problem?").response
    assert response.details == [] and "Document check" not in response.message


# ----------------------------------------------------------------------- final fix 1: Arabic absence claims
OBSERVED_AR = "لا توجد إجراءات تشغيل قياسية مذكورة في السجلات الخاصة بإخراج جهاز طبي من الخدمة."  # E2E, verbatim


@pytest.mark.parametrize("reply", [
    OBSERVED_AR,
    "لا توجد إجراءات مذكورة.",                                        # the short form of the observed claim
    "الوثيقة لا تذكر الأجهزة التي يجب فحصها أولاً.",                  # subject - verb
    "لا تذكر الوثيقة الأجهزة التي يجب فحصها أولاً.",                  # verb - subject
    "لم تُشِر الوثيقة إلى ذلك.",                                       # jussive, with diacritics
    "لم يرد في الدليل أي ذكر لفترة المعايرة.",
    "لم يتم ذكر ذلك في الوثيقة.",                                     # passive
    "هذه المعلومة غير مذكورة في المستند.",
    "الإجراءات غير منصوص عليها في الوثائق.",
    "لا يحدد دليل المستخدم فترة المعايرة.",
    "المستند لا يتضمن أي إجراءات للتعقيم.",
    "لا توجد معلومات في الوثيقة عن هذا الإجراء.",
    "ليس هناك وصف لهذا الإجراء في الوثيقة.",
    "لا توجد تفاصيل محددة في الوثيقة حول ذلك.",
    "ولا تحتوي الوثيقةُ على جدولٍ زمنيٍّ للصيانة.",                    # clitic و + diacritics
])
def test_arabic_claims_that_a_document_is_silent_are_detected(reply):
    assert claims_document_silence(reply)


@pytest.mark.parametrize("reply", [
    "No procedure is described in the document.",
    "No steps are specified in the manual.",
    "The SOP does not explicitly mention the interval.",
])
def test_english_equivalents_are_detected(reply):
    assert claims_document_silence(reply)


@pytest.mark.parametrize("reply", [
    "لا يحتوي الجهاز على زئبق.",                                      # a negation about a device, not a document
    "لا يوجد جدول صيانة محدد للجهاز DEV-001.",                       # records, "specific" - no document reference
    "لا توجد تذاكر مفتوحة.",
    "لم يتم العثور على سجلات.",
    "الجهاز لا يعمل.",
    "لا تستخدم الجهاز قبل المعايرة.",
    "لا يوجد دليل محدد على وجود عطل.",                                # دليل = "evidence" here
    "لم يرد الفني على البلاغ.",                                        # يرد = "replied" here
    "لا توجد معلومات عن الجهاز في السجلات.",
    "هذه القيمة غير محددة في السجلات.",
    "لم يحدد المريض موعداً.",
    "الوثيقة تذكر أن الأجهزة ذات الأولوية تُفحص أولاً.",               # a positive statement about a document
    "المقتطفات المسترجعة من الوثيقة لا تغطي هذا السؤال.",            # the honest excerpt wording
    "النتائج المسترجعة لا تذكر ذلك.",
])
def test_unrelated_arabic_negations_are_not_flagged(reply):
    assert not claims_document_silence(reply)


@pytest.mark.parametrize("reply, expected", [
    ('الوثيقة "Medical equipment maintenance programme overview" لا تحتوي على تفاصيل محددة، ولا تذكر الأجهزة.', True),
    ("الـ SOP لا يحدد خطوات التنظيف.", True),                         # Latin document noun in an Arabic sentence
    ("الـ manual لا يذكر فترة الاستبدال.", True),
    ("يمكن البدء بالفحص. The manual does not specify the interval.", True),
    ("The SOP says to inspect high-priority devices first. الجهاز لا يعمل.", False),
    ("حسب الـ SOP، يجب فحص الأجهزة ذات الأولوية أولاً (الصفحة 39).", False),
])
def test_mixed_arabic_english_replies(reply, expected):
    assert claims_document_silence(reply) is expected


def test_only_the_diacritics_of_the_displayed_reply_change(registry, mini_rag):
    reply = "لم تُشِر الوثيقةُ إلى ذلك."                                # shown without diacritics, otherwise word for word
    agent, _ = agent_with(registry, NO_MORE_TOOLS, reply)
    turn = agent.respond("ماذا تقول الوثائق عن IPM problem؟")
    assert turn.response.message == "لم تشر الوثيقة إلى ذلك."
    assert turn.response.details == [EXCERPT_SCOPE_NOTE_AR.format(passages=_searches(turn)[0].data["count"])]


# ----------------------------------------------------------------------- final fix 2: case A vs case B notes
CASE_A_EN, CASE_A_AR = "No supporting passage was retrieved.", "لم يتم استرجاع أي مقتطف يدعم الإجابة."


def test_case_a_english_no_passage_note(registry, recording):
    recording([])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "I could not find it.")
    response = agent.respond("What does the SOP say about decommissioning?").response
    assert response.message == "I could not find it." and response.details == [NO_DOCUMENT_EVIDENCE_NOTE]
    note = response.details[0]
    assert CASE_A_EN in note and CASE_A_AR not in note and "excerpt" not in note    # English only; not case B


def test_case_a_arabic_no_passage_note(registry, recording):
    recording([])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "لم أجد شيئاً.")
    response = agent.respond("ماذا تقول الوثائق عن المعايرة؟").response
    assert response.details == [NO_DOCUMENT_EVIDENCE_NOTE_AR]
    note = response.details[0]
    assert CASE_A_AR in note and CASE_A_EN not in note                              # Arabic only
    assert "المقتطفات المسترجعة فقط" not in note                                 # not case B


def test_case_b_english_excerpt_note(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "No procedure is described in the document.")
    turn = agent.respond("What does the SOP say when IPM identifies a problem?")
    passages = _searches(turn)[0].data["count"]
    note = EXCERPT_SCOPE_NOTE.format(passages=passages)
    assert turn.response.details == [note] and note not in turn.response.message and CASE_A_EN not in note
    assert f"only the {passages} retrieved excerpt(s) were reviewed" in note and "not the full document" in note
    assert "The full document may contain additional information" in note
    assert "sops-maintenance_programme" in turn.response.sources                    # citations/provenance intact


def test_case_b_arabic_excerpt_note_for_the_observed_claim(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, OBSERVED_AR)
    turn = agent.respond("ماذا تقول إجراءات التشغيل القياسية عن IPM problem؟")
    passages = _searches(turn)[0].data["count"]
    assert passages >= 1
    expected = EXCERPT_SCOPE_NOTE_AR.format(passages=passages)
    assert turn.response.details == [expected] and expected not in turn.response.message
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"            # QVL v1: Arabic is never verified
    assert "وليس الوثيقة كاملة" in expected and "قد تحتوي الوثيقة الكاملة على معلومات إضافية" in expected
    assert CASE_A_AR not in expected


def test_no_excerpt_note_when_no_passage_was_retrieved_even_if_the_reply_claims_silence(registry, recording):
    recording([])
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "The SOP does not specify the decommissioning steps.")
    response = agent.respond("What does the SOP say about decommissioning?").response
    shown = " ".join([response.message, *response.details])
    assert "retrieved excerpt" not in shown and "not the full document" not in shown       # no case B
    assert response.details == [NO_DOCUMENT_EVIDENCE_NOTE]                                       # case A instead


@pytest.mark.parametrize("note", [NO_DOCUMENT_EVIDENCE_NOTE, NO_DOCUMENT_EVIDENCE_NOTE_AR,
                                  EXCERPT_SCOPE_NOTE.format(passages=3), EXCERPT_SCOPE_NOTE_AR.format(passages=3)])
def test_no_note_claims_the_full_document_was_searched_or_reviewed(note):
    import re
    assert not re.search(r"(?i)\b(?:full|entire|whole) document (?:was|has been|is) (?:reviewed|searched|checked)",
                         note)
    assert not re.search(r"(?i)\bthe document (?:does not|doesn't) (?:contain|include|mention)", note)
    for arabic_claim in ("تمت مراجعة الوثيقة كاملة", "راجعنا الوثيقة كاملة", "الوثيقة لا تحتوي", "الوثيقة لا تذكر"):
        assert arabic_claim not in note


def test_an_english_exchange_gets_english_notes_only(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "The manual does not mention it.")
    response = agent.respond("What does the SOP say when IPM identifies a problem?").response
    assert response.details and not any("\u0600" <= c <= "\u06ff" for c in " ".join([response.message, *response.details]))


def test_the_prompts_forbid_inferring_absence_from_a_search():
    from ai.agents.prompts import load_prompt
    answer = load_prompt("chatbot", "answer")
    assert "never that a document does not exist or is not indexed" in answer
    assert "never that the document itself does not contain" in answer           # passages are only excerpts
    assert 'never use placeholder values such as "all"' in load_prompt("chatbot", "plan")


# ======================================================================= Step 4: unique sources
def _rag_result(*doc_ids):
    return ToolResult(tool_name="search_documents", success=True,
                      data={"count": len(doc_ids), "items": [{"document_id": d, "text": "t"} for d in doc_ids]})


def test_sources_are_unique_and_keep_first_appearance_order(registry):
    first = _rag_result("doc-b", "doc-a", "doc-b", "doc-b", "doc-c")
    second = _rag_result("doc-a", "doc-d")
    _, sources, available = classify_sources(registry, [first, second])
    assert sources == ["search_documents", "doc-b", "doc-a", "doc-c", "doc-d"] and available


def test_sources_from_a_routed_search_are_unique(registry, mini_rag):
    agent, _ = agent_with(registry, NO_MORE_TOOLS, "Answer.")
    sources = agent.respond("What do the documents say about calibration, alarms and IPM?").response.sources
    assert len(sources) == len(set(sources)) and sources[0] == "search_documents"
    assert set(sources[1:]) <= set(mini_rag.documents)                     # every id is a real indexed document
