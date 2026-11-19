"""Isolated evaluation index and deterministic cosine retrieval (FakeEncoder only)."""
import builtins
import io
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.constants import AI_PACKAGE_DIR, CORPUS_SHA256
from ai.evaluation.xling.encoders import EncodingSession, FakeEncoder, PrefixScheme
from ai.evaluation.xling.index import (
    MANIFEST_FILE, VECTORS_FILE, EvalIndexError, IndexManifest, build_index, load_index, read_build_resources,
)
from ai.evaluation.xling.model_specs import E5_SMALL
from ai.evaluation.xling.retrieval import cosine_search, rank_scores

T = datetime(2026, 11, 19, tzinfo=timezone.utc)
PROD = AI_PACKAGE_DIR / "data"


@pytest.fixture(scope="module")
def e5_fake():
    return FakeEncoder(dim=48, seed=1, prefix_scheme=PrefixScheme.from_spec(E5_SMALL))


@pytest.fixture(scope="module")
def built(tmp_path_factory, corpus, e5_fake):
    return build_index(corpus, e5_fake, tmp_path_factory.mktemp("idx") / "index", index_id="SYN-IDX-1", created_at=T)


# ---- index ----------------------------------------------------------------------------------------------------
def test_index_covers_corpus_in_stable_chunk_order(built, corpus):
    m = built.index.manifest
    assert list(m.chunk_ids) == sorted(corpus.chunks) and m.chunk_count == 4372
    assert built.index.chunk_ids == m.chunk_ids and len(built.index.vectors) == 4372


def test_index_manifest_records_identity_and_build(built, e5_fake):
    m = built.index.manifest
    assert m.corpus_sha256 == CORPUS_SHA256 and m.encoder == e5_fake.identity
    assert m.encoder.prefix_scheme.document_prefix == "passage: " and m.encoder.embedding_dim == 48
    assert (m.build.dtype, m.build.byte_order, m.build.ordering) == ("float32", "little", "chunk_id_ascending")
    assert m.vectors_bytes == 4372 * 48 * 4
    assert sorted(p.name for p in built.directory.iterdir()) == ["build_resources.json", MANIFEST_FILE, VECTORS_FILE]
    assert read_build_resources(built.directory).elapsed_s >= 0


def test_embedded_document_text_includes_prefix(built, corpus, e5_fake):
    from ai.evaluation.xling.determinism import canonical_sha256
    texts = ["passage: " + corpus.chunks[c].text for c in built.index.chunk_ids]
    assert built.index.manifest.embedded_documents_sha256 == canonical_sha256(texts)


def test_rebuild_is_reproducible(tmp_path, corpus, e5_fake, built):
    again = build_index(corpus, e5_fake, tmp_path / "again", index_id="SYN-IDX-1", created_at=T)
    assert again.index.manifest == built.index.manifest
    assert again.index.vectors == built.index.vectors


def test_reload_round_trip(built, corpus):
    assert load_index(built.directory, corpus) == built.index


def test_never_overwrites_or_writes_inside_ai(tmp_path, corpus, built, e5_fake):
    with pytest.raises(ArtifactWriteError, match="never reused"):
        build_index(corpus, e5_fake, built.directory, index_id="SYN-IDX-1", created_at=T)
    target = PROD / "processed" / "xling-eval-index"
    with pytest.raises(ArtifactWriteError, match="inside the ai/ package tree"):
        build_index(corpus, e5_fake, target, index_id="SYN-IDX-X", created_at=T)
    assert not target.exists()


def test_production_index_is_never_opened(tmp_path, corpus, e5_fake, monkeypatch):
    opened = []
    real_open, real_io_open = builtins.open, io.open

    def spy(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def io_spy(file, *args, **kwargs):
        opened.append(str(file))
        return real_io_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", io_spy)
    b = build_index(corpus, e5_fake, tmp_path / "iso", index_id="SYN-IDX-2", created_at=T)
    cosine_search(b.index, EncodingSession(e5_fake).queries(["daily test"])[0].vector, 10)
    monkeypatch.undo()
    assert opened, "spy did not observe any file access"
    from pathlib import Path as _P
    production = {(PROD / "processed" / n).resolve() for n in ("vectors.npy", "ingest_state.json", "chunks.json")}
    production.add((PROD / "manifest.json").resolve())
    touched = {_P(p).resolve() for p in opened} & production
    assert not touched, f"evaluation index touched production files: {touched}"


def test_production_processed_dir_is_not_an_evaluation_index(corpus):
    with pytest.raises(EvalIndexError, match="not a complete evaluation index"):
        load_index(PROD / "processed", corpus)


def test_tampered_vectors_are_rejected(tmp_path, corpus, e5_fake):
    b = build_index(corpus, e5_fake, tmp_path / "t", index_id="SYN-IDX-3", created_at=T)
    path = b.directory / VECTORS_FILE
    data = bytearray(path.read_bytes())
    data[0] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(EvalIndexError, match="altered or truncated"):
        load_index(b.directory, corpus)


def test_tampered_or_foreign_manifest_is_rejected(tmp_path, corpus, built):
    raw = json.loads((built.directory / MANIFEST_FILE).read_text(encoding="utf-8"))
    for change in ({"corpus_sha256": "0" * 64}, {"chunk_count": 10}, {"n_truncated_documents": 3}):
        with pytest.raises(ValidationError):
            IndexManifest.model_validate({**raw, **change})
    raw["chunk_ids"] = list(reversed(raw["chunk_ids"]))
    with pytest.raises(ValidationError):
        IndexManifest.model_validate(raw)


def test_document_truncation_is_accounted(tmp_path, corpus):
    enc = FakeEncoder(dim=16, max_seq_length=120)
    b = build_index(corpus, enc, tmp_path / "trunc", index_id="SYN-IDX-4", created_at=T)
    tokens = {c: r.token_count for c, r in zip(sorted(corpus.chunks), enc.encode([corpus.chunks[c].text
                                                                                for c in sorted(corpus.chunks)]))}
    expected = sorted(c for c, n in tokens.items() if n > 120)
    m = b.index.manifest
    assert expected and list(m.truncated_chunk_ids) == expected and m.n_truncated_documents == len(expected)
    assert m.document_tokens.max == max(tokens.values())


# ---- retrieval ------------------------------------------------------------------------------------------------
def test_ties_break_by_chunk_id_regardless_of_input_order():
    scores = [("c", 0.5), ("a", 0.5), ("b", 0.9), ("d", 0.5)]
    for order in (scores, list(reversed(scores))):
        assert [(h.rank, h.chunk_id) for h in rank_scores(order, 3)] == [(1, "b"), (2, "a"), (3, "c")]


def test_top_k_min_score_and_empty_results():
    scores = [("a", 0.2), ("b", 0.1)]
    assert [h.chunk_id for h in rank_scores(scores, 1)] == ["a"]
    assert rank_scores(scores, 5, min_score=0.15)[0].score == 0.2
    assert rank_scores(scores, 5, min_score=0.99) == []
    with pytest.raises(ValueError):
        rank_scores(scores, 0)
    with pytest.raises(ValueError):
        rank_scores([("a", float("nan"))], 1)
    with pytest.raises(ValueError):
        rank_scores([("a", 0.1), ("a", 0.2)], 1)


def test_cosine_search_finds_the_identical_document(built, corpus, e5_fake):
    target = built.index.chunk_ids[1234]
    doc_vector = EncodingSession(e5_fake).documents([corpus.chunks[target].text])[0].vector
    hits = cosine_search(built.index, doc_vector, 5)
    assert hits[0].score == pytest.approx(1.0, abs=1e-6)
    same = [h.chunk_id for h in hits if h.score == pytest.approx(hits[0].score, abs=1e-12)]
    assert target in same and same == sorted(same)
    assert cosine_search(built.index, doc_vector, 5) == hits             # deterministic
    with pytest.raises(ValueError, match="dimension"):
        cosine_search(built.index, doc_vector[:10], 5)
