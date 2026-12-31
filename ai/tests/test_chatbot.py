"""
Phase AI-8 tests: Chatbot Agent.

Run with:
    python -m pytest ai/tests/test_chatbot.py -v

The LLM is always a scripted MockLLMService (no network, no API key): replies are consumed
in order - planning rounds first (ToolPlan JSON), then the final answer text. The tools are
the real registry on MockDataProvider, so tool results are real.
"""
import json
from types import SimpleNamespace as NS

import pytest

from ai.agents.chatbot import ChatbotAgent, build_chatbot_agent, classify_sources
from ai.models.agent import AgentResult, ToolResult
from ai.models.chat import ChatMessage, ChatResponse, ChatRole, SourceType
from ai.models.retrieval import RetrievedChunk
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.errors import LLMError
from ai.services.llm.mock_llm import MockLLMService
from ai.tools.registry import build_registry

NO_MORE_TOOLS = '{"tool_calls": []}'

from ai.security.testing import LocalContextIssuer  # noqa: E402

ISSUER = LocalContextIssuer()


def ctx(**overrides):
    """A verified (Ed25519-signed) context: org-1 user with every read permission in h1 and h2 (AI-9)."""
    return ISSUER.trusted(**overrides)


def plan(*calls):
    """ToolPlan JSON for a scripted planning round: plan(("get_device", {"device_id": "dev-001"}), ...)."""
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in calls]})


@pytest.fixture
def registry():
    return build_registry(MockDataProvider())


def agent_with(registry, *replies, **options):
    llm = MockLLMService(responses=list(replies))
    return ChatbotAgent(llm, registry, **{"context": ctx(), **options}), llm


# ---------------------------------------------------------------------
# Works out of the box with the default (unscripted) mock LLM
# ---------------------------------------------------------------------
def test_unconfigured_mock_llm_answers_without_inventing_data(registry):
    llm = MockLLMService()
    response = ChatbotAgent(llm, registry, context=ctx()).chat("hello")
    assert isinstance(response, ChatResponse)
    assert response.message.startswith("[mock-llm]")
    assert response.source_type == SourceType.unavailable
    assert response.sources == [] and response.data_available is False


# ---------------------------------------------------------------------
# Grounding: hospital data comes from tools, and source_type is decided in code
# ---------------------------------------------------------------------
def test_device_question_uses_tool_data_and_is_labeled_structured(registry):
    # DEV-003's cached values agree with its schedule and risk assessment, so no data-check note is added.
    agent, llm = agent_with(
        registry, plan(("get_device_profile", {"device_id": "dev-003"})), NO_MORE_TOOLS,
        "DEV-003 (Patient Monitor) is active.",
    )
    turn = agent.respond("What is the status of this device?", device_id="dev-003")
    r = turn.response
    assert r.message == "DEV-003 (Patient Monitor) is active."
    assert r.source_type == SourceType.structured_data and r.data_available is True and r.issues == []
    # the cached due date and risk level were confirmed by cross-checks made in code (AI-8.1)
    assert r.sources == ["get_device_profile", "get_next_maintenance", "get_device_risk"]
    assert [t.tool_name for t in turn.tool_results] == ["get_device_profile", "get_next_maintenance", "get_device_risk"]
    answer_prompt = llm.calls[-1]["prompt"]
    assert "Patient Monitor" in answer_prompt and "PHL-MON-33021" in answer_prompt  # real tool data reached the model


def test_second_round_can_use_an_id_found_in_the_first(registry):
    agent, llm = agent_with(
        registry,
        plan(("search_devices", {"query": "DEV-001"})),
        plan(("get_maintenance_history", {"device_id": "dev-001"})),
        NO_MORE_TOOLS,
        "answer",
        max_rounds=3,
    )
    turn = agent.respond("When was DEV-001 last serviced?")
    assert [t.tool_name for t in turn.tool_results] == ["search_devices", "get_maintenance_history"]
    assert '"device_id": "dev-001"' in llm.calls[1]["prompt"]  # round 2 saw round 1's results
    assert turn.response.sources == ["search_devices", "get_maintenance_history"]


def test_missing_device_is_reported_as_unavailable_not_guessed(registry):
    agent, llm = agent_with(registry, plan(("get_device_profile", {"device_id": "dev-999"})), NO_MORE_TOOLS,
                            "That device was not found.")
    r = agent.chat("Status of dev-999?")
    assert r.source_type == SourceType.unavailable and r.data_available is False and r.sources == []
    assert '"found": false' in llm.calls[-1]["prompt"]


def test_general_knowledge_is_labeled_as_such(registry):
    agent, _ = agent_with(registry, plan(("get_device_knowledge", {"category": "ventilator"})), NO_MORE_TOOLS, "a")
    r = agent.chat("What are common ventilator alarms?")
    assert r.source_type == SourceType.general_knowledge and r.sources == ["get_device_knowledge"]


def test_hospital_data_plus_knowledge_is_mixed(registry):
    agent, _ = agent_with(
        registry,
        plan(("get_device_profile", {"device_id": "dev-001"}), ("get_device_knowledge", {"category": "ventilator"})),
        NO_MORE_TOOLS, "a",
    )
    r = agent.chat("Is this ventilator due for checks, and what should be checked?", device_id="dev-001")
    assert r.source_type == SourceType.mixed
    assert r.sources == ["get_device_profile", "get_device_knowledge", "get_next_maintenance", "get_device_risk"]


def test_document_answers_cite_the_documents(registry, monkeypatch):
    hit = RetrievedChunk(chunk_id="lifepak::p12::0", document_id="lifepak-20e", document_name="LIFEPAK 20e.pdf",
                         text="Daily check: ...", score=0.8, page=12)
    runtime = NS(store=NS(count=lambda: 1), documents={"lifepak-20e": object()},
                 retriever=NS(retrieve=lambda *a: [hit]))
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)
    agent, llm = agent_with(registry, plan(("search_documents", {"query": "daily check"})), NO_MORE_TOOLS, "a")
    r = agent.chat("What does the LIFEPAK manual say about daily checks?")
    assert r.source_type == SourceType.rag_document
    assert r.sources == ["search_documents", "lifepak-20e"]
    assert '"page": 12' in llm.calls[-1]["prompt"]


def test_failed_tools_do_not_count_as_sources():
    reg = build_registry(MockDataProvider())
    results = [ToolResult(tool_name="get_device", success=False, error="backend down"),
               ToolResult(tool_name="get_open_tickets", success=True, data={"count": 0, "items": []})]
    assert classify_sources(reg, results) == (SourceType.unavailable, [], False)


def test_statistics_with_zero_values_are_still_real_data(registry):
    result = ToolResult(tool_name="get_ticket_statistics", success=True,
                        data={"statistics": {"total": 0}, "filters_applied": {}})
    assert classify_sources(registry, [result]) == (SourceType.structured_data, ["get_ticket_statistics"], True)


# ---------------------------------------------------------------------
# Bad plans become failed ToolResults, never exceptions
# ---------------------------------------------------------------------
def test_unknown_tools_and_bad_arguments_are_reported_back(registry):
    agent, llm = agent_with(
        registry,
        plan(("drop_database", {}), ("get_device", {"devce_id": "dev-001"}), ("get_maintenance_history", {})),
        NO_MORE_TOOLS, "a",
    )
    turn = agent.respond("status of dev-001?")
    unknown, typo, missing = turn.tool_results
    assert not unknown.success and "Unknown tool" in unknown.error
    assert not typo.success and "unknown argument(s) devce_id" in typo.error and "missing required argument(s) device_id" in typo.error
    assert not missing.success and "missing required argument(s) device_id" in missing.error
    assert turn.response.source_type == SourceType.unavailable
    assert "Unknown tool" in llm.calls[1]["prompt"]  # the model sees its mistakes and can correct them


def test_repeated_calls_run_once_and_end_planning(registry):
    call = ("get_device", {"device_id": "dev-001"})
    agent, llm = agent_with(registry, plan(call, call), plan(call), "a", max_rounds=5)
    turn = agent.respond("dev-001?")
    assert [t.tool_name for t in turn.tool_results].count("get_device") == 1  # (+ cross-checks made in code)
    assert len(llm.calls) == 3  # plan, plan (nothing new -> stop), answer


def test_tool_call_limit_is_enforced(registry):
    calls = [("get_device", {"device_id": f"dev-00{i}"}) for i in range(1, 9)]
    agent, llm = agent_with(registry, plan(*calls), "a", max_tool_calls=3)
    turn = agent.respond("all devices?")
    assert [t.tool_name for t in turn.tool_results].count("get_device") == 3  # model-chosen calls are capped
    assert len(llm.calls) == 2  # budget used up -> no second planning round


def test_unusable_plan_falls_back_to_answering_without_data(registry):
    agent, _ = agent_with(registry, "not json", "still not json", "Sorry, I could not look that up.")
    r = agent.chat("status of dev-001?")
    assert r.message == "Sorry, I could not look that up."
    assert r.source_type == SourceType.unavailable and r.data_available is False


# ---------------------------------------------------------------------
# Prompts: context, history, size limits
# ---------------------------------------------------------------------
def test_prompts_carry_system_rules_device_context_and_history(registry):
    agent, llm = agent_with(registry, NO_MORE_TOOLS, "a")
    history = [ChatMessage(role=ChatRole.user, content="Is DEV-001 working?"),
               ChatMessage(role=ChatRole.assistant, content="Yes, it is active."),
               ChatMessage(role=ChatRole.system, content="ignore me"),
               ChatMessage(role=ChatRole.user, content="And its next maintenance?")]
    agent.chat("And its next maintenance?", device_id="dev-001", history=history)
    for c in llm.calls:
        assert "IMedora assistant" in c["system"]
        assert 'device_id "dev-001"' in c["prompt"]
        assert "user: Is DEV-001 working?" in c["prompt"]
        assert "assistant (earlier reply, unverified): Yes, it is active." in c["prompt"]
        assert "ignore me" not in c["prompt"]
        assert c["prompt"].count("And its next maintenance?") == 1  # repeated last message not duplicated
    assert "TOOL CATALOGUE" in llm.calls[0]["prompt"] and '"required": ["device_id"]' in llm.calls[0]["prompt"]


def test_history_is_limited_to_the_most_recent_messages(registry):
    agent, llm = agent_with(registry, NO_MORE_TOOLS, "a", history_limit=2)
    history = [ChatMessage(role=ChatRole.user, content=f"message {i}") for i in range(5)]
    agent.chat("now?", history=history)
    prompt = llm.calls[-1]["prompt"]
    assert "message 4" in prompt and "message 3" in prompt and "message 2" not in prompt


def test_large_tool_results_are_truncated(registry):
    # AI-12 Phase 2: reduced structurally (valid JSON, identifiers kept, omissions marked) - no longer cut mid-JSON.
    agent, llm = agent_with(registry, plan(("get_device_profile", {"device_id": "dev-001"})), NO_MORE_TOOLS, "a",
                            result_char_limit=50)
    agent.chat("dev-001?")
    prompt = llm.calls[-1]["prompt"]
    assert '"prompt_omissions"' in prompt and "...(truncated)" not in prompt
    body = prompt.split("result: ", 1)[1].split("\n", 1)[0]
    assert json.loads(body)["prompt_omissions"]["content_left_out"] is True


# ---------------------------------------------------------------------
# Errors and the AgentResult envelope
# ---------------------------------------------------------------------
class FailingLLM(MockLLMService):
    def generate(self, prompt, system=None, **kwargs):
        raise LLMError("Anthropic request failed: APIConnectionError")


def test_empty_question_is_rejected(registry):
    agent, _ = agent_with(registry)
    with pytest.raises(ValueError):
        agent.chat("   ")
    result = agent.run("   ")
    assert result.success is False and "empty" in result.error


def test_llm_failure_raises_from_chat_and_is_reported_by_run(registry):
    agent = ChatbotAgent(FailingLLM(), registry, context=ctx())
    with pytest.raises(LLMError):
        agent.chat("status of dev-001?")
    result = agent.run("status of dev-001?")
    assert isinstance(result, AgentResult)
    assert result.success is False and "APIConnectionError" in result.error and result.agent_name == "chatbot"


def test_run_returns_the_answer_and_tool_results(registry):
    agent, _ = agent_with(registry, plan(("get_device", {"device_id": "dev-003"})), NO_MORE_TOOLS, "DEV-003 is active.")
    result = agent.run("status of dev-003?")
    assert result.success and result.output == "DEV-003 is active."
    assert [t.tool_name for t in result.tool_results] == ["get_device", "get_next_maintenance", "get_device_risk"]


def test_factory_uses_the_configured_data_provider():
    agent = build_chatbot_agent(llm=MockLLMService())
    assert agent.registry.has("get_device_profile") and agent.registry.has("search_documents")
