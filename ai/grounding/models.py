"""
Grounding models (Phase AI-10) - INTERNAL. None of these is part of the public ChatResponse.

    EvidenceItem        one piece of evidence with its provenance (a database record returned by an authorized
                        tool, a retrieved document passage, curated general knowledge, a lookup that was made,
                        or something said in the conversation)
    EvidenceReference   a pointer from a checked fact to the exact evidence (and field) behind it
    EvidenceConflict    two or more pieces of evidence that disagree about the same thing
    ClaimCheck          one checkable fact inside a sentence (a date, a number, an id, a status...) and its verdict
    GroundedClaim       one sentence of the reply with all its checks
    GroundingResult     everything above for one reply, plus the notes shown to the user

Statuses are decided in code by ai/grounding/verification.py, never by the language model.
"""
import re
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class EvidenceKind(str, Enum):
    RECORD = "record"                        # IMedora data returned by an authorized tool (database)
    DOCUMENT = "document"                    # a retrieved document passage (RAG) - untrusted content
    GENERAL_KNOWLEDGE = "general_knowledge"  # the curated knowledge base: generic, not hospital data
    LOOKUP = "lookup"                        # a tool call that was made (its arguments and outcome)
    CONVERSATION = "conversation"            # said by the user or in an earlier reply - never verified


class EvidenceItem(BaseModel):
    evidence_id: str
    kind: EvidenceKind
    tool_name: Optional[str] = None
    category: Optional[str] = None
    execution_status: str = "ok"             # "ok" or the ToolErrorCode value of the call
    cross_check: bool = False                # made by IMedora in code, not chosen by the model
    result_index: Optional[int] = None       # which tool call it came from
    # database records
    record_type: Optional[str] = None
    record_id: Optional[str] = None
    entity_keys: List[str] = Field(default_factory=list, description="Lower-cased ids/codes identifying the record.")
    fields: Dict[str, Any] = Field(default_factory=dict, description="Flattened scalar fields: path -> value.")
    units: Dict[str, str] = Field(default_factory=dict, description="Field path -> canonical unit, when known.")
    label_terms: List[str] = Field(default_factory=list, description="Words naming what the record measures.")
    hospital_id: Optional[str] = None
    organization_id: Optional[str] = None
    scope: Optional[Dict[str, Any]] = None   # the trusted scope the tool call ran under (AI-9)
    arguments: Dict[str, Any] = Field(default_factory=dict)  # LOOKUP: scalar call arguments
    # documents
    document_id: Optional[str] = None
    document_title: Optional[str] = None
    page: Optional[int] = None
    chunk_id: Optional[str] = None
    excerpt: Optional[str] = None            # short, internal only - never rendered into a reply
    retrieval: Dict[str, Any] = Field(default_factory=dict)
    listing_only: bool = False               # a document listing: proves the document exists, not its content
    from_list: bool = False                  # one of the "items" of a list result (counts are computed over lists)
    complete: Optional[bool] = None          # LOOKUP of a list: every matching record was returned (not cut by a
                                             # limit, not narrowed by a free-text query) - required to prove absence
    unit_noun: Optional[str] = None          # analytics: what the metric counts ("device", "ticket")
    # documents / knowledge / conversation
    text: Optional[str] = None
    speaker: Optional[str] = None            # CONVERSATION: "user" or "assistant" (an earlier, unverified reply)


class EvidenceReference(BaseModel):
    evidence_id: str
    kind: EvidenceKind
    tool_name: Optional[str] = None
    record_type: Optional[str] = None
    record_id: Optional[str] = None
    field: Optional[str] = None
    value: Any = None
    unit: Optional[str] = None
    document_id: Optional[str] = None
    document_title: Optional[str] = None
    page: Optional[int] = None
    chunk_id: Optional[str] = None
    hospital_id: Optional[str] = None
    organization_id: Optional[str] = None
    execution_status: str = "ok"
    note: Optional[str] = None               # e.g. "converted from 48 hours", "count of items with status=open"
    # AI-10.1 provenance (D3)
    retrieval_score: Optional[float] = None  # documents: similarity score of the retrieved passage
    retrieval_query: Optional[str] = None    # documents: the query that retrieved it
    scope_level: Optional[str] = None        # the trusted AI-9 scope level the call ran under


class EvidenceConflict(BaseModel):
    subject: str                             # e.g. "status of dev-001", "maintenance interval"
    field: Optional[str] = None
    values: List[EvidenceReference]
    covered_by_data_checks: bool = False     # already reported by the AI-8.1 consistency checks


class AtomKind(str, Enum):
    DATE = "date"
    TIME = "time"
    NUMBER = "number"
    IDENTIFIER = "identifier"
    ATTRIBUTE = "attribute"                  # status / risk level / priority ... of a record
    ARITHMETIC = "arithmetic"                # a calculation written in the reply
    CITATION = "citation"                    # a document, a page, or "according to the records"
    ABSENCE = "absence"                      # "there are no open tickets"


REASON_CODE = re.compile(r"[A-Z][A-Z_]{2,40}")


class ClaimStatus(str, Enum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"            # the evidence says something else
    MISATTRIBUTED = "misattributed"          # the value exists, but belongs to another record/field/document
    CONFLICTING = "conflicting"              # the evidence itself disagrees
    AMBIGUOUS = "ambiguous"                  # AI-10.1: written so it can mean two things (01/12/2026); AI-10.3: also
                                             # a claim whose subject could be several devices that disagree
    UNVERIFIABLE = "unverifiable"            # AI-10.3: what the claim is about cannot be established safely (its
                                             # device's records were not returned, a filter cannot be checked...)
    UNSUPPORTED = "unsupported"              # no evidence for it
    FABRICATED_SOURCE = "fabricated_source"  # cites a document/page/lookup that was not retrieved
    USER_PROVIDED = "user_provided"          # only the conversation says so - not a verified record
    GENERAL_KNOWLEDGE = "general_knowledge"  # general statement, not presented as hospital data


# Worst first: a sentence takes the most severe status of its checks.
SEVERITY = [ClaimStatus.CONTRADICTED, ClaimStatus.FABRICATED_SOURCE, ClaimStatus.MISATTRIBUTED,
            ClaimStatus.CONFLICTING, ClaimStatus.AMBIGUOUS, ClaimStatus.UNVERIFIABLE, ClaimStatus.UNSUPPORTED,
            ClaimStatus.USER_PROVIDED,
            ClaimStatus.GENERAL_KNOWLEDGE, ClaimStatus.SUPPORTED]


class ClaimClass(str, Enum):
    RECORD = "record"                        # presented as IMedora / hospital data
    DOCUMENT = "document"                    # presented as what a document says
    GENERAL = "general"                      # general guidance, not tied to hospital records


class ClaimCheck(BaseModel):
    atom: AtomKind
    text: str                                # the words in the reply
    value: Any = None                        # normalised value (date iso, float, lower-cased code...)
    unit: Optional[str] = None
    status: ClaimStatus
    reason: Optional[str] = None             # machine code, e.g. NUMBER_MISMATCH, PAGE_NOT_RETRIEVED
    match: Optional[str] = None              # reliability of a SUPPORTED match: exact|rounded|converted|derived
    explanation: Optional[str] = None        # plain language, safe to show (no document text, no secrets)
    refs: List[EvidenceReference] = Field(default_factory=list)
    flagged: bool = False                    # shown to the user in the grounding note
    # AI-10.1 whole-reply checks (D7)
    conflict_values: List[str] = Field(default_factory=list)  # every value of a conflict this check is part of
    subject: Optional[str] = None            # the record(s) the sentence is about, when known
    field_kind: Optional[str] = None         # what is stated about it ("device status", "warranty expiry date")


class GroundedClaim(BaseModel):
    index: int
    text: str
    claim_class: ClaimClass
    status: ClaimStatus
    checks: List[ClaimCheck] = Field(default_factory=list)


class GroundingResult(BaseModel):
    claims: List[GroundedClaim] = Field(default_factory=list)
    conflicts: List[EvidenceConflict] = Field(default_factory=list)
    evidence_counts: Dict[str, int] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list, description="Malformed or incomplete evidence that was skipped.")
    notes: List[str] = Field(default_factory=list, description="User-facing lines appended to the reply.")
    completed: bool = True                   # False if the check itself failed (a note says so)
    # AI-10.1
    checked: bool = True                     # False: no automatic verdicts were given (e.g. an Arabic reply)
    language: str = "en"                     # "en" | "ar" | "mixed" (Arabic and English in one reply)
    # qvl-1.1: hospital-data lookups of this request (cross-checks excluded), and how many of them returned no record
    record_lookups: int = 0
    empty_record_lookups: int = 0
    retrieved_documents: List[EvidenceReference] = Field(
        default_factory=list, description="Every document passage retrieved for the request, cited or not.")

    # the reply answers from documents, but none of its values or statements was compared with a passage (only a source was named)
    document_answer_unchecked: bool = False

    def checks(self, status: Optional[ClaimStatus] = None) -> List[ClaimCheck]:
        return [c for claim in self.claims for c in claim.checks if status is None or c.status == status]

    @property
    def flagged(self) -> List[ClaimCheck]:
        return [c for c in self.checks() if c.flagged]

    @property
    def absence_established(self) -> bool:
        """A "there are none" statement was proved by a lookup that covers exactly what it says, or the reply says that
        the one record looked up by its id was not found."""
        return any(c.status == ClaimStatus.SUPPORTED and (
            (c.atom == AtomKind.ABSENCE and c.match == "exact")
            or (c.atom == AtomKind.IDENTIFIER and c.match == "not_found")) for c in self.checks())

    def reason_codes(self) -> Dict[str, int]:
        """Why claims were not supported: how often each fixed reason code occurs. Safe to log - anything that does not look
        like a code is counted as OTHER, so no text of the reply or the evidence can get in."""
        out: Dict[str, int] = {}
        for c in self.checks():
            if c.status != ClaimStatus.SUPPORTED and c.reason:
                code = c.reason if REASON_CODE.fullmatch(c.reason) else "OTHER"
                out[code] = out.get(code, 0) + 1
        return dict(sorted(out.items()))

    def summary(self) -> Dict[str, int]:
        """Counts only - safe to log (no reply text, no evidence values)."""
        out: Dict[str, int] = {}
        for c in self.checks():
            # AI-10.4: a verified id is subject identification, not a supported claim
            key = "subject_identified" if c.atom == AtomKind.IDENTIFIER and c.status == ClaimStatus.SUPPORTED \
                else c.status.value
            out[key] = out.get(key, 0) + 1
        out["flagged"] = len(self.flagged)
        out["conflicts"] = len(self.conflicts)
        return out
