"""
Chat models for the Chatbot Agent (Phase AI-8).

`SourceType` is mandatory on every `ChatResponse` - per the project
brief, every answer must declare whether it came from real hospital
data, general device knowledge, retrieved documents, or a mix, so the
UI (and the person reading it) always knows how much to trust it.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ai.models.agent import ToolErrorCode
from ai.models.verification import VerificationSummary


class ChatRole(str, Enum):
    user = "user"
    assistant = "assistant"
    system = "system"


class ChatMessage(BaseModel):
    role: ChatRole
    content: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SourceType(str, Enum):
    structured_data = "structured_data"  # came from DataProvider tools
    general_knowledge = "general_knowledge"  # came from the static device knowledge base
    rag_document = "rag_document"  # came from retrieved manuals/SOPs
    mixed = "mixed"
    unavailable = "unavailable"  # the needed data doesn't exist - said so, not guessed


class AnswerType(str, Enum):
    """What the reader should think of the answer as. Mixed answers get the weaker or more specific label: any hospital
    record -> hospital_records (then `source_type` is "mixed"); general knowledge beside a document -> general_knowledge."""
    hospital_records = "hospital_records"
    documents = "documents"
    general_knowledge = "general_knowledge"


class AnswerReference(BaseModel):
    """A source to show with the answer: a record area ("ticket", "device"...) or a retrieved document."""
    kind: str = Field(description='"records", "document", or "see_also": a manual to read beside the answer, not used for it')
    name: str
    pages: List[int] = Field(default_factory=list)


class ResponseIssue(BaseModel):
    """Something the reader must know about the data behind an answer (Phase AI-8.1)."""
    code: ToolErrorCode
    message: str
    tool_name: Optional[str] = None
    device_id: Optional[str] = None
    details: Dict[str, Any] = Field(default_factory=dict)


class ChatResponse(BaseModel):
    message: str = Field(description="The answer only: no verification notice, warning or disclaimer.")
    source_type: SourceType
    sources: List[str] = Field(
        default_factory=list, description="Tool names, document ids, or knowledge-base keys actually used."
    )
    data_available: bool = Field(
        default=True, description="False when the answer had to say 'that data isn't available' instead of answering."
    )
    issues: List[ResponseIssue] = Field(
        default_factory=list,
        description="Failed lookups, missing data and conflicting records found while answering. Empty = none.",
    )
    verification: Optional[VerificationSummary] = Field(
        default=None,
        description="QVL v1 (ai/quality/): outcome of the deterministic verification of this reply. Additive: "
                    "None only where no verification applies (it is always set on chatbot replies).",
    )
    answer_type: Optional[AnswerType] = Field(
        default=None, description="With `verification`: which single notice the app shows. Decided in code.")
    references: List[AnswerReference] = Field(default_factory=list, description="Sources to show with the answer.")
    details: List[str] = Field(
        default_factory=list, description="Findings of the automatic checks (fact check, conflicting records, cut-off "
                                          "reply...), for the app's 'Details' button. Never part of `message`.")
