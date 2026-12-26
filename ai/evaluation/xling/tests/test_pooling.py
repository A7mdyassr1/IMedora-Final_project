"""Pooling: top-10 merge, approved gold pages, stable dedupe, frozen self-verifying hash, linking checks."""
import copy
import json

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.pooling import PoolingError, PoolManifest, build_pool, top_chunk_ids
from ai.evaluation.xling.tests.builders import T0, doc_chunks, fixture_layer_b_snapshots, manifest, record, two_runs
from ai.evaluation.xling.tests.conftest import load_variant, topic_by_id


def test_pool_merges_top10_dedupes_and_adds_approved_gold_pages(loaded, corpus):
    runs = two_runs(loaded, corpus)
    pool = build_pool("SYN-POOL-1", T0, loaded, corpus, runs)
    t1, t2 = pool.topic("SYN-T01"), pool.topic("SYN-T02")
    lifepak = doc_chunks(corpus, "manuals-lifepak-lifepak-20e", 16)
    assert t1.run_chunk_ids == tuple(sorted(lifepak[0:15]))                 # 0-9 and 5-14 deduplicated
    gold = sorted(corpus.chunk_ids_on_page("manuals-lifepak-lifepak-20e", 128))   # p128 approved, p129 undecided
    assert t1.gold_chunk_ids == tuple(gold) and gold
    assert set(t1.chunk_ids) == set(lifepak[0:15]) | set(gold)
    assert [(g.page, g.state.value) for g in t1.gold_pages] == [(128, "approved"), (129, "missing")]
    assert t2.gold_chunk_ids == () and [g.state.value for g in t2.gold_pages] == ["missing"]
    assert [r.run_id for r in pool.runs] == ["R-A1", "R-A7"]
    assert pool.depth == 10 and pool.dataset_sha256 == loaded.sha256 and pool.dataset_synthetic


def test_only_top10_by_rank_is_pooled(loaded, corpus):
    chunks = doc_chunks(corpus, "manuals-magnetom-magnetom", 12)
    m = manifest(loaded, "R-DEEP", config_id="A6", variant="EN", top_k=12)
    rec = record(corpus, "R-DEEP", "SYN-T04", chunks, config_id="A6", variant="EN")
    pool = build_pool("SYN-POOL-2", T0, loaded, corpus, [(m, [rec])])
    assert pool.topic("SYN-T04").run_chunk_ids == tuple(sorted(chunks[:10]))
    assert top_chunk_ids(rec) == chunks[:10]


def test_pool_hash_is_reproducible_and_order_independent(loaded, corpus):
    runs = two_runs(loaded, corpus)
    a = build_pool("SYN-POOL-1", T0, loaded, corpus, runs)
    b = build_pool("SYN-POOL-1", T0, loaded, corpus, list(reversed(runs)))
    assert a.pool_sha256 == b.pool_sha256
    assert PoolManifest.model_validate_json(a.model_dump_json()).pool_sha256 == a.pool_sha256


def test_tampered_pool_manifest_is_rejected(loaded, corpus):
    pool = build_pool("SYN-POOL-1", T0, loaded, corpus, two_runs(loaded, corpus))
    raw = json.loads(pool.model_dump_json())
    raw["runs"][0]["eligible_for_final_gates"] = True
    with pytest.raises(ValidationError, match="pool_sha256 mismatch"):
        PoolManifest.model_validate(raw)
    raw = json.loads(pool.model_dump_json())
    raw["topics"][0]["chunk_ids"] = raw["topics"][0]["chunk_ids"][1:]
    with pytest.raises(ValidationError):
        PoolManifest.model_validate(raw)


def test_pool_records_run_identity_hashes(loaded, corpus):
    runs = two_runs(loaded, corpus)
    pool = build_pool("SYN-POOL-1", T0, loaded, corpus, runs)
    changed = [(runs[0][0], [r.model_copy(update={"query_tokens": 99}) for r in runs[0][1]]), runs[1]]
    other = build_pool("SYN-POOL-1", T0, loaded, corpus, changed)
    assert pool.runs[0].results_sha256 != other.runs[0].results_sha256
    assert pool.runs[0].manifest_sha256 == other.runs[0].manifest_sha256


@pytest.mark.parametrize("breaker,match", [
    (lambda m, r, c, l: (m, [r[0].model_copy(update={"run_id": "R-OTHER"})]), "belongs to run"),
    (lambda m, r, c, l: (m, [r[0].model_copy(update={"topic_id": "SYN-T99", "query_id": "SYN-T99-EN"})]),
     "topic not in the dataset"),
    (lambda m, r, c, l: (m, [r[0].model_copy(update={"query_id": "SYN-T01-AR"})]), "query_id does not match"),
    (lambda m, r, c, l: (m, [r[0], r[0]]), "duplicate record"),
    (lambda m, r, c, l: (manifest(l, "R-A1", layer="B"), r), "produces no rankings"),
])
def test_pooling_rejects_incorrectly_linked_runs(loaded, corpus, breaker, match):
    m, r = two_runs(loaded, corpus)[0]
    with pytest.raises(PoolingError, match=match):
        build_pool("SYN-POOL-X", T0, loaded, corpus, [breaker(m, r, corpus, loaded)])


def test_pooling_rejects_unknown_or_misattributed_chunks(loaded, corpus):
    m, r = two_runs(loaded, corpus)[0]
    good = r[0]
    bad_items = [dict(item.model_dump(), chunk_id="no-such-chunk") if i == 0 else item.model_dump()
                 for i, item in enumerate(good.results)]
    with pytest.raises(PoolingError, match="not in the frozen corpus"):
        build_pool("SYN-POOL-X", T0, loaded, corpus,
                   [(m, [type(good).model_validate({**good.model_dump(), "results": bad_items})])])
    wrong_page = [dict(item.model_dump(), page=(item.page or 0) + 500) if i == 0 else item.model_dump()
                  for i, item in enumerate(good.results)]
    with pytest.raises(PoolingError, match="document/page do not match"):
        build_pool("SYN-POOL-X", T0, loaded, corpus,
                   [(m, [type(good).model_validate({**good.model_dump(), "results": wrong_page})])])


def test_pooling_rejects_runs_from_another_dataset_version(tmp_path, loaded, corpus, raw_dataset):
    raw_dataset["description"] = "Synthetic Stage 1 test fixture, edited."
    other = load_variant(tmp_path, corpus, raw_dataset)
    m, r = two_runs(loaded, corpus)[0]
    with pytest.raises(PoolingError, match="different dataset version"):
        build_pool("SYN-POOL-X", T0, other, corpus, [(m, r)])


def test_pooling_rejects_duplicate_runs_and_bad_derivations(loaded, corpus):
    runs = two_runs(loaded, corpus)
    with pytest.raises(PoolingError, match="offered twice"):
        build_pool("SYN-POOL-X", T0, loaded, corpus, [runs[0], runs[0]])
    chunks = doc_chunks(corpus, "manuals-magnetom-magnetom", 3)
    m = manifest(loaded, "R-A9", config_id="A9", variant="AR_mt_en")
    good = record(corpus, "R-A9", "SYN-T04", chunks, config_id="A9", variant="AR_mt_en",
                  derivation_id="SYN-T04-AR-MT-R2-P0",
                  query_text="safety screening required before entering MAGNETOM MRI scanner room")
    lb1, _ = fixture_layer_b_snapshots(loaded, corpus)
    build_pool("SYN-POOL-X", T0, loaded, corpus, [(m, [good], (lb1,))])
    bad = good.model_copy(update={"derivation_id": "SYN-T04-AR-MT-R9-P0"})
    with pytest.raises(PoolingError, match="is not a AR_mt_en"):
        build_pool("SYN-POOL-X", T0, loaded, corpus, [(m, [bad], (lb1,))])
    with pytest.raises(PoolingError, match="was not supplied"):
        build_pool("SYN-POOL-X", T0, loaded, corpus, [(m, [good])])


def test_diagnostic_labels_do_not_change_pool_membership(tmp_path, corpus, raw_dataset, loaded):
    raw = copy.deepcopy(raw_dataset)
    for topic in raw["topics"]:
        topic["diagnostic_labels"] = {"difficulty": "hard", "lexical_overlap_en": "low", "notes": "changed"}
    other = load_variant(tmp_path, corpus, raw)
    a = build_pool("SYN-POOL-1", T0, loaded, corpus, two_runs(loaded, corpus))
    b = build_pool("SYN-POOL-1", T0, other, corpus, two_runs(other, corpus))
    assert a.topics == b.topics


