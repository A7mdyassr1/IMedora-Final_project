"""Human review of English planner outputs (Stage 4 closure). Separate from automated validation, always.

Policy (approved): every executed search query a planner produced must be reviewed by TWO independent primary
reviewers with DOCUMENTED English proficiency (a stated level and the evidence for it). Each review records the
reviewer identity, decision and timestamp, and is bound to the exact planner snapshot (by hash), topic, repeat and
search call. The disagreement policy mirrors relevance judging:
  - both primaries approve        -> approved
  - both primaries reject         -> rejected
  - they disagree, or either answers cannot_judge -> a third, distinct ADJUDICATOR decides (approve / reject);
    without one the output stays `needs_adjudication`.
An output that is not `approved` is never final-gate eligible (`english_review_blockers`). Automated flags
(planner.AutomatedValidation) are heuristics and are never read here. This module defines no minimum proficiency
level (pending human decision) and creates no review: reviews are human artifacts.

The Arabic rater requirement for AR/MIX adequacy ratings (layer_b.PlannerHumanRating) is unchanged and separate.
"""
from enum import Enum
from typing import Annotated, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from ai.evaluation.xling.constants import ID_PATTERN, SHA256_PATTERN
from ai.evaluation.xling.planner import CallDisposition, PlannerSnapshot

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReviewDecision(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"
    CANNOT_JUDGE = "cannot_judge"


class ReviewOutcome(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_ADJUDICATION = "needs_adjudication"
    UNREVIEWED = "unreviewed"
    INVALID = "invalid"


class EnglishOutputReview(_Strict):
    schema_version: Literal["imedora.xling.english_review/1"]
    review_id: Identifier
    snapshot_sha256: Sha256
    topic_id: Identifier
    planner_repeat_id: int = Field(ge=1)
    search_call_index: int = Field(ge=0)
    reviewer_id: Identifier
    english_proficiency: str = Field(max_length=100)      # e.g. "native", "CEFR C2" - documented, never assumed
    proficiency_evidence: str = Field(max_length=300)     # e.g. certificate or employment record reference
    role: Literal["primary", "adjudicator"]
    decision: ReviewDecision
    at: AwareDatetime
    note: str = Field(default="", max_length=1000)

    @field_validator("english_proficiency", "proficiency_evidence")
    @classmethod
    def _documented(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("English proficiency and its evidence must be documented")
        return value

    @property
    def target(self) -> Tuple[str, int, int]:
        return (self.topic_id, self.planner_repeat_id, self.search_call_index)


def _latest(reviews: Sequence[EnglishOutputReview]) -> Dict[str, EnglishOutputReview]:
    out: Dict[str, EnglishOutputReview] = {}
    for r in sorted(reviews, key=lambda r: r.at):
        out[r.reviewer_id] = r
    return out


def english_review_outcome(snapshot: PlannerSnapshot, topic_id: str, repeat: int, call_index: int,
                           reviews: Sequence[EnglishOutputReview]) -> Tuple[ReviewOutcome, List[str]]:
    problems: List[str] = []
    record = snapshot.record(topic_id, repeat)
    call = next((c for c in record.search_calls if c.call_index == call_index), None) if record else None
    if call is None or call.disposition is not CallDisposition.VALID:
        return ReviewOutcome.INVALID, [f"{(topic_id, repeat, call_index)}: not an executed search call of the snapshot"]
    mine = [r for r in reviews if r.snapshot_sha256 == snapshot.snapshot_sha256
            and r.target == (topic_id, repeat, call_index)]
    for r in mine:
        if r.at < snapshot.created_at:
            problems.append(f"{r.review_id}: review predates the planner snapshot")
    primaries = _latest([r for r in mine if r.role == "primary"])
    adjudicators = _latest([r for r in mine if r.role == "adjudicator"])
    if set(primaries) & set(adjudicators):
        problems.append("an adjudicator must not be one of the primary reviewers")
    if len(primaries) > 2 or len(adjudicators) > 1:
        problems.append("exactly two primary reviewers and at most one adjudicator per output")
    if problems:
        return ReviewOutcome.INVALID, problems
    if len(primaries) < 2:
        return ReviewOutcome.UNREVIEWED, [f"{len(primaries)} of 2 primary English reviews"]
    a, b = (r.decision for r in primaries.values())
    if a is b and a is not ReviewDecision.CANNOT_JUDGE:
        return (ReviewOutcome.APPROVED if a is ReviewDecision.APPROVE else ReviewOutcome.REJECTED), []
    adjudicator: Optional[EnglishOutputReview] = next(iter(adjudicators.values()), None)
    if adjudicator is None or adjudicator.decision is ReviewDecision.CANNOT_JUDGE:
        return ReviewOutcome.NEEDS_ADJUDICATION, ["primary reviewers disagree or could not judge"]
    return (ReviewOutcome.APPROVED if adjudicator.decision is ReviewDecision.APPROVE else ReviewOutcome.REJECTED), []


def english_review_blockers(snapshot: PlannerSnapshot, reviews: Sequence[EnglishOutputReview],
                            targets: Optional[Sequence[Tuple[str, int, int]]] = None) -> Tuple[str, ...]:
    """A blocker for every executed search query (or every given target) that is not approved."""
    if targets is None:
        targets = [(r.input.topic_id, r.input.planner_repeat_id, c.call_index)
                   for r in snapshot.records for c in r.valid_calls]
    blockers = []
    for target in targets:
        outcome, problems = english_review_outcome(snapshot, *target, reviews)
        if outcome is not ReviewOutcome.APPROVED:
            blockers.append(f"English review of {target} in snapshot {snapshot.snapshot_id}: {outcome.value}"
                            + (f" ({'; '.join(problems)})" if problems else ""))
    return tuple(blockers)
