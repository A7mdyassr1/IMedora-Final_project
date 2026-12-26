"""POST /ai/chat (B9, Master Instructions section 5; Decision 7).

The request is the mobile app's `AiRequest` (question, device it was asked from, conversation so far);
the response is its `AiReply` (`text`, `follow_ups`) plus how far to trust the answer (`source_type`,
`data_available`; team decision 2026-11-26), which the AI design requires on every answer, and - additive, QVL v1 -
`verification`: the AI service's deterministic verification outcome (docs/ai/quality-verification-layer.md).

Limits come from the settings (AI_QUESTION_MAX_CHARS, AI_HISTORY_MAX_MESSAGES,
AI_HISTORY_MESSAGE_MAX_CHARS) and are checked here, so an oversized request is a normal 422.
"""
import uuid
from datetime import datetime
from typing import List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings

SourceType = Literal["structured_data", "general_knowledge", "rag_document", "mixed", "unavailable"]
VerificationOutcome = Literal["PASS", "REVIEW_REQUIRED", "BLOCK"]
AnswerType = Literal["hospital_records", "documents", "general_knowledge"]
# Only for an AI service that sends no answer_type.
ANSWER_TYPE_OF = {"general_knowledge": "general_knowledge", "rag_document": "documents"}
QVL_POLICY_VERSION = "qvl-1.1"   # the AI's rule catalogue (ai/quality/rules.py) that the backend's own codes come from


class AiChatMessage(BaseModel):
    """One earlier message of the conversation. The app's ChatMessage also has `id`, `created_at` and
    `follow_ups`: they may be sent and are ignored."""
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def _length(cls, value: str) -> str:
        limit = get_settings().ai_history_message_max_chars
        if len(value) > limit:
            raise ValueError(f"at most {limit} characters")
        return value


class AiChatRequest(BaseModel):
    question: str = Field(description="The new question (not blank).")
    device_id: Optional[uuid.UUID] = Field(default=None, description="Set when the chat was opened from a device: "
                                                                     "it must be a device you can see (404 otherwise).")
    structured_notice: bool = Field(default=False, description="Send true when the app shows its own notice from "
                                    "`verification` and `answer_type`. Without it the one notice is added to `text`.")
    history: List[AiChatMessage] = Field(default_factory=list, description="The conversation so far, oldest first. "
                                                                           "It may end with the new question.")

    @field_validator("question")
    @classmethod
    def _question(cls, value: str) -> str:
        value = value.strip()
        limit = get_settings().ai_question_max_chars
        if not value:
            raise ValueError("must not be blank")
        if len(value) > limit:
            raise ValueError(f"at most {limit} characters")
        return value

    @field_validator("history")
    @classmethod
    def _history(cls, value: List[AiChatMessage]) -> List[AiChatMessage]:
        limit = get_settings().ai_history_max_messages
        if len(value) > limit:
            raise ValueError(f"at most {limit} messages")
        return value


class AiVerification(BaseModel):
    """QVL v1: codes and counts only - never answer text or record values."""
    model_config = ConfigDict(frozen=True)   # the fallbacks below are shared instances

    outcome: VerificationOutcome = Field(
        description="`PASS`: every claim the automatic checks can evaluate passed (not a guarantee that every "
                    "statement is correct). `REVIEW_REQUIRED`: show the unverified notice; a person must confirm "
                    "it. `BLOCK`: the generated answer was withheld and `text` is a fixed message.")
    checked: bool = Field(description="False when no claim-by-claim check ran (a fixed message, an Arabic answer, "
                                      "or no verification from the AI service).")
    rule_ids: Tuple[str, ...] = Field(description="The verification rules that applied (e.g. `QVL-GRD-001`).")
    reason_code: Optional[str] = Field(default=None, description="Name of the rule that decided the outcome, e.g. "
                                       "`REPLY_NOT_CHECKED_LANGUAGE`.")
    checks_evaluated: int = Field(ge=0, description="How many claim checks were evaluated.")
    policy_version: str = Field(description="Version of the rule catalogue.")
    verified_at: Optional[datetime] = Field(default=None, description="When the AI service verified the answer.")


VERIFICATION_MISSING = AiVerification(outcome="REVIEW_REQUIRED", checked=False, rule_ids=("QVL-SYS-003",),
                                      reason_code="VERIFICATION_MISSING",
                                      checks_evaluated=0, policy_version=QVL_POLICY_VERSION)
BACKEND_FIXED_MESSAGE = AiVerification(outcome="PASS", checked=False, rule_ids=("QVL-SYS-001",), checks_evaluated=0,
                                       reason_code="FIXED_SYSTEM_MESSAGE",
                                       policy_version=QVL_POLICY_VERSION)


class AiReference(BaseModel):
    kind: Literal["records", "document", "see_also"]
    name: str = Field(max_length=500, description="A record area (`device`, `ticket`, `inventory`...) or a document's name.")
    pages: List[int] = Field(default_factory=list, max_length=100)


class AiChatResponse(BaseModel):
    text: str = Field(description="The answer. It holds no notice when the request says `structured_notice`.")
    follow_ups: List[str] = Field(description="Suggested next questions (may be empty).")
    source_type: SourceType = Field(description="Where the answer comes from: hospital data (`structured_data`), "
                                                "general device knowledge, retrieved documents, a mix, or "
                                                "`unavailable` when the needed data does not exist.")
    data_available: bool = Field(description="False when the answer had to say that the data is not available.")
    verification: AiVerification = Field(
        description="Additive (QVL v1): how the answer was verified. An AI service that sends none (an older "
                    "version) is reported as `REVIEW_REQUIRED` (`QVL-SYS-003`), never `PASS`.")
    answer_type: AnswerType = Field(description="Which notice to show with the answer: from the hospital's records, from "
                                                "reference documents, or general knowledge.")
    references: List[AiReference] = Field(default_factory=list, description="Sources to show with the answer.")
    details: List[str] = Field(default_factory=list, description="Findings of the automatic checks, for a details button.")
