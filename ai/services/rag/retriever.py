"""Query -> embedding -> filtered vector search -> RetrievedChunk list. Returns only what is actually stored."""
from typing import Dict, List, Optional

from ai.models.retrieval import RetrievedChunk
from ai.services.rag.base import EmbeddingService, VectorStore


class RAGRetriever:
    def __init__(self, embedder: EmbeddingService, store: VectorStore):
        self.embedder, self.store = embedder, store

    def retrieve(
        self, query: str, top_k: int = 5, device_category: Optional[str] = None,
        manufacturer: Optional[str] = None, model: Optional[str] = None, min_score: float = 0.0,
    ) -> List[RetrievedChunk]:
        if not query or not query.strip():
            return []
        filters: Dict[str, str] = {
            k: v for k, v in (("device_category", device_category), ("manufacturer", manufacturer), ("model", model)) if v
        }
        hits = self.store.search_with_scores(self.embedder.embed_text(query), top_k, filters or None)
        out = []
        for chunk, score in hits:
            if score < min_score:
                continue
            m = chunk.metadata
            out.append(RetrievedChunk(
                chunk_id=chunk.chunk_id, document_id=chunk.document_id, document_name=m.get("document_name"),
                text=chunk.text, score=round(score, 4), page=chunk.page, device_category=m.get("device_category"),
                manufacturer=m.get("manufacturer"), model=m.get("model"), source=m.get("source"),
            ))
        return out
