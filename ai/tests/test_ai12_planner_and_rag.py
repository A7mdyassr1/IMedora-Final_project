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
from ai.security.permissions import HOSPITAL_PERMISSIONS, TICKET_READ
from ai.security.testing import LocalContextIssuer, grant
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.common import BaseLLMService, extract_json_object, extract_json_value
from ai.services.llm.errors import LLMOutputError
from ai.services.llm.mock_llm import MockLLMService
from ai.services.llm.openai_llm import OpenAILLMService
from ai.tests.test_llm import FakeOpenAI
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'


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
