"""G0 (100% coverage on frozen pool + frozen labels), the certificate that scoring requires, and
diagnostic-label isolation from every gate calculation."""
import copy
from datetime import timedelta

import pytest

from ai.evaluation.xling.coverage import G0Certificate, G0Failure, certify_g0, check_g0
from ai.evaluation.xling.eligibility import NegativeRole, negative_role
from ai.evaluation.xling.judging import FinalLabelSet, _seal
from ai.evaluation.xling.metrics import score_run
from ai.evaluation.xling.pooling import build_pool
from ai.evaluation.xling.schemas import Dataset
from ai.evaluation.xling.tests.builders import T0, doc_chunks, manifest, record, run_pipeline, two_runs
from ai.evaluation.xling.tests.conftest import load_variant, topic_by_id


@pytest.fixture
def setup(loaded, corpus):
    runs = two_runs(loaded, corpus)
    return runs, run_pipeline(loaded, corpus, runs)


def _reseal_labels(label_set: FinalLabelSet, **changes) -> FinalLabelSet:
    """A consistently re-hashed label set with changes (simulates a label set produced wrongly, not edited later)."""
    content = {k: getattr(label_set, k) for k in FinalLabelSet.model_fields if k != "label_set_sha256"}
    content.update(changes)
    return _seal(FinalLabelSet, content, "label_set_sha256")


def test_g0_passes_and_certificate_enables_scoring(loaded, corpus, setup):
    runs, p = setup
    report = check_g0(p.pool, p.labels, loaded, corpus, runs)
    assert report.passed and report.problems == ()
    assert all(rc.coverage == 1.0 and rc.top_items == 20 for rc in report.runs)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    scores = score_run(runs[0][0], runs[0][1], cert)
    assert set(scores.topics) == {"SYN-T01", "SYN-T02"}
    assert set(scores.topics["SYN-T01"].values) == {"ndcg@10", "recall@10", "recall@5", "mrr@10", "hit@5"}
    assert scores.counts() == {"scored": 2, "empty_results": 0, "failed_tool_call": 0, "missing_result": 0,
                               "multiple_calls_unaggregated": 0}


def test_certificate_cannot_be_forged(setup):
    _, p = setup
    with pytest.raises(G0Failure):
        G0Certificate(pool_sha256=p.pool.pool_sha256, label_set_sha256=p.labels.label_set_sha256,
                      dataset_sha256="0" * 64, runs={}, report=None)


def test_scoring_refuses_uncertified_or_changed_runs(loaded, corpus, setup):
    runs, p = setup
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs[:1])
    with pytest.raises(G0Failure, match="not certified"):
        score_run(runs[1][0], runs[1][1], cert)
    changed = [r.model_copy(update={"query_tokens": 77}) for r in runs[0][1]]
    with pytest.raises(G0Failure, match="not certified"):
        score_run(runs[0][0], changed, cert)


def test_missing_labels_fail_g0(loaded, corpus):
    runs = two_runs(loaded, corpus)
    p = run_pipeline(loaded, corpus, runs[:1])                 # pool + labels from run A1 only
    report = check_g0(p.pool, p.labels, loaded, corpus, runs)  # but A7 is scored too
    assert not report.passed
    joined = " | ".join(report.problems)
    assert "R-A7: run was not part of the pool" in joined and "G0 requires 100%" in joined
    a7 = next(rc for rc in report.runs if rc.run_id == "R-A7")
    assert 0 < a7.coverage < 1.0
    with pytest.raises(G0Failure):
        certify_g0(p.pool, p.labels, loaded, corpus, runs)


def test_label_set_missing_one_pooled_item_fails(loaded, corpus, setup):
    runs, p = setup
    dropped = _reseal_labels(p.labels, labels=p.labels.labels[1:])
    report = check_g0(p.pool, dropped, loaded, corpus, runs)
    assert "1 pooled item(s) have no final label" in report.problems
    assert any("top-10 items have no final label" in x for x in report.problems)


def test_stale_run_fails(loaded, corpus, setup):
    runs, p = setup
    m, results = runs[0]
    rescored = [r.model_copy(update={"results": tuple(i.model_copy(update={"score": 0.5}) for i in r.results)})
                for r in results]
    report = check_g0(p.pool, p.labels, loaded, corpus, [(m, rescored), runs[1]])
    assert "R-A1: run differs from the version that was pooled (stale)" in report.problems


def test_pool_and_label_hash_mismatch_fail(loaded, corpus, setup):
    runs, p = setup
    tampered_pool = p.pool.model_copy(update={"pool_id": "SYN-POOL-EDITED"})   # model_copy skips validation
    report = check_g0(tampered_pool, p.labels, loaded, corpus, runs)
    assert "pool hash mismatch: the pool manifest changed after it was frozen" in report.problems
    tampered_labels = p.labels.model_copy(update={"label_set_id": "SYN-EDITED"})
    report = check_g0(p.pool, tampered_labels, loaded, corpus, runs)
    assert "label-set hash mismatch: the final labels changed after they were frozen" in report.problems


def test_labels_linked_to_another_pool_fail(loaded, corpus, setup):
    runs, p = setup
    other_pool = build_pool("SYN-POOL-2", T0, loaded, corpus, runs)
    report = check_g0(other_pool, p.labels, loaded, corpus, runs)
    assert "label set is linked to a different pool" in report.problems
    assert any("not linked to this pool" in x for x in report.problems)


def test_labels_older_than_pool_fail(loaded, corpus, setup):
    runs, p = setup
    early = _reseal_labels(p.labels, created_at=p.pool.created_at - timedelta(minutes=1))
    assert "label set predates the pool it claims to label" in check_g0(p.pool, early, loaded, corpus, runs).problems


def test_stale_dataset_fails(tmp_path, corpus, raw_dataset, loaded, setup):
    runs, p = setup
    raw_dataset["description"] = "Synthetic Stage 1 test fixture, edited after pooling."
    edited = load_variant(tmp_path, corpus, raw_dataset)
    report = check_g0(p.pool, p.labels, edited, corpus, runs)
    assert "pool / label set were built from a different dataset version (stale)" in report.problems


def test_no_scored_runs_fails(loaded, corpus, setup):
    _, p = setup
    assert "no scored runs given" in check_g0(p.pool, p.labels, loaded, corpus, []).problems


def test_classification_conflicts_are_warnings_not_failures(loaded, corpus):
    chunks = doc_chunks(corpus, "manuals-anesthesia-machine-anesthesia", 5)
    m = manifest(loaded, "R-NEG", config_id="A1", variant="EN", scored=("SYN-T03", "SYN-T05"))
    runs = [(m, [record(corpus, "R-NEG", "SYN-T03", chunks, config_id="A1", variant="EN"),
                 record(corpus, "R-NEG", "SYN-T05", chunks, config_id="A1", variant="EN")])]
    p = run_pipeline(loaded, corpus, runs, grade_fn=lambda j, t, c: 3)
    report = check_g0(p.pool, p.labels, loaded, corpus, runs)
    assert report.passed
    assert any(w.startswith("SYN-T03: negative topic has a chunk judged relevant") for w in report.warnings)
    assert not any(w.startswith("SYN-T05") for w in report.warnings)   # ambiguous, unadjudicated: excluded


# ---- negative roles (policy: ambiguous needs explicit human adjudication) -------------------------------------
def test_negative_roles(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    roles = {t.topic_id: negative_role(t.negative) for t in ds.topics}
    assert roles["SYN-T01"] is NegativeRole.POSITIVE
    assert roles["SYN-T03"] is NegativeRole.CLEAN_NEGATIVE
    assert roles["SYN-T05"] is NegativeRole.EXCLUDED_AMBIGUOUS
    for decision, expected in (("clean_negative", NegativeRole.CLEAN_NEGATIVE),
                               ("exclude", NegativeRole.EXCLUDED_AMBIGUOUS)):
        raw = copy.deepcopy(raw_dataset)
        topic_by_id(raw, "SYN-T05")["negative"]["adjudication"] = {
            "decision": decision, "adjudicator_id": "SYN-ADJ-01", "at": "2026-11-19T00:00:00Z", "rationale": "SYNTHETIC"}
        t5 = next(t for t in Dataset.model_validate(raw).topics if t.topic_id == "SYN-T05")
        assert negative_role(t5.negative) is expected


# ---- diagnostic labels cannot affect any gate calculation -----------------------------------------------------
def test_diagnostic_labels_cannot_affect_g0_or_metrics(tmp_path, corpus, raw_dataset, loaded):
    raw = copy.deepcopy(raw_dataset)
    for topic in raw["topics"]:
        topic["diagnostic_labels"] = {"difficulty": "hard", "lexical_overlap_en": "low", "has_numbers": False,
                                      "query_length_bucket": "long", "notes": "changed"}
    other = load_variant(tmp_path, corpus, raw)
    results = []
    for ds in (loaded, other):
        runs = two_runs(ds, corpus)
        p = run_pipeline(ds, corpus, runs)
        cert = certify_g0(p.pool, p.labels, ds, corpus, runs)
        results.append(({k: v.values for k, v in score_run(runs[0][0], runs[0][1], cert).topics.items()},
                         [(l.topic_id, l.chunk_id, l.final_grade) for l in p.labels.labels],
                         cert.report.runs, cert.report.warnings))
    assert results[0] == results[1]
