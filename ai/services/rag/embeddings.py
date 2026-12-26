"""
Embedding services.

MockEmbeddingService: deterministic hashed bag-of-words (no model, no network).
It matches on shared vocabulary, so it gives real - if lexical - retrieval for
tests and offline use. For semantic search set EMBEDDING_PROVIDER=local and
EMBEDDING_MODEL=<a sentence-transformers model name> (`pip install sentence-transformers`).
"""
import hashlib
import math
import re
from collections import Counter
from typing import List, Optional

from ai.config import AISettings, get_settings
from ai.services.rag.base import EmbeddingService
from ai.services.text_utils import tokenize

_COMMIT_SHA = re.compile(r"[0-9a-f]{40}")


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
    """sentence-transformers model run locally.

    - `revision`: an immutable 40-character commit SHA of the model repository (production requires one, so the
      weights cannot change under a built index).
    - `local_files_only`: load from the local cache only (HF_HOME / the container's model volume) - never download
      at runtime (production requires it).
    - `query_prefix` / `document_prefix`: the model's own input convention, e.g. "query: " / "passage: " for E5
      models. Applied here, the only place text is embedded, so queries and documents always match the index.

    The identifier records model, revision and prefixes: an index built any other way is detected as a mismatch.
    """

    def __init__(self, model_name: str, revision: Optional[str] = None, local_files_only: bool = False,
                 query_prefix: str = "", document_prefix: str = "", cache_folder: Optional[str] = None):
        if revision is not None and not _COMMIT_SHA.fullmatch(revision):
            raise ValueError("EMBEDDING_MODEL_REVISION must be a 40-character lowercase hex commit SHA.")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("EMBEDDING_PROVIDER=local needs `pip install sentence-transformers`.") from exc
        self.model_name = model_name
        self.revision = revision
        self.query_prefix, self.document_prefix = query_prefix or "", document_prefix or ""
        options: dict = {}
        if revision is not None:
            options["revision"] = revision
        if local_files_only:
            options["local_files_only"] = True
        if cache_folder:
            options["cache_folder"] = cache_folder
        self._model = SentenceTransformer(model_name, **options)

    @property
    def identifier(self) -> str:
        ident = f"local:{self.model_name}"
        if getattr(self, "revision", None):
            ident += f"@{self.revision}"
        q, d = getattr(self, "query_prefix", ""), getattr(self, "document_prefix", "")
        if q or d:
            ident += "+p" + hashlib.sha256((q + "|" + d).encode("utf-8")).hexdigest()[:12]
        return ident

    def embed_text(self, text: str) -> List[float]:
        return self._model.encode(self.query_prefix + text, normalize_embeddings=True).tolist()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._model.encode([self.document_prefix + t for t in texts], normalize_embeddings=True).tolist()


def build_embedding_service(settings: AISettings = None) -> EmbeddingService:
    s = settings or get_settings()
    from ai.runtime.guard import check_factory_settings
    check_factory_settings(s, "EMBEDDING_PROVIDER")  # AI-11.1: production refuses mocks and stale or forged settings
    if s.embedding_provider == "mock":
        return MockEmbeddingService(s.mock_embedding_dimensions)
    if s.embedding_provider == "local":
        return LocalEmbeddingService(
            s.embedding_model, revision=(s.embedding_model_revision or "").strip() or None,
            local_files_only=s.embedding_local_files_only, query_prefix=s.embedding_query_prefix,
            document_prefix=s.embedding_document_prefix)
    raise NotImplementedError(f"embedding_provider='{s.embedding_provider}' is not implemented yet (Phase AI-7).")
