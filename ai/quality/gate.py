"""
QVL v1 verification gate: one deterministic decision per chatbot reply, from results that already exist.

Inputs are this request's own results - the AI-10 grounding result of the model's reply, the AI-8.1 issues, the raw
tool results with their AI-9 call scope and the verified context. The gate calls nothing (no model, no backend, no
tool), so no model-generated content can upgrade an outcome: the model's text is only ever the thing being judged.

    outcome = worst rule that applied (ai/quality/rules.py):
      BLOCK            the generated reply is withheld and replaced by BLOCKED_MESSAGE (fixed, written here);
                       its sources and issues are dropped too (they may describe the withheld data)
      REVIEW_REQUIRED  the reply is kept and REVIEW_NOTICE is appended: it is never shown as verified
      PASS             the reply is unchanged

Fail closed: an exception inside the gate is QVL-SYS-002 (REVIEW_REQUIRED - never PASS); the scope check runs first
and on its own, and its failure is a BLOCK (QVL-SCP-005). Logging: one line per reply with the outcome, rule ids and
counts - never the question, the reply, evidence values, record ids or personal data.
"""
import logging
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence, Set, Tuple

from ai.grounding.models import ClaimClass, ClaimStatus, GroundingResult
from ai.models.agent import ToolErrorCode, ToolResult
from ai.models.verification import VerificationOutcome, VerificationSummary
from ai.quality.rules import POLICY_VERSION, outcome_of
from ai.quality.scope import check_scope

logger = logging.getLogger("imedora.ai.quality")

BLOCKED_MESSAGE = (
    "This answer was withheld: the automatic verification could not confirm that it is safe to show (it did not "
    "match IMedora's records or sources). Please check the records in IMedora directly or ask the question in a "
    "different way.")
BLOCKED_MESSAGE_AR = (
    "تم حجب هذه الإجابة: لم يتمكن التحقق التلقائي من تأكيد أنها آمنة للعرض "
    "(لم تتطابق مع سجلات IMedora أو مصادرها). يُرجى مراجعة السجلات في IMedora مباشرةً أو طرح السؤال بصيغة أخرى.")
REVIEW_NOTICE = (
    "Verification (added automatically): REVIEW REQUIRED - this answer has not been verified: it could not be fully "
    "checked against IMedora's records and sources. Confirm the details in IMedora before acting on them.")
REVIEW_NOTICE_AR = (
    "تحقق (أُضيف تلقائياً): هذه الإجابة غير مُتحقَّق منها - تعذّر التحقق منها بالكامل مقابل سجلات IMedora "
    "ومصادرها. يُرجى تأكيد التفاصيل في IMedora قبل الاعتماد عليها.")

# Grounding statuses -> rule ids. CONTRADICTED and FABRICATED_SOURCE count whether or not the grounder flagged them
# for its note (stricter only); every other status counts only when the grounder flagged it as wrong or unconfirmed
# for the user (ai/grounding/verification.py `_flag`: e.g. a general statement with no lookup is not flagged).
_REVIEW_STATUS = {
    ClaimStatus.MISATTRIBUTED: "QVL-GRD-003",
    ClaimStatus.CONFLICTING: "QVL-GRD-004",
    ClaimStatus.AMBIGUOUS: "QVL-GRD-005",
    ClaimStatus.UNVERIFIABLE: "QVL-GRD-006",
    ClaimStatus.UNSUPPORTED: "QVL-GRD-007",
    ClaimStatus.USER_PROVIDED: "QVL-GRD-008",
}
_RECORD_CLASSES = (ClaimClass.RECORD, ClaimClass.DOCUMENT)


@dataclass(frozen=True)
class GateDecision:
    summary: VerificationSummary
    message: str           # what the user is shown
    withheld: bool         # True on BLOCK: the generated reply was replaced


def verify_reply(
    message: str, *, grounding: Optional[GroundingResult], issues: Sequence[Any], results: Sequence[ToolResult],
    trusted: Any, incomplete: bool = False, system_message: bool = False, arabic: bool = False,
    incomplete_warning: Optional[str] = None,
) -> GateDecision:
    """Decide one reply. `system_message`: the reply is a fixed text written in code (no model output) - it is PASS
    with checked=False unless the scope check fails. `incomplete_warning`: the grounding warning the caller adds for a
    cut-off reply (covered by QVL-OUT-001, so not counted again as unreadable evidence). Never raises."""
    correlation_id = getattr(trusted, "correlation_id", None)
    rule_ids: Set[str] = set()
    checked, evaluated = False, 0
    scope = check_scope(results, trusted, correlation_id=correlation_id)  # never raises; failure is a BLOCK
    rule_ids |= scope.rule_ids
    try:
        if system_message:
            rule_ids.add("QVL-SYS-001")
        else:
            found, checked, evaluated = grounding_rules(grounding, incomplete_warning)
            rule_ids |= found
            rule_ids |= issue_rules(issues)
            if incomplete:
                rule_ids.add("QVL-OUT-001")
    except Exception as exc:  # noqa: BLE001 - fail closed; never PASS on a gate failure
        logger.error("qvl gate error=%s correlation_id=%s", type(exc).__name__, correlation_id)
        rule_ids.add("QVL-SYS-002")
        checked = False
    outcome = outcome_of(rule_ids)
    summary = VerificationSummary(outcome=outcome, checked=checked, rule_ids=sorted(rule_ids),
                                  checks_evaluated=evaluated, policy_version=POLICY_VERSION)
    logger.info("qvl outcome=%s checked=%s rules=%s checks=%d system_message=%s hospital_results=%d "
                "reference_results=%d records=%d policy=%s correlation_id=%s",
                outcome.value, checked, ",".join(summary.rule_ids) or "-", evaluated, system_message,
                scope.hospital_results, scope.reference_results, scope.records_checked, POLICY_VERSION,
                correlation_id)
    return GateDecision(summary=summary, message=present(message, outcome, arabic),
                        withheld=outcome == VerificationOutcome.BLOCK)


def grounding_rules(grounding: Optional[GroundingResult],
                    incomplete_warning: Optional[str] = None) -> Tuple[Set[str], bool, int]:
    """(rule ids, checked, checks evaluated) for a model reply, from its AI-10 grounding result."""
    if grounding is None:
        return {"QVL-GRD-013"}, False, 0
    rules: Set[str] = set()
    evaluated = sum(len(c.checks) for c in grounding.claims)
    if not grounding.completed:
        return {"QVL-GRD-011"}, False, evaluated
    if not grounding.checked:  # Arabic or mixed: the deterministic checks are English-only (decision 2)
        return {"QVL-GRD-010"}, False, evaluated
    if any(w != incomplete_warning for w in grounding.warnings):
        rules.add("QVL-GRD-012")
    for claim in grounding.claims:
        for check in claim.checks:
            rule = _check_rule(check, claim.claim_class)
            if rule:
                rules.add(rule)
    if grounding.record_lookups and grounding.empty_record_lookups == grounding.record_lookups \
            and not grounding.absence_established:
        rules.add("QVL-GRD-014")
    if evaluated == 0:
        rules.add("QVL-GRD-015" if grounding.record_lookups else "QVL-GRD-000")
    return rules, True, evaluated


def _check_rule(check: Any, claim_class: ClaimClass) -> Optional[str]:
    status = check.status
    if status == ClaimStatus.CONTRADICTED:
        if check.reason == "REPLY_SELF_CONTRADICTION" or claim_class in _RECORD_CLASSES:
            return "QVL-GRD-001"
        return "QVL-GRD-009"
    if status == ClaimStatus.FABRICATED_SOURCE:
        return "QVL-GRD-002" if claim_class in _RECORD_CLASSES else "QVL-GRD-009"
    if check.flagged:
        return _REVIEW_STATUS.get(status)
    return None


def issue_rules(issues: Iterable[Any]) -> Set[str]:
    return {"QVL-DAT-001"} if any(getattr(i, "code", None) == ToolErrorCode.DATA_CONFLICT for i in issues) else set()


def present(message: str, outcome: VerificationOutcome, arabic: bool = False) -> str:
    if outcome == VerificationOutcome.BLOCK:
        return f"{BLOCKED_MESSAGE_AR}\n{BLOCKED_MESSAGE}" if arabic else BLOCKED_MESSAGE
    if outcome == VerificationOutcome.REVIEW_REQUIRED:
        notice = f"{REVIEW_NOTICE_AR}\n{REVIEW_NOTICE}" if arabic else REVIEW_NOTICE
        return f"{message}\n\n{notice}"
    return message
