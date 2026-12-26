"""Stage 8.4 / 8.4.1: the approved reviewer-independence policy is enforced at IMPORT, per topic.

Within one topic a person holds at most ONE of: validator, approver, gold reviewer - in any language and whatever
the decision (an approver who decided revise / reject is still an approver; a validator who rejected the draft is
still a validator). The coordinator (anyone who changed a topic's status) never reviews. Roles may overlap across
different topics. Every refusal leaves the parent untouched and writes nothing. The same rule is re-derived by gate
G2 from the stored history (test_g2_independence.py). Aliases are TST-xx test fixtures in temporary directories."""
import json

import pytest

from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.review_workflow import ReviewWorkflowError, apply_status_change
from ai.evaluation.xling.tests.test_review_workflow import (  # noqa: F401  (v1 is a fixture)
    IMPORTED, approve_row, as_loaded, do_import, export, fill, gold_row, v1, validate_row,
)

P01_PAGE = ("P01", "manuals-anesthesia-machine-anesthesia", 104)
P02_PAGE = ("P02", "manuals-anesthesia-machine-anesthesia", 13)
NOTE = "Checked the wording against the English need; terminology and phrasing need another look."


def conflict(alias, roles, topic="P01"):
    return f"{topic}: independence: {alias} holds more than one reviewer role in this topic \\({roles}\\)"


def _refused(parent, corpus, packet, match):
    before = json.dumps(parent.dataset.model_dump(mode="json"), sort_keys=True)
    with pytest.raises(ReviewWorkflowError, match=match):
        do_import(parent, corpus, packet, "IMP-X")
    assert json.dumps(parent.dataset.model_dump(mode="json"), sort_keys=True) == before   # parent untouched


def _imported(parent, corpus, packet, tmp_path, name):
    return as_loaded(do_import(parent, corpus, packet, f"IMP-{name}"), corpus, tmp_path, name)


def _validated(v1, corpus, tmp_path, mix=True):
    """P01 validated by different people (EN by a non-native speaker); MIX optionally left as a draft."""
    packet = export(v1, tmp_path, name="val")
    validate_row(packet, "P01-EN", "TST-01", native="no")
    validate_row(packet, "P01-AR", "TST-02")
    if mix:
        validate_row(packet, "P01-MIX", "TST-03")
    return _imported(v1, corpus, packet, tmp_path, "val-out")


def _decide(packet, query, slot, alias, decision):
    approve_row(packet, query, slot, alias)
    fill(packet, "query_approval.csv", f"APR-{query}-R{slot}", decision=decision, note=NOTE)


def _status(parent, corpus, tmp_path, topic, status, by, name):
    data = apply_status_change(parent, topic, status, by, IMPORTED)
    folder = tmp_path / name
    folder.mkdir()
    (folder / "dataset.json").write_bytes(data)
    return load_dataset(folder / "dataset.json", corpus)


# --- validator vs approver / gold, in any language -------------------------------------------------------------------
def test_a_validator_cannot_approve_any_query_of_the_same_topic(v1, corpus, tmp_path):
    loaded = _validated(v1, corpus, tmp_path)
    packet = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    approve_row(packet, "P01-AR", 1, "TST-01", native="no")              # EN validator on the AR query
    _refused(loaded, corpus, packet, conflict("TST-01", "validator \\+ approver"))
    packet = export(loaded, tmp_path, "approval", "PKT-B", "apr2")
    approve_row(packet, "P01-MIX", 2, "TST-02")                          # AR validator on the MIX query
    _refused(loaded, corpus, packet, conflict("TST-02", "validator \\+ approver"))


def test_a_validator_cannot_decide_gold_pages_or_negatives_of_the_same_topic(v1, corpus, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-AR", "TST-02")
    gold_row(packet, *P01_PAGE, "TST-02")                                # same packet
    _refused(v1, corpus, packet, conflict("TST-02", "validator \\+ gold reviewer"))
    loaded = _validated(v1, corpus, tmp_path)
    later = export(loaded, tmp_path, packet_id="PKT-02", name="p2")
    gold_row(later, *P01_PAGE, "TST-03")                                 # a later packet
    _refused(loaded, corpus, later, conflict("TST-03", "validator \\+ gold reviewer"))
    neg = export(v1, tmp_path, packet_id="PKT-03", name="p3")
    validate_row(neg, "N01-EN", "TST-07", native="no", evidence="manuals-monitoring-patient-monitoring p109")
    fill(neg, "negative_decisions.csv", "NEG-N01", reviewer_alias="TST-07", decision="confirm",
         rationale="No infusion pump manual exists in the corpus; the pages checked do not answer it.",
         decided_at="2026-12-02T11:00:00Z")
    _refused(v1, corpus, neg, conflict("TST-07", "validator \\+ gold reviewer", "N01"))


# --- approver vs validator / gold, whatever the decision ---------------------------------------------------------------
@pytest.mark.parametrize("decision", ["approve", "revise", "reject"])
def test_an_approver_cannot_later_validate_or_decide_gold_for_the_same_topic(v1, corpus, tmp_path, decision):
    loaded = _validated(v1, corpus, tmp_path, mix=False)                 # P01-MIX is still a draft
    apr = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    _decide(apr, "P01-AR", 1, "TST-05", decision)
    loaded = _imported(loaded, corpus, apr, tmp_path, "v-2")
    validation = export(loaded, tmp_path, packet_id="PKT-03", name="p3")
    validate_row(validation, "P01-MIX", "TST-05", validated_at="2026-12-04T09:00:00Z")
    _refused(loaded, corpus, validation, conflict("TST-05", "validator \\+ approver"))
    gold = export(loaded, tmp_path, packet_id="PKT-04", name="p4")
    gold_row(gold, *P01_PAGE, "TST-05", at="2026-12-04T10:00:00Z")
    _refused(loaded, corpus, gold, conflict("TST-05", "approver \\+ gold reviewer"))


def test_a_gold_reviewer_cannot_later_validate_or_approve_the_same_topic(v1, corpus, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-EN", "TST-01", native="no")
    validate_row(packet, "P01-AR", "TST-02")
    gold_row(packet, *P01_PAGE, "TST-05")
    loaded = _imported(v1, corpus, packet, tmp_path, "v-1")
    later = export(loaded, tmp_path, packet_id="PKT-03", name="p3")
    validate_row(later, "P01-MIX", "TST-05", validated_at="2026-12-04T09:00:00Z")
    _refused(loaded, corpus, later, conflict("TST-05", "validator \\+ gold reviewer"))
    apr = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    _decide(apr, "P01-AR", 1, "TST-05", "reject")
    _refused(loaded, corpus, apr, conflict("TST-05", "approver \\+ gold reviewer"))


def test_a_validator_who_rejected_the_draft_is_still_the_topics_validator(v1, corpus, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-EN", "TST-08", native="no", decision="reject",
                 rationale="Draft wording is ambiguous about which test is meant; rewrite needed.")
    validate_row(packet, "P01-AR", "TST-02")
    loaded = _imported(v1, corpus, packet, tmp_path, "v-1")
    apr = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    approve_row(apr, "P01-AR", 1, "TST-08", native="no")
    _refused(loaded, corpus, apr, conflict("TST-08", "validator \\+ approver"))
    gold = export(loaded, tmp_path, packet_id="PKT-03", name="p3")
    gold_row(gold, *P01_PAGE, "TST-08", at="2026-12-04T10:00:00Z")
    _refused(loaded, corpus, gold, conflict("TST-08", "validator \\+ gold reviewer"))


# --- coordinator --------------------------------------------------------------------------------------------------------
def test_the_coordinator_never_reviews_and_a_reviewer_never_coordinates(v1, corpus, tmp_path):
    loaded = _validated(v1, corpus, tmp_path)
    with pytest.raises(ReviewWorkflowError, match="TST-02 is a validator, approver or gold reviewer of P01; the "
                                                  "coordinator must not review"):
        apply_status_change(loaded, "P02", "in_review", "TST-02", IMPORTED)   # a reviewer of ANY topic
    coordinated = _status(loaded, corpus, tmp_path, "P01", "in_review", "TST-09", "status")
    apr = export(coordinated, tmp_path, "approval", "PKT-A", "apr")
    _decide(apr, "P01-AR", 1, "TST-09", "revise")
    _refused(coordinated, corpus, apr, "P01: independence: TST-09 is a coordinator and also acts as approver")
    other = export(coordinated, tmp_path, packet_id="PKT-03", name="p3")
    gold_row(other, *P02_PAGE, "TST-09")                                 # coordinator of P01 reviewing P02
    _refused(coordinated, corpus, other, "P02: independence: TST-09 is a coordinator and also acts as gold reviewer")


# --- what stays allowed -------------------------------------------------------------------------------------------------
def test_roles_may_overlap_across_different_topics_and_variants_of_one_role(v1, corpus, tmp_path):
    packet = export(v1, tmp_path, name="p1")
    validate_row(packet, "P01-EN", "TST-01", native="no")
    validate_row(packet, "P01-AR", "TST-02")
    validate_row(packet, "P01-MIX", "TST-02")                            # one validator, two variants: allowed
    validate_row(packet, "P02-AR", "TST-03", evidence="manuals-anesthesia-machine-anesthesia p13")
    gold_row(packet, *P02_PAGE, "TST-01")                                # P01 validator is P02's gold reviewer
    gold_row(packet, *P01_PAGE, "TST-03")                                # P02 validator is P01's gold reviewer
    loaded = _imported(v1, corpus, packet, tmp_path, "v-1")
    apr = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    approve_row(apr, "P02-AR", 1, "TST-02")                              # P01 validator approves P02
    approve_row(apr, "P01-AR", 1, "TST-06")
    approve_row(apr, "P01-MIX", 1, "TST-06")                             # one approver, two variants: allowed
    child = _imported(loaded, corpus, apr, tmp_path, "v-2")
    topics = {t.topic_id: t for t in child.dataset.topics}
    assert [r.reviewer_id for r in topics["P01"].review.AR] == ["TST-06"]
    assert [(r.reviewer_id, r.role.value) for r in topics["P02"].review.AR] == [("TST-02", "approver")]
    assert topics["P01"].review.gold_reviewer_ids == ("TST-03",)
    assert topics["P02"].review.gold_reviewer_ids == ("TST-01",)


def test_the_required_approver_count_cannot_be_met_by_a_conflicted_reviewer(v1, corpus, tmp_path):
    loaded = _validated(v1, corpus, tmp_path)
    apr = export(loaded, tmp_path, "approval", "PKT-A", "apr")
    approve_row(apr, "P01-AR", 1, "TST-05")
    approve_row(apr, "P01-AR", 2, "TST-03")                              # MIX validator as the second AR approver
    _refused(loaded, corpus, apr, conflict("TST-03", "validator \\+ approver"))   # whole packet refused
    apr = export(loaded, tmp_path, "approval", "PKT-B", "apr2")
    approve_row(apr, "P01-AR", 1, "TST-05")
    approve_row(apr, "P01-AR", 2, "TST-06")
    child = _imported(loaded, corpus, apr, tmp_path, "ok")
    assert {r.reviewer_id for r in child.dataset.topics[0].review.AR} == {"TST-05", "TST-06"}
