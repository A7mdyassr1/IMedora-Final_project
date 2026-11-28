"""Index integrity (manifest, misalignment, interrupted saves) and duplicate documents in ingestion."""
import json
import shutil

import numpy as np
import pytest

from ai.models.rag import RAGChunk
from ai.services.rag import ingest
from ai.services.rag.vector_store import INDEX_MANIFEST, IndexIntegrityError, LocalVectorStore
from ai.tests.test_rag import VENT, build, data_dir  # noqa: F401 - data_dir is a fixture


def _store(tmp_path, n=3, dims=4):
    store = LocalVectorStore(tmp_path)
    chunks = [RAGChunk(chunk_id=f"c{i}", document_id=f"d{i % 2}", text=f"text {i}") for i in range(n)]
    store.add_documents(chunks, np.eye(n, dims).tolist())
    store.save()
    return store


def test_save_writes_a_manifest_that_load_verifies(tmp_path):
    _store(tmp_path)
    manifest = json.loads((tmp_path / INDEX_MANIFEST).read_text(encoding="utf-8"))
    assert manifest["chunks"] == 3 and manifest["dimensions"] == 4 and len(manifest["vectors_sha256"]) == 64
    assert LocalVectorStore(tmp_path).count() == 3
    assert LocalVectorStore.verify_dir(tmp_path) == {"chunks": 3, "dimensions": 4, "documents": 2, "manifest": True}


def test_an_interrupted_save_fails_closed_instead_of_misattributing_sources(tmp_path):
    """New vectors replaced, chunks.json still the old one: rows no longer belong to their chunks."""
    _store(tmp_path, n=3, dims=4)
    # Same shape, so the structural checks pass: only the manifest can tell the rows were replaced.
    np.save(tmp_path / "vectors.npy", np.flip(np.eye(3, 4), axis=0).astype(np.float32), allow_pickle=False)
    with pytest.raises(IndexIntegrityError, match="vectors_sha256"):
        LocalVectorStore(tmp_path)


@pytest.mark.parametrize("damage, message", [
    (lambda d: np.save(d / "vectors.npy", np.eye(2, 4, dtype=np.float32), allow_pickle=False), "3 chunks but 2"),
    (lambda d: (d / "chunks.json").write_text(json.dumps(
        [{"chunk_id": "c0", "document_id": "d", "text": "t"}] * 3), encoding="utf-8"), "not unique"),
    (lambda d: np.save(d / "vectors.npy", np.full((3, 4), np.nan, dtype=np.float32), allow_pickle=False), "NaN"),
    (lambda d: (d / INDEX_MANIFEST).write_text("{", encoding="utf-8"), "not valid JSON"),
    (lambda d: (d / "vectors.npy").write_bytes(b"garbage"), "could not be read"),
])
def test_damaged_indexes_are_refused(tmp_path, damage, message):
    _store(tmp_path)
    if message in ("3 chunks but 2", "not unique", "NaN"):
        (tmp_path / INDEX_MANIFEST).unlink()  # also without a manifest: the structural checks still apply
    damage(tmp_path)
    with pytest.raises(IndexIntegrityError, match=message):
        LocalVectorStore(tmp_path)


def test_an_index_written_before_manifests_still_loads(tmp_path):
    _store(tmp_path)
    (tmp_path / INDEX_MANIFEST).unlink()
    assert LocalVectorStore(tmp_path).count() == 3 and LocalVectorStore.verify_dir(tmp_path)["manifest"] is False


def test_verify_command_reports_ok_and_invalid(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    _store(data / "processed")
    monkeypatch.setenv("AI_DATA_DIR", str(data))
    from ai.config import get_settings
    get_settings.cache_clear()
    try:
        assert ingest.main(["--verify"]) == 0 and "OK index chunks=3" in capsys.readouterr().out
        (data / "processed" / "chunks.json").write_text("[]", encoding="utf-8")
        assert ingest.main(["--verify"]) == 1 and "INDEX INVALID" in capsys.readouterr().out
    finally:
        get_settings.cache_clear()


def test_a_file_with_the_same_bytes_under_another_name_is_not_indexed_twice(data_dir):  # noqa: F811
    shutil.copy(data_dir / "manuals" / "ventilator" / "vent_manual.txt", data_dir / "sops" / "vent_copy.txt")
    pipeline, _, store, _ = build(data_dir)
    report = pipeline.run()
    assert report.duplicates == [("sops/vent_copy.txt", "manuals/ventilator/vent_manual.txt")]
    assert "sops/vent_copy.txt" not in report.added and "duplicates=1" in report.summary()
    assert store.count() == 3 and report.failed == []


def test_a_previously_indexed_duplicate_is_removed(data_dir):  # noqa: F811
    (data_dir / "sops" / "vent_copy.txt").write_text(VENT + "\nextra line", encoding="utf-8")
    first = build(data_dir)
    first[0].run()
    assert "sops-vent_copy" in first[2].document_ids()
    (data_dir / "sops" / "vent_copy.txt").write_text(VENT, encoding="utf-8")  # now identical to the manual
    pipeline, _, store, processed = build(data_dir)
    report = pipeline.run()
    assert report.duplicates and "sops-vent_copy" not in store.document_ids() and store.count() == 3
    assert "sops-vent_copy" not in json.loads((processed / ingest.STATE_FILE).read_text(encoding="utf-8"))["documents"]
