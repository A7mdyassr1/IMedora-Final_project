"""
QVL v1 rule catalogue: stable, machine-readable rule ids and the outcome each one forces.

The outcome of a reply is the WORST outcome of the rules that applied (BLOCK > REVIEW_REQUIRED > PASS). Rule ids are
stable: a rule is never renumbered or reused for another meaning; a change of meaning gets a new id and a new
POLICY_VERSION. Rules map existing checks - the AI-10 grounding statuses (ai/grounding/), the AI-8.1 consistency issues
(ai/agents/chatbot/consistency.py) and the AI-9 trusted scope - to outcomes; they do not re-implement those checks.

Families:
  QVL-SCP  evidence scope and provenance (AI-9 trusted context)            -> BLOCK (authorization / leakage risk)
  QVL-GRD  claim-by-claim grounding of the model's reply (AI-10)           -> BLOCK / REVIEW_REQUIRED / PASS
  QVL-DAT  the data behind the reply (AI-8.1 consistency issues)        -> REVIEW_REQUIRED
  QVL-OUT  the reply as produced (AI-12 Phase 2)                           -> REVIEW_REQUIRED
  QVL-SYS  fixed system messages, gate failures, missing verification    -> PASS / REVIEW_REQUIRED
"""
from dataclasses import dataclass
from typing import Dict, Iterable, Optional

from ai.models.verification import VerificationOutcome

POLICY_VERSION = "qvl-1.1"

PASS, REVIEW, BLOCK = VerificationOutcome.PASS, VerificationOutcome.REVIEW_REQUIRED, VerificationOutcome.BLOCK
_RANK = {PASS: 0, REVIEW: 1, BLOCK: 2}


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    outcome: VerificationOutcome
    description: str


_CATALOGUE = (
    # ---- scope and provenance: authorization or data-leakage risk -> BLOCK ----
    Rule("QVL-SCP-001", "EVIDENCE_OUTSIDE_ORGANIZATION", BLOCK,
         "A hospital-data record or lookup belongs to an organization other than the signed context's."),
    Rule("QVL-SCP-002", "EVIDENCE_OUTSIDE_HOSPITAL_SCOPE", BLOCK,
         "A hospital-data record or lookup names a hospital outside the hospitals the call was authorized for."),
    Rule("QVL-SCP-003", "SCOPE_PROVENANCE_MISSING", BLOCK,
         "A hospital-data record has no (or a malformed) hospital/organization, or its lookup carries no valid "
         "trusted scope: its tenant cannot be established, so it is not shown."),
    Rule("QVL-SCP-004", "UNCLASSIFIED_EVIDENCE_SOURCE", BLOCK,
         "Data came from a tool that is neither a known hospital-data tool nor general reference material."),
    Rule("QVL-SCP-005", "SCOPE_CHECK_FAILED", BLOCK,
         "The scope check could not run (no verified context, or an internal error): fail closed."),
    # ---- grounding of the model's reply (AI-10) ----
    Rule("QVL-GRD-000", "NO_CHECKABLE_CLAIMS", PASS,
         "Informational: the reply states nothing the deterministic checks can evaluate (no date, number, id, "
         "status, citation, calculation or 'there are none' statement)."),
    Rule("QVL-GRD-001", "RECORD_OR_DOCUMENT_CLAIM_CONTRADICTED", BLOCK,
         "A fact presented as hospital data or as document content contradicts the evidence (or the reply "
         "contradicts itself about a record)."),
    Rule("QVL-GRD-002", "SOURCE_FABRICATED", BLOCK,
         "The reply cites a document, page or lookup that was not retrieved for this request."),
    Rule("QVL-GRD-003", "CLAIM_MISATTRIBUTED", REVIEW,
         "A value exists in the evidence but belongs to another record, field or document."),
    Rule("QVL-GRD-004", "CLAIM_CONFLICTING", REVIEW,
         "The evidence itself disagrees about a stated value, and the reply does not report the conflict."),
    Rule("QVL-GRD-005", "CLAIM_AMBIGUOUS", REVIEW,
         "A stated value or its subject can be read in more than one way."),
    Rule("QVL-GRD-006", "CLAIM_UNVERIFIABLE", REVIEW,
         "What a claim is about cannot be established safely from the evidence."),
    Rule("QVL-GRD-007", "CLAIM_UNSUPPORTED", REVIEW,
         "A fact presented as hospital data or document content has no evidence behind it."),
    Rule("QVL-GRD-008", "CLAIM_FROM_CONVERSATION_ONLY", REVIEW,
         "A fact presented as a record comes only from the conversation, not from IMedora data."),
    Rule("QVL-GRD-009", "GENERAL_CLAIM_CONTRADICTED", REVIEW,
         "A general (non-record) statement contradicts the evidence or cites something not retrieved."),
    Rule("QVL-GRD-010", "REPLY_NOT_CHECKED_LANGUAGE", REVIEW,
         "The reply is Arabic or mixed Arabic/English; the deterministic checks support English only, so it is "
         "not verified."),
    Rule("QVL-GRD-011", "GROUNDING_INCOMPLETE", REVIEW,
         "The claim-by-claim check did not complete."),
    Rule("QVL-GRD-012", "EVIDENCE_PARTLY_UNREADABLE", REVIEW,
         "Part of the evidence could not be read by the check (malformed or incomplete results were skipped)."),
    Rule("QVL-GRD-013", "GROUNDING_RESULT_MISSING", REVIEW,
         "A model reply has no grounding result."),
    # qvl-1.1 (2026-12-25): an empty or unchecked hospital-data lookup is never a clean result
    Rule("QVL-GRD-014", "EMPTY_LOOKUP_PROVES_NOTHING", REVIEW,
         "Every hospital-data lookup returned no record, and the reply makes no 'there are none' statement that one "
         "of them proves (a filtered, name-based or incomplete lookup does not show that no records exist)."),
    Rule("QVL-GRD-015", "RECORD_ANSWER_NOT_CHECKED", REVIEW,
         "Hospital data was looked up, but the reply states nothing the deterministic checks could evaluate."),
    # ---- the data behind the reply (AI-8.1) ----
    Rule("QVL-DAT-001", "RECORDS_CONFLICT", REVIEW,
         "Records returned for this request disagree with each other (a data conflict)."),
    # ---- the reply as produced (AI-12 Phase 2) ----
    Rule("QVL-OUT-001", "REPLY_INCOMPLETE", REVIEW,
         "The model's reply was cut off at its output limit; only the part shown was checked."),
    # ---- system ----
    Rule("QVL-SYS-001", "FIXED_SYSTEM_MESSAGE", PASS,
         "The reply is a fixed message written in code (no model text); there is nothing to check (checked=false)."),
    Rule("QVL-SYS-002", "GATE_ERROR", REVIEW,
         "The verification gate failed internally (fail closed: never PASS)."),
    Rule("QVL-SYS-003", "VERIFICATION_MISSING", REVIEW,
         "Applied by the backend: the AI reply carries no (or an unreadable) verification result, e.g. an older AI "
         "service. It is never treated as PASS."),
)

RULES: Dict[str, Rule] = {r.rule_id: r for r in _CATALOGUE}
assert len(RULES) == len(_CATALOGUE), "duplicate QVL rule id"


def rule(rule_id: str) -> Rule:
    return RULES[rule_id]


def worst(outcomes: Iterable[VerificationOutcome]) -> VerificationOutcome:
    """The most severe outcome; PASS when there is none."""
    result = PASS
    for o in outcomes:
        if _RANK[o] > _RANK[result]:
            result = o
    return result


def reason_of(rule_ids: Iterable[str]) -> Optional[str]:
    """The name of the first rule (by id) that forces the outcome, or None when no rule applied."""
    ids = sorted(rule_ids)
    outcome = outcome_of(ids)
    return next((RULES[r].name if r in RULES else "UNKNOWN_RULE" for r in ids
                 if (RULES[r].outcome if r in RULES else REVIEW) == outcome), None)


def outcome_of(rule_ids: Iterable[str]) -> VerificationOutcome:
    """Worst rule wins. An unknown rule id can only come from a programming error: it fails closed (REVIEW)."""
    return worst(RULES[r].outcome if r in RULES else REVIEW for r in rule_ids)
