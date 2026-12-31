"""Layer C end-to-end (fixture planner + FakeEncoder isolated retrieval), and G0 planner-snapshot integrity."""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.bindings import RunBundle
from ai.evaluation.xling.coverage import G0Failure, certify_g0, check_g0
from ai.evaluation.xling.determinism import canonical_sha256
from ai.evaluation.xling.encoders import FakeEncoder, PrefixScheme
from ai.evaluation.xling.index import build_index
from ai.evaluation.xling.layer_a import run_layer_a
from ai.evaluation.xling.layer_c import (
    LayerCError, bundle, read_layer_c_bundle, reproducible_view, run_layer_c, write_layer_c_run,
)
from ai.evaluation.xling.metrics import RecordStatus, score_run
from ai.evaluation.xling.model_specs import E5_SMALL
from ai.evaluation.xling.planner import (
    FixturePlanner, PlannerStatus, execute_planner, load_planner_fixture, p0_prompt_identity, sha256_text,
)
from ai.evaluation.xling.pooling import PoolingError, build_pool
from ai.evaluation.xling.results import HarnessInfo, InputVariant
from ai.evaluation.xling.tests.builders import (
    PLANNER_FIXTURE, SYN_HARNESS, T0, fixture_layer_b_snapshots, layer_c_snapshot, run_pipeline, search_response,
)
from ai.evaluation.xling.constants import AI_PACKAGE_DIR

PLANNER = FixturePlanner(load_planner_fixture(PLANNER_FIXTURE))
TOPICS = ("SYN-T01", "SYN-T02", "SYN-T04")
IDX_T = datetime(2026, 11, 19, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def e5(tmp_path_factory, corpus):
    enc = FakeEncoder(dim=48, seed=5, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    return enc, build_index(corpus, enc, tmp_path_factory.mktemp("c") / "idx", index_id="SYN-IDX-C", created_at=IDX_T)


def _snapshot(loaded, corpus, variant, repeats, topics, run_id, created_at=T0):
    return execute_planner(layer="C", run_id=run_id, snapshot_id=f"SNAP-{run_id}", loaded=loaded, corpus=corpus,
                           planner=PLANNER, prompt=p0_prompt_identity(), input_variant=variant, repeats=repeats,
                           harness=SYN_HARNESS, created_at=created_at, topic_ids=list(topics))


def _layer_c(loaded, corpus, e5, variant=InputVariant.AR, repeats=3, topics=TOPICS, run_id=None, snapshot=None, **kw):
    run_id = run_id or f"R-C-{variant.value}"
    snapshot = snapshot or _snapshot(loaded, corpus, variant, repeats, topics, run_id)
    enc, built = e5
    return run_layer_c(run_id=run_id, config_id=f"C-{variant.value}", loaded=loaded, corpus=corpus,
                       index=built.index, encoder=enc, snapshot=snapshot, harness=SYN_HARNESS, created_at=T0, seed=1,
                       index_build_seconds=built.resources.elapsed_s, **kw)


# ---- end-to-end flow -----------------------------------------------------------------------------------------
def test_every_expected_key_has_a_trace_with_its_status(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5)
    st = {(t.topic_id, t.planner_repeat_id): (t.planner_status, t.repeat_status) for t in run.traces}
    assert len(run.traces) == 9 and set(st) == {(t, r) for t in TOPICS for r in (1, 2, 3)}
    assert st[("SYN-T01", 1)] == ("completed", "scored")
    assert st[("SYN-T01", 3)] == ("no_tool_call", "failed_tool_call")
    assert st[("SYN-T02", 2)] == ("invalid_tool_call", "failed_tool_call")
    assert st[("SYN-T02", 3)] == ("missing_output", "missing_result")
    assert run.report.counts == {"scored": 6, "empty_results": 0, "failed_tool_call": 2, "missing_result": 1,
                                 "multiple_calls_unaggregated": 0}
    assert len(run.results) == 6                                       # one record per executed search call


def test_tool_argument_is_exactly_the_retriever_query(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5)
    traces = {(t.topic_id, t.planner_repeat_id): t for t in run.traces}
    for r in run.results:
        trace = traces[(r.topic_id, r.planner_repeat_id)]
        call = next(c for c in trace.calls if c.call_index == r.search_call_index)
        planned = next(c for c in run.snapshot.record(r.topic_id, r.planner_repeat_id).search_calls
                       if c.call_index == r.search_call_index)
        assert call.retriever_query == planned.query == call.arguments["query"].strip()
        assert r.query_text_sha256 == sha256_text(call.retriever_query) == call.retriever_query_sha256
        assert call.embedded_text == "query: " + call.retriever_query
        assert r.embedded_text_sha256 == sha256_text(call.embedded_text)
        assert [c for c, _ in call.ranking] == [h.chunk_id for h in r.results]
        assert [x for _, x in call.ranking] == [h.score for h in r.results]
        assert len(r.results) <= call.effective_top_k
    passthrough = traces[("SYN-T01", 2)].calls[0]                       # Arabic left untranslated: used as-is
    assert passthrough.retriever_query == "كيف أجري الاختبار الذاتي اليومي LIFEPAK 20e"
    assert passthrough.query_language == "mixed" and passthrough.tool_name == "search_documents"


def test_requested_top_k_is_honoured_and_recorded(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5)
    calls = {(t.topic_id, t.planner_repeat_id): t.calls[0] for t in run.traces if t.calls}
    requested = calls[("SYN-T01", 1)]                                   # planner asked for top_k=5
    assert (requested.requested_top_k, requested.validated_top_k, requested.effective_top_k) == (5, 5, 5)
    assert len(requested.ranking) == 5
    default = calls[("SYN-T02", 1)]                                     # no top_k: production default 5
    assert (default.requested_top_k, default.effective_top_k) == (None, 5) and len(default.ranking) == 5


def test_missing_output_is_never_substituted(loaded, corpus, e5):
    ar = _layer_c(loaded, corpus, e5)
    assert not [r for r in ar.results if (r.topic_id, r.planner_repeat_id) == ("SYN-T02", 3)]
    mix = _layer_c(loaded, corpus, e5, variant=InputVariant.MIX, repeats=1)
    t4 = next(t for t in mix.traces if t.topic_id == "SYN-T04")
    assert (t4.planner_status, t4.repeat_status, t4.calls) == ("missing_output", "missing_result", ())
    assert all(r.variant is InputVariant.MIX for r in mix.results)


def test_en_ar_mix_are_independent_runs(loaded, corpus, e5):
    runs = {v: _layer_c(loaded, corpus, e5, variant=v, repeats=1) for v in (InputVariant.EN, InputVariant.AR,
                                                                              InputVariant.MIX)}
    for v, run in runs.items():
        assert run.snapshot.input_variant == v.value and run.manifest.query_config.input_variant is v
        assert {r.variant for r in run.results} <= {v} and {r.query_id[-len(v.value):] for r in run.results} <= {v.value}
        assert all(t.user_message == getattr(next(x for x in loaded.dataset.topics if x.topic_id == t.topic_id).queries,
                                             v.value).text for t in run.traces)
    assert len({r.snapshot.snapshot_sha256 for r in runs.values()}) == 3


def test_empty_retrieval_is_kept(loaded, corpus, e5):
    snap = layer_c_snapshot(loaded, corpus, "R-C-AR", TOPICS, 1,
                            fn=lambda i: search_response("daily auto test", min_score=1.0))
    run = _layer_c(loaded, corpus, e5, snapshot=snap)
    assert run.report.counts["empty_results"] == 3 and all(r.results == () for r in run.results)
    assert all(t.calls[0].effective_min_score == 1.0 for t in run.traces)


def test_blockers_and_eligibility_and_filters(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5)
    assert run.manifest.eligible_for_final_gates is False
    assert "fake encoder (SYNTHETIC)" in run.report.final_gate_blockers
    assert not any("does not apply" in b for b in run.report.final_gate_blockers)    # filters are reproduced
    filtered = next(t for t in run.traces if (t.topic_id, t.planner_repeat_id) == ("SYN-T04", 3)).calls[0]
    assert filtered.filters == {"device_category": "magnetom"} and filtered.n_candidates == 152
    assert filtered.ranking and all(corpus.chunks[c].document_id == "manuals-magnetom-magnetom"
                                    for c, _ in filtered.ranking)


def test_layer_c_refuses_foreign_or_tampered_snapshots(loaded, corpus, e5):
    snap = _snapshot(loaded, corpus, InputVariant.AR, 1, TOPICS, "R-C-AR")
    with pytest.raises(LayerCError, match="own planner snapshot"):
        _layer_c(loaded, corpus, e5, run_id="R-C-OTHER", snapshot=snap)
    layer_b = execute_planner(layer="B", run_id="R-C-AR", snapshot_id="S", loaded=loaded, corpus=corpus,
                              planner=PLANNER, prompt=p0_prompt_identity(), input_variant=InputVariant.AR,
                              repeats=1, harness=SYN_HARNESS, created_at=T0, topic_ids=list(TOPICS))
    with pytest.raises(LayerCError, match="own planner snapshot"):
        _layer_c(loaded, corpus, e5, snapshot=layer_b)
    with pytest.raises(LayerCError, match="modified"):
        _layer_c(loaded, corpus, e5, snapshot=snap.model_copy(update={"repeats": 2}))
    enc, built = e5
    with pytest.raises(LayerCError, match="harness revision"):
        run_layer_c(run_id="R-C-AR", config_id="C", loaded=loaded, corpus=corpus, index=built.index, encoder=enc,
                    snapshot=snap, harness=HarnessInfo(git_commit="2" * 40, dirty=False, stage=4), created_at=T0,
                    seed=1, index_build_seconds=0.0)


# ---- pool / G0 / scoring integration ---------------------------------------------------------------------------
@pytest.fixture
def integrated(loaded, corpus, e5):
    c_runs = [_layer_c(loaded, corpus, e5, variant=v, repeats=r)
              for v, r in ((InputVariant.AR, 3), (InputVariant.EN, 1), (InputVariant.MIX, 1))]
    lb1, _ = fixture_layer_b_snapshots(loaded, corpus)
    enc, built = e5
    a9 = run_layer_a(run_id="R-A9", config_id="A9", variant=InputVariant.AR_MT_EN, loaded=loaded, corpus=corpus,
                     index=built.index, encoder=enc, harness=SYN_HARNESS, created_at=T0, seed=1,
                     index_build_seconds=0.0, topic_ids=["SYN-T04"])
    bundles = [bundle(r) for r in c_runs] + [RunBundle(a9.manifest, a9.results, (lb1,))]
    p = run_pipeline(loaded, corpus, bundles)
    return c_runs, bundles, p


def test_pool_g0_and_scores_are_bound_to_the_snapshots(loaded, corpus, integrated):
    c_runs, bundles, p = integrated
    by_run = {r.run_id: r for r in p.pool.runs}
    for b in bundles:
        assert by_run[b.run_id].planner_snapshot_sha256s == b.snapshot_sha256s()
    cert = certify_g0(p.pool, p.labels, loaded, corpus, bundles)
    ar_run = c_runs[0]
    scores = score_run(ar_run.manifest, ar_run.results, cert)
    counts = scores.counts()
    assert counts == {"scored": 6, "empty_results": 0, "failed_tool_call": 2, "missing_result": 1,
                      "multiple_calls_unaggregated": 0}
    assert counts == ar_run.report.counts
    reasons = cert.report.final_gate_ineligibility
    assert all(reasons[b.run_id] for b in bundles) and not cert.report.eligible_for_final_gates("R-C-AR")
    assert any("missing planner output" in x for x in reasons["R-C-AR"])
    assert any("synthetic (fixture) planner" in x for x in reasons["R-A9"])   # producer snapshot blockers propagate


def _g0_problems(loaded, corpus, p, bundles):
    return " | ".join(check_g0(p.pool, p.labels, loaded, corpus, bundles).problems)


def test_g0_detects_modified_snapshot(loaded, corpus, integrated):
    _, bundles, p = integrated
    b = bundles[0]
    edited = b.planner_snapshots[0].model_copy(update={"snapshot_id": "SNAP-EDITED"})
    problems = _g0_problems(loaded, corpus, p, [RunBundle(b.manifest, b.results, (edited,))] + bundles[1:])
    assert "modified after it was frozen" in problems


def test_g0_detects_swapped_snapshot(loaded, corpus, integrated):
    _, bundles, p = integrated
    b = bundles[0]
    rerun = _snapshot(loaded, corpus, InputVariant.AR, 3, TOPICS, b.run_id, created_at=T0 + timedelta(seconds=1))
    problems = _g0_problems(loaded, corpus, p, [RunBundle(b.manifest, b.results, (rerun,))] + bundles[1:])
    assert "differ from the ones bound into the pool" in problems


@pytest.mark.parametrize("snapshots,match", [
    (lambda b, others: (), "exactly its own planner snapshot"),
    (lambda b, others: (b.planner_snapshots[0], b.planner_snapshots[0]), "bundled twice"),
    (lambda b, others: (others[1].planner_snapshots[0],), "belongs to run"),
])
def test_g0_detects_missing_duplicate_or_mismatched_snapshot(loaded, corpus, integrated, snapshots, match):
    _, bundles, p = integrated
    b = bundles[0]
    problems = _g0_problems(loaded, corpus, p, [RunBundle(b.manifest, b.results, snapshots(b, bundles))] + bundles[1:])
    assert match in problems


def test_g0_detects_results_changed_after_pooling(loaded, corpus, integrated):
    _, bundles, p = integrated
    b = bundles[0]
    report = check_g0(p.pool, p.labels, loaded, corpus,
                      [RunBundle(b.manifest, b.results[1:], b.planner_snapshots)] + bundles[1:])
    assert not report.passed and any("stale" in x for x in report.problems)
    assert any("instrumentation gap" in x for x in report.final_gate_ineligibility["R-C-AR"])


def test_g0_requires_layer_b_provenance_for_derived_queries(loaded, corpus, integrated):
    _, bundles, p = integrated
    a = bundles[-1]
    problems = _g0_problems(loaded, corpus, p, bundles[:-1] + [RunBundle(a.manifest, a.results, ())])
    assert "was not supplied" in problems
    _, lb_p1 = fixture_layer_b_snapshots(loaded, corpus)
    problems = _g0_problems(loaded, corpus, p, bundles[:-1] + [RunBundle(a.manifest, a.results, (lb_p1,))])
    assert "was not supplied" in problems and "does not use" in problems


def test_g0_detects_stale_dataset_binding(tmp_path, loaded, corpus, raw_dataset, integrated):
    from ai.evaluation.xling.tests.conftest import load_variant
    _, bundles, p = integrated
    raw_dataset["description"] = "Synthetic Stage 1 test fixture, edited after the planner ran."
    other = load_variant(tmp_path, corpus, raw_dataset)
    problems = _g0_problems(other, corpus, p, bundles)
    assert "different dataset version" in problems


def test_instrumentation_gap_blocks_eligibility_but_is_scored(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5, repeats=1)
    dropped = next(r for r in run.results if r.topic_id == "SYN-T01")
    gapped = RunBundle(run.manifest, tuple(r for r in run.results if r is not dropped), (run.snapshot,))
    p = run_pipeline(loaded, corpus, [gapped])
    cert = certify_g0(p.pool, p.labels, loaded, corpus, [gapped])
    assert any("instrumentation gap" in x for x in cert.report.final_gate_ineligibility[run.manifest.run_id])
    scores = score_run(gapped.manifest, gapped.results, cert)
    rec = scores.topics["SYN-T01"].records[0]
    assert (rec.status, rec.planner_status) == (RecordStatus.MISSING_RESULT, "completed")


def test_pooling_refuses_unbound_layer_c_runs(loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5, repeats=1)
    with pytest.raises(PoolingError, match="exactly its own planner snapshot"):
        build_pool("P", T0, loaded, corpus, [(run.manifest, run.results)])


# ---- reproducibility and artifacts ------------------------------------------------------------------------------
def test_reproducible_view_and_cross_process_determinism(tmp_path, loaded, corpus, e5):
    a = _layer_c(loaded, corpus, e5)
    b = _layer_c(loaded, corpus, e5, snapshot=_snapshot(loaded, corpus, InputVariant.AR, 3, TOPICS, "R-C-AR",
                                                        created_at=T0 + timedelta(hours=5)))
    assert reproducible_view(a) == reproducible_view(b)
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
        "from ai.evaluation.xling.planner import FixturePlanner, execute_planner, load_planner_fixture, p0_prompt_identity\n"
        "from ai.evaluation.xling.results import InputVariant\n"
        "from ai.evaluation.xling.tests.builders import PLANNER_FIXTURE, SYN_HARNESS, T0\n"
        "from ai.evaluation.xling.tests.conftest import FIXTURE_PATH\n"
        "c = load_frozen_corpus(); d = load_dataset(FIXTURE_PATH, c, allow_synthetic=True)\n"
        "enc = FakeEncoder(dim=48, seed=5, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))\n"
        "built = build_index(c, enc, Path(sys.argv[1]), index_id='SYN-IDX-C', created_at=datetime(2026, 11, 19, tzinfo=timezone.utc))\n"
        "s = execute_planner(layer='C', run_id='R-C-AR', snapshot_id='SNAP-R-C-AR', loaded=d, corpus=c,\n"
        "    planner=FixturePlanner(load_planner_fixture(PLANNER_FIXTURE)), prompt=p0_prompt_identity(),\n"
        "    input_variant=InputVariant.AR, repeats=3, harness=SYN_HARNESS, created_at=T0,\n"
        "    topic_ids=['SYN-T01', 'SYN-T02', 'SYN-T04'])\n"
        "run = run_layer_c(run_id='R-C-AR', config_id='C-AR', loaded=d, corpus=c, index=built.index, encoder=enc,\n"
        "    snapshot=s, harness=SYN_HARNESS, created_at=T0, seed=1, index_build_seconds=0.0)\n"
        "print(canonical_sha256(reproducible_view(run)))\n"
    )
    out = subprocess.run([sys.executable, "-B", "-c", code, str(tmp_path / "idx2")], capture_output=True, text=True,
                         check=True, cwd=AI_PACKAGE_DIR.parent, env={**os.environ, "PYTHONHASHSEED": "777"}).stdout.strip()
    assert out == canonical_sha256(reproducible_view(a))


def test_artifacts_round_trip_and_never_overwrite(tmp_path, loaded, corpus, e5):
    run = _layer_c(loaded, corpus, e5)
    directory = write_layer_c_run(run, tmp_path / "lc")
    back = read_layer_c_bundle(directory)
    assert back == bundle(run)
    with pytest.raises(ArtifactWriteError):
        write_layer_c_run(run, tmp_path / "lc")
    p = run_pipeline(loaded, corpus, [back])
    certify_g0(p.pool, p.labels, loaded, corpus, [back])               # a bundle read from disk certifies
    with pytest.raises(G0Failure):
        certify_g0(p.pool, p.labels, loaded, corpus, [(back.manifest, back.results)])


def test_planner_status_values_are_exhaustive():
    assert {s.value for s in PlannerStatus} == {"completed", "no_tool_call", "invalid_tool_call", "missing_output"}
