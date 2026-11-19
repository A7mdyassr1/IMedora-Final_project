"""Layer C repeats: preserved and traceable, per-topic summaries (mean/best/worst/sd), failed tool calls and missing
outputs counted (from the certified planner snapshot), and statistics paired at the TOPIC level."""
from statistics import fmean, stdev

import pytest

from ai.evaluation.xling.coverage import certify_g0
from ai.evaluation.xling.metrics import RecordStatus, score_run, topic_level_bootstrap, topic_level_wilcoxon
from ai.evaluation.xling.planner import PlannerResponse
from ai.evaluation.xling.pooling import PoolingError, build_pool
from ai.evaluation.xling.stats import paired_bootstrap, wilcoxon_signed_rank
from ai.evaluation.xling.tests.builders import (
    T0, doc_chunks, fixture_layer_b_snapshots, layer_c_snapshot, manifest, record, run_pipeline, scripted_query,
    search_response,
)

TOPICS = ("SYN-T01", "SYN-T02", "SYN-T04")
DOCS = {"SYN-T01": "manuals-lifepak-lifepak-20e", "SYN-T02": "sops-decommissioning-medical-devices",
        "SYN-T04": "manuals-magnetom-magnetom"}
CHUNKS = {}


def grade(judge_id, topic_id, chunk_id):
    """SYNTHETIC: the first 6 chunks of each topic's document are relevant (3), the rest not (0)."""
    return 3 if chunk_id in CHUNKS[topic_id][:6] else 0


def c1_planner(i):
    """T02 repeat 2: planner answers without searching; T02 repeat 3: no planner output at all."""
    if (i.topic_id, i.planner_repeat_id) == ("SYN-T02", 2):
        return PlannerResponse(response_text="SYNTHETIC direct answer", latency_ms=1.0)
    if (i.topic_id, i.planner_repeat_id) == ("SYN-T02", 3):
        return None
    return search_response(scripted_query(i.topic_id, i.planner_repeat_id), top_k=10)


def _rec(corpus, run_id, topic, chunks, repeat, config_id):
    return record(corpus, run_id, topic, chunks, config_id=config_id, variant="AR", repeat=repeat,
                  query_text=scripted_query(topic, repeat), call_index=0)


@pytest.fixture
def scenario(loaded, corpus):
    for t, d in DOCS.items():
        CHUNKS[t] = doc_chunks(corpus, d, 20)
    c = CHUNKS
    s1 = layer_c_snapshot(loaded, corpus, "R-C1", TOPICS, 3, fn=c1_planner)
    m1 = manifest(loaded, "R-C1", layer="C", config_id="C-AR", variant="AR", scored=TOPICS, snapshot=s1)
    r1 = [_rec(corpus, "R-C1", "SYN-T01", c["SYN-T01"][0:10], 1, "C-AR"),
          _rec(corpus, "R-C1", "SYN-T01", c["SYN-T01"][4:14], 2, "C-AR"),
          _rec(corpus, "R-C1", "SYN-T01", [], 3, "C-AR"),
          _rec(corpus, "R-C1", "SYN-T02", c["SYN-T02"][0:10], 1, "C-AR")] + \
         [_rec(corpus, "R-C1", "SYN-T04", c["SYN-T04"][i:i + 10], i + 1, "C-AR") for i in range(3)]
    s2 = layer_c_snapshot(loaded, corpus, "R-C2", TOPICS, 3)
    m2 = manifest(loaded, "R-C2", layer="C", config_id="C-AR2", variant="AR", scored=TOPICS, snapshot=s2)
    r2 = [_rec(corpus, "R-C2", t, c[t][2 + r:12 + r], r + 1, "C-AR2") for t in TOPICS for r in range(3)]
    runs = [(m1, r1, (s1,)), (m2, r2, (s2,))]
    p = run_pipeline(loaded, corpus, runs, grade_fn=grade)
    return runs, certify_g0(p.pool, p.labels, loaded, corpus, runs)


def test_every_repeat_is_preserved_and_traceable(scenario):
    runs, cert = scenario
    scores = score_run(runs[0][0], runs[0][1], cert)
    assert len(scores.records) == 9                                   # 3 topics x 3 repeats, nothing merged away
    statuses = {(r.topic_id, r.planner_repeat_id): (r.status, r.planner_status) for r in scores.records}
    assert statuses[("SYN-T01", 1)] == (RecordStatus.SCORED, "completed")
    assert statuses[("SYN-T01", 3)] == (RecordStatus.EMPTY_RESULTS, "completed")
    assert statuses[("SYN-T02", 2)] == (RecordStatus.FAILED_TOOL_CALL, "no_tool_call")
    assert statuses[("SYN-T02", 3)] == (RecordStatus.MISSING_RESULT, "missing_output")
    t1 = scores.topics["SYN-T01"]
    assert [r.planner_repeat_id for r in t1.records] == [1, 2, 3]
    assert all(r.query_id == "SYN-T01-AR" for r in t1.records)


def test_failed_tool_calls_and_missing_outputs_are_counted(scenario):
    runs, cert = scenario
    scores = score_run(runs[0][0], runs[0][1], cert)
    assert scores.counts() == {"scored": 6, "empty_results": 1, "failed_tool_call": 1, "missing_result": 1,
                               "multiple_calls_unaggregated": 0}
    t2 = scores.topics["SYN-T02"]
    assert (t2.n_expected, t2.n_scored, t2.n_failed_tool_calls, t2.n_missing_results) == (3, 1, 1, 1)
    assert cert.report.final_gate_ineligibility["R-C1"]               # a missing planner output blocks final gates
    assert any("missing planner output" in r for r in cert.report.final_gate_ineligibility["R-C1"])


def test_per_topic_summary_is_separate_from_repeats(scenario):
    runs, cert = scenario
    t1 = score_run(runs[0][0], runs[0][1], cert).topics["SYN-T01"]
    per_repeat = [r.values["recall@10"] for r in t1.records]
    assert per_repeat == [1.0, pytest.approx(2 / 6), 0.0]             # chunks 0-9, 4-13, empty; relevant = 0-5
    s = t1.summaries["recall@10"]
    assert s.mean == pytest.approx(fmean(per_repeat)) and s.best == 1.0 and s.worst == 0.0
    assert s.sd == pytest.approx(stdev(per_repeat)) and s.n_values == 3
    assert s.mean_completed == pytest.approx(fmean(per_repeat)) and s.n_completed == 3   # empty = completed failure
    t2 = score_run(runs[0][0], runs[0][1], cert).topics["SYN-T02"].summaries["recall@10"]
    assert (t2.mean, t2.worst, t2.mean_completed, t2.n_completed) == (pytest.approx(1 / 3), 0.0, 1.0, 1)


def test_single_record_topics_have_no_sd(loaded, corpus):
    chunks = doc_chunks(corpus, "manuals-lifepak-lifepak-20e", 10)
    m = manifest(loaded, "R-A", config_id="A1", variant="EN", scored=("SYN-T01",))
    runs = [(m, [record(corpus, "R-A", "SYN-T01", chunks, config_id="A1", variant="EN")])]
    p = run_pipeline(loaded, corpus, runs, grade_fn=lambda j, t, c: 2)
    s = score_run(m, runs[0][1], certify_g0(p.pool, p.labels, loaded, corpus, runs)).topics["SYN-T01"]
    assert s.n_expected == 1 and s.summaries["ndcg@10"].sd is None and s.records[0].planner_repeat_id is None


def test_bootstrap_is_paired_at_topic_level_not_repeat_level(scenario):
    runs, cert = scenario
    a = score_run(runs[0][0], runs[0][1], cert)
    b = score_run(runs[1][0], runs[1][1], cert)
    result, excluded = topic_level_bootstrap(a, b, "ndcg@10", seed=9)
    assert result.n_topics == 3 and excluded == ()                    # 3 topics, not 9 repeats
    assert result == paired_bootstrap(a.topic_means("ndcg@10"), b.topic_means("ndcg@10"), seed=9)
    w, _ = topic_level_wilcoxon(a, b, "ndcg@10")
    assert w.n_topics == 3 and w == wilcoxon_signed_rank(a.topic_means("ndcg@10"), b.topic_means("ndcg@10"))


def test_topic_level_pairing_requires_the_same_topics(scenario):
    runs, cert = scenario
    a = score_run(runs[0][0], runs[0][1], cert)
    other = type(a)(run_id="R-X", layer=a.layer, topics={k: v for k, v in a.topics.items() if k != "SYN-T04"})
    with pytest.raises(ValueError, match="pairing is by topic"):
        topic_level_bootstrap(a, other, "ndcg@10")


def test_retrieval_records_must_match_completed_planner_calls(loaded, corpus, scenario):
    runs, _ = scenario
    m1, r1, (s1,) = runs[0]
    for_failed = _rec(corpus, "R-C1", "SYN-T02", CHUNKS["SYN-T02"][:3], 2, "C-AR")   # planner did not search
    with pytest.raises(PoolingError, match="search call is planner status no_tool_call"):
        build_pool("SYN-POOL-R", T0, loaded, corpus, [(m1, r1 + [for_failed], (s1,))])
    wrong_query = [r1[0].model_copy(update={"query_text_sha256": "9" * 64})] + r1[1:]
    with pytest.raises(PoolingError, match="exact search query"):
        build_pool("SYN-POOL-R", T0, loaded, corpus, [(m1, wrong_query, (s1,))])
    with pytest.raises(PoolingError, match="exactly its own planner snapshot"):
        build_pool("SYN-POOL-R", T0, loaded, corpus, [(m1, r1)])
    with pytest.raises(PoolingError, match="belongs to run R-C2"):
        build_pool("SYN-POOL-R", T0, loaded, corpus, [(m1, r1, (runs[1][2][0],))])


def test_layer_a_scores_one_input_per_topic(loaded, corpus):
    chunks = doc_chunks(corpus, "manuals-magnetom-magnetom", 6)
    lb1, _ = fixture_layer_b_snapshots(loaded, corpus)
    texts = {"SYN-T04-AR-MT-R1-P0": "MAGNETOM MRI room safety checks before entry",
             "SYN-T04-AR-MT-R2-P0": "safety screening required before entering MAGNETOM MRI scanner room"}
    m = manifest(loaded, "R-A9", config_id="A9", variant="AR_mt_en", scored=("SYN-T04",))
    recs = [record(corpus, "R-A9", "SYN-T04", chunks, config_id="A9", variant="AR_mt_en", derivation_id=d,
                   query_text=t) for d, t in texts.items()]
    runs = [(m, recs, (lb1,))]
    p = run_pipeline(loaded, corpus, runs, grade_fn=lambda j, t, c: 1)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    with pytest.raises(ValueError, match="one input per topic"):
        score_run(m, recs, cert)
