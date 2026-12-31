"""
Document ingestion (Phase AI-6): files -> pages -> chunks -> embeddings -> vector store.

    python -m ai.services.rag.ingest                       # index new/changed files
    python -m ai.services.rag.ingest --scaffold-manifest   # list files missing from manifest.json
    python -m ai.services.rag.ingest --prune               # also drop documents whose file was deleted
    python -m ai.services.rag.ingest --rebuild             # re-embed everything

Scans ai/data/{manuals,sops,documents}/ recursively (.pdf .txt .md). Re-running is
safe and cheap: a file is only re-processed when its content OR its manifest entry
changed. One bad file is reported in `failed` and never stops the others.

Metadata is never guessed. A document's device_category / manufacturer / model come
only from manifest.json, except that files under manuals/<folder>/ take <folder> as
device_category (an explicit choice you made by filing it there).
"""
import argparse
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ai.config import get_settings
from ai.models.rag import RAGChunk, RAGDocument
from ai.services.rag.base import EmbeddingService, VectorStore
from ai.services.rag.chunker import split_text
from ai.services.rag.loaders import document_type_for, load_pages

logger = logging.getLogger("imedora.ai.rag")

DOC_ROOTS = ("manuals", "sops", "documents")
STATE_FILE = "ingest_state.json"
_META_FIELDS = ("device_category", "manufacturer", "model", "source")


@dataclass
class IngestReport:
    added: List[str] = field(default_factory=list)
    updated: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    stale: List[str] = field(default_factory=list)  # indexed, but the file is gone (use --prune)
    failed: List[Tuple[str, str]] = field(default_factory=list)
    duplicates: List[Tuple[str, str]] = field(default_factory=list)  # (file, the earlier file with identical bytes)
    chunks_added: int = 0

    def summary(self) -> str:
        lines = [
            f"added={len(self.added)} updated={len(self.updated)} skipped={len(self.skipped)} "
            f"removed={len(self.removed)} failed={len(self.failed)} chunks_added={self.chunks_added}"
            + (f" duplicates={len(self.duplicates)}" if self.duplicates else "")
        ]
        lines += [f"  DUPLICATE {p}: same content as {first} (not indexed)" for p, first in self.duplicates]
        lines += [f"  FAILED {p}: {e}" for p, e in self.failed]
        lines += [f"  STALE (file missing, use --prune): {p}" for p in self.stale]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# manifest
# ---------------------------------------------------------------------------
def _key(rel: str) -> str:
    return rel.replace("\\", "/").strip("/").lower()


def load_manifest(path: Path) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name} must be a JSON object mapping file paths to metadata")
    return {_key(k): v for k, v in raw.items() if isinstance(v, dict)}


def discover(data_dir: Path) -> List[str]:
    """Relative posix paths of every supported file under the document roots."""
    found: List[str] = []
    for root in DOC_ROOTS:
        base = data_dir / root
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and not p.name.startswith(".") and document_type_for(p):
                found.append(p.relative_to(data_dir).as_posix())
    return found


def scaffold_manifest(data_dir: Path, manifest_path: Path) -> List[str]:
    """Append an empty entry (nulls to fill in) for every file the manifest doesn't mention yet."""
    existing: Dict[str, Any] = {}
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
    known = {_key(k) for k in existing}
    added = []
    for rel in discover(data_dir):
        if _key(rel) not in known:
            parts = rel.split("/")
            existing[rel] = {
                "device_category": parts[1] if parts[0] == "manuals" and len(parts) >= 3 else None,
                "manufacturer": None, "model": None, "source": None,
            }
            added.append(rel)
    if added:
        manifest_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    return added


def doc_id_for(rel: str) -> str:
    return re.sub(r"[^\w.\-]+", "-", rel.rsplit(".", 1)[0], flags=re.UNICODE).strip("-").lower()


def build_document(rel: str, manifest: Dict[str, Dict[str, Any]]) -> RAGDocument:
    entry = manifest.get(_key(rel), {})
    parts = rel.split("/")
    category = entry.get("device_category") or (parts[1] if parts[0] == "manuals" and len(parts) >= 3 else None)
    return RAGDocument(
        document_id=doc_id_for(rel),
        document_name=str(entry.get("title") or Path(rel).stem),
        document_type=document_type_for(Path(rel)),  # type: ignore[arg-type]
        device_category=category,
        manufacturer=entry.get("manufacturer"),
        model=entry.get("model"),
        source=entry.get("source"),
    )


def _chunk_metadata(doc: RAGDocument, rel: str) -> Dict[str, str]:
    meta = {"document_name": doc.document_name, "document_type": doc.document_type, "rel_path": rel}
    meta.update({f: getattr(doc, f) for f in _META_FIELDS if getattr(doc, f)})
    return meta


# ---------------------------------------------------------------------------
# state (what is already indexed)
# ---------------------------------------------------------------------------
def _read_state(processed_dir: Path) -> Dict[str, Any]:
    path = processed_dir / STATE_FILE
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logger.warning("Corrupt %s - starting from an empty index", STATE_FILE)
    return {"embedder": None, "documents": {}}


def _write_state(processed_dir: Path, state: Dict[str, Any]) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    tmp = processed_dir / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(processed_dir / STATE_FILE)


def load_registry(processed_dir: Path) -> Dict[str, RAGDocument]:
    """document_id -> RAGDocument for everything currently indexed."""
    return {
        doc_id: RAGDocument(**info["document"]) for doc_id, info in _read_state(processed_dir)["documents"].items()
    }


# ---------------------------------------------------------------------------
# pipeline
# ---------------------------------------------------------------------------
class IngestionPipeline:
    def __init__(
        self, data_dir: Path, processed_dir: Path, embedder: EmbeddingService, store: VectorStore,
        manifest_path: Optional[Path] = None, chunk_size: int = 800, chunk_overlap: int = 120, batch_size: int = 64,
    ):
        self.data_dir, self.processed_dir = Path(data_dir), Path(processed_dir)
        self.embedder, self.store = embedder, store
        self.manifest_path = Path(manifest_path) if manifest_path else self.data_dir / "manifest.json"
        self.chunk_size, self.chunk_overlap, self.batch_size = chunk_size, chunk_overlap, batch_size

    def _fingerprint(self, path: Path, doc: RAGDocument) -> str:
        h = hashlib.sha256(path.read_bytes())
        h.update(json.dumps(doc.model_dump(mode="json"), sort_keys=True).encode("utf-8"))
        h.update(f"{self.chunk_size}/{self.chunk_overlap}".encode("utf-8"))
        return h.hexdigest()

    def _make_chunks(self, rel: str, path: Path, doc: RAGDocument) -> List[RAGChunk]:
        meta = _chunk_metadata(doc, rel)
        chunks: List[RAGChunk] = []
        for page, text in load_pages(path):
            for i, piece in enumerate(split_text(text, self.chunk_size, self.chunk_overlap)):
                chunks.append(RAGChunk(
                    chunk_id=f"{doc.document_id}::p{page or 0}::{i}", document_id=doc.document_id,
                    text=piece, page=page, metadata=dict(meta),
                ))
        if not chunks:
            raise ValueError("document produced no text chunks")
        return chunks

    def _embed(self, chunks: List[RAGChunk]) -> List[List[float]]:
        out: List[List[float]] = []
        for i in range(0, len(chunks), self.batch_size):
            out += self.embedder.embed_documents([c.text for c in chunks[i:i + self.batch_size]])
        return out

    def run(self, prune: bool = False, rebuild: bool = False) -> IngestReport:
        report = IngestReport()
        manifest = load_manifest(self.manifest_path)
        state = _read_state(self.processed_dir)
        docs: Dict[str, Any] = state["documents"]
        embedder_id = getattr(self.embedder, "identifier", type(self.embedder).__name__)

        if rebuild or (state.get("embedder") not in (None, embedder_id)):
            # vectors from another embedder (or a forced rebuild) can't be mixed with new ones
            for doc_id in list(docs):
                self.store.delete(doc_id)
            docs.clear()
        state["embedder"] = embedder_id

        on_disk = discover(self.data_dir)
        wanted_ids = set()
        seen_content: Dict[str, str] = {}  # sha256 of the file bytes -> first file (sorted order) with them
        for rel in on_disk:
            doc = build_document(rel, manifest)
            wanted_ids.add(doc.document_id)
            try:
                content = hashlib.sha256((self.data_dir / rel).read_bytes()).hexdigest()
                if content in seen_content:
                    # The same file under a second name would return every passage twice: not indexed, and an
                    # earlier copy of it in the index is removed.
                    report.duplicates.append((rel, seen_content[content]))
                    if doc.document_id in docs:
                        self.store.delete(doc.document_id)
                        del docs[doc.document_id]
                    continue
                seen_content[content] = rel
                fingerprint = self._fingerprint(self.data_dir / rel, doc)
                previous = docs.get(doc.document_id)
                if previous and previous["fingerprint"] == fingerprint:
                    report.skipped.append(rel)
                    continue
                chunks = self._make_chunks(rel, self.data_dir / rel, doc)
                vectors = self._embed(chunks)
                self.store.delete(doc.document_id)  # only after the new version is ready
                self.store.add_documents(chunks, vectors)
                docs[doc.document_id] = {
                    "rel_path": rel, "fingerprint": fingerprint, "chunks": len(chunks),
                    "document": doc.model_dump(mode="json"),
                }
                report.chunks_added += len(chunks)
                (report.updated if previous else report.added).append(rel)
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the rest
                report.failed.append((rel, f"{type(exc).__name__}: {exc}"))

        for doc_id in [d for d in docs if d not in wanted_ids]:
            rel = docs[doc_id]["rel_path"]
            if prune:
                self.store.delete(doc_id)
                del docs[doc_id]
                report.removed.append(rel)
            else:
                report.stale.append(rel)

        if hasattr(self.store, "save"):
            self.store.save()  # type: ignore[attr-defined]
        _write_state(self.processed_dir, state)
        return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Index manuals/SOPs/documents for RAG search.")
    parser.add_argument("--scaffold-manifest", action="store_true", help="add empty manifest entries for unlisted files and exit")
    parser.add_argument("--prune", action="store_true", help="remove indexed documents whose file was deleted")
    parser.add_argument("--rebuild", action="store_true", help="re-process every file")
    parser.add_argument("--verify", action="store_true",
                        help="check the persisted index (counts, unique ids, manifest hashes) without loading a model")
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.verify:
        from ai.services.rag.vector_store import IndexIntegrityError, LocalVectorStore
        try:
            summary = LocalVectorStore.verify_dir(settings.processed_path)
        except IndexIntegrityError as exc:
            print(f"INDEX INVALID: {exc}")
            return 1
        manifest = "verified" if summary["manifest"] else "absent (index older than manifests; structure checked)"
        print(f"OK index chunks={summary['chunks']} documents={summary['documents']} "
              f"dimensions={summary['dimensions']} manifest={manifest} "
              f"embedder={_read_state(settings.processed_path).get('embedder')}")
        return 0
    if args.scaffold_manifest:
        added = scaffold_manifest(settings.ai_data_dir, settings.manifest_path)
        print(f"Added {len(added)} entries to {settings.manifest_path.name}" + "".join(f"\n  + {a}" for a in added))
        return 0

    from ai.services.rag.embeddings import build_embedding_service
    from ai.services.rag.vector_store import LocalVectorStore

    if settings.vector_store_type != "local":
        print(f"vector_store_type='{settings.vector_store_type}' is not implemented yet; use 'local'.")
        return 2
    pipeline = IngestionPipeline(
        settings.ai_data_dir, settings.processed_path, build_embedding_service(settings),
        LocalVectorStore(settings.processed_path), settings.manifest_path,
        settings.rag_chunk_size, settings.rag_chunk_overlap,
    )
    report = pipeline.run(prune=args.prune, rebuild=args.rebuild)
    print(report.summary())
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
