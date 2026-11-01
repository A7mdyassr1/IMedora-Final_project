"""Local vector store: numpy cosine search, optional persistence to a folder (chunks.json + vectors.npy)."""
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ai.models.rag import RAGChunk
from ai.services.rag.base import VectorStore
from ai.services.text_utils import slugify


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
        q = np.asarray(query_embedding, dtype=np.float32)
        if q.shape[0] != self._vectors.shape[1]:
            raise ValueError("query embedding size does not match the store")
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
        os.replace(tmp_npy, self._dir / "vectors.npy")
        os.replace(tmp_json, self._dir / "chunks.json")

    def _load(self) -> None:
        raw = json.loads((self._dir / "chunks.json").read_text(encoding="utf-8"))
        self._chunks = [RAGChunk(**c) for c in raw]
        self._vectors = np.load(self._dir / "vectors.npy", allow_pickle=False)
