"""Encoders for the evaluation harness (Stage 3).

Design
  - Prefixes are applied in ONE place, by `EncodingSession`, from the encoder's `PrefixScheme`:
        query text    = (query_instruction or "") + query_prefix + text
        document text = document_prefix + text
    Encoders receive the final embedded text and never add anything themselves.
  - Every encoder declares an `EncoderIdentity` (kind, model, 40-hex revision, dimensions, max sequence length,
    pooling, L2 normalisation, prefix scheme). Real-model identities must match the approved MODEL_REGISTRY entry.
  - Every output is validated and the session FAILS CLOSED: wrong count or dimension, non-finite values, a vector
    that is not L2-normalised (|norm - 1| > NORM_TOLERANCE), or a missing token count are errors. Nothing is silently
    renormalised. A text longer than max_seq_length is recorded as truncated (the harness computes this from the
    token count, so an encoder cannot hide truncation).

FakeEncoder: deterministic hashed bag-of-tokens (SHA-256 per token), no third-party dependency, identical output on
  every process and platform. Its model name starts with "SYNTHETIC-" and its "revision" is the SHA-1 of its own
  configuration (a computed fingerprint, not a model commit). Fake runs can never be final-gate eligible.

SentenceTransformerEncoder: lazy adapter for the approved E5 / BGE models. Importing this module imports neither
  sentence-transformers nor torch. The adapter requires a pinned 40-character commit SHA, the approved prefix scheme
  and a VerifiedModelArtifact (model_artifacts.py) of exactly that model and revision: a name or revision label is
  never trusted. `load()` additionally requires the offline environment (network_disabled) and the library,
  re-verifies every file checksum immediately before loading, loads from the verified local DIRECTORY (no hub
  resolution, local_files_only), and verifies dimension, max sequence length, pooling mode and that the model adds
  no prompt of its own. Tests use synthetic artifact directories and an injected stand-in backend.
"""
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Protocol, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai.evaluation.xling.model_artifacts import ModelArtifactError, VerifiedModelArtifact, reverify
from ai.evaluation.xling.model_specs import MODEL_REGISTRY, ModelSpec, validate_commit_sha

NORM_TOLERANCE = 1e-3
FAKE_MODEL_PREFIX = "SYNTHETIC-fake-encoder"


class EncoderError(ValueError):
    """An encoder produced invalid output or metadata (fail closed)."""


class EncoderUnavailable(RuntimeError):
    """A real encoder cannot be used here (missing dependency, revision, offline mode or approval)."""


class PrefixSchemeMismatch(EncoderError):
    """Prefix metadata differs from the approved scheme, or from the index being queried."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------------------------------------------
class PrefixScheme(_Strict):
    document_prefix: str
    query_prefix: str
    query_instruction: Optional[str] = None

    @classmethod
    def from_spec(cls, spec: ModelSpec) -> "PrefixScheme":
        return cls(document_prefix=spec.document_prefix, query_prefix=spec.query_prefix,
                   query_instruction=spec.query_instruction)

    def query_text(self, text: str) -> str:
        return (self.query_instruction or "") + self.query_prefix + text

    def document_text(self, text: str) -> str:
        return self.document_prefix + text


NO_PREFIX = PrefixScheme(document_prefix="", query_prefix="", query_instruction=None)


class EncoderIdentity(_Strict):
    kind: Literal["fake", "sentence_transformers"]
    model_name: str
    revision: str
    embedding_dim: int = Field(gt=0)
    max_seq_length: int = Field(gt=0)
    pooling: Literal["mean", "cls"]
    normalization: Literal["l2"] = "l2"
    similarity: Literal["cosine"] = "cosine"
    prefix_scheme: PrefixScheme

    @field_validator("revision")
    @classmethod
    def _revision(cls, value: str) -> str:
        return validate_commit_sha(value)

    @model_validator(mode="after")
    def _approved(self) -> "EncoderIdentity":
        if self.kind == "fake":
            if not self.model_name.startswith(FAKE_MODEL_PREFIX):
                raise ValueError(f"a fake encoder's model name must start with {FAKE_MODEL_PREFIX!r}")
            return self
        spec = next((s for s in MODEL_REGISTRY.values() if s.name == self.model_name), None)
        if spec is None:
            raise ValueError(f"{self.model_name} is not an approved evaluation model")
        if self.prefix_scheme != PrefixScheme.from_spec(spec):
            raise PrefixSchemeMismatch(f"{self.model_name}: prefix scheme differs from the approved scheme")
        if (self.embedding_dim, self.max_seq_length, self.pooling) != \
                (spec.embedding_dim, spec.max_seq_length, spec.pooling):
            raise ValueError(f"{self.model_name}: dimension / max_seq_length / pooling differ from the approved spec")
        return self

    @property
    def is_fake(self) -> bool:
        return self.kind == "fake"


# ---------------------------------------------------------------------------------------------------------------
# Encoder protocol and validated session
# ---------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class RawEncoding:
    vector: Sequence[float]
    token_count: Optional[int]


class Encoder(Protocol):
    identity: EncoderIdentity

    def encode(self, texts: Sequence[str]) -> Sequence[RawEncoding]:
        """Encode final (already prefixed) texts. Must return one RawEncoding per text, in order."""


@dataclass(frozen=True)
class EncodedText:
    raw_text: str
    embedded_text: str
    vector: Tuple[float, ...]
    token_count: int
    truncated: bool


def validate_encodings(identity: EncoderIdentity, embedded: Sequence[str],
                       raw: Sequence[RawEncoding]) -> List[Tuple[Tuple[float, ...], int, bool]]:
    if len(raw) != len(embedded):
        raise EncoderError(f"encoder returned {len(raw)} vectors for {len(embedded)} texts")
    out = []
    for i, r in enumerate(raw):
        if r.token_count is None or not isinstance(r.token_count, int) or r.token_count < 0:
            raise EncoderError(f"text {i}: missing or invalid token count (truncation cannot be accounted for)")
        vector = tuple(float(x) for x in r.vector)
        if len(vector) != identity.embedding_dim:
            raise EncoderError(f"text {i}: dimension {len(vector)} != expected {identity.embedding_dim}")
        if not all(math.isfinite(x) for x in vector):
            raise EncoderError(f"text {i}: vector contains NaN or Inf")
        norm = math.sqrt(math.fsum(x * x for x in vector))
        if abs(norm - 1.0) > NORM_TOLERANCE:
            raise EncoderError(f"text {i}: vector is not L2-normalised (norm {norm:.6f})")
        out.append((vector, r.token_count, r.token_count > identity.max_seq_length))
    return out


class EncodingSession:
    """Applies the identity's prefix scheme and validates every output. The only path to vectors."""

    def __init__(self, encoder: Encoder, batch_size: int = 32):
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self.encoder, self.identity, self.batch_size = encoder, encoder.identity, batch_size

    def _encode(self, texts: Sequence[str], embedded: List[str]) -> List[EncodedText]:
        out: List[EncodedText] = []
        for start in range(0, len(embedded), self.batch_size):
            batch = embedded[start:start + self.batch_size]
            checked = validate_encodings(self.identity, batch, list(self.encoder.encode(batch)))
            for offset, (vector, tokens, truncated) in enumerate(checked):
                i = start + offset
                out.append(EncodedText(texts[i], embedded[i], vector, tokens, truncated))
        return out

    def queries(self, texts: Sequence[str]) -> List[EncodedText]:
        return self._encode(texts, [self.identity.prefix_scheme.query_text(t) for t in texts])

    def documents(self, texts: Sequence[str]) -> List[EncodedText]:
        return self._encode(texts, [self.identity.prefix_scheme.document_text(t) for t in texts])


PRODUCTION_EMBEDDER = "ai/services/rag/embeddings.py (LocalEmbeddingService.embed_text / embed_documents)"


def prefix_compatibility_blockers(scheme: PrefixScheme, model_name: str) -> Tuple[str, ...]:
    """PRODUCTION compatibility blockers - not evaluation failures.

    The production embedding service embeds raw text: it applies no query prefix/instruction and no document prefix.
    Any evaluation that used a non-empty prefix scheme therefore measures the CANDIDATE pipeline, not production as
    it is today, and must never be read as proof that production retrieval with that model is compatible.
    """
    if not (scheme.query_prefix or scheme.query_instruction or scheme.document_prefix):
        return ()
    return (f"PRODUCTION COMPATIBILITY BLOCKER: {PRODUCTION_EMBEDDER} embeds raw text and does not apply this "
            f"run's query prefix {scheme.query_prefix!r}, query instruction {scheme.query_instruction!r} or document "
            f"prefix {scheme.document_prefix!r}. Results describe the candidate pipeline for {model_name} "
            "and do not show that production retrieval with it is compatible.",)


def production_compatibility_blockers(identity: EncoderIdentity) -> Tuple[str, ...]:
    return prefix_compatibility_blockers(identity.prefix_scheme, identity.model_name)


def require_same_identity(index_identity: EncoderIdentity, query_identity: EncoderIdentity) -> None:
    """Queries must be encoded exactly as the index documents were (model, revision, prefixes, dims, ...)."""
    if index_identity.prefix_scheme != query_identity.prefix_scheme:
        raise PrefixSchemeMismatch("query encoder prefix scheme differs from the index's")
    if index_identity != query_identity:
        raise EncoderError("query encoder identity differs from the index's (model / revision / dims / pooling)")


# ---------------------------------------------------------------------------------------------------------------
# FakeEncoder
# ---------------------------------------------------------------------------------------------------------------
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


class FakeEncoder:
    """Deterministic hashed bag-of-tokens encoder for tests and harness plumbing. SYNTHETIC: not a model."""

    VERSION = 1

    def __init__(self, dim: int = 64, seed: int = 0, max_seq_length: int = 512,
                 prefix_scheme: PrefixScheme = NO_PREFIX, pooling: Literal["mean", "cls"] = "mean"):
        if dim < 8:
            raise ValueError("dim must be >= 8")
        descriptor = {"algorithm": "sha256-hashed-bag-of-tokens", "version": self.VERSION, "dim": dim, "seed": seed,
                      "max_seq_length": max_seq_length}
        fingerprint = hashlib.sha1(json.dumps(descriptor, sort_keys=True).encode("utf-8")).hexdigest()
        self.identity = EncoderIdentity(
            kind="fake", model_name=f"{FAKE_MODEL_PREFIX}/v{self.VERSION}/d{dim}/s{seed}", revision=fingerprint,
            embedding_dim=dim, max_seq_length=max_seq_length, pooling=pooling, prefix_scheme=prefix_scheme,
        )
        self._dim, self._seed = dim, seed
        self._cache: Dict[str, Tuple[int, float]] = {}

    def _bucket(self, token: str) -> Tuple[int, float]:
        hit = self._cache.get(token)
        if hit is None:
            h = int.from_bytes(hashlib.sha256(f"{self._seed}|{token}".encode("utf-8")).digest()[:8], "big")
            hit = (h % self._dim, 1.0 if (h >> 63) & 1 else -1.0)
            self._cache[token] = hit
        return hit

    def encode(self, texts: Sequence[str]) -> List[RawEncoding]:
        out = []
        max_len = self.identity.max_seq_length
        for text in texts:
            tokens = _TOKEN_RE.findall(text.casefold())
            used = tokens[:max_len] or ["<empty>"]
            vec = [0.0] * self._dim
            for token in used:
                index, sign = self._bucket(token)
                vec[index] += sign
            norm = math.sqrt(math.fsum(x * x for x in vec))
            if norm == 0.0:  # every token cancelled out: fall back to a fixed direction
                index, sign = self._bucket("<cancelled>")
                vec = [0.0] * self._dim
                vec[index], norm = sign, 1.0
            out.append(RawEncoding(vector=[x / norm for x in vec], token_count=len(tokens)))
        return out


# ---------------------------------------------------------------------------------------------------------------
# Real-model adapter (lazy)
# ---------------------------------------------------------------------------------------------------------------
_POOLING_ALIASES = {"mean": "mean", "mean_tokens": "mean", "cls": "cls", "cls_token": "cls"}


def _pooling_mode(module: Any) -> Optional[str]:
    """Pooling mode of a sentence-transformers Pooling module, across library versions:
    `get_pooling_mode_str()` (<= 5.x) or the `pooling_mode` attribute / config entry (6.x). None if not a pooling
    module. Unknown names are returned unchanged so the approved-mode check fails closed."""
    raw = None
    if hasattr(module, "get_pooling_mode_str"):
        raw = module.get_pooling_mode_str()
    elif isinstance(getattr(module, "pooling_mode", None), str):
        raw = module.pooling_mode
    elif hasattr(module, "get_config_dict") and type(module).__name__ == "Pooling":
        raw = module.get_config_dict().get("pooling_mode")
    return None if raw is None else _POOLING_ALIASES.get(raw, raw)


class SentenceTransformerEncoder:
    """Adapter for an approved model (E5 or BGE). Fails closed; never downloads (local_files_only + offline env)."""

    def __init__(self, spec: ModelSpec, *, artifact: Optional[VerifiedModelArtifact] = None, device: str = "cpu",
                 batch_size: int = 32, _backend: Any = None):
        revision = spec.require_pinned_revision()            # raises UnpinnedRevisionError
        approved = MODEL_REGISTRY.get(spec.key)
        if approved is None:
            raise EncoderUnavailable(f"{spec.key} is not an approved evaluation model")
        if PrefixScheme.from_spec(spec) != PrefixScheme.from_spec(approved):
            raise PrefixSchemeMismatch(f"{spec.name}: prefixes differ from the approved scheme")
        if spec.model_copy(update={"revision": None}) != approved:
            raise EncoderUnavailable(f"{spec.name}: spec differs from the approved registry entry")
        self.identity = EncoderIdentity(
            kind="sentence_transformers", model_name=spec.name, revision=revision,
            embedding_dim=spec.embedding_dim, max_seq_length=spec.max_seq_length, pooling=spec.pooling,
            prefix_scheme=PrefixScheme.from_spec(spec),
        )
        identity = (spec.key, spec.name, revision)
        if artifact is not None and (artifact.model_key, artifact.model_name, artifact.revision) != identity:
            raise EncoderUnavailable(f"verified artifact {artifact.model_key}@{artifact.revision} is not "
                                     f"{spec.key}@{revision}")
        self.artifact, self.device, self.batch_size = artifact, device, batch_size
        self._backend = None
        if _backend is not None:  # testing seam: a stand-in backend with the sentence-transformers interface
            self._verify_backend(_backend)
            self._backend = _backend

    def load(self) -> None:
        if self._backend is not None:
            return
        if os.environ.get("HF_HUB_OFFLINE") != "1" or os.environ.get("TRANSFORMERS_OFFLINE") != "1":
            raise EncoderUnavailable("real encoders load only inside network_disabled() (offline mode); "
                                     "models are never downloaded by the harness")
        if self.artifact is None:
            raise EncoderUnavailable("a VerifiedModelArtifact is required: models load only from a checksum-verified "
                                     "local snapshot (model_artifacts.verify_model_artifact)")
        try:
            artifact = reverify(self.artifact)       # every file checked again immediately before loading
        except ModelArtifactError as exc:
            raise EncoderUnavailable(f"model artifact failed re-verification: {exc}") from None
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EncoderUnavailable("sentence-transformers is not installed; installing it is a separate, "
                                     "explicitly approved step") from exc
        backend = SentenceTransformer(str(artifact.directory), device=self.device, local_files_only=True)
        self._verify_backend(backend)
        self._backend = backend

    def _verify_backend(self, backend: Any) -> None:
        ident = self.identity
        try:
            dim = (backend.get_embedding_dimension() if hasattr(backend, "get_embedding_dimension")   # 6.x
                   else backend.get_sentence_embedding_dimension())
            max_len = backend.max_seq_length
            tokenizer = backend.tokenizer
        except AttributeError as exc:
            raise EncoderError(f"{ident.model_name}: backend lacks required metadata ({exc})") from exc
        if dim != ident.embedding_dim:
            raise EncoderError(f"{ident.model_name}: backend dimension {dim} != approved {ident.embedding_dim}")
        if max_len != ident.max_seq_length:
            raise EncoderError(f"{ident.model_name}: backend max_seq_length {max_len} != approved {ident.max_seq_length}")
        if tokenizer is None:
            raise EncoderError(f"{ident.model_name}: no tokenizer; truncation cannot be accounted for")
        if getattr(backend, "default_prompt_name", None) is not None:
            raise PrefixSchemeMismatch(f"{ident.model_name}: model config adds its own default prompt")
        modes = [mode for m in (backend if hasattr(backend, "__iter__") else []) if (mode := _pooling_mode(m))]
        if modes != [ident.pooling]:
            raise EncoderError(f"{ident.model_name}: pooling mode {modes or 'unknown'} != approved {ident.pooling!r}")

    def encode(self, texts: Sequence[str]) -> List[RawEncoding]:
        self.load()
        texts = list(texts)
        vectors = self._backend.encode(texts, batch_size=self.batch_size, normalize_embeddings=True,
                                       show_progress_bar=False)
        token_ids = self._backend.tokenizer(texts, add_special_tokens=True, truncation=False)["input_ids"]
        return [RawEncoding(vector=[float(x) for x in v], token_count=len(ids)) for v, ids in zip(vectors, token_ids)]


def real_encoder(model_key: str, revision: str, **kwargs: Any) -> SentenceTransformerEncoder:
    """Convenience constructor: approved spec + an explicitly supplied (human-chosen) commit SHA."""
    spec = MODEL_REGISTRY.get(model_key)
    if spec is None:
        raise EncoderUnavailable(f"{model_key} is not an approved evaluation model")
    return SentenceTransformerEncoder(spec.with_revision(revision), **kwargs)
