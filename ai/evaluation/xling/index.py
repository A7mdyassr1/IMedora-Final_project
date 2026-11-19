"""Evaluation-only vector index, built from the VERIFIED frozen corpus (Stage 3).

Isolation: the index reads chunk text only from `CorpusInfo` (hash-verified chunks.json). It never opens the
production vectors.npy, ingest_state.json or manifest.json, and it is written only through artifacts.py (never
inside ai/, never overwriting). An index directory holds:
    vectors.f32           float32, little-endian, row-major, one row per chunk in chunk_id order
    build_resources.json  volatile resource report (not part of any hash)
    index_manifest.json   written LAST (its presence marks a complete index), self-hashed

Determinism: chunks are ordered by chunk_id (ascending string order); document text = document_prefix + chunk text;
vectors are stored as float32 and the in-memory index is always loaded back from those bytes, so a built index and
a reloaded index behave identically.
"""
import array
import hashlib
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import fmean
from typing import Annotated, List, Literal, Optional, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ai.evaluation.xling.artifacts import create_new_dir, write_frozen, write_new_bytes
from ai.evaluation.xling.constants import CORPUS_CHUNK_COUNT, CORPUS_SHA256, ID_PATTERN, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.determinism import canonical_sha256, content_sha256
from ai.evaluation.xling.encoders import Encoder, EncoderIdentity, EncodingSession
from ai.evaluation.xling.resources import ResourceMonitor, ResourceReport

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]

VECTORS_FILE = "vectors.f32"
MANIFEST_FILE = "index_manifest.json"
RESOURCES_FILE = "build_resources.json"


class EvalIndexError(ValueError):
    """The evaluation index is incomplete, altered, or does not belong to the frozen corpus / encoder."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BuildConfig(_Strict):
    batch_size: int = Field(ge=1)
    dtype: Literal["float32"] = "float32"
    byte_order: Literal["little"] = "little"
    ordering: Literal["chunk_id_ascending"] = "chunk_id_ascending"
    document_text: Literal["document_prefix + chunk.text"] = "document_prefix + chunk.text"


class TokenStats(_Strict):
    max: int
    mean: float
    total: int


class IndexManifest(_Strict):
    schema_version: Literal["imedora.xling.index/1"]
    index_id: Identifier
    created_at: AwareDatetime
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    chunk_count: int
    encoder: EncoderIdentity
    build: BuildConfig
    chunk_ids: Tuple[str, ...]
    chunk_ids_sha256: Sha256
    embedded_documents_sha256: Sha256
    vectors_file: Literal["vectors.f32"] = VECTORS_FILE
    vectors_sha256: Sha256
    vectors_bytes: int
    truncated_chunk_ids: Tuple[str, ...] = ()
    n_truncated_documents: int
    document_tokens: TokenStats
    index_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "IndexManifest":
        if self.chunk_count != CORPUS_CHUNK_COUNT or len(self.chunk_ids) != self.chunk_count:
            raise ValueError("index must cover every chunk of the frozen corpus")
        if list(self.chunk_ids) != sorted(set(self.chunk_ids)):
            raise ValueError("chunk_ids must be unique and in ascending chunk_id order")
        if canonical_sha256(list(self.chunk_ids)) != self.chunk_ids_sha256:
            raise ValueError("chunk_ids_sha256 mismatch")
        if self.vectors_bytes != self.chunk_count * self.encoder.embedding_dim * 4:
            raise ValueError("vectors_bytes does not match chunk_count x dim x float32")
        if self.n_truncated_documents != len(self.truncated_chunk_ids) or \
                not set(self.truncated_chunk_ids) <= set(self.chunk_ids):
            raise ValueError("truncation accounting is inconsistent")
        expected = content_sha256(self.model_dump(mode="json"), "index_sha256")
        if expected != self.index_sha256:
            raise ValueError(f"index_sha256 mismatch: content hashes to {expected}")
        return self


@dataclass(frozen=True)
class EvalIndex:
    manifest: IndexManifest
    chunk_ids: Tuple[str, ...]
    vectors: Tuple[Tuple[float, ...], ...]
    norms: Tuple[float, ...]

    @property
    def identity(self) -> EncoderIdentity:
        return self.manifest.encoder


@dataclass(frozen=True)
class BuiltIndex:
    index: EvalIndex
    directory: Path
    resources: ResourceReport


def _pack(vectors: List[Tuple[float, ...]]) -> bytes:
    arr = array.array("f")
    for v in vectors:
        arr.extend(v)
    if sys.byteorder != "little":  # pragma: no cover - little-endian hosts
        arr.byteswap()
    return arr.tobytes()


def _unpack(data: bytes, rows: int, dim: int) -> Tuple[Tuple[float, ...], ...]:
    arr = array.array("f")
    arr.frombytes(data)
    if sys.byteorder != "little":  # pragma: no cover
        arr.byteswap()
    return tuple(tuple(arr[r * dim:(r + 1) * dim]) for r in range(rows))


def build_index(corpus: CorpusInfo, encoder: Encoder, index_dir: Path, *, index_id: str, created_at: datetime,
                batch_size: int = 32, monitor: Optional[ResourceMonitor] = None) -> BuiltIndex:
    if corpus.sha256 != CORPUS_SHA256:  # pragma: no cover - CorpusInfo exists only for the frozen corpus
        raise EvalIndexError("corpus is not the frozen evaluation corpus")
    monitor = monitor or ResourceMonitor()
    monitor.sample("index:start")
    directory = create_new_dir(index_dir)                    # refuses ai/ and existing directories
    chunk_ids = sorted(corpus.chunks)
    session = EncodingSession(encoder, batch_size=batch_size)
    encoded = session.documents([corpus.chunks[c].text for c in chunk_ids])
    monitor.sample("index:encoded")

    data = _pack([e.vector for e in encoded])
    write_new_bytes(directory / VECTORS_FILE, data)
    tokens = [e.token_count for e in encoded]
    content = dict(
        schema_version="imedora.xling.index/1", index_id=index_id, created_at=created_at,
        corpus_sha256=CORPUS_SHA256, chunk_count=len(chunk_ids), encoder=encoder.identity,
        build=BuildConfig(batch_size=batch_size), chunk_ids=tuple(chunk_ids),
        chunk_ids_sha256=canonical_sha256(chunk_ids),
        embedded_documents_sha256=canonical_sha256([e.embedded_text for e in encoded]),
        vectors_sha256=hashlib.sha256(data).hexdigest(), vectors_bytes=len(data),
        truncated_chunk_ids=tuple(c for c, e in zip(chunk_ids, encoded) if e.truncated),
        n_truncated_documents=sum(1 for e in encoded if e.truncated),
        document_tokens=TokenStats(max=max(tokens), mean=fmean(tokens), total=sum(tokens)),
    )
    draft = IndexManifest.model_construct(**content, index_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    manifest = IndexManifest.model_validate({**dumped, "index_sha256": content_sha256(dumped, "index_sha256")})
    monitor.sample("index:written")
    resources = monitor.report()
    write_frozen(directory / RESOURCES_FILE, resources)
    write_frozen(directory / MANIFEST_FILE, manifest)          # last: marks the index complete
    return BuiltIndex(index=load_index(directory, corpus), directory=directory, resources=resources)


def load_index(index_dir: Path, corpus: CorpusInfo) -> EvalIndex:
    directory = Path(index_dir)
    manifest_path = directory / MANIFEST_FILE
    if not manifest_path.is_file():
        raise EvalIndexError(f"{directory} is not a complete evaluation index (no {MANIFEST_FILE})")
    manifest = IndexManifest.model_validate_json(manifest_path.read_bytes())
    if manifest.corpus_sha256 != corpus.sha256 or list(manifest.chunk_ids) != sorted(corpus.chunks):
        raise EvalIndexError("index does not belong to the verified frozen corpus")
    data = (directory / VECTORS_FILE).read_bytes()
    if len(data) != manifest.vectors_bytes or hashlib.sha256(data).hexdigest() != manifest.vectors_sha256:
        raise EvalIndexError("vectors file does not match the index manifest (altered or truncated)")
    vectors = _unpack(data, manifest.chunk_count, manifest.encoder.embedding_dim)
    norms = tuple(sum(x * x for x in v) ** 0.5 for v in vectors)
    if any(n == 0.0 for n in norms):
        raise EvalIndexError("index contains a zero vector")
    return EvalIndex(manifest=manifest, chunk_ids=manifest.chunk_ids, vectors=vectors, norms=norms)


def read_build_resources(index_dir: Path) -> Optional[ResourceReport]:
    path = Path(index_dir) / RESOURCES_FILE
    return ResourceReport.model_validate_json(path.read_bytes()) if path.is_file() else None
