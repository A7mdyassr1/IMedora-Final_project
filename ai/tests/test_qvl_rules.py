"""
QVL v1: the rule catalogue and the outcome policy (worst rule wins).

Run with:
    python -m pytest ai/tests/test_qvl_rules.py -v
"""
import re
from pathlib import Path

import pytest

from ai.models.verification import VerificationOutcome as O
from ai.quality.rules import POLICY_VERSION, RULES, outcome_of, reason_of, worst

QUALITY = Path(__file__).resolve().parents[1] / "quality"


def test_rule_ids_are_stable_machine_readable_and_unique():
    assert POLICY_VERSION == "qvl-1.1"
    for rule_id, rule in RULES.items():
        assert re.fullmatch(r"QVL-(SCP|GRD|DAT|OUT|SYS)-\d{3}", rule_id), rule_id
        assert rule.rule_id == rule_id and re.fullmatch(r"[A-Z_]+", rule.name) and rule.description
    assert len({r.name for r in RULES.values()}) == len(RULES)


def test_every_rule_id_used_in_code_is_in_the_catalogue():
    used = set()
    for path in QUALITY.glob("*.py"):
        if path.name != "rules.py":
            used |= set(re.findall(r"QVL-[A-Z]{3}-\d{3}", path.read_text(encoding="utf-8")))
    assert used and used <= set(RULES), used - set(RULES)


@pytest.mark.parametrize("rule_id, outcome", [
    ("QVL-SCP-001", O.BLOCK), ("QVL-SCP-002", O.BLOCK), ("QVL-SCP-003", O.BLOCK), ("QVL-SCP-004", O.BLOCK),
    ("QVL-SCP-005", O.BLOCK),                                       # scope / provenance / security: always BLOCK
    ("QVL-GRD-001", O.BLOCK), ("QVL-GRD-002", O.BLOCK),             # contradicted or fabricated record/document claim
    ("QVL-GRD-003", O.REVIEW_REQUIRED),                             # misattributed: review, not block (decision 1)
    ("QVL-GRD-010", O.REVIEW_REQUIRED),                             # Arabic / mixed: never PASS (decision 2)
    ("QVL-GRD-011", O.REVIEW_REQUIRED), ("QVL-GRD-013", O.REVIEW_REQUIRED),  # incomplete grounding: fail closed
    ("QVL-DAT-001", O.REVIEW_REQUIRED), ("QVL-OUT-001", O.REVIEW_REQUIRED),
    ("QVL-SYS-001", O.PASS), ("QVL-GRD-000", O.PASS),               # informational
    ("QVL-SYS-002", O.REVIEW_REQUIRED), ("QVL-SYS-003", O.REVIEW_REQUIRED),  # gate error / missing: never PASS
])
def test_approved_policy(rule_id, outcome):
    assert RULES[rule_id].outcome == outcome


def test_only_informational_rules_pass():
    assert {r for r, rule in RULES.items() if rule.outcome == O.PASS} == {"QVL-GRD-000", "QVL-SYS-001"}


def test_worst_rule_wins_and_order_does_not_matter():
    assert outcome_of([]) == O.PASS
    assert outcome_of(["QVL-GRD-000"]) == O.PASS
    assert outcome_of(["QVL-SYS-001", "QVL-GRD-003"]) == O.REVIEW_REQUIRED
    assert outcome_of(["QVL-GRD-003", "QVL-GRD-001", "QVL-GRD-000"]) == O.BLOCK
    assert outcome_of(["QVL-GRD-001", "QVL-GRD-003"]) == outcome_of(["QVL-GRD-003", "QVL-GRD-001"])
    assert worst([O.PASS, O.BLOCK, O.REVIEW_REQUIRED]) == O.BLOCK


# The approved QVL v1 catalogue (owner decisions, 2026-12-08; qvl-1.1 adds QVL-GRD-014/015, approved 2026-12-25). Changing ANY entry - removing, renaming, adding or
# changing an outcome - must fail here: it is a policy change that needs an explicit decision and a new
# POLICY_VERSION, and this snapshot is then updated together with the version.
APPROVED_POLICY_VERSION = "qvl-1.1"
APPROVED_CATALOGUE = {
    "QVL-SCP-001": ("EVIDENCE_OUTSIDE_ORGANIZATION", O.BLOCK),
    "QVL-SCP-002": ("EVIDENCE_OUTSIDE_HOSPITAL_SCOPE", O.BLOCK),
    "QVL-SCP-003": ("SCOPE_PROVENANCE_MISSING", O.BLOCK),
    "QVL-SCP-004": ("UNCLASSIFIED_EVIDENCE_SOURCE", O.BLOCK),
    "QVL-SCP-005": ("SCOPE_CHECK_FAILED", O.BLOCK),
    "QVL-GRD-000": ("NO_CHECKABLE_CLAIMS", O.PASS),
    "QVL-GRD-001": ("RECORD_OR_DOCUMENT_CLAIM_CONTRADICTED", O.BLOCK),
    "QVL-GRD-002": ("SOURCE_FABRICATED", O.BLOCK),
    "QVL-GRD-003": ("CLAIM_MISATTRIBUTED", O.REVIEW_REQUIRED),
    "QVL-GRD-004": ("CLAIM_CONFLICTING", O.REVIEW_REQUIRED),
    "QVL-GRD-005": ("CLAIM_AMBIGUOUS", O.REVIEW_REQUIRED),
    "QVL-GRD-006": ("CLAIM_UNVERIFIABLE", O.REVIEW_REQUIRED),
    "QVL-GRD-007": ("CLAIM_UNSUPPORTED", O.REVIEW_REQUIRED),
    "QVL-GRD-008": ("CLAIM_FROM_CONVERSATION_ONLY", O.REVIEW_REQUIRED),
    "QVL-GRD-009": ("GENERAL_CLAIM_CONTRADICTED", O.REVIEW_REQUIRED),
    "QVL-GRD-010": ("REPLY_NOT_CHECKED_LANGUAGE", O.REVIEW_REQUIRED),
    "QVL-GRD-011": ("GROUNDING_INCOMPLETE", O.REVIEW_REQUIRED),
    "QVL-GRD-012": ("EVIDENCE_PARTLY_UNREADABLE", O.REVIEW_REQUIRED),
    "QVL-GRD-013": ("GROUNDING_RESULT_MISSING", O.REVIEW_REQUIRED),
    "QVL-GRD-014": ("EMPTY_LOOKUP_PROVES_NOTHING", O.REVIEW_REQUIRED),
    "QVL-GRD-015": ("RECORD_ANSWER_NOT_CHECKED", O.REVIEW_REQUIRED),
    "QVL-DAT-001": ("RECORDS_CONFLICT", O.REVIEW_REQUIRED),
    "QVL-OUT-001": ("REPLY_INCOMPLETE", O.REVIEW_REQUIRED),
    "QVL-SYS-001": ("FIXED_SYSTEM_MESSAGE", O.PASS),
    "QVL-SYS-002": ("GATE_ERROR", O.REVIEW_REQUIRED),
    "QVL-SYS-003": ("VERIFICATION_MISSING", O.REVIEW_REQUIRED),
}


def test_the_complete_catalogue_is_pinned_to_its_policy_version():
    assert POLICY_VERSION == APPROVED_POLICY_VERSION, "a policy-version change needs an explicit decision"
    actual = {rule_id: (rule.name, rule.outcome) for rule_id, rule in RULES.items()}
    assert set(actual) == set(APPROVED_CATALOGUE), (
        f"rule ids added {sorted(set(actual) - set(APPROVED_CATALOGUE))} / removed "
        f"{sorted(set(APPROVED_CATALOGUE) - set(actual))}: needs a policy decision and a new POLICY_VERSION")
    changed = {r: (APPROVED_CATALOGUE[r], actual[r]) for r in actual if actual[r] != APPROVED_CATALOGUE[r]}
    assert not changed, f"rule renamed or outcome changed (approved, actual): {changed}"
    assert len(RULES) == 26


def test_every_rule_that_is_not_a_clean_pass_has_a_reason_code():
    # The apps show their notice from the outcome, and the reason code behind "Details"
    for rule_id in RULES:
        code = reason_of([rule_id])
        assert code is None or code == code.upper(), rule_id
        if outcome_of([rule_id]) != O.PASS:
            assert code, rule_id
    assert reason_of(["QVL-XXX-999"])                                   # an unknown rule is never a silent pass
    assert reason_of(["QVL-GRD-000"]) == "NO_CHECKABLE_CLAIMS"           # the apps do not call this one verified


def test_an_unknown_rule_id_fails_closed():
    assert outcome_of(["QVL-XXX-999"]) == O.REVIEW_REQUIRED
    assert outcome_of(["QVL-XXX-999", "QVL-SCP-001"]) == O.BLOCK
