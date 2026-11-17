"""
Embedding services.

MockEmbeddingService: deterministic hashed bag-of-words (no model, no network).
It matches on shared vocabulary, so it gives real - if lexical - retrieval for
tests and offline use. For semantic search set EMBEDDING_PROVIDER=local and
EMBEDDING_MODEL=<a sentence-transformers model name> (`pip install sentence-transformers`).
"""
import hashlib
import math
from collections import Counter
from typing import List

from ai.config import AISettings, get_settings
from ai.services.rag.base import EmbeddingService
from ai.services.text_utils import tokenize


class MockEmbeddingService(EmbeddingService):
    def __new__(cls, *args, **kwargs):
        from ai.runtime.guard import refuse_mock_construction
        refuse_mock_construction("embedding", cls)  # AI-11.1: no mock exists when AI_ENVIRONMENT=production
        return super().__new__(cls)

    def __init__(self, dimensions: int = 512):
        if dimensions < 8:
            raise ValueError("dimensions must be >= 8")
        self.dimensions = dimensions

    @property
    def identifier(self) -> str:
        return f"mock:{self.dimensions}"

    def embed_text(self, text: str) -> List[float]:
        vec = [0.0] * self.dimensions
        for token, count in Counter(tokenize(text)).items():
            h = int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "big")  # stable across runs
            vec[h % self.dimensions] += (1.0 if (h >> 40) & 1 else -1.0) * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self.embed_text(t) for t in texts]


class LocalEmbeddingService(EmbeddingService):
    """sentence-transformers model run locally (downloads the model from Hugging Face on first use)."""

    def __init__(self, model_name: str):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("EMBEDDING_PROVIDER=local needs `pip install sentence-transformers`.") from exc
        self.model_name = model_name
        self._model = SentenceTransformer(model_name)

    @property
    def identifier(self) -> str:
        return f"local:{self.model_name}"

    def embed_text(self, text: str) -> List[float]:
        return self._model.encode(text, normalize_embeddings=True).tolist()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._model.encode(texts, normalize_embeddings=True).tolist()


def build_embedding_service(settings: AISettings = None) -> EmbeddingService:
    s = settings or get_settings()
    from ai.runtime.guard import check_factory_settings
    check_factory_settings(s, "EMBEDDING_PROVIDER")  # AI-11.1: production refuses mocks and stale or forged settings
    if s.embedding_provider == "mock":
        return MockEmbeddingService(s.mock_embedding_dimensions)
    if s.embedding_provider == "local":
        return LocalEmbeddingService(s.embedding_model)
    raise NotImplementedError(f"embedding_provider='{s.embedding_provider}' is not implemented yet (Phase AI-7).")
