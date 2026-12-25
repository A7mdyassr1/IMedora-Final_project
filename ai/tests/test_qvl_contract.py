"""
QVL v1 contract: `response.verification` is additive. Existing fields, keys and behaviour for clients that ignore it
are unchanged; the outcome travels through the AI-11 boundary with the correlation id.

Run with:
    python -m pytest ai/tests/test_qvl_contract.py -v
"""
import json

from ai.agents.catalog import build_agent_registry
from ai.agents.orchestrator import Orchestrator
from ai.integration.handler import AIRequestHandler
from ai.models.chat import ChatResponse, SourceType
from ai.models.verification import VerificationSummary
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.mock_llm import MockLLMService
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'
TOP_LEVEL = {"correlation_id", "status", "agent_name", "message", "response", "error_code", "error_message"}


def answer(reply, calls=(), correlation_id="req-qvl-contract"):
    plan = json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in calls]})
    llm = MockLLMService(responses=[plan, NO_MORE_TOOLS, reply])
    handler = AIRequestHandler(ISSUER.verifier(), Orchestrator(build_agent_registry(),
                                                               build_registry(MockDataProvider()), llm))
    result = handler.handle({"question": "Status?"}, ISSUER.token(correlation_id=correlation_id))
    return json.loads(json.dumps(result.public_dict()))  # plain json, as the HTTP layer (JSONResponse) does


def test_the_field_is_optional_and_the_old_shape_still_validates():
    old = ChatResponse(message="ok", source_type=SourceType.general_knowledge)
    assert old.verification is None
    assert "verification" not in ChatResponse.model_json_schema().get("required", [])
    assert ChatResponse.model_validate({"message": "ok", "source_type": "unavailable"}).verification is None


def test_the_verification_object_is_small_and_value_free():
    schema = VerificationSummary.model_json_schema()
    assert set(schema["properties"]) == {"outcome", "checked", "rule_ids", "checks_evaluated", "policy_version",
                                         "verified_at", "reason_code"}
    assert set(schema["$defs"]["VerificationOutcome"]["enum"]) == {"PASS", "REVIEW_REQUIRED", "BLOCK"}


def test_through_the_boundary_the_outcome_travels_with_the_correlation_id_and_nothing_else_changes():
    out = answer("DEV-004 is under maintenance.", [("get_device_profile", {"device_id": "dev-004"})])
    assert set(out) == TOP_LEVEL and out["correlation_id"] == "req-qvl-contract" and out["status"] == "SUCCESS"
    assert set(out["response"]) == {"message", "source_type", "sources", "data_available", "issues", "verification",
                                    "answer_type", "references", "details"}
    assert out["message"] == out["response"]["message"] == "DEV-004 is under maintenance."
    v = out["response"]["verification"]
    assert v["outcome"] == "PASS" and v["checked"] is True and v["policy_version"] == "qvl-1.1"
    assert isinstance(v["rule_ids"], list) and isinstance(v["verified_at"], str)
    assert "tool_results" not in out and "grounding" not in json.dumps(out)


def test_review_travels_as_fields_and_block_replaces_the_message():
    # The notice of a client that reads only the message is added by the backend: test_ai_notice_unit.py there
    review = answer("DEV-004 is operational.", [("get_device_profile", {"device_id": "dev-004"})])
    assert review["response"]["verification"]["outcome"] == "REVIEW_REQUIRED"
    assert review["message"] == "DEV-004 is operational." and review["response"]["verification"]["reason_code"]
    assert review["response"]["answer_type"] == "hospital_records" and review["response"]["details"]
    block = answer("DEV-004 is active.", [("get_device_profile", {"device_id": "dev-004"})])
    assert block["response"]["verification"]["outcome"] == "BLOCK"
    assert "withheld" in block["message"] and "DEV-004 is active" not in json.dumps(block)
    assert block["response"]["details"] == [] and block["response"]["references"] == []
