"""
Arabic Proofreading Agent output (architecture decision ARCH-1, P18 governance record v2).

Every finding is a PROPOSAL for the qualified human Arabic proofreader. The models make that structural:
`status` can only be "proposed", `requires_human_review` can only be True, and a report can never be
`approved`. Nothing the agent produces can count as the human proofreading sign-off (D3b).
"""
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

MAX_WORDING_CHARS = 600
MAX_EXPLANATION_CHARS = 800

HUMAN_REVIEW_NOTICE = (
    "Proposals only. Every finding must be reviewed by the qualified native-Arabic human proofreader, who records "
    "the decision with the coordinator. The agent approves nothing, edits nothing and is not the proofreading "
    "sign-off."
)


class FindingCategory(str, Enum):
    TRANSLATION_FIDELITY = "translation_fidelity"   # a requirement added, softened, lost or changed
    TERMINOLOGY = "terminology"                     # role / concept terms not rendered consistently
    CLARITY = "clarity"                             # unclear or ambiguous Arabic wording
    LANGUAGE_QUALITY = "language_quality"           # grammar, register, punctuation, gender-inclusive wording
    RTL_FORMATTING = "rtl_formatting"               # direction marks, mixed-script and markdown formatting


class Confidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FindingOrigin(str, Enum):
    AUTOMATED_CHECK = "automated_check"   # deterministic code in ai/agents/proofreading/checks.py
    MODEL_PROPOSAL = "model_proposal"     # proposed by the language model, then validated in code


class ProofreadingFinding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    issue_id: str = Field(pattern=r"^[A-Z]{3,5}-A(10|[1-9])-\d{2}$")
    section: str = Field(pattern=r"^A(10|[1-9])$", description="Arabic section; its English counterpart has the same number.")
    location: str = Field(max_length=120, description="Human-readable location, e.g. 'A7 (line 162)'.")
    line: Optional[int] = Field(default=None, ge=1, description="1-based line in the instructions document.")
    category: FindingCategory
    origin: FindingOrigin
    current_wording: Optional[str] = Field(default=None, max_length=MAX_WORDING_CHARS)
    suggested_wording: Optional[str] = Field(default=None, max_length=MAX_WORDING_CHARS)
    explanation: str = Field(min_length=1, max_length=MAX_EXPLANATION_CHARS)
    confidence: Confidence
    status: Literal["proposed"] = "proposed"
    requires_human_review: Literal[True] = True


ModelReviewStatus = Literal[
    "completed",               # the model answered and its proposals were validated
    "malformed",               # the model's answer was not valid JSON for the schema (after one retry)
    "failed",                  # the model call failed (connection, timeout, provider error)
    "skipped_after_failure",   # an earlier section's call failed: no further calls in this run (bounded)
    "skipped_time_budget",     # the run's time budget was used up before this section
    "skipped_mock_provider",   # no real model is configured: an empty answer would look like "no issues"
    "skipped_remote_provider", # the model is not local and remote use is not allowed (ARCH-1c is open)
]


class SectionReview(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    section: str
    english_line: int
    arabic_line: int
    model_review: ModelReviewStatus
    proposals_received: int = 0
    proposals_accepted: int = 0
    proposals_discarded: int = 0


class ProofreadingReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    agent: Literal["arabic_proofreader"] = "arabic_proofreader"
    document: str = Field(description="Repository-relative path of the reviewed document (read only).")
    document_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sections_checked: List[str]
    findings: List[ProofreadingFinding] = Field(default_factory=list)
    sections: List[SectionReview] = Field(default_factory=list)
    discarded_proposals: Dict[str, int] = Field(
        default_factory=dict, description="Why model proposals were refused, by reason (never their text).")
    status: Literal["proposed_for_human_review"] = "proposed_for_human_review"
    approved: Literal[False] = False
    human_signoff_required: Literal[True] = True
    notice: str = HUMAN_REVIEW_NOTICE
