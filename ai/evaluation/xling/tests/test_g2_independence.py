"""Stage 8.4.1: gate G2 (final eligibility) re-derives reviewer roles from the stored history and refuses any
topic-level conflict - independently of the import-time checks, which an edited dataset never went through.

The baseline is a P01 made fully eligible through the real workflow (validation, gold decision, approvals, status
changes) in a temporary, TEST-ONLY copy of v1 with P01 moved to the final split; aliases are TST-xx fixtures. Each
test then changes the stored history WITHOUT validation (`model_copy`), as an edit outside the workflow would."""
import json
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.eligibility import final_gate_ineligibility, final_gate_topics
from ai.evaluation.xling.review_workflow import apply_status_change
from ai.evaluation.xling.rules import dataset_coordinators, role_conflicts, topic_roles
from ai.evaluation.xling.schemas import GoldPageApproval, ReviewDecision, ReviewRecord, ReviewRole, StatusChange, Topic
from ai.evaluation.xling.tests.test_review_workflow import (  # noqa: F401  (v1 is a fixture)
    approve_row, as_loaded, do_import, export, gold_row, v1, validate_row,
)

T = datetime.fromisoformat
DOC = "manuals-anesthesia-machine-anesthesia"


def _write(folder, data):
    folder.mkdir()
    (folder / "dataset.json").write_bytes(data)
    return folder / "dataset.json"


@pytest.fixture(scope="module")
def eligible(v1, corpus, tmp_path_factory):
    root = tmp_path_factory.mktemp("g2")
    obj = v1.dataset.model_dump(mode="json")
    obj["topics"][0]["split"] = "final"                                    # test-only copy
    base = load_dataset(_write(root / "base", json.dumps(obj, ensure_ascii=False).encode("utf-8")), corpus)
    val = export(base, root, name="val")
    validate_row(val, "P01-EN", "TST-01", native="no")
    validate_row(val, "P01-AR", "TST-02")
    validate_row(val, "P01-MIX", "TST-03")
    gold_row(val, "P01", DOC, 104, "TST-04")
    validate_row(val, "P02-AR", "TST-06", evidence=f"{DOC} p13")          # TST-06 also works on another topic
    validated = as_loaded(do_import(base, corpus, val, "IMP-V"), corpus, root, "validated")
    apr = export(validated, root, "approval", "PKT-A", "apr")
    approve_row(apr, "P01-EN", 1, "TST-05", native="no")
    for query in ("P01-AR", "P01-MIX"):
        approve_row(apr, query, 1, "TST-06")
        approve_row(apr, query, 2, "TST-07")
    approved = as_loaded(do_import(validated, corpus, apr, "IMP-A", T("2026-12-05T08:00:00+00:00")), corpus, root,
                         "approved-reviews")
    for i, status in enumerate(("in_review", "approved")):
        data = apply_status_change(approved, "P01", status, "TST-09", T(f"2026-12-0{6 + i}T08:00:00+00:00"))
        approved = load_dataset(_write(root / status, data), corpus)
    return approved


def _p01(loaded):
    return loaded.dataset.topics[0]


def _gate(topic, coordinators=frozenset()):
    return final_gate_ineligibility(topic, dataset_synthetic=False, coordinators=coordinators)


def _review(topic, **lists):
    return topic.model_copy(update={"review": topic.review.model_copy(update=lists)})


def _record(topic, variant, alias, role, decision="approve", at="2026-12-04T09:00:00+00:00"):
    base = getattr(topic.review, variant)[-1]                               # a well-formed record to vary
    return base.model_copy(update={"reviewer_id": alias, "role": ReviewRole(role), "decision": ReviewDecision(decision),
                                   "at": T(at)})


def test_the_workflow_built_topic_is_eligible_and_roles_come_from_the_stored_history(eligible):
    p01, coordinators = _p01(eligible), dataset_coordinators(eligible.dataset.topics)
    assert coordinators == {"TST-09"} and _gate(p01, coordinators) == []
    roles, problems = topic_roles(p01)
    assert problems == [] and roles == {
        "TST-01": {"validator"}, "TST-02": {"validator"}, "TST-03": {"validator"}, "TST-04": {"gold reviewer"},
        "TST-05": {"approver"}, "TST-06": {"approver"}, "TST-07": {"approver"}}
    p02 = eligible.dataset.topics[1]                                        # TST-06 validated P02-AR: allowed
    assert topic_roles(p02)[0] == {"TST-06": {"validator"}} and role_conflicts(p02, coordinators) == []
    assert [t.topic_id for t in final_gate_topics(eligible.dataset)] == ["P01"]


def test_conflicting_roles_across_languages_of_one_topic_are_ineligible(eligible):
    p01 = _p01(eligible)
    tampered = _review(p01, AR=p01.review.AR + (_record(p01, "AR", "TST-01", "approver"),))   # EN validator on AR
    assert "independence: TST-01 holds more than one reviewer role in this topic (validator + approver)" in \
        _gate(tampered)
    dataset = eligible.dataset.model_copy(update={"topics": (tampered,) + eligible.dataset.topics[1:]})
    assert final_gate_topics(dataset) == ()


def test_gold_review_and_validation_by_one_person_is_ineligible(eligible):
    p01 = _p01(eligible)
    page = p01.gold_page_approvals[0].model_copy(update={"reviewer_id": "TST-02", "at": T("2026-12-04T10:00:00+00:00")})
    tampered = p01.model_copy(update={"gold_page_approvals": p01.gold_page_approvals + (page,),
                                      "review": p01.review.model_copy(update={
                                          "gold_reviewer_ids": p01.review.gold_reviewer_ids + ("TST-02",)})})
    assert "independence: TST-02 holds more than one reviewer role in this topic (validator + gold reviewer)" in \
        _gate(tampered)


@pytest.mark.parametrize("decision", ["revise", "reject"])
def test_an_approver_who_only_revised_or_rejected_is_still_an_approver(eligible, decision):
    p01 = _p01(eligible)
    tampered = _review(p01, EN=p01.review.EN + (_record(p01, "EN", "TST-04", "approver", decision),))
    reasons = _gate(tampered)
    assert "independence: TST-04 holds more than one reviewer role in this topic (approver + gold reviewer)" in reasons
    tampered = _review(p01, EN=p01.review.EN + (_record(p01, "EN", "TST-08", "approver", decision),))
    assert not any("independence" in r for r in _gate(tampered))          # an unconflicted revise only blocks


def test_coordinator_participation_is_ineligible(eligible):
    p01 = _p01(eligible)
    late = StatusChange(status="approved", by="TST-06", at=T("2026-12-08T08:00:00+00:00"))
    tampered = _review(p01, status_history=p01.review.status_history + (late,))
    assert "independence: TST-06 is a coordinator and also acts as approver in this topic" in _gate(tampered)
    assert "independence: TST-07 is a coordinator and also acts as approver in this topic" in \
        _gate(p01, frozenset({"TST-07"}))                                   # coordinator identity from the dataset
    p02 = eligible.dataset.topics[1]
    other = _review(p02, status_history=p02.review.status_history + (
        StatusChange(status="in_review", by="TST-05", at=T("2026-12-08T08:00:00+00:00")),))
    dataset = eligible.dataset.model_copy(update={"topics": (p01, other) + eligible.dataset.topics[2:]})
    assert final_gate_topics(dataset) == ()                                 # P01's approver coordinated P02


@pytest.mark.parametrize("tamper,message", [
    (lambda t: _review(t, AR=(t.review.AR[0].model_copy(update={"role": None}),) + t.review.AR[1:]),
     "records no role (unverifiable history)"),
    (lambda t: _review(t, AR=(t.review.AR[0].model_copy(update={"role": ReviewRole.VALIDATOR}),) + t.review.AR[1:]),
     "is not a validator's rejection of the draft (inconsistent history)"),
    (lambda t: _review(t, AR=(t.review.AR[0].model_copy(update={
        "at": t.queries.AR.validation.at - timedelta(hours=1)}),) + t.review.AR[1:]),
     "is an approval of a text that was not yet validated (inconsistent history)"),
    (lambda t: t.model_copy(update={"gold_page_approvals": t.gold_page_approvals + (
        t.gold_page_approvals[0].model_copy(update={"reviewer_id": "TST-08"}),)}),
     "gold decisions by TST-08 are not recorded as gold reviewers (inconsistent history)"),
], ids=["role-removed", "approval-relabelled-as-validator", "approval-before-validation", "unnamed-gold-decider"])
def test_tampered_or_inconsistent_review_history_is_ineligible(eligible, tamper, message):
    reasons = _gate(tamper(_p01(eligible)))
    assert any(message in r for r in reasons), reasons


def test_an_approved_status_is_not_trusted_on_load(eligible):
    p01 = _p01(eligible)
    tampered = _review(p01, AR=p01.review.AR + (_record(p01, "AR", "TST-01", "approver"),))
    with pytest.raises(ValidationError, match="TST-01 holds more than one reviewer role"):
        Topic.model_validate(tampered.model_dump(mode="json"))              # status 'approved' is refused
    assert Topic.model_validate(p01.model_dump(mode="json")) == p01


def test_existing_requirements_are_unchanged(eligible):
    p01 = _p01(eligible)
    only_one = _review(p01, AR=p01.review.AR[:1])                           # one AR approver left
    assert "AR: 1 qualified native-Arabic biomedical approver(s); 2 required (author excluded)" in _gate(only_one)
    assert isinstance(p01.review.AR[0], ReviewRecord) and isinstance(p01.gold_page_approvals[0], GoldPageApproval)
