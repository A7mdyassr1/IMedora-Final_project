"""English-output review policy: two documented primaries, adjudication on disagreement, separation from automated
flags, and final-gate blocking until approved. All reviewer ids are SYN- placeholders built in memory."""
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.bindings import RunBundle
from ai.evaluation.xling.coverage import check_g0
from ai.evaluation.xling.encoders import FakeEncoder, PrefixScheme
from ai.evaluation.xling.index import build_index
from ai.evaluation.xling.layer_a import run_layer_a
from ai.evaluation.xling.layer_b import layer_b_final_gate_blockers, run_layer_b
from ai.evaluation.xling.model_specs import E5_SMALL
from ai.evaluation.xling.planner import FixturePlanner, load_planner_fixture, p0_prompt_identity
from ai.evaluation.xling.results import InputVariant
from ai.evaluation.xling.reviews import EnglishOutputReview, ReviewOutcome, english_review_outcome
from ai.evaluation.xling.tests.builders import (
    PLANNER_FIXTURE, SYN_HARNESS, T0, fixture_layer_b_snapshots, run_pipeline,
)

TARGET = ("SYN-T04", 1, 0)


@pytest.fixture(scope="module")
def lb_run(loaded, corpus):
    return run_layer_b(run_id="SYN-LAYERB-RUN-0001", config_id="B-AR", snapshot_id="SNAP-LB-0001", loaded=loaded,
                       corpus=corpus, planner=FixturePlanner(load_planner_fixture(PLANNER_FIXTURE)),
                       prompt=p0_prompt_identity(), input_variant=InputVariant.AR, repeats=2, harness=SYN_HARNESS,
                       created_at=T0 - timedelta(hours=1), seed=1, topic_ids=["SYN-T04"])


def review(snapshot, reviewer, decision, role="primary", target=TARGET, at="2026-11-19T03:00:00Z", **kw):
    return EnglishOutputReview(**{
        "schema_version": "imedora.xling.english_review/1", "review_id": f"SYN-REV-{reviewer}-{target[1]}-{at[11:13]}",
        "snapshot_sha256": snapshot.snapshot_sha256, "topic_id": target[0], "planner_repeat_id": target[1],
        "search_call_index": target[2], "reviewer_id": reviewer, "english_proficiency": "SYNTHETIC CEFR C2",
        "proficiency_evidence": "SYNTHETIC placeholder evidence", "role": role, "decision": decision, "at": at, **kw})


def outcome(snapshot, reviews, target=TARGET):
    return english_review_outcome(snapshot, *target, reviews)[0]


def test_two_primary_reviews_are_required(lb_run):
    s = lb_run.snapshot
    assert outcome(s, []) is ReviewOutcome.UNREVIEWED
    assert outcome(s, [review(s, "SYN-EN-1", "approve")]) is ReviewOutcome.UNREVIEWED
    assert outcome(s, [review(s, "SYN-EN-1", "approve"), review(s, "SYN-EN-1", "approve", at="2026-11-19T04:00:00Z")]) \
        is ReviewOutcome.UNREVIEWED                                       # the same person twice is one review
    assert outcome(s, [review(s, "SYN-EN-1", "approve"), review(s, "SYN-EN-2", "approve")]) is ReviewOutcome.APPROVED
    assert outcome(s, [review(s, "SYN-EN-1", "reject"), review(s, "SYN-EN-2", "reject")]) is ReviewOutcome.REJECTED


def test_disagreement_goes_to_a_distinct_adjudicator(lb_run):
    s = lb_run.snapshot
    split = [review(s, "SYN-EN-1", "approve"), review(s, "SYN-EN-2", "reject")]
    assert outcome(s, split) is ReviewOutcome.NEEDS_ADJUDICATION
    assert outcome(s, split + [review(s, "SYN-EN-3", "approve", role="adjudicator")]) is ReviewOutcome.APPROVED
    assert outcome(s, split + [review(s, "SYN-EN-3", "reject", role="adjudicator")]) is ReviewOutcome.REJECTED
    assert outcome(s, split + [review(s, "SYN-EN-3", "cannot_judge", role="adjudicator")]) \
        is ReviewOutcome.NEEDS_ADJUDICATION
    unsure = [review(s, "SYN-EN-1", "approve"), review(s, "SYN-EN-2", "cannot_judge")]
    assert outcome(s, unsure) is ReviewOutcome.NEEDS_ADJUDICATION
    assert outcome(s, split + [review(s, "SYN-EN-1", "approve", role="adjudicator")]) is ReviewOutcome.INVALID
    assert outcome(s, split + [review(s, "SYN-EN-3", "approve"), review(s, "SYN-EN-4", "approve")]) \
        is ReviewOutcome.INVALID                                          # more than two primaries


def test_later_review_by_the_same_reviewer_supersedes(lb_run):
    s = lb_run.snapshot
    reviews = [review(s, "SYN-EN-1", "reject"), review(s, "SYN-EN-1", "approve", at="2026-11-19T05:00:00Z"),
               review(s, "SYN-EN-2", "approve")]
    assert outcome(s, reviews) is ReviewOutcome.APPROVED


def test_proficiency_must_be_documented(lb_run):
    s = lb_run.snapshot
    for field in ("english_proficiency", "proficiency_evidence"):
        with pytest.raises(ValidationError, match="documented"):
            review(s, "SYN-EN-1", "approve", **{field: "  "})


def test_reviews_are_bound_to_the_exact_snapshot_and_call(lb_run, loaded, corpus):
    s = lb_run.snapshot
    other = [review(s, "SYN-EN-1", "approve").model_copy(update={"snapshot_sha256": "0" * 64}),
             review(s, "SYN-EN-2", "approve").model_copy(update={"snapshot_sha256": "0" * 64})]
    assert outcome(s, other) is ReviewOutcome.UNREVIEWED                  # reviews of another snapshot never count
    assert outcome(s, [], target=("SYN-T04", 1, 5)) is ReviewOutcome.INVALID          # not an executed call
    early = [review(s, "SYN-EN-1", "approve", at="2026-11-18T00:00:00Z"), review(s, "SYN-EN-2", "approve")]
    assert outcome(s, early) is ReviewOutcome.INVALID                     # predates the snapshot


def test_automated_flags_are_not_reviews(lb_run):
    s = lb_run.snapshot
    assert s.record(*TARGET[:2]).validation.query_is_english               # a heuristic flag says "English"...
    assert outcome(s, []) is ReviewOutcome.UNREVIEWED                       # ...but that is no human approval
    assert "english_proficiency" not in s.model_dump_json()


def test_unreviewed_layer_b_outputs_are_blocked(lb_run):
    s = lb_run.snapshot
    blockers = layer_b_final_gate_blockers(lb_run, [])
    assert sum("English review" in b for b in blockers) == 2              # both executed queries, unreviewed
    approved = [review(s, f"SYN-EN-{i}", "approve", target=(t, r, 0)) for t, r in (("SYN-T04", 1), ("SYN-T04", 2))
                for i in (1, 2)]
    assert not any("English review" in b for b in layer_b_final_gate_blockers(lb_run, approved))
    assert layer_b_final_gate_blockers(lb_run, approved) == s.final_gate_blockers   # synthetic blockers remain


def test_g0_marks_layer_a_runs_using_unreviewed_translations(tmp_path, loaded, corpus):
    lb1, _ = fixture_layer_b_snapshots(loaded, corpus)
    enc = FakeEncoder(dim=16, seed=3, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    built = build_index(corpus, enc, tmp_path / "idx", index_id="SYN-IDX-R", created_at=T0)
    a9 = run_layer_a(run_id="R-A9", config_id="A9", variant=InputVariant.AR_MT_EN, loaded=loaded, corpus=corpus,
                     index=built.index, encoder=enc, harness=SYN_HARNESS, created_at=T0, seed=1,
                     index_build_seconds=0.0, topic_ids=["SYN-T04"])
    b = RunBundle(a9.manifest, a9.results, (lb1,))
    p = run_pipeline(loaded, corpus, [b])
    unreviewed = check_g0(p.pool, p.labels, loaded, corpus, [b])
    assert unreviewed.passed and any("English review" in r for r in unreviewed.final_gate_ineligibility["R-A9"])
    approved = [review(lb1, f"SYN-EN-{i}", "approve") for i in (1, 2)]
    reviewed = check_g0(p.pool, p.labels, loaded, corpus, [b], english_reviews=approved)
    assert not any("English review" in r for r in reviewed.final_gate_ineligibility["R-A9"])
    assert reviewed.final_gate_ineligibility["R-A9"]                      # still synthetic: never eligible
