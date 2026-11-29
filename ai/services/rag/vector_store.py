"""Local vector store: numpy cosine search, optional persistence to a folder (chunks.json + vectors.npy).

Integrity: row i of vectors.npy belongs to chunk i of chunks.json, so a mismatch would attribute answers to the wrong
source. Every save writes `index_manifest.json` LAST (counts, dimensions, SHA-256 of both files); every load checks
rows == chunks, unique chunk ids, finite vectors and - when a manifest exists - the hashes. A save interrupted
between the two files therefore fails closed (IndexIntegrityError: rebuild) instead of loading misaligned data.
An index written before manifests existed (no manifest) gets the structural checks only.
"""
import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ai.models.rag import RAGChunk
from ai.services.rag.base import VectorStore
from ai.services.text_utils import slugify

INDEX_MANIFEST = "index_manifest.json"
MANIFEST_FORMAT = 1


class IndexIntegrityError(ValueError):
    """The persisted index is inconsistent or was changed after it was written. Rebuild it."""


class QueryEmbeddingError(RuntimeError):
    """The query embedding is unusable (not a numeric vector, wrong size, NaN or infinite values): a fault of the
    embedder, never the caller's input and never "no match". Deliberately NOT a ValueError, which tools report as
    INVALID_INPUT; as a RuntimeError the search tool reports a failed lookup (TOOL_EXECUTION_ERROR)."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class LocalVectorStore(VectorStore):
    def __init__(self, persist_dir: Optional[Path] = None):
        self._dir = Path(persist_dir) if persist_dir else None
        self._chunks: List[RAGChunk] = []
        self._vectors = np.zeros((0, 0), dtype=np.float32)
        if self._dir and (self._dir / "chunks.json").exists() and (self._dir / "vectors.npy").exists():
            self._load()

    # ---- helpers ----
    @staticmethod
    def _unit(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vectors / norms

    def count(self) -> int:
        return len(self._chunks)

    def document_ids(self) -> List[str]:
        return sorted({c.document_id for c in self._chunks})

    # ---- VectorStore interface ----
    def add_documents(self, chunks: List[RAGChunk], embeddings: List[List[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        if not chunks:
            return
        new = self._unit(np.asarray(embeddings, dtype=np.float32))
        if self._chunks and new.shape[1] != self._vectors.shape[1]:
            raise ValueError(f"embedding size {new.shape[1]} does not match the store's {self._vectors.shape[1]}")
        existing = {c.chunk_id for c in self._chunks}
        dupes = [c.chunk_id for c in chunks if c.chunk_id in existing]
        if dupes:
            raise ValueError(f"chunk ids already in the store: {dupes[:3]} (use update(), or delete the document first)")
        self._vectors = new if not self._chunks else np.vstack([self._vectors, new])
        self._chunks.extend(chunks)

    def search_with_scores(
        self, query_embedding: List[float], top_k: int = 5, filters: Optional[Dict[str, str]] = None
    ) -> List[Tuple[RAGChunk, float]]:
        if not self._chunks or top_k < 1:
            return []
        try:
            q = np.asarray(query_embedding, dtype=np.float32)
        except (TypeError, ValueError):
            raise QueryEmbeddingError("the query embedding is not a numeric vector") from None
        if q.ndim != 1 or q.shape[0] != self._vectors.shape[1]:
            raise QueryEmbeddingError("query embedding size does not match the store")
        if not np.isfinite(q).all():  # NaN scores would be dropped below and look like "no passage matched"
            raise QueryEmbeddingError("the query embedding contains NaN or infinite values")
        norm = np.linalg.norm(q)
        scores = self._vectors @ (q / norm if norm else q)
        if filters:
            wanted = {k: slugify(v) for k, v in filters.items() if v}
            keep = np.array([
                all(slugify(c.metadata.get(k, "")) == v for k, v in wanted.items()) for c in self._chunks
            ])
            scores = np.where(keep, scores, -np.inf)
        order = np.argsort(-scores)[:top_k]
        return [(self._chunks[i], float(scores[i])) for i in order if np.isfinite(scores[i])]

    def delete(self, document_id: str) -> None:
        keep = [i for i, c in enumerate(self._chunks) if c.document_id != document_id]
        if len(keep) == len(self._chunks):
            return
        self._chunks = [self._chunks[i] for i in keep]
        self._vectors = self._vectors[keep] if keep else np.zeros((0, 0), dtype=np.float32)

    def update(self, chunk: RAGChunk, embedding: List[float]) -> None:
        for i, existing in enumerate(self._chunks):
            if existing.chunk_id == chunk.chunk_id:
                self._chunks[i] = chunk
                self._vectors[i] = self._unit(np.asarray([embedding], dtype=np.float32))[0]
                return
        self.add_documents([chunk], [embedding])

    # ---- persistence ----
    def save(self) -> None:
        if not self._dir:
            return
        self._dir.mkdir(parents=True, exist_ok=True)
        tmp_json, tmp_npy = self._dir / "chunks.json.tmp", self._dir / "vectors.tmp.npy"
        tmp_json.write_text(json.dumps([c.model_dump(mode="json") for c in self._chunks], ensure_ascii=False), encoding="utf-8")
        np.save(tmp_npy, self._vectors, allow_pickle=False)
        manifest = {"format": MANIFEST_FORMAT, "chunks": len(self._chunks),
                    "dimensions": int(self._vectors.shape[1]) if self._chunks else 0,
                    "chunks_sha256": _sha256(tmp_json), "vectors_sha256": _sha256(tmp_npy)}
        os.replace(tmp_npy, self._dir / "vectors.npy")
        os.replace(tmp_json, self._dir / "chunks.json")
        tmp_manifest = self._dir / (INDEX_MANIFEST + ".tmp")
        tmp_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(tmp_manifest, self._dir / INDEX_MANIFEST)  # last: it vouches for both files above

    def _load(self) -> None:
        directory = self._dir
        if directory is None:
            return
        summary = self.verify_dir(directory)
        raw = json.loads((directory / "chunks.json").read_text(encoding="utf-8"))
        self._chunks = [RAGChunk(**c) for c in raw]
        self._vectors = np.load(directory / "vectors.npy", allow_pickle=False)
        if len(self._chunks) != summary["chunks"] or (self._chunks and self._vectors.shape[0] != len(self._chunks)):
            raise IndexIntegrityError("the index changed while it was being loaded")  # replaced between check and load

    @staticmethod
    def verify_dir(directory: Path) -> dict:
        """Check a persisted index without loading a model. Raises IndexIntegrityError; returns a summary."""
        directory = Path(directory)
        chunks_path, vectors_path = directory / "chunks.json", directory / "vectors.npy"
        try:
            raw = json.loads(chunks_path.read_text(encoding="utf-8"))
            vectors = np.load(vectors_path, allow_pickle=False)
        except (OSError, ValueError) as exc:
            raise IndexIntegrityError(f"the index files could not be read ({type(exc).__name__})") from None
        if not isinstance(raw, list):
            raise IndexIntegrityError("chunks.json must be a list")
        rows = int(vectors.shape[0]) if vectors.ndim == 2 else -1
        if raw and rows != len(raw):
            raise IndexIntegrityError(f"{len(raw)} chunks but {max(rows, 0)} vector rows: rebuild the index")
        ids = [c.get("chunk_id") if isinstance(c, dict) else None for c in raw]
        if None in ids or len(set(ids)) != len(ids):
            raise IndexIntegrityError("chunk ids are missing or not unique: rebuild the index")
        if raw and not np.isfinite(vectors).all():
            raise IndexIntegrityError("the vectors contain NaN or infinite values: rebuild the index")
        summary = {"chunks": len(raw), "dimensions": int(vectors.shape[1]) if raw else 0,
                   "documents": len({c.get("document_id") for c in raw}), "manifest": False}
        manifest_path = directory / INDEX_MANIFEST
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except ValueError:
                raise IndexIntegrityError(f"{INDEX_MANIFEST} is not valid JSON: rebuild the index") from None
            if not isinstance(manifest, dict):
                raise IndexIntegrityError(f"{INDEX_MANIFEST} must be a JSON object: rebuild the index")
            expected = {"format": MANIFEST_FORMAT, "chunks": summary["chunks"], "dimensions": summary["dimensions"],
                        "chunks_sha256": _sha256(chunks_path), "vectors_sha256": _sha256(vectors_path)}
            wrong = sorted(k for k, value in expected.items() if manifest.get(k) != value)
            if wrong:
                raise IndexIntegrityError(f"the index does not match {INDEX_MANIFEST} ({', '.join(wrong)}): "
                                          f"it was interrupted or changed after it was written - rebuild it")
            summary["manifest"] = True
        return summary
