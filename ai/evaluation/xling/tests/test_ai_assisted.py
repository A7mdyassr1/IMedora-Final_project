"""Stage 8.2 schema rules for AI-assisted, human-validated queries. Reviewer aliases below are TEST fixtures only."""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.rules import approval_problems, stale_reviews, trivial_rationale
from ai.evaluation.xling.schemas import Topic

DRAFT = Path(__file__).resolve().parents[1] / "datasets" / "pilot-draft-v0" / "dataset.json"
V0_SHA = hashlib.sha256(DRAFT.read_bytes()).hexdigest()
AT = "2026-12-01T10:00:00Z"
RATIONALE = "Checked p104 table: leakage test is automatic, about 2 minutes; wording matches how engineers ask."


def _raw_topic(topic_id="P01"):
    data = json.loads(DRAFT.read_text(encoding="utf-8"))
    return copy.deepcopy(next(t for t in data["topics"] if t["topic_id"] == topic_id))


def validate(raw, variant, validator="TST-01", text=None, **overrides):
    q = raw["queries"][variant]
    page = raw["gold_candidates"]["documents"][0] if raw["gold_candidates"]["documents"] else None
    evidence = [{"document_id": page["document_id"], "page": page["pages"][0]["page"]}] if page else \
        [{"document_id": "manuals-lifepak-lifepak-20e", "page": 29}]
    validation = {"validator_id": validator, "native_arabic": variant != "EN", "biomedical_role": "biomedical engineer",
                  "information_need_verified": True, "answerability_verified": True,
                  "technical_correctness_verified": True, "language_dialect_verified": True,
                  "responsibility_accepted": True, "evidence_checked": evidence,
                  "flags_acknowledged": [f["flag_id"] for f in raw.get("review_flags", [])],
                  "rationale": RATIONALE, "at": AT, "packet_id": "PKT-T1", "row_digest": "a" * 64}
    validation.update(overrides)
    raw["queries"][variant] = {**q, "origin": "ai_assisted_human_validated", "author_id": validator,
                               "text": text or q["text"],
                               "ai_draft": {"text": q["text"], "author_id": q["author_id"], "dialect": q.get("dialect"),
                                            "code_switched_terms": q.get("code_switched_terms", []),
                                            "source_dataset_id": "imedora-xling-pilot-draft-v0",
                                            "source_dataset_sha256": V0_SHA},
                               "validation": validation}
    return raw


def test_validated_query_keeps_its_original_ai_draft():
    raw = validate(_raw_topic(), "EN", text="Perseus A500: when must the leakage test run, and how long does it take?")
    t = Topic.model_validate(raw)
    assert t.queries.EN.ai_draft.text.startswith("Perseus A500 leakage test - when")
    assert t.queries.EN.text != t.queries.EN.ai_draft.text and t.queries.EN.author_id == "TST-01"


@pytest.mark.parametrize("drop", ["ai_draft", "validation"])
def test_validated_query_without_provenance_is_rejected(drop):
    raw = validate(_raw_topic(), "EN")
    raw["queries"]["EN"][drop] = None
    with pytest.raises(ValidationError, match="must keep its original AI draft"):
        Topic.model_validate(raw)


def test_ai_content_cannot_be_relabelled_as_human_authored():
    raw = validate(_raw_topic(), "EN")
    raw["queries"]["EN"]["origin"] = "human_authored"
    with pytest.raises(ValidationError, match="no silent relabelling"):
        Topic.model_validate(raw)


@pytest.mark.parametrize("field", ["information_need_verified", "answerability_verified",
                                   "technical_correctness_verified", "language_dialect_verified",
                                   "responsibility_accepted"])
def test_every_check_must_be_affirmed(field):
    with pytest.raises(ValidationError, match=f"{field} not affirmed"):
        Topic.model_validate(validate(_raw_topic(), "EN", **{field: False}))


@pytest.mark.parametrize("rationale", ["ok", "Approved.", "LGTM", "looks good", "fine, correct, yes"])
def test_rubber_stamp_rationale_is_rejected(rationale):
    assert trivial_rationale(rationale)
    with pytest.raises(ValidationError, match="meaningful review"):
        Topic.model_validate(validate(_raw_topic(), "EN", rationale=rationale))


def test_validator_must_be_the_responsible_author_and_not_the_ai():
    raw = validate(_raw_topic(), "EN")
    raw["queries"]["EN"]["author_id"] = "TST-99"
    with pytest.raises(ValidationError, match="responsible author"):
        Topic.model_validate(raw)
    with pytest.raises(ValidationError, match="cannot validate its own draft"):
        Topic.model_validate(validate(_raw_topic(), "EN", validator="AI-DRAFT"))


def test_ar_mix_validator_must_be_native_arabic():
    with pytest.raises(ValidationError, match="native-Arabic validator"):
        Topic.model_validate(validate(_raw_topic(), "AR", native_arabic=False))


def test_answerability_must_be_checked_against_a_gold_candidate_page():
    with pytest.raises(ValidationError, match="gold candidate page"):
        Topic.model_validate(validate(_raw_topic(), "EN", evidence_checked=[
            {"document_id": "manuals-anesthesia-machine-anesthesia", "page": 51}]))


def test_review_flags_must_be_acknowledged():
    raw = _raw_topic("P06")
    raw["review_flags"] = [{"flag_id": "P06-SCOPE", "message": "clinical-indication scope"}]
    with pytest.raises(ValidationError, match="not acknowledged"):
        Topic.model_validate(validate(copy.deepcopy(raw), "EN", flags_acknowledged=[]))
    assert Topic.model_validate(validate(copy.deepcopy(raw), "EN")).queries.EN.validation.flags_acknowledged ==         ("P06-SCOPE",)


def _review(reviewer, text, at="2026-12-02T10:00:00Z", **extra):
    return {"reviewer_id": reviewer, "native_arabic": False, "biomedical_role": "clinical engineer",
            "decision": "approve", "at": at, "note": "matches need and wording",
            "reviewed_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), **extra}


def test_only_reviews_bound_to_the_validated_text_count():
    raw = validate(_raw_topic(), "EN", text="Perseus A500: when must the leakage test run, and how long does it take?")
    final = raw["queries"]["EN"]["text"]
    raw["review"]["EN"] = [_review("TST-02", final)]
    assert not any(p.startswith("EN:") and "approver" in p for p in approval_problems(Topic.model_validate(raw)))
    for stale in (_review("TST-02", raw["queries"]["EN"]["ai_draft"]["text"]),          # reviewed the AI draft
                  _review("TST-02", final, at="2026-11-30T10:00:00Z"),                   # before validation
                  {k: v for k, v in _review("TST-02", final).items() if k != "reviewed_text_sha256"}):
        raw["review"]["EN"] = [stale]
        topic = Topic.model_validate(raw)
        problems = approval_problems(topic)
        assert stale_reviews(topic) == {"EN": ["TST-02"]}                 # ignored, visible, never counted
        assert "EN: 0 approver(s); 1 required (author excluded)" in problems
        assert not any("outstanding" in p for p in problems)


def test_the_validator_never_counts_as_an_approver():
    raw = validate(_raw_topic(), "EN")
    raw["review"]["EN"] = [_review("TST-01", raw["queries"]["EN"]["text"])]
    assert "EN: 0 approver(s); 1 required (author excluded)" in approval_problems(Topic.model_validate(raw))


def test_a_validated_topic_is_still_ineligible_without_every_other_decision():
    raw = _raw_topic()
    for v in ("EN", "AR", "MIX"):
        validate(raw, v, validator=f"TST-0{'EAM'.index(v[0]) + 1}")
    reasons = final_gate_ineligibility(Topic.model_validate(raw), dataset_synthetic=False)
    assert not any("AI draft" in r for r in reasons)
    assert any("approver" in r for r in reasons) and any("gold reviewer" in r for r in reasons)


def test_a_rejection_of_the_same_text_blocks_but_one_of_a_superseded_draft_does_not():
    draft_reject = {**_review("TST-08", "x", at="2026-11-30T10:00:00Z"), "decision": "reject",
                    "note": "draft wording is wrong for this device"}
    # validator kept the draft text unchanged: the earlier rejection of that same text still blocks
    raw = validate(_raw_topic(), "EN")
    draft_reject["reviewed_text_sha256"] = hashlib.sha256(raw["queries"]["EN"]["text"].encode()).hexdigest()
    raw["review"]["EN"] = [draft_reject]
    assert "EN: outstanding revise/reject from TST-08" in approval_problems(Topic.model_validate(raw))
    # validator edited the text: the rejection was about a superseded text -> ignored, but visible
    raw = validate(_raw_topic(), "EN", text="Perseus A500: when must the leakage test run, and how long does it take?")
    draft_reject["reviewed_text_sha256"] = hashlib.sha256(raw["queries"]["EN"]["ai_draft"]["text"].encode()).hexdigest()
    raw["review"]["EN"] = [draft_reject]
    topic = Topic.model_validate(raw)
    assert not any("outstanding" in p for p in approval_problems(topic))
    assert stale_reviews(topic) == {"EN": ["TST-08"]}
