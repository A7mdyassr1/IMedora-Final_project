"""QVL v1 - the backend forwards the AI service's verification outcome (additive `verification` field), without a
database (httpx.MockTransport stands in for the AI service).

Rules (docs/ai/quality-verification-layer.md, docs/api/ai-service-contract.md):
- a valid verification from the AI service is forwarded as it is;
- none (an older AI service), an unreadable one or an unknown outcome -> REVIEW_REQUIRED / QVL-SYS-003, never PASS;
- the text is exactly what the AI wrote: the one notice is added for clients that show only `text`
  (test_ai_notice_unit.py);
- the backend's own fixed answer (the AI's 403) -> PASS, checked=false, QVL-SYS-001;
- nothing about the answer reaches the logs; existing fields are unchanged.
"""
import json
import logging

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.ai_context import AiContextSigner
from app.schemas.ai import (
    BACKEND_FIXED_MESSAGE, QVL_POLICY_VERSION, VERIFICATION_MISSING, AiChatResponse, AiVerification,
)
from app.services.ai_client import AiServiceClient, CallerContext

BLOCKED_TEXT = "This answer was withheld: the automatic verification could not confirm that it is safe to show."

CHAT = {"message": "DEV-001 was last serviced on 2026-10-02.", "source_type": "structured_data",
        "sources": ["get_last_maintenance"], "data_available": True, "issues": []}
VERIFIED = {"outcome": "PASS", "checked": True, "rule_ids": [], "checks_evaluated": 2, "policy_version": "qvl-1.1",
            "verified_at": "2026-12-08T10:00:00Z"}
CALLER = CallerContext(role="technician", user_id="u-1", organization_id="o-1", own_hospital_id="h-1")
SECRET_TEXT = "PRIVATE-QVL-ANSWER-TEXT"


def _envelope(response):
    return {"correlation_id": "bk-1", "status": "SUCCESS", "agent_name": "chatbot",
            "message": response["message"] if isinstance(response, dict) else None, "response": response,
            "error_code": None, "error_message": None}


def _chat(body, status=200):
    signer = AiContextSigner(Ed25519PrivateKey.generate(), "imedora-backend", "imedora-ai", 60)
    transport = httpx.MockTransport(lambda request: httpx.Response(status, content=json.dumps(body).encode()))
    return AiServiceClient("http://ai.internal:8100/", signer, 30, transport=transport).chat({"question": "q"}, CALLER)


def test_a_verification_from_the_ai_service_is_forwarded_and_the_text_is_untouched():
    reply = _chat(_envelope({**CHAT, "verification": VERIFIED}))
    v = reply.verification
    assert (v.outcome, v.checked, v.rule_ids, v.checks_evaluated, v.policy_version) == ("PASS", True, (), 2, "qvl-1.1")
    assert reply.message == CHAT["message"] and reply.source_type == "structured_data" and reply.data_available


@pytest.mark.parametrize("outcome, rules, text", [
    ("REVIEW_REQUIRED", ["QVL-GRD-010"], CHAT["message"]),
    ("BLOCK", ["QVL-GRD-001"], BLOCKED_TEXT),                                          # the AI's fixed text
])
def test_review_and_block_are_forwarded_as_they_are(outcome, rules, text):
    part = {**CHAT, "message": text, "verification": {**VERIFIED, "outcome": outcome, "rule_ids": rules}}
    if outcome == "BLOCK":
        part.update(source_type="unavailable", sources=[], data_available=False)
    reply = _chat(_envelope(part))
    assert reply.verification.outcome == outcome and list(reply.verification.rule_ids) == rules
    assert reply.message == text
    if outcome == "BLOCK":                                            # BLOCK stays exactly as the AI withheld it
        assert (reply.source_type, reply.data_available) == ("unavailable", False)


def test_an_older_ai_service_without_verification_is_review_required(caplog):
    with caplog.at_level(logging.DEBUG, logger="app.services.ai_client"):
        reply = _chat(_envelope(CHAT))                               # the pre-QVL reply, byte for byte
    v = reply.verification
    assert (v.outcome, v.checked, v.rule_ids) == ("REVIEW_REQUIRED", False, ("QVL-SYS-003",))
    assert reply.message == CHAT["message"] and v.reason_code == "VERIFICATION_MISSING"
    assert (reply.source_type, reply.data_available) == ("structured_data", True)   # other fields unchanged
    assert "no verification" in caplog.text and CHAT["message"] not in caplog.text


def test_a_reply_with_only_a_message_is_review_required():
    reply = _chat({**_envelope(None), "message": "No such device."})
    assert reply.verification.rule_ids == ("QVL-SYS-003",) and reply.verification.outcome == "REVIEW_REQUIRED"
    assert reply.message == "No such device."


@pytest.mark.parametrize("bad", [
    "PASS", 1, [], {"outcome": "PASS"},                                       # not an object / incomplete
    {**VERIFIED, "outcome": "VERIFIED"}, {**VERIFIED, "outcome": "pass"},     # an outcome the backend doesn't know
    {**VERIFIED, "outcome": "CORRECT"},                                       # reserved, not produced by QVL v1
    {**VERIFIED, "checked": "yes"}, {**VERIFIED, "rule_ids": ["rm -rf"]}, {**VERIFIED, "rule_ids": ["QVL-X"] * 51},
    {**VERIFIED, "checks_evaluated": -1}, {**VERIFIED, "policy_version": ""},
    {**VERIFIED, "policy_version": SECRET_TEXT * 3}, {**VERIFIED, "verified_at": "yesterday"},
])
def test_an_unreadable_verification_costs_only_the_verification_and_never_passes(bad, caplog):
    with caplog.at_level(logging.DEBUG, logger="app.services.ai_client"):
        reply = _chat(_envelope({**CHAT, "verification": bad}))
    assert reply.message == CHAT["message"]                              # still delivered, marked by the outcome
    assert reply.verification.outcome == "REVIEW_REQUIRED" and reply.verification.rule_ids == ("QVL-SYS-003",)
    assert SECRET_TEXT not in caplog.text and "rm -rf" not in caplog.text


def test_the_backends_own_fixed_answer_passes_unchecked_without_a_notice():
    reply = _chat({"error_message": SECRET_TEXT}, status=403)
    v = reply.verification
    assert (v.outcome, v.checked, v.rule_ids) == ("PASS", False, ("QVL-SYS-001",))
    assert v.reason_code == "FIXED_SYSTEM_MESSAGE" and SECRET_TEXT not in reply.message


def test_backend_contract_constants_match_the_approved_qvl_v1_contract():
    assert QVL_POLICY_VERSION == "qvl-1.1"
    assert VERIFICATION_MISSING.model_dump() == {
        "outcome": "REVIEW_REQUIRED", "checked": False, "rule_ids": ("QVL-SYS-003",), "checks_evaluated": 0,
        "reason_code": "VERIFICATION_MISSING",
        "policy_version": "qvl-1.1", "verified_at": None}
    assert BACKEND_FIXED_MESSAGE.model_dump() == {
        "outcome": "PASS", "checked": False, "rule_ids": ("QVL-SYS-001",), "checks_evaluated": 0,
        "reason_code": "FIXED_SYSTEM_MESSAGE",
        "policy_version": "qvl-1.1", "verified_at": None}


def test_the_response_field_is_additive():
    fields = set(AiChatResponse.model_fields)
    assert fields == {"text", "follow_ups", "source_type", "data_available", "verification", "answer_type", "references",
                      "details"}
    schema = AiChatResponse.model_json_schema()
    assert set(schema["$defs"]["AiVerification"]["properties"]["outcome"]["enum"]) == {"PASS", "REVIEW_REQUIRED",
                                                                                        "BLOCK"}


def test_the_shared_fallbacks_cannot_be_changed():
    v = _chat(_envelope(CHAT)).verification
    with pytest.raises(Exception):
        v.outcome = "PASS"  # type: ignore[misc]
    assert _chat(_envelope(CHAT)).verification.outcome == "REVIEW_REQUIRED"
    assert isinstance(v, AiVerification)


def _error_of(body, token=None, status=503):
    signer = AiContextSigner(Ed25519PrivateKey.generate(), "imedora-backend", "imedora-ai", 60)
    content = body if isinstance(body, bytes) else json.dumps(body).encode()
    transport = httpx.MockTransport(lambda request: httpx.Response(status, content=content))
    client = AiServiceClient("http://ai.internal:8100/", signer, 30, transport=transport)
    with pytest.raises(Exception) as caught:
        client.chat({"question": "q"}, CALLER, data_token=token)
    return caught.value.status_code, caught.value.code


def test_a_question_that_needs_records_without_data_access_has_its_own_error():
    disabled = {"status": "SERVICE_UNAVAILABLE", "error_code": "DATA_ACCESS_DISABLED"}
    assert _error_of(disabled) == (503, "ai_data_access_disabled")
    assert _error_of(disabled, token="a.b.c") == (503, "ai_unavailable")          # access WAS given: an ordinary failure
    assert _error_of(disabled, status=502) == (503, "ai_unavailable")
    for other in ({"error_code": "SERVICE_BUSY"}, {"error_code": ["DATA_ACCESS_DISABLED"]}, [], b"not json",
                  b"{" + b" " * 20000 + b'"error_code": "DATA_ACCESS_DISABLED"}'):
        assert _error_of(other) == (503, "ai_unavailable")
