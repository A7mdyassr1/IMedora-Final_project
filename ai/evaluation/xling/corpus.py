"""Read-only verification of the frozen evaluation corpus.

The corpus file is opened once, in binary read mode. Its bytes are hashed and compared with the approved
CORPUS_SHA256 *before* they are parsed, and the parsed content is the hashed content (no second read).
The expected hash is not a parameter: no caller can verify against a different value.

A `CorpusInfo` can only be produced by `load_frozen_corpus`, so any API that takes one has, by construction,
been given a corpus that passed the hash check. It exposes chunk-level data (Stage 2: pooling of gold pages and
the chunk text shown in judge packets).
"""
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Dict, FrozenSet, List, Mapping, Optional, Set, Tuple

from ai.evaluation.xling.constants import (
    CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_PATH, CORPUS_SHA256,
)

_VERIFIED = object()


class CorpusIntegrityError(RuntimeError):
    """The corpus is missing, altered, or not the frozen evaluation corpus."""


@dataclass(frozen=True)
class CorpusChunk:
    chunk_id: str
    document_id: str
    page: Optional[int]
    document_name: str
    text: str
    metadata: Mapping[str, str] = field(default_factory=dict)   # string metadata, as the production store keeps it


@dataclass(frozen=True)
class CorpusInfo:
    path: Path
    sha256: str
    size_bytes: int
    chunk_count: int
    document_count: int
    pages_by_document: Mapping[str, FrozenSet[int]]
    chunks: Mapping[str, CorpusChunk] = field(default_factory=dict, repr=False)
    chunk_ids_by_page: Mapping[Tuple[str, int], Tuple[str, ...]] = field(default_factory=dict, repr=False)
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _VERIFIED:
            raise CorpusIntegrityError("CorpusInfo can only be created by load_frozen_corpus()")

    def has_page(self, document_id: str, page: int) -> bool:
        return page in self.pages_by_document.get(document_id, frozenset())

    def chunk_ids_on_page(self, document_id: str, page: int) -> Tuple[str, ...]:
        return self.chunk_ids_by_page.get((document_id, page), ())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise CorpusIntegrityError(f"evaluation corpus not found: {path}")
    with open(path, "rb") as handle:  # read-only, binary: the hash is of the exact stored bytes
        return handle.read()


def verify_corpus_hash(path: Optional[Path] = None) -> str:
    """Return the corpus SHA-256 if it equals the approved value; raise CorpusIntegrityError otherwise."""
    actual = sha256_bytes(_read_bytes(Path(path) if path else CORPUS_PATH))
    if actual != CORPUS_SHA256:
        raise CorpusIntegrityError(
            f"corpus hash mismatch: expected {CORPUS_SHA256}, found {actual}. "
            "The evaluation corpus is frozen; do not evaluate against a different index."
        )
    return actual


def load_frozen_corpus(path: Optional[Path] = None) -> CorpusInfo:
    corpus_path = Path(path) if path else CORPUS_PATH
    data = _read_bytes(corpus_path)
    actual = sha256_bytes(data)
    if actual != CORPUS_SHA256:
        raise CorpusIntegrityError(
            f"corpus hash mismatch: expected {CORPUS_SHA256}, found {actual}. "
            "The evaluation corpus is frozen; do not evaluate against a different index."
        )
    try:
        raw_chunks = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:  # pragma: no cover - impossible once the hash matches
        raise CorpusIntegrityError(f"corpus is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(raw_chunks, list):
        raise CorpusIntegrityError("corpus must be a JSON list of chunks")

    pages: Dict[str, Set[int]] = {}
    chunks: Dict[str, CorpusChunk] = {}
    by_page: Dict[Tuple[str, int], List[str]] = {}
    for raw in raw_chunks:
        if not isinstance(raw, dict) or "chunk_id" not in raw or "document_id" not in raw:
            raise CorpusIntegrityError("corpus chunk without chunk_id/document_id")
        page = raw.get("page") if isinstance(raw.get("page"), int) else None
        metadata = raw.get("metadata") or {}
        chunk = CorpusChunk(
            chunk_id=raw["chunk_id"], document_id=raw["document_id"], page=page,
            document_name=str(metadata.get("document_name") or raw["document_id"]), text=str(raw.get("text", "")),
            metadata=MappingProxyType({str(k): v for k, v in metadata.items() if isinstance(v, str)}),
        )
        chunks[chunk.chunk_id] = chunk
        bucket = pages.setdefault(chunk.document_id, set())
        if page is not None:
            bucket.add(page)
            by_page.setdefault((chunk.document_id, page), []).append(chunk.chunk_id)

    if len(raw_chunks) != CORPUS_CHUNK_COUNT or len(chunks) != CORPUS_CHUNK_COUNT:
        raise CorpusIntegrityError(f"expected {CORPUS_CHUNK_COUNT} unique chunks, found {len(raw_chunks)}/{len(chunks)}")
    if len(pages) != CORPUS_DOCUMENT_COUNT:
        raise CorpusIntegrityError(f"expected {CORPUS_DOCUMENT_COUNT} documents, found {len(pages)}")

    return CorpusInfo(
        path=corpus_path,
        sha256=actual,
        size_bytes=len(data),
        chunk_count=len(chunks),
        document_count=len(pages),
        pages_by_document=MappingProxyType({doc: frozenset(p) for doc, p in sorted(pages.items())}),
        chunks=MappingProxyType(chunks),
        chunk_ids_by_page=MappingProxyType({k: tuple(sorted(v)) for k, v in by_page.items()}),
        _token=_VERIFIED,
    )
