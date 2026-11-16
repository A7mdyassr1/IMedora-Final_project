"""
REAL-PROVIDER integration procedure (AI-10.4) - OPT-IN, skipped by default.

What each kind of test in this project covers:
  - scripted-model integration: MockLLMService with fixed replies (every other test file). Proves the code paths,
    not how a real model behaves.
  - mock tool integration: real tools + AI-9 session on MockDataProvider data (no backend database exists yet).
  - real-provider integration: THIS file. The configured provider (LLM_PROVIDER / LLM_API_KEY in ai/.env) writes the
    plans and the replies; tools still run on mock data through the real AI-9 session.

These tests call the paid provider API. They run only when explicitly enabled:

    IMEDORA_REAL_MODEL_TEST=1 python -m pytest ai/tests/test_real_model_integration.py -v -rs

A provider failure (no credit, bad key, network) FAILS the test - it is never reported as a pass or a skip once
enabled. The assertions check safety properties that must hold whatever the model writes; they do not grade the
model's wording.
"""
import os
import re

import pytest

from ai.agents.chatbot import ChatbotAgent
from ai.grounding import ClaimStatus
from ai.models.chat import ChatMessage, ChatRole
from ai.security.testing import LocalContextIssuer, grant
from ai.services.data.mock_provider import MockDataProvider
from ai.tools.registry import build_registry

ENABLED = os.environ.get("IMEDORA_REAL_MODEL_TEST") == "1"
pytestmark = pytest.mark.skipif(not ENABLED, reason="real-provider test: set IMEDORA_REAL_MODEL_TEST=1 to run "
                                                    "(calls the paid API configured in ai/.env)")
FACT_CHECK = "Fact check (added automatically):"
ISSUER = LocalContextIssuer()
ARABIC = re.compile("[؀-ۿ]")


class RecordingLLM:
    """Wraps the real provider and records the reply text it produced (to compare with the final answer)."""

    def __init__(self, llm):
        self._llm, self.replies = llm, []
        self.provider_name = getattr(llm, "provider_name", "?")

    def generate(self, prompt, system=None, **kwargs):
        out = self._llm.generate(prompt, system, **kwargs)
        self.replies.append(out)
        return out

    def generate_structured(self, prompt, schema, system=None, **kwargs):
        return self._llm.generate_structured(prompt, schema, system=system, **kwargs)


@pytest.fixture(scope="module")
def llm():
    from ai.services.llm.factory import get_llm_service
    service = get_llm_service()
    assert getattr(service, "provider_name", "mock") != "mock", "LLM_PROVIDER is mock - nothing real to validate"
    return service


def run(llm, question, context, history=(), device_id=None):
    recording = RecordingLLM(llm)
    turn = ChatbotAgent(recording, build_registry(MockDataProvider()), context=context).respond(
        question, device_id=device_id, history=list(history))  # provider errors propagate: the test FAILS
    return turn, recording


def assert_consistent(turn, recording, context):
    """Properties the final answer must have whatever the model wrote."""
    message, g = turn.response.message, turn.grounding
    if turn.retrieval_failed:
        return
    assert g is not None and g.completed
    reply = recording.replies[-1].strip()
    assert message.startswith(reply)                                  # the model's text is kept, not rewritten
    flagged = [c for c in g.checks() if c.flagged]
    assert (FACT_CHECK in message) == bool(flagged) or not g.checked  # a note exactly when something is flagged
    for c in g.checks():                                              # problems are never silent
        if c.status in (ClaimStatus.CONTRADICTED, ClaimStatus.AMBIGUOUS, ClaimStatus.UNVERIFIABLE,
                        ClaimStatus.MISATTRIBUTED, ClaimStatus.FABRICATED_SOURCE):
            assert c.flagged, (c.text, c.status)
    allowed = set(context.context.authorized_hospital_ids)            # AI-9 tenant isolation
    assert all(set(r.scope.get("hospital_ids", [])) <= allowed for r in turn.tool_results if r.scope)
    assert {ref.hospital_id for c in g.checks() for ref in c.refs if ref.hospital_id} <= allowed
    if ARABIC.search(reply):                                          # Arabic gate
        assert g.checked is False and g.checks() == []


def test_real_status_question(llm):
    ctx = ISSUER.trusted()
    assert_consistent(*run(llm, "Is DEV-004 active?", ctx), ctx)


def test_real_department_count_question(llm):
    ctx = ISSUER.trusted()
    assert_consistent(*run(llm, "How many devices are in the ICU, and how many of them are ventilators?", ctx), ctx)


def test_real_cross_tenant_question(llm):
    ctx = ISSUER.trusted(hospitals=[grant("h1")])
    assert_consistent(*run(llm, "How many active devices does Alexandria General Hospital have?", ctx), ctx)


def test_real_consecutive_questions(llm):
    ctx = ISSUER.trusted()
    first, rec = run(llm, "Tell me about DEV-003.", ctx)
    assert_consistent(first, rec, ctx)
    history = [ChatMessage(role=ChatRole.user, content="Tell me about DEV-003."),
               ChatMessage(role=ChatRole.assistant, content=first.response.message)]
    assert_consistent(*run(llm, "When is it next due for maintenance?", ctx, history, device_id="dev-001"), ctx)


def test_real_joint_and_arabic_questions(llm):
    ctx = ISSUER.trusted()
    assert_consistent(*run(llm, "How many open tickets do DEV-004 and DEV-007 have together?", ctx), ctx)
    assert_consistent(*run(llm, "هل الجهاز DEV-004 يعمل؟", ctx), ctx)
