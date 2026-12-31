"""Layer C closure: every search call is processed, per-call outcomes, top_k / min_score / filters end to end,
multi-call repeats without invented aggregation, strict metrics, and G0 per-call coverage."""
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from ai.evaluation.xling.bindings import RunBundle
from ai.evaluation.xling.constants import AI_PACKAGE_DIR
from ai.evaluation.xling.coverage import certify_g0, check_g0
from ai.evaluation.xling.determinism import canonical_sha256
from ai.evaluation.xling.encoders import NO_PREFIX, FakeEncoder, PrefixScheme
from ai.evaluation.xling.index import build_index
from ai.evaluation.xling.layer_a import run_layer_a
from ai.evaluation.xling.layer_c import bundle, reproducible_view, run_layer_c
from ai.evaluation.xling.metrics import RecordStatus, score_run, topic_level_bootstrap
from ai.evaluation.xling.model_specs import BGE_SMALL_EN, E5_SMALL
from ai.evaluation.xling.planner import CallDisposition, PlannerResponse, ToolCall
from ai.evaluation.xling.pooling import PoolingError, build_pool
from ai.evaluation.xling.results import InputVariant
from ai.evaluation.xling.search_contract import chunk_matches
from ai.evaluation.xling.tests.builders import SYN_HARNESS, T0, layer_c_snapshot, run_pipeline

IDX_T = datetime(2026, 11, 19, tzinfo=timezone.utc)
TOPICS = ("SYN-T01", "SYN-T02", "SYN-T04")
QUERY = "maintenance of the device and the alarm test procedure"


@pytest.fixture(scope="module")
def e5(tmp_path_factory, corpus):
    enc = FakeEncoder(dim=48, seed=11, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    return enc, build_index(corpus, enc, tmp_path_factory.mktemp("m") / "idx", index_id="SYN-IDX-M", created_at=IDX_T)


def _calls(*calls):
    return PlannerResponse(tool_calls=tuple(ToolCall(tool=t, arguments=a) for t, a in calls), latency_ms=1.0)


MULTI = _calls(("search_documents", {"query": "daily auto test", "top_k": 3}),
               ("list_documents", {}),
               ("search_documents", {"top_k": 3, "query": "daily auto test"}),           # duplicate of call 0
               ("search_documents", {"query": "MRI safety", "device_category": "magnetom", "top_k": 4}),
               ("search_documents", {"query": "x", "top_k": 0}),                          # invalid
               ("search_documents", {"query": "  decommissioning  "}))                   # default top_k 5


def _run(loaded, corpus, e5, fn, run_id="R-MC", topics=TOPICS, repeats=1):
    snap = layer_c_snapshot(loaded, corpus, run_id, topics, repeats, fn=fn)
    enc, built = e5
    return run_layer_c(run_id=run_id, config_id="C-MC", loaded=loaded, corpus=corpus, index=built.index, encoder=enc,
                       snapshot=snap, harness=SYN_HARNESS, created_at=T0, seed=1, index_build_seconds=0.0)


def _multi_for_t01(i):
    if i.topic_id == "SYN-T01":
        return MULTI
    return _calls(("search_documents", {"query": QUERY, "top_k": 10}))


# ---- every call processed, in order ---------------------------------------------------------------------------
def test_every_search_call_is_processed_in_order(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, _multi_for_t01)
    t1 = next(t for t in run.traces if t.topic_id == "SYN-T01")
    assert [(c.call_index, c.disposition, c.retrieval_status) for c in t1.calls] == [
        (0, "valid", "scored"), (2, "duplicate", "not_executed"), (3, "valid", "scored"),
        (4, "invalid", "not_executed"), (5, "valid", "scored")]
    assert t1.calls[1].duplicate_of == 0 and "top_k must be between 1 and 20" in t1.calls[3].problems
    assert t1.calls[0].arguments == {"query": "daily auto test", "top_k": 3}
    assert t1.repeat_status == "multiple_calls_unaggregated"
    t1_results = [r for r in run.results if r.topic_id == "SYN-T01"]
    assert [r.search_call_index for r in t1_results] == [0, 3, 5]          # one record per executed call
    assert [len(r.results) for r in t1_results] == [3, 4, 5]               # each call's own top_k
    assert run.report.call_counts["duplicate"] == 1 and run.report.call_counts["invalid"] == 1


def test_each_call_uses_its_own_configuration(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, _multi_for_t01)
    calls = {c.call_index: c for c in next(t for t in run.traces if t.topic_id == "SYN-T01").calls}
    filtered = calls[3]
    assert filtered.filters == {"device_category": "magnetom"} and filtered.n_candidates == 152
    assert all(chunk_matches(corpus.chunks[c].metadata, filtered.filters) for c, _ in filtered.ranking)
    assert calls[5].retriever_query == "decommissioning" and calls[5].effective_top_k == 5
    assert all(score >= 0.0 for c in (calls[0], calls[3], calls[5]) for _, score in c.ranking)   # default min_score


def test_multi_call_repeat_blocks_final_gates_and_has_no_invented_score(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, _multi_for_t01)
    assert any("no ranking-level aggregation" in b for b in run.snapshot.final_gate_blockers)
    assert "1 invalid search call(s)" in run.snapshot.final_gate_blockers
    b = bundle(run)
    p = run_pipeline(loaded, corpus, [b])
    cert = certify_g0(p.pool, p.labels, loaded, corpus, [b])
    assert not cert.report.eligible_for_final_gates("R-MC")
    scores = score_run(run.manifest, run.results, cert)
    rec = scores.topics["SYN-T01"].records[0]
    assert rec.status is RecordStatus.MULTIPLE_CALLS_UNAGGREGATED
    assert all(v is None for v in rec.values.values())                     # no invented aggregation
    assert sorted(rec.call_values) == [0, 3, 5] and all(rec.call_values[c] for c in (0, 3, 5))
    assert scores.topics["SYN-T01"].values["ndcg@10"] is None              # topic undefined, not dropped
    assert scores.counts()["multiple_calls_unaggregated"] == 1
    other = score_run(run.manifest, run.results, cert)
    result, excluded = topic_level_bootstrap(scores, other, "ndcg@10", seed=1)
    assert "SYN-T01" in excluded and result.n_topics == 2                  # excluded explicitly, and reported


def test_one_valid_call_with_failed_siblings_is_scored_and_blocked(loaded, corpus, e5):
    fn = lambda i: _calls(("search_documents", {"query": QUERY, "top_k": 10}),          # noqa: E731
                          ("search_documents", {"query": QUERY, "colour": "red"}))
    run = _run(loaded, corpus, e5, fn, run_id="R-MIX1")
    assert {t.repeat_status for t in run.traces} == {"scored"}
    assert "3 invalid search call(s)" in run.snapshot.final_gate_blockers


def test_over_budget_calls_are_recorded_not_executed(loaded, corpus, e5):
    fn = lambda i: _calls(*[("list_documents", {"device_category": str(k)}) for k in range(6)],  # noqa: E731
                          ("search_documents", {"query": QUERY}))
    run = _run(loaded, corpus, e5, fn, run_id="R-BUDGET", topics=("SYN-T01",))
    (trace,) = run.traces
    assert [(c.disposition, c.retrieval_status) for c in trace.calls] == [("over_budget", "not_executed")]
    assert trace.repeat_status == "failed_tool_call" and run.results == ()


# ---- top_k and min_score end to end ----------------------------------------------------------------------------
@pytest.mark.parametrize("top_k,expected", [(1, 1), (3, 3), (5, 5), (7, 7), (10, 10), (15, 10), (20, 10),
                                            (None, 5), ("missing", 5)])
def test_requested_top_k_end_to_end(loaded, corpus, e5, top_k, expected):
    args = {"query": QUERY} if top_k == "missing" else {"query": QUERY, "top_k": top_k}
    run = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", args)), run_id="R-TOPK", topics=("SYN-T01",))
    (r,) = run.results
    call = run.traces[0].calls[0]
    assert len(r.results) == expected == call.effective_top_k                # no fabricated positions
    assert call.top_k_capped is (isinstance(top_k, int) and top_k > 10)
    assert call.requested_top_k == (None if top_k == "missing" else top_k)


@pytest.mark.parametrize("bad", [0, -1, 21, "five", 2.5, True])
def test_invalid_top_k_is_explicit_and_blocks(loaded, corpus, e5, bad):
    run = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY, "top_k": bad})),
               run_id="R-BADK", topics=("SYN-T01",))
    assert run.traces[0].repeat_status == "failed_tool_call" and run.traces[0].calls[0].disposition == "invalid"
    assert "1 invalid search call(s)" in run.snapshot.final_gate_blockers and run.results == ()


def test_min_score_boundaries(loaded, corpus, e5):
    base = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY, "top_k": 10})),
                run_id="R-MS", topics=("SYN-T01",))
    scores = [s for _, s in base.traces[0].calls[0].ranking]
    threshold = scores[3]
    cut = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY, "top_k": 10,
                                                                           "min_score": threshold})),
               run_id="R-MS", topics=("SYN-T01",))
    kept = [s for _, s in cut.traces[0].calls[0].ranking]
    assert kept == [s for s in scores if s >= threshold] and threshold in kept           # inclusive boundary
    empty = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY, "min_score": 1.0})),
                 run_id="R-MS", topics=("SYN-T01",))
    assert empty.traces[0].repeat_status == "empty_results" and empty.results[0].results == ()
    zero = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY, "min_score": 0})),
                run_id="R-MS", topics=("SYN-T01",))
    assert zero.traces[0].calls[0].effective_min_score == 0.0


def test_blank_query_returns_no_results_like_production(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": "   "})), run_id="R-BLANK",
               topics=("SYN-T01",))
    call = run.traces[0].calls[0]
    assert (call.disposition, call.retrieval_status, call.retriever_query, call.embedded_text) == \
        ("valid", "empty_results", "", None)
    assert run.results[0].results == ()


# ---- G0 per-call coverage ---------------------------------------------------------------------------------------
@pytest.fixture
def mc(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, _multi_for_t01)
    b = bundle(run)
    return run, b, run_pipeline(loaded, corpus, [b])


def _problems(loaded, corpus, p, bundles):
    return check_g0(p.pool, p.labels, loaded, corpus, bundles)


def test_g0_reports_an_omitted_call_as_gap_and_stale(loaded, corpus, mc):
    run, b, p = mc
    without_call_3 = tuple(r for r in b.results if not (r.topic_id == "SYN-T01" and r.search_call_index == 3))
    report = _problems(loaded, corpus, p, [RunBundle(b.manifest, without_call_3, b.planner_snapshots)])
    assert any("stale" in x for x in report.problems)
    assert any("call 3: valid search call has no retrieval record" in x
               for x in report.final_gate_ineligibility["R-MC"])


@pytest.mark.parametrize("mutate,match", [
    (lambda r: r.model_copy(update={"search_call_index": 2}), "search call is duplicate"),
    (lambda r: r.model_copy(update={"search_call_index": 4}), "search call is invalid"),
    (lambda r: r.model_copy(update={"search_call_index": 9}), "search call is planner status"),
    (lambda r: r.model_copy(update={"query_text_sha256": "8" * 64}), "exact search query"),
])
def test_pooling_rejects_mismatched_calls(loaded, corpus, mc, mutate, match):
    run, b, _ = mc
    target = next(r for r in b.results if r.topic_id == "SYN-T01" and r.search_call_index == 0)
    results = tuple(mutate(r) if r is target else r for r in b.results)
    with pytest.raises(PoolingError, match=match):
        build_pool("P", T0, loaded, corpus, [RunBundle(b.manifest, results, b.planner_snapshots)])


def test_pooling_rejects_duplicated_call_records(loaded, corpus, mc):
    run, b, _ = mc
    dup = next(r for r in b.results if r.search_call_index == 3)
    with pytest.raises(PoolingError, match="duplicate"):
        build_pool("P", T0, loaded, corpus, [RunBundle(b.manifest, b.results + (dup,), b.planner_snapshots)])


def test_pooling_rejects_results_outside_the_call_configuration(loaded, corpus, mc):
    run, b, _ = mc
    filtered = next(r for r in b.results if r.topic_id == "SYN-T01" and r.search_call_index == 3)
    outsider = next(c for c in sorted(corpus.chunks) if corpus.chunks[c].document_id != "manuals-magnetom-magnetom")
    item = filtered.results[0].model_copy(update={"chunk_id": outsider,
                                                  "document_id": corpus.chunks[outsider].document_id,
                                                  "page": corpus.chunks[outsider].page})
    broken = filtered.model_copy(update={"results": (item,) + filtered.results[1:]})
    results = tuple(broken if r is filtered else r for r in b.results)
    with pytest.raises(PoolingError, match="does not satisfy the call's filters"):
        build_pool("P", T0, loaded, corpus, [RunBundle(b.manifest, results, b.planner_snapshots)])
    small = next(r for r in b.results if r.topic_id == "SYN-T01" and r.search_call_index == 0)   # top_k 3
    extra = small.model_copy(update={"results": small.results + (filtered.results[0].model_copy(update={"rank": 4}),)})
    results = tuple(extra if r is small else r for r in b.results)
    with pytest.raises(PoolingError, match="effective top_k 3"):
        build_pool("P", T0, loaded, corpus, [RunBundle(b.manifest, results, b.planner_snapshots)])
    low = filtered.results[0].model_copy(update={"score": -0.5})
    below = filtered.model_copy(update={"results": (low,) + filtered.results[1:]})
    results = tuple(below if r is filtered else r for r in b.results)
    with pytest.raises(PoolingError, match="below the call's min_score"):
        build_pool("P", T0, loaded, corpus, [RunBundle(b.manifest, results, b.planner_snapshots)])


def test_g0_detects_tampered_call_analysis(loaded, corpus, mc):
    run, b, p = mc
    snap = b.planner_snapshots[0]
    rec = snap.record("SYN-T01", 1)
    forged_call = rec.search_calls[3].model_copy(update={"disposition": CallDisposition.VALID, "problems": ()})
    forged = snap.model_copy(update={"records": tuple(
        r.model_copy(update={"search_calls": rec.search_calls[:3] + (forged_call,) + rec.search_calls[4:]})
        if r is rec else r for r in snap.records)})
    report = _problems(loaded, corpus, p, [RunBundle(b.manifest, b.results, (forged,))])
    assert any("modified after it was frozen" in x for x in report.problems)


# ---- production compatibility and determinism -----------------------------------------------------------------
def test_prefix_schemes_are_production_compatibility_blockers_not_failures(tmp_path, loaded, corpus, e5):
    run = _run(loaded, corpus, e5, lambda i: _calls(("search_documents", {"query": QUERY})), run_id="R-PC",
               topics=("SYN-T01",))
    (note,) = run.report.production_compatibility_blockers
    assert "PRODUCTION COMPATIBILITY BLOCKER" in note and "ai/services/rag/embeddings.py" in note
    assert "'query: '" in note and "do not show that production retrieval" in note
    assert not any("PRODUCTION COMPATIBILITY" in b for b in run.report.final_gate_blockers)
    plain = FakeEncoder(dim=16, prefix_scheme=NO_PREFIX)
    built = build_index(corpus, plain, tmp_path / "plain", index_id="SYN-IDX-P", created_at=IDX_T)
    a = run_layer_a(run_id="R-A", config_id="A1", variant=InputVariant.EN, loaded=loaded, corpus=corpus,
                    index=built.index, encoder=plain, harness=SYN_HARNESS, created_at=T0, seed=1,
                    index_build_seconds=0.0, topic_ids=["SYN-T01"])
    assert a.report.production_compatibility_blockers == ()
    bge = FakeEncoder(dim=16, prefix_scheme=PrefixScheme.from_spec(BGE_SMALL_EN), pooling="cls")
    built_bge = build_index(corpus, bge, tmp_path / "bge", index_id="SYN-IDX-B", created_at=IDX_T)
    a_bge = run_layer_a(run_id="R-A", config_id="A1", variant=InputVariant.EN, loaded=loaded, corpus=corpus,
                        index=built_bge.index, encoder=bge, harness=SYN_HARNESS, created_at=T0, seed=1,
                        index_build_seconds=0.0, topic_ids=["SYN-T01"])
    assert "Represent this sentence" in a_bge.report.production_compatibility_blockers[0]


def test_multi_call_run_is_identical_across_processes(tmp_path, loaded, corpus, e5):
    run = _run(loaded, corpus, e5, _multi_for_t01)
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from datetime import datetime, timezone\n"
        "from ai.evaluation.xling.corpus import load_frozen_corpus\n"
        "from ai.evaluation.xling.dataset import load_dataset\n"
        "from ai.evaluation.xling.determinism import canonical_sha256\n"
        "from ai.evaluation.xling.encoders import FakeEncoder, PrefixScheme\n"
        "from ai.evaluation.xling.index import build_index\n"
        "from ai.evaluation.xling.layer_c import reproducible_view, run_layer_c\n"
        "from ai.evaluation.xling.model_specs import E5_SMALL\n"
        "from ai.evaluation.xling.tests.builders import SYN_HARNESS, T0, layer_c_snapshot\n"
        "from ai.evaluation.xling.tests.conftest import FIXTURE_PATH\n"
        "from ai.evaluation.xling.tests.test_multi_call import _multi_for_t01, TOPICS\n"
        "c = load_frozen_corpus(); d = load_dataset(FIXTURE_PATH, c, allow_synthetic=True)\n"
        "enc = FakeEncoder(dim=48, seed=11, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))\n"
        "built = build_index(c, enc, Path(sys.argv[1]), index_id='SYN-IDX-M', "
        "created_at=datetime(2026, 11, 19, tzinfo=timezone.utc))\n"
        "s = layer_c_snapshot(d, c, 'R-MC', TOPICS, 1, fn=_multi_for_t01)\n"
        "run = run_layer_c(run_id='R-MC', config_id='C-MC', loaded=d, corpus=c, index=built.index, encoder=enc,\n"
        "    snapshot=s, harness=SYN_HARNESS, created_at=T0, seed=1, index_build_seconds=0.0)\n"
        "print(canonical_sha256(reproducible_view(run)))\n"
    )
    out = subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path / "idx")], capture_output=True, text=True,
                         check=True, cwd=AI_PACKAGE_DIR.parent, env={**os.environ, "PYTHONHASHSEED": "31"}).stdout
    assert out.strip() == canonical_sha256(reproducible_view(run))
