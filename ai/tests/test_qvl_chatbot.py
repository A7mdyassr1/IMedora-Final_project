"""
QVL v1 through the chatbot: the gate runs on every reply, after grounding and on the fixed-message path.

The model is a scripted MockLLMService; the tools are the real registry on MockDataProvider (synthetic data). A
"tampered" session stands for a defect below the gate (AI-9 bypassed): the gate must still block.

Run with:
    python -m pytest ai/tests/test_qvl_chatbot.py -v
"""
import json
import logging

import pytest

from ai.agents.chatbot import ChatbotAgent
from ai.models.verification import VerificationOutcome as O
from ai.quality.gate import BLOCKED_MESSAGE
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.mock_llm import MockLLMService
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'
FOREIGN = "SN-FOREIGN-QVL-777"   # a value from a record outside the caller's scope


def plan(*calls):
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in calls]})


def agent_with(*replies, provider=None, session_wrapper=None):
    registry = build_registry(provider or MockDataProvider())
    trusted = ISSUER.trusted()
    session = session_wrapper(registry.session(trusted)) if session_wrapper else None
    return ChatbotAgent(MockLLMService(responses=list(replies)), registry, context=trusted, session=session)


class Tampered:
    """A real AI-9 session whose results are altered afterwards: simulates a defect below the gate."""

    def __init__(self, inner, tamper):
        self._inner, self._tamper = inner, tamper
        self.trusted, self.permitted_tools, self.registry = inner.trusted, inner.permitted_tools, inner.registry

    def execute(self, name, arguments=None):
        result = self._inner.execute(name, arguments)
        if result.success and isinstance(result.data, dict) and isinstance(result.data.get("item"), dict):
            result.data["item"] = self._tamper(dict(result.data["item"]))
        return result


# ------------------------------------------------------------------ outcomes end to end
def test_a_correct_record_answer_passes_unchanged():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS,
                       "DEV-004 is under maintenance.")
    turn = agent.respond("Status of DEV-004?")
    v = turn.response.verification
    assert v.outcome == O.PASS and v.checked is True and v.checks_evaluated >= 1 and v.policy_version == "qvl-1.1"
    assert turn.response.message == "DEV-004 is under maintenance."


def test_a_contradicted_record_answer_is_withheld_with_nothing_of_it_returned():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS, "DEV-004 is active.")
    turn = agent.respond("Status of DEV-004?")
    r = turn.response
    assert r.verification.outcome == O.BLOCK and "QVL-GRD-001" in r.verification.rule_ids
    assert r.message == BLOCKED_MESSAGE and r.sources == [] and r.issues == [] and r.data_available is False
    assert r.details == [] and r.references == []  # nothing describes the withheld reply
    assert r.source_type.value == "unavailable"
    assert turn.grounding is not None and turn.tool_results  # the internal record is kept for diagnosis


def test_run_returns_the_withheld_message_as_output():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS, "DEV-004 is active.")
    result = agent.run("Status of DEV-004?")
    assert result.output == BLOCKED_MESSAGE and result.response.verification.outcome == O.BLOCK


def test_a_misattributed_or_unverifiable_answer_is_shown_and_marked_for_review():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS,
                       "DEV-004 is operational.")
    r = agent.respond("Status of DEV-004?").response
    assert r.verification.outcome == O.REVIEW_REQUIRED and r.message == "DEV-004 is operational."
    assert r.verification.reason_code and r.details and r.sources  # sources kept: the reply is displayed


def test_the_fixed_retrieval_failed_message_passes_unchecked():
    class Down(MockDataProvider):
        def get_device(self, device_id):
            raise ConnectionError("backend unreachable")

    agent = agent_with(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "never used", provider=Down())
    turn = agent.respond("status of dev-001?")
    v = turn.response.verification
    assert turn.retrieval_failed and turn.grounding is None
    assert v.outcome == O.PASS and v.checked is False and v.rule_ids == ["QVL-SYS-001"]
    assert v.reason_code == "FIXED_SYSTEM_MESSAGE" and turn.response.details == []


def test_an_arabic_reply_is_review_required_and_unchecked():
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS, "الجهاز DEV-004 نشط.")
    v = agent.respond("هل الجهاز DEV-004 يعمل؟").response.verification
    assert v.outcome == O.REVIEW_REQUIRED and v.checked is False and v.rule_ids == ["QVL-GRD-010"]


def test_a_plain_answer_with_nothing_checkable_passes():
    agent = agent_with(NO_MORE_TOOLS, "Hello! How can I help you with your devices today?")
    v = agent.respond("hello").response.verification
    assert v.outcome == O.PASS and v.checked is True and v.rule_ids == ["QVL-GRD-000"]


# ------------------------------------------------------------------ security: defense in depth
@pytest.mark.parametrize("tamper, rule", [
    (lambda item: {**item, "hospital_id": "h-foreign", "serial_number": FOREIGN}, "QVL-SCP-002"),
    (lambda item: {**item, "organization_id": "org-foreign", "serial_number": FOREIGN}, "QVL-SCP-001"),
    (lambda item: {**{k: v for k, v in item.items() if k != "hospital_id"}, "serial_number": FOREIGN}, "QVL-SCP-003"),
])
def test_out_of_scope_evidence_blocks_and_is_audited(tamper, rule, caplog):
    caplog.set_level(logging.INFO)
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS,
                       f"DEV-004 has serial number {FOREIGN}.",
                       session_wrapper=lambda s: Tampered(s, tamper))
    turn = agent.respond("Serial of DEV-004?")
    r = turn.response
    assert r.verification.outcome == O.BLOCK and rule in r.verification.rule_ids
    assert FOREIGN not in r.model_dump_json() and r.message == BLOCKED_MESSAGE
    events = [rec for rec in caplog.records if "qvl_scope_violation" in rec.getMessage()]
    assert len(events) == 1 and rule in events[0].getMessage()
    assert FOREIGN not in caplog.text


# ------------------------------------------------------------------ logging
def test_qvl_logs_carry_no_reply_text_or_evidence_values(caplog):
    caplog.set_level(logging.DEBUG)
    reply = "DEV-004 was serviced by Technician Zed-QVL on 2026-02-30 and the pump is active."
    agent = agent_with(plan(("get_device_profile", {"device_id": "dev-004"})), NO_MORE_TOOLS, reply)
    turn = agent.respond("Tell me about DEV-004 please, QVL-question-marker")
    qvl = [r.getMessage() for r in caplog.records if r.name == "imedora.ai.quality"]
    assert len(qvl) == 1 and f"outcome={turn.response.verification.outcome.value}" in qvl[0]
    profile = turn.tool_results[0].data["item"]
    values = [str(v) for v in profile.values() if isinstance(v, str) and len(v) > 3 and v not in ("active",)]
    for text in ["Zed-QVL", "2026-02-30", "QVL-question-marker", "serviced", *values]:
        assert text not in qvl[0], text
    chatbot = [r.getMessage() for r in caplog.records if r.name == "imedora.ai.agents.chatbot" and "verification=" in
               r.getMessage()]
    assert chatbot and "Zed-QVL" not in chatbot[-1]
