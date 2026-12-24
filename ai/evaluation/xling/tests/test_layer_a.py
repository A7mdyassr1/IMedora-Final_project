"""Layer A with FakeEncoder: exact embedded text, metadata, reproducibility, empty results, unavailable inputs,
resource-failure independence, artifacts, and compatibility with pooling / G0 / scoring."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.coverage import certify_g0
from ai.evaluation.xling.encoders import EncoderError, FakeEncoder, PrefixScheme, PrefixSchemeMismatch
from ai.evaluation.xling.index import build_index
from ai.evaluation.xling.layer_a import (
    LayerAError, read_layer_a_run, reproducible_view, run_layer_a, write_layer_a_run,
)
from ai.evaluation.xling.metrics import RecordStatus, score_run
from ai.evaluation.xling.model_specs import BGE_SMALL_EN, E5_SMALL
from ai.evaluation.xling.resources import ResourceMonitor
from ai.evaluation.xling.results import EnvironmentBlock, HarnessInfo, InputVariant
from ai.evaluation.xling.tests.builders import run_pipeline

T = datetime(2026, 11, 19, tzinfo=timezone.utc)
HARNESS = HarnessInfo(git_commit="1" * 40, dirty=True, stage=3)   # SYNTHETIC placeholder commit
BGE_INSTRUCTION = "Represent this sentence for searching relevant passages: "


@pytest.fixture(scope="module")
def e5(tmp_path_factory, corpus):
    enc = FakeEncoder(dim=48, seed=2, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    return enc, build_index(corpus, enc, tmp_path_factory.mktemp("a") / "e5", index_id="SYN-IDX-E5", created_at=T)


@pytest.fixture(scope="module")
def bge(tmp_path_factory, corpus):
    enc = FakeEncoder(dim=48, seed=2, prefix_scheme=PrefixScheme.from_spec(BGE_SMALL_EN), pooling="cls")
    return enc, build_index(corpus, enc, tmp_path_factory.mktemp("b") / "bge", index_id="SYN-IDX-BGE", created_at=T)


def _run(loaded, corpus, pair, *, run_id="SYN-RUN-A7", variant=InputVariant.AR, config_id="A7", **kw):
    enc, built = pair
    kw.setdefault("created_at", T)
    return run_layer_a(run_id=run_id, config_id=config_id, variant=variant, loaded=loaded, corpus=corpus,
                       index=built.index, encoder=enc, harness=HARNESS, seed=1,
                       index_build_seconds=built.resources.elapsed_s, **kw)


def test_exact_embedded_text_and_metadata_e5(loaded, corpus, e5):
    run = _run(loaded, corpus, e5)
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    for eq in run.embedded_queries:
        assert eq.raw_text == topics[eq.topic_id].queries.AR.text
        assert eq.embedded_text == "query: " + eq.raw_text
    m = run.manifest
    assert (m.encoding.document_prefix, m.encoding.query_prefix, m.encoding.query_instruction) == ("passage: ", "query: ", None)
    assert m.model.name.startswith("SYNTHETIC-fake-encoder") and m.model.revision == e5[0].identity.revision
    assert m.index.sha256 == e5[1].index.manifest.index_sha256 and m.index.built_from_corpus_sha256 == m.corpus.sha256
    assert m.query_config.input_variant is InputVariant.AR and m.eligible_for_final_gates is False
    assert [r.topic_id for r in run.results] == sorted(topics) and all(len(r.results) == 10 for r in run.results)
    r0, q0 = run.results[0], run.embedded_queries[0]
    assert r0.embedded_text_sha256 == q0.embedded_text_sha256 and r0.query_text_sha256 == q0.query_text_sha256


def test_exact_embedded_text_bge(loaded, corpus, bge):
    run = _run(loaded, corpus, bge, variant=InputVariant.EN, config_id="A1")
    assert all(e.embedded_text == BGE_INSTRUCTION + e.raw_text for e in run.embedded_queries)
    assert run.manifest.encoding.query_instruction == BGE_INSTRUCTION and run.manifest.model.pooling == "cls"


def test_encoder_must_match_the_index(loaded, corpus, e5, bge):
    with pytest.raises(PrefixSchemeMismatch):
        _run(loaded, corpus, (bge[0], e5[1]))
    with pytest.raises(EncoderError):
        _run(loaded, corpus, (FakeEncoder(dim=48, seed=99, prefix_scheme=PrefixScheme.from_spec(E5_SMALL)), e5[1]))


def test_corpus_mismatch_is_rejected(loaded, corpus, e5):
    enc, built = e5
    foreign = built.index.__class__(manifest=built.index.manifest.model_copy(update={"corpus_sha256": "0" * 64}),
                                    chunk_ids=built.index.chunk_ids, vectors=built.index.vectors, norms=built.index.norms)
    with pytest.raises(LayerAError, match="frozen corpus"):
        _run(loaded, corpus, (enc, type(built)(index=foreign, directory=built.directory, resources=built.resources)))


def test_fake_runs_are_never_final_gate_eligible(loaded, corpus, e5):
    with pytest.raises(LayerAError, match="never be eligible"):
        _run(loaded, corpus, e5, eligible_for_final_gates=True)


def test_layer_a_is_reproducible_except_volatile_fields(loaded, corpus, e5):
    a = _run(loaded, corpus, e5)
    b = _run(loaded, corpus, e5, created_at=T + timedelta(days=1),
             environment=EnvironmentBlock(python="x", os="y", cpu="z", ram_gb=1, packages={}))
    assert reproducible_view(a) == reproducible_view(b)
    assert a.results[0].results == b.results[0].results
    assert "created_at" not in reproducible_view(a)["manifest"]
    assert all("latency_ms" not in r for r in reproducible_view(a)["results"])


def test_empty_results_are_kept_as_outcomes(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, min_score=0.9999)
    assert len(run.results) == 5 and all(r.results == () for r in run.results)
    assert run.report.n_empty_results == 5


def test_unavailable_derived_inputs_are_reported_not_invented(loaded, corpus, e5):
    run = _run(loaded, corpus, e5, variant=InputVariant.AR_MT_EN, config_id="A9")
    assert [(r.topic_id, r.derivation_id, r.query_id) for r in run.results] == \
        [("SYN-T04", "SYN-T04-AR-MT-R1-P0", "SYN-T04-AR")]
    assert run.embedded_queries[0].raw_text == "MAGNETOM MRI room safety checks before entry"
    assert {u.topic_id for u in run.report.unavailable} == {"SYN-T01", "SYN-T02", "SYN-T03", "SYN-T05"}
    from ai.evaluation.xling.layer_a import DerivationSelector
    r2 = _run(loaded, corpus, e5, variant=InputVariant.AR_MT_EN, config_id="A9", topic_ids=["SYN-T04"],
              selector=DerivationSelector(planner_repeat_id=2))
    assert r2.results[0].derivation_id == "SYN-T04-AR-MT-R2-P0"


def test_query_truncation_is_counted(tmp_path, loaded, corpus):
    enc = FakeEncoder(dim=16, max_seq_length=6, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    built = build_index(corpus, enc, tmp_path / "small", index_id="SYN-IDX-T", created_at=T)
    run = _run(loaded, corpus, (enc, built), variant=InputVariant.EN, config_id="A6")
    flags = [r.query_truncated for r in run.results]
    assert any(flags) and run.report.n_queries_truncated == sum(flags)
    assert run.manifest.index.truncated_documents == built.index.manifest.n_truncated_documents > 0


def test_resource_failure_does_not_change_results(loaded, corpus, e5):
    def broken():
        raise OSError("probe exploded")

    ok = _run(loaded, corpus, e5)
    failed = _run(loaded, corpus, e5, monitor=ResourceMonitor(reader=broken, source="broken"))
    assert reproducible_view(ok) == reproducible_view(failed)
    assert failed.manifest.resources is None
    assert failed.report.resources.peak_rss_mb is None and any("probe exploded" in e for e in failed.report.resources.errors)


def test_artifacts_round_trip_and_never_overwrite(tmp_path, loaded, corpus, e5):
    run = _run(loaded, corpus, e5)
    directory = write_layer_a_run(run, tmp_path / "run")
    manifest, results = read_layer_a_run(directory)
    assert manifest == run.manifest and results == run.results
    stored = json.loads((directory / "embedded_queries.json").read_text(encoding="utf-8"))
    assert stored[0]["embedded_text"].startswith("query: ")
    with pytest.raises(ArtifactWriteError):
        write_layer_a_run(run, tmp_path / "run")


def test_layer_a_feeds_pooling_g0_and_scoring(loaded, corpus, e5):
    a7 = _run(loaded, corpus, e5, topic_ids=["SYN-T01", "SYN-T02"])
    a6 = _run(loaded, corpus, e5, run_id="SYN-RUN-A6", variant=InputVariant.EN, config_id="A6",
              topic_ids=["SYN-T01", "SYN-T02"])
    empty = _run(loaded, corpus, e5, run_id="SYN-RUN-A8", variant=InputVariant.MIX, config_id="A8",
                 topic_ids=["SYN-T01", "SYN-T02"], min_score=0.9999)
    runs = [(r.manifest, list(r.results)) for r in (a7, a6, empty)]
    p = run_pipeline(loaded, corpus, runs)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    scores = score_run(*runs[2], cert)
    assert {r.status for r in scores.records} == {RecordStatus.EMPTY_RESULTS}
    assert set(score_run(*runs[0], cert).topics) == {"SYN-T01", "SYN-T02"}
