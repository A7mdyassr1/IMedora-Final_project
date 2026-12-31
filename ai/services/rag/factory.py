"""Builds the configured RAG runtime once (embedder + store + retriever + document registry)."""
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict

from ai.config import get_settings
from ai.models.rag import RAGDocument
from ai.services.rag.embeddings import build_embedding_service
from ai.services.rag.ingest import load_registry
from ai.services.rag.retriever import RAGRetriever
from ai.services.rag.vector_store import LocalVectorStore


@dataclass
class RagRuntime:
    retriever: RAGRetriever
    store: LocalVectorStore
    documents: Dict[str, RAGDocument]


@lru_cache
def get_rag_runtime() -> RagRuntime:
    s = get_settings()
    if s.vector_store_type != "local":
        raise NotImplementedError(f"vector_store_type='{s.vector_store_type}' is not implemented yet.")
    embedder = build_embedding_service(s)
    store = LocalVectorStore(s.processed_path)
    return RagRuntime(RAGRetriever(embedder, store), store, load_registry(s.processed_path))
