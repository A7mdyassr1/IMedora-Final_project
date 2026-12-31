"""Explicit gold-page approvals: validation, provenance, revoke/reject/missing handling, no inference from other
approvals, and gold pooling when every retrieval run returned nothing for a topic."""
import copy
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.coverage import certify_g0
from ai.evaluation.xling.metrics import RecordStatus, score_run
from ai.evaluation.xling.pooling import GoldPageState, PoolingError, build_pool
from ai.evaluation.xling.schemas import Dataset
from ai.evaluation.xling.tests.builders import T0, doc_chunks, manifest, record, run_pipeline, two_runs
from ai.evaluation.xling.tests.conftest import load_variant, topic_by_id

LIFEPAK = "manuals-lifepak-lifepak-20e"


def _approval(page=128, status="approved", at="2026-11-19T00:00:00Z", reviewer="SYN-REVIEWER-GOLD-01",
              topic="SYN-T01", doc=LIFEPAK):
    return {"topic_id": topic, "document_id": doc, "page": page, "reviewer_id": reviewer, "status": status, "at": at}


def _with_approvals(raw, approvals, topic="SYN-T01"):
    raw = copy.deepcopy(raw)
    topic_by_id(raw, topic)["gold_page_approvals"] = approvals
    return raw


# ---- validation of approval records ---------------------------------------------------------------------------
@pytest.mark.parametrize("approvals,match", [
    ([_approval(topic="SYN-T02")], "names topic SYN-T02"),
    ([_approval(page=130)], "not a gold candidate page"),
    ([_approval(doc="manuals-magnetom-magnetom", page=13)], "not a gold candidate page"),
    ([_approval(status="revoked")], "no approval was in effect"),
    ([_approval(), _approval(status="rejected", at="2026-11-19T00:01:00Z"),
      _approval(status="revoked", at="2026-11-19T00:02:00Z")], "no approval was in effect"),
    ([_approval(), _approval(status="rejected", reviewer="SYN-REVIEWER-GOLD-02")], "same timestamp"),
    ([_approval(at="2026-11-19T00:00:00")], "timezone"),
    ([_approval(status="maybe")], "status"),
    ([{**_approval(), "reviewer_id": ""}], "reviewer_id"),
])
def test_invalid_gold_approvals_are_rejected(raw_dataset, approvals, match):
    with pytest.raises(ValidationError, match=match):
        Dataset.model_validate(_with_approvals(raw_dataset, approvals))


def test_valid_revoke_and_reapprove_sequence(raw_dataset):
    Dataset.model_validate(_with_approvals(raw_dataset, [
        _approval(), _approval(status="revoked", at="2026-11-19T00:10:00Z", reviewer="SYN-REVIEWER-GOLD-02"),
        _approval(at="2026-11-19T00:20:00Z")]))


# ---- pooling uses only explicitly approved pages, with provenance ---------------------------------------------
def _pool_t01(tmp_path, corpus, raw, created_at=T0 + timedelta(hours=1)):
    loaded = load_variant(tmp_path, corpus, raw)
    return build_pool("SYN-POOL-G", created_at, loaded, corpus, two_runs(loaded, corpus)).topic("SYN-T01")


def test_approval_identity_and_provenance_recorded(tmp_path, corpus, raw_dataset):
    t1 = _pool_t01(tmp_path, corpus, raw_dataset)
    p128, p129 = t1.gold_pages
    assert (p128.document_id, p128.page, p128.state, p128.reviewer_id) == \
        (LIFEPAK, 128, GoldPageState.APPROVED, "SYN-REVIEWER-GOLD-01")
    assert p128.decided_at == T0
    assert p128.chunk_ids == tuple(sorted(corpus.chunk_ids_on_page(LIFEPAK, 128)))
    assert (p129.state, p129.reviewer_id, p129.decided_at, p129.chunk_ids) == (GoldPageState.MISSING, None, None, ())


@pytest.mark.parametrize("approvals,expected", [
    ([], {128: "missing", 129: "missing"}),
    ([_approval(status="rejected")], {128: "rejected", 129: "missing"}),
    ([_approval(), _approval(status="revoked", at="2026-11-19T00:10:00Z")], {128: "revoked", 129: "missing"}),
    ([_approval(), _approval(status="revoked", at="2026-11-19T00:10:00Z"), _approval(at="2026-11-19T00:20:00Z")],
     {128: "approved", 129: "missing"}),
    ([_approval(), _approval(page=129, reviewer="SYN-REVIEWER-GOLD-02")], {128: "approved", 129: "approved"}),
])
def test_only_latest_approved_pages_contribute(tmp_path, corpus, raw_dataset, approvals, expected):
    t1 = _pool_t01(tmp_path, corpus, _with_approvals(raw_dataset, approvals))
    assert {g.page: g.state.value for g in t1.gold_pages} == expected
    approved = [p for p, s in expected.items() if s == "approved"]
    gold = sorted(c for p in approved for c in corpus.chunk_ids_on_page(LIFEPAK, p))
    assert t1.gold_chunk_ids == tuple(gold)


def test_gold_approval_is_never_inferred_from_other_approvals(tmp_path, corpus, raw_dataset):
    raw = _with_approvals(raw_dataset, [])
    topic = topic_by_id(raw, "SYN-T01")
    assert topic["review"]["gold_reviewer_ids"]                       # a gold reviewer is named on the topic...
    topic["review"]["AR"] = [{"reviewer_id": "SYN-REVIEWER-AR-01", "native_arabic": True,
                              "biomedical_role": "SYNTHETIC", "decision": "approve", "equivalent_to_en": True,
                              "natural": True, "at": "2026-11-19T00:00:00Z"}]   # ...and a query was approved
    t1 = _pool_t01(tmp_path, corpus, raw)
    assert t1.gold_chunk_ids == () and {g.state for g in t1.gold_pages} == {GoldPageState.MISSING}


def test_decision_after_pool_creation_is_rejected(tmp_path, corpus, raw_dataset):
    raw = _with_approvals(raw_dataset, [_approval(at="2026-11-19T05:00:00Z")])
    with pytest.raises(PoolingError, match="dated after the pool creation time"):
        _pool_t01(tmp_path, corpus, raw, created_at=T0 + timedelta(hours=1))


# ---- zero retrieval results ------------------------------------------------------------------------------------
def test_gold_pooled_when_every_run_returns_nothing(loaded, corpus):
    """T01: every run returned an EMPTY ranking. T04: no run produced a record at all. Both still get their approved
    gold pages; the empty rankings are kept and scored as genuine failures."""
    scored = ("SYN-T01", "SYN-T04")
    m1 = manifest(loaded, "R-Z1", config_id="A1", variant="EN", scored=scored)
    m2 = manifest(loaded, "R-Z2", config_id="A7", variant="AR", scored=scored)
    runs = [(m1, [record(corpus, "R-Z1", "SYN-T01", [], config_id="A1", variant="EN")]),
            (m2, [record(corpus, "R-Z2", "SYN-T01", [], config_id="A7", variant="AR")])]
    pool = build_pool("SYN-POOL-Z", T0 + timedelta(hours=1), loaded, corpus, runs)
    t1, t4 = pool.topic("SYN-T01"), pool.topic("SYN-T04")
    assert t1.run_chunk_ids == () and t1.chunk_ids == tuple(sorted(corpus.chunk_ids_on_page(LIFEPAK, 128)))
    assert t1.empty_result_run_ids == ("R-Z1", "R-Z2")
    assert t4.run_chunk_ids == () and t4.chunk_ids == tuple(sorted(corpus.chunk_ids_on_page("manuals-magnetom-magnetom", 13)))
    assert [(r.run_id, r.n_records, r.n_empty_records) for r in pool.runs] == [("R-Z1", 1, 1), ("R-Z2", 1, 1)]

    p = run_pipeline(loaded, corpus, runs, grade_fn=lambda j, t, c: 3)
    assert {l.topic_id for l in p.labels.labels} == {"SYN-T01", "SYN-T04"}
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    scores = score_run(m1, runs[0][1], cert)
    t1s, t4s = scores.topics["SYN-T01"], scores.topics["SYN-T04"]
    assert t1s.records[0].status is RecordStatus.EMPTY_RESULTS and t1s.values["ndcg@10"] == 0.0
    assert t4s.records[0].status is RecordStatus.MISSING_RESULT and t4s.values["recall@10"] == 0.0
    assert scores.counts() == {"scored": 0, "empty_results": 1, "failed_tool_call": 0, "missing_result": 1,
                               "multiple_calls_unaggregated": 0}


def test_topic_with_no_results_and_no_approved_gold_is_pooled_empty(loaded, corpus):
    m = manifest(loaded, "R-E", config_id="A1", variant="EN", scored=("SYN-T02",))
    pool = build_pool("SYN-POOL-E", T0 + timedelta(hours=1), loaded, corpus,
                      [(m, [record(corpus, "R-E", "SYN-T02", [], config_id="A1", variant="EN")])])
    t2 = pool.topic("SYN-T02")
    assert t2.chunk_ids == () and t2.empty_result_run_ids == ("R-E",)


def test_pool_topics_are_exactly_the_scored_topics(loaded, corpus):
    chunks = doc_chunks(corpus, LIFEPAK, 3)
    m = manifest(loaded, "R-S", config_id="A1", variant="EN", scored=("SYN-T01",))
    pool = build_pool("SYN-POOL-S", T0 + timedelta(hours=1), loaded, corpus,
                      [(m, [record(corpus, "R-S", "SYN-T01", chunks, config_id="A1", variant="EN")])])
    assert [t.topic_id for t in pool.topics] == ["SYN-T01"]          # T04's approved gold is not pulled in
    bad = record(corpus, "R-S", "SYN-T02", chunks, config_id="A1", variant="EN")
    with pytest.raises(PoolingError, match="not in the run's scored_topic_ids"):
        build_pool("SYN-POOL-S", T0 + timedelta(hours=1), loaded, corpus, [(m, [bad])])
