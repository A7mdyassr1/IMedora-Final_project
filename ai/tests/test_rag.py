"""
Phase AI-6 tests: chunking, embeddings, vector store, ingestion, retrieval, RAG tools.

Run with:
    python -m pytest ai/tests/test_rag.py -v
"""
import json
from pathlib import Path
from typing import List

import pytest

from ai.models.rag import RAGChunk
from ai.services.data.mock_provider import MockDataProvider
from ai.services.rag import factory as rag_factory
from ai.services.rag.chunker import split_text
from ai.services.rag.embeddings import MockEmbeddingService
from ai.services.rag.ingest import (
    IngestionPipeline, discover, load_manifest, load_registry, scaffold_manifest,
)
from ai.services.rag.retriever import RAGRetriever
from ai.services.rag.vector_store import LocalVectorStore
from ai.tools.registry import build_registry


# ---------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------
def make_pdf(path: Path, pages: List[str]) -> None:
    """Writes a minimal valid text PDF (no extra dependency needed to build one)."""
    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(n)) + f"] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET"
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> >> >>")
        objs.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs):
        offsets.append(len(out))
        out += f"{i + 1} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    path.write_bytes(out)


VENT = "Ventilator leak alarm: check the breathing circuit connections and the exhalation valve for cracks."
CT = "CT scanner calibration: run the air calibration every morning and scan the quality assurance phantom."
SOP = "Preventive maintenance programme: schedule inspections and keep a record of every corrective repair."


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "data"
    (d / "manuals" / "ventilator").mkdir(parents=True)
    (d / "manuals" / "ct-scanner").mkdir(parents=True)
    (d / "sops").mkdir()
    (d / "manuals" / "ventilator" / "vent_manual.txt").write_text(VENT, encoding="utf-8")
    (d / "manuals" / "ct-scanner" / "ct_manual.md").write_text(CT, encoding="utf-8")
    (d / "sops" / "who_maintenance.txt").write_text(SOP, encoding="utf-8")
    return d


def build(data_dir, **kw):
    processed = data_dir / "processed"
    embedder, store = MockEmbeddingService(256), LocalVectorStore(processed)
    pipeline = IngestionPipeline(data_dir, processed, embedder, store, **kw)
    return pipeline, embedder, store, processed


# ---------------------------------------------------------------------
# chunker
# ---------------------------------------------------------------------
def test_short_text_is_one_chunk_and_empty_text_is_none():
    assert split_text("hello world", 100, 10) == ["hello world"]
    assert split_text("   \n  ", 100, 10) == []


def test_long_text_is_split_with_overlap_and_nothing_is_lost():
    text = " ".join(f"word{i}" for i in range(400))
    chunks = split_text(text, 200, 40)
    assert len(chunks) > 5
    assert all(0 < len(c) <= 200 for c in chunks)
    assert all(f"word{i}" in " ".join(chunks) for i in range(400))
    assert chunks[0].split()[-1] in chunks[1]  # overlap carries context across the boundary


def test_chunks_prefer_paragraph_boundaries():
    text = ("A" * 150 + "\n\n" + "B" * 150)
    first = split_text(text, 200, 20)[0]
    assert first == "A" * 150


def test_chunker_rejects_bad_parameters():
    with pytest.raises(ValueError):
        split_text("x", 100, 100)
    with pytest.raises(ValueError):
        split_text("x", 0, 0)


# ---------------------------------------------------------------------
# embeddings
# ---------------------------------------------------------------------
def test_mock_embeddings_are_deterministic_normalised_and_sized():
    e = MockEmbeddingService(128)
    a, b = e.embed_text("ventilator leak alarm"), e.embed_text("ventilator leak alarm")
    assert a == b and len(a) == 128
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6
    assert e.embed_documents(["x y", "z"]) == [e.embed_text("x y"), e.embed_text("z")]


def test_similar_text_scores_higher_than_unrelated_text():
    e = MockEmbeddingService(512)
    q = e.embed_text("ventilator alarm")
    dot = lambda u, v: sum(x * y for x, y in zip(u, v))  # noqa: E731
    assert dot(q, e.embed_text("the ventilator raised an alarm")) > dot(q, e.embed_text("MRI helium level"))


def test_empty_text_embeds_to_zeros_without_error():
    assert set(MockEmbeddingService(64).embed_text("")) == {0.0}


# ---------------------------------------------------------------------
# vector store
# ---------------------------------------------------------------------
def _chunk(cid, doc, text="t", **meta):
    return RAGChunk(chunk_id=cid, document_id=doc, text=text, metadata=meta)


def test_store_search_ranks_by_similarity():
    s = LocalVectorStore()
    s.add_documents([_chunk("a", "d1"), _chunk("b", "d1")], [[1, 0, 0], [0, 1, 0]])
    hits = s.search_with_scores([0.9, 0.1, 0], top_k=2)
    assert [c.chunk_id for c, _ in hits] == ["a", "b"] and hits[0][1] > hits[1][1]
    assert [c.chunk_id for c in s.search([0, 1, 0], top_k=1)] == ["b"]


def test_store_filters_are_normalised_and_applied_before_top_k():
    s = LocalVectorStore()
    s.add_documents(
        [_chunk("a", "d1", device_category="CT Scanner"), _chunk("b", "d2", device_category="Ventilator")],
        [[1, 0], [0.99, 0.1]],
    )
    hits = s.search_with_scores([1, 0], top_k=1, filters={"device_category": "ct_scanner"})
    assert [c.chunk_id for c, _ in hits] == ["a"]
    assert s.search([1, 0], top_k=5, filters={"device_category": "mri"}) == []


def test_store_delete_update_and_validation():
    s = LocalVectorStore()
    s.add_documents([_chunk("a", "d1"), _chunk("b", "d2")], [[1, 0], [0, 1]])
    with pytest.raises(ValueError):
        s.add_documents([_chunk("a", "d1")], [[1, 0]])  # duplicate id
    with pytest.raises(ValueError):
        s.add_documents([_chunk("c", "d3")], [[1, 0, 0]])  # wrong size
    s.update(_chunk("a", "d1", text="new"), [0, 1])
    assert s.search([0, 1], top_k=1)[0].chunk_id in {"a", "b"} and s.count() == 2
    s.delete("d1")
    assert s.document_ids() == ["d2"]
    s.delete("never-existed")
    assert s.count() == 1


def test_empty_store_search_returns_nothing():
    assert LocalVectorStore().search([1, 0]) == []


def test_store_round_trips_through_disk(tmp_path):
    s = LocalVectorStore(tmp_path)
    s.add_documents([_chunk("a", "d1", device_category="x")], [[1, 0]])
    s.save()
    again = LocalVectorStore(tmp_path)
    assert again.count() == 1 and again.search([1, 0])[0].metadata == {"device_category": "x"}


# ---------------------------------------------------------------------
# ingestion
# ---------------------------------------------------------------------
def test_first_run_indexes_every_supported_file(data_dir):
    (data_dir / "manuals" / "ventilator" / "ignore.docx").write_text("x")
    (data_dir / "manuals" / "ventilator" / ".gitkeep").write_text("")
    pipeline, *_ = build(data_dir)
    report = pipeline.run()
    assert sorted(report.added) == [
        "manuals/ct-scanner/ct_manual.md", "manuals/ventilator/vent_manual.txt", "sops/who_maintenance.txt"]
    assert report.failed == [] and report.chunks_added == 3


def test_rerun_skips_unchanged_files(data_dir):
    build(data_dir)[0].run()
    again = build(data_dir)[0].run()  # brand-new objects: state comes from disk
    assert len(again.skipped) == 3 and not again.added and not again.updated and again.chunks_added == 0


def test_changed_file_replaces_its_old_chunks(data_dir):
    pipeline, embedder, store, _ = build(data_dir)
    pipeline.run()
    (data_dir / "manuals" / "ventilator" / "vent_manual.txt").write_text(
        "Ventilator oxygen cell: calibrate the oxygen sensor monthly.", encoding="utf-8")
    report = pipeline.run()
    assert report.updated == ["manuals/ventilator/vent_manual.txt"]
    texts = [c.text for c, _ in store.search_with_scores(embedder.embed_text("ventilator"), 10)]
    assert any("oxygen cell" in t for t in texts) and not any("exhalation valve" in t for t in texts)


def test_metadata_comes_from_the_manifest_and_manual_folders_only(data_dir):
    (data_dir / "manifest.json").write_text(json.dumps({
        "manuals\\ventilator\\vent_manual.txt": {"manufacturer": "Draeger", "model": "Evita V300", "source": "https://example.test/m"},
    }), encoding="utf-8")
    build(data_dir)[0].run()
    docs = load_registry(data_dir / "processed")
    vent = docs["manuals-ventilator-vent_manual"]
    assert (vent.device_category, vent.manufacturer, vent.model) == ("ventilator", "Draeger", "Evita V300")
    ct = docs["manuals-ct-scanner-ct_manual"]
    assert ct.device_category == "ct-scanner" and ct.manufacturer is None and ct.model is None  # not guessed
    sop = docs["sops-who_maintenance"]
    assert sop.device_category is None and sop.manufacturer is None


def test_editing_the_manifest_reindexes_only_that_document(data_dir):
    build(data_dir)[0].run()
    (data_dir / "manifest.json").write_text(json.dumps(
        {"manuals/ct-scanner/ct_manual.md": {"manufacturer": "GE Healthcare"}}), encoding="utf-8")
    report = build(data_dir)[0].run()
    assert report.updated == ["manuals/ct-scanner/ct_manual.md"] and len(report.skipped) == 2


def test_deleted_files_are_reported_stale_and_removed_with_prune(data_dir):
    pipeline, embedder, store, processed = build(data_dir)
    pipeline.run()
    (data_dir / "sops" / "who_maintenance.txt").unlink()
    assert pipeline.run().stale == ["sops/who_maintenance.txt"]
    assert store.count() == 3
    assert pipeline.run(prune=True).removed == ["sops/who_maintenance.txt"]
    assert store.count() == 2 and "sops-who_maintenance" not in load_registry(processed)


def test_one_bad_file_is_reported_and_the_rest_still_index(data_dir):
    (data_dir / "manuals" / "ventilator" / "empty.txt").write_text("   ", encoding="utf-8")
    (data_dir / "manuals" / "ventilator" / "broken.pdf").write_bytes(b"this is not a pdf")
    report = build(data_dir)[0].run()
    assert {p for p, _ in report.failed} == {"manuals/ventilator/empty.txt", "manuals/ventilator/broken.pdf"}
    assert len(report.added) == 3
    assert "FAILED" in report.summary()


def test_changing_the_embedder_forces_a_full_rebuild(data_dir):
    build(data_dir)[0].run()
    processed = data_dir / "processed"
    other = IngestionPipeline(data_dir, processed, MockEmbeddingService(128), LocalVectorStore(processed))
    report = other.run()
    assert len(report.added) == 3 and not report.skipped  # nothing reused from the 256-d index


def test_pdf_pages_keep_their_page_numbers(data_dir):
    make_pdf(data_dir / "manuals" / "ventilator" / "guide.pdf", ["first page about filters", "second page about alarms"])
    pipeline, embedder, store, _ = build(data_dir)
    pipeline.run()
    hit = store.search_with_scores(embedder.embed_text("alarms"), 1, {"document_type": "pdf"})[0][0]
    assert hit.page == 2 and "alarms" in hit.text


def test_owner_protected_pdf_opens_and_password_pdf_fails_clearly(data_dir):
    from pypdf import PdfReader, PdfWriter

    plain = data_dir / "plain.pdf"
    make_pdf(plain, ["ventilator filter replacement procedure"])
    for name, user_pw in (("owner_only.pdf", ""), ("needs_password.pdf", "secret")):
        writer = PdfWriter()
        writer.append(PdfReader(str(plain)))
        writer.encrypt(user_password=user_pw, owner_password="owner", algorithm="RC4-128")
        with open(data_dir / "manuals" / "ventilator" / name, "wb") as fh:
            writer.write(fh)
    report = build(data_dir)[0].run()
    assert "manuals/ventilator/owner_only.pdf" in report.added
    failed = dict(report.failed)
    assert "password" in failed["manuals/ventilator/needs_password.pdf"].lower()


def test_scaffold_manifest_lists_only_unlisted_files_and_never_overwrites(data_dir):
    manifest = data_dir / "manifest.json"
    manifest.write_text(json.dumps({"sops/who_maintenance.txt": {"manufacturer": "WHO"}}), encoding="utf-8")
    added = scaffold_manifest(data_dir, manifest)
    assert sorted(added) == ["manuals/ct-scanner/ct_manual.md", "manuals/ventilator/vent_manual.txt"]
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    assert saved["sops/who_maintenance.txt"] == {"manufacturer": "WHO"}
    assert saved["manuals/ventilator/vent_manual.txt"]["device_category"] == "ventilator"
    assert scaffold_manifest(data_dir, manifest) == []


def test_invalid_manifest_gives_a_clear_error(tmp_path):
    bad = tmp_path / "manifest.json"
    bad.write_text("{oops", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_manifest(bad)


def test_discover_ignores_unsupported_and_hidden_files(data_dir):
    (data_dir / "documents").mkdir()
    (data_dir / "documents" / "notes.TXT").write_text("x")
    (data_dir / "documents" / "image.png").write_bytes(b"x")
    assert "documents/notes.TXT" in discover(data_dir) and not any(p.endswith(".png") for p in discover(data_dir))


# ---------------------------------------------------------------------
# retrieval + tools
# ---------------------------------------------------------------------
@pytest.fixture
def indexed(data_dir):
    pipeline, embedder, store, processed = build(data_dir)
    pipeline.run()
    return RAGRetriever(embedder, store), embedder, store, processed


def test_retriever_returns_the_relevant_document_first(indexed):
    retriever, *_ = indexed
    top = retriever.retrieve("ventilator leak alarm exhalation valve", top_k=3)[0]
    assert top.document_id == "manuals-ventilator-vent_manual" and top.score > 0.3
    assert top.device_category == "ventilator" and top.document_name == "vent_manual"


def test_retriever_filters_by_category_and_handles_blank_queries(indexed):
    retriever, *_ = indexed
    only_ct = retriever.retrieve("calibration alarm", top_k=5, device_category="CT Scanner")
    assert only_ct and all(h.device_category == "ct-scanner" for h in only_ct)
    assert retriever.retrieve("   ") == []
    assert retriever.retrieve("anything", device_category="mri") == []
    assert retriever.retrieve("ventilator", min_score=0.99) == []


@pytest.fixture
def rag_registry(indexed, monkeypatch):
    retriever, _, store, processed = indexed
    runtime = rag_factory.RagRuntime(retriever, store, load_registry(processed))
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)
    return build_registry(MockDataProvider(), allow_unscoped_calls=True)


def test_search_documents_tool_returns_labeled_hits(rag_registry):
    res = rag_registry.call("search_documents", query="air calibration phantom", device_category="ct-scanner")
    assert res.success is True and res.data["count"] >= 1
    assert res.data["source_type"] == "rag_document" and res.data["indexed_documents"] == 3
    assert res.data["items"][0]["document_id"] == "manuals-ct-scanner-ct_manual"
    assert res.data["filters_applied"] == {"device_category": "ct-scanner"}
    assert res.data["retrieval"] == {"attempt": "original", "fallback_used": False}


def test_search_documents_with_an_unmatched_filter_says_so_and_falls_back_once(rag_registry):
    # AI-12: before, a filter that matched nothing returned 0 hits (and the model then said "not indexed"). Now the
    # search is repeated ONCE without the optional filters and the result says so. The no-match case without
    # any hit is covered in test_ai12_planner_and_rag.py.
    res = rag_registry.call("search_documents", query="ventilator", manufacturer="Nobody")
    assert res.success is True and res.data["count"] >= 1
    assert res.data["items"][0]["document_id"] == "manuals-ventilator-vent_manual"
    assert res.data["filters_applied"] == {}
    assert res.data["retrieval"] == {"attempt": "fallback_without_filters", "fallback_used": True,
                                     "filters_requested": {"manufacturer": "Nobody"}}
    assert "No indexed passage matched the filters" in res.data["message"]


def test_list_documents_tool(rag_registry):
    assert rag_registry.call("list_documents").data["count"] == 3
    only = rag_registry.call("list_documents", device_category="Ventilator").data
    assert [d["document_id"] for d in only["items"]] == ["manuals-ventilator-vent_manual"]


def test_empty_index_tells_the_user_how_to_index_instead_of_inventing(tmp_path, monkeypatch):
    store = LocalVectorStore()
    runtime = rag_factory.RagRuntime(RAGRetriever(MockEmbeddingService(64), store), store, {})
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call("search_documents", query="anything")
    assert res.success is True and res.data["count"] == 0 and "ai.services.rag.ingest" in res.data["message"]


def test_a_real_fault_becomes_a_failed_toolresult(monkeypatch):
    def boom():
        raise RuntimeError("index corrupted")
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", boom)
    res = build_registry(MockDataProvider(), allow_unscoped_calls=True).call("search_documents", query="x")
    assert res.success is False and "index corrupted" in res.error
