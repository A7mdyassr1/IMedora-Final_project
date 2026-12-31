"""Encoders: FakeEncoder determinism, prefix schemes, fail-closed validation, real-adapter guards (no real model)."""
import hashlib
import math
import os
import subprocess
import sys

import pytest

from ai.evaluation.xling.constants import AI_PACKAGE_DIR
from ai.evaluation.xling.encoders import (
    NO_PREFIX, EncoderError, EncoderIdentity, EncoderUnavailable, EncodingSession, FakeEncoder, PrefixScheme,
    PrefixSchemeMismatch, RawEncoding, SentenceTransformerEncoder, real_encoder, require_same_identity,
    validate_encodings,
)
from ai.evaluation.xling.model_specs import BGE_SMALL_EN, E5_SMALL, UnpinnedRevisionError
from ai.evaluation.xling.network import network_disabled

PLACEHOLDER_SHA = "0" * 40   # format-valid placeholder for adapter tests - NOT a model commit
BGE_INSTRUCTION = "Represent this sentence for searching relevant passages: "
TEXTS = ["How do I run the daily auto test?", "كيف أجري الاختبار الذاتي اليومي؟", "MAGNETOM safety checks"]


def _digest(vectors) -> str:
    return hashlib.sha256(repr([tuple(v) for v in vectors]).encode()).hexdigest()


# ---- FakeEncoder ----------------------------------------------------------------------------------------------
def test_fake_encoder_is_deterministic_and_normalised():
    a, b = FakeEncoder(dim=32, seed=3), FakeEncoder(dim=32, seed=3)
    va, vb = [r.vector for r in a.encode(TEXTS)], [r.vector for r in b.encode(TEXTS)]
    assert va == vb
    assert all(abs(math.sqrt(sum(x * x for x in v)) - 1.0) < 1e-12 for v in va)
    assert [r.vector for r in FakeEncoder(dim=32, seed=4).encode(TEXTS)] != va
    assert a.encode([""])[0].token_count == 0 and len(a.encode([""])[0].vector) == 32


def test_fake_encoder_is_identical_across_processes():
    code = ("import hashlib;from ai.evaluation.xling.encoders import FakeEncoder;"
            f"v=[r.vector for r in FakeEncoder(dim=32,seed=3).encode({TEXTS!r})];"
            "print(hashlib.sha256(repr([tuple(x) for x in v]).encode()).hexdigest())")
    outputs = set()
    for hash_seed in ("1", "98765"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        outputs.add(subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True,
                                   cwd=AI_PACKAGE_DIR.parent, env=env).stdout.strip())
    assert outputs == {_digest(r.vector for r in FakeEncoder(dim=32, seed=3).encode(TEXTS))}


def test_fake_encoder_runs_without_torch_or_sentence_transformers():
    code = ("import sys;from ai.evaluation.xling.encoders import FakeEncoder, EncodingSession;"
            "EncodingSession(FakeEncoder()).queries(['x']);"
            "print(sorted(m for m in ('torch','sentence_transformers','transformers') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True,
                         cwd=AI_PACKAGE_DIR.parent).stdout.strip()
    assert out == "[]"


def test_fake_identity_is_synthetic_and_fingerprinted():
    ident = FakeEncoder(dim=32, seed=3).identity
    assert ident.kind == "fake" and ident.model_name.startswith("SYNTHETIC-fake-encoder")
    assert len(ident.revision) == 40 and ident.revision != FakeEncoder(dim=32, seed=4).identity.revision
    with pytest.raises(ValueError, match="SYNTHETIC-fake-encoder"):
        EncoderIdentity(**{**ident.model_dump(), "model_name": "intfloat-lookalike"})


# ---- prefixes -------------------------------------------------------------------------------------------------
def test_e5_passage_and_query_prefixes():
    session = EncodingSession(FakeEncoder(prefix_scheme=PrefixScheme.from_spec(E5_SMALL)))
    assert session.queries(["abc"])[0].embedded_text == "query: abc"
    assert session.documents(["abc"])[0].embedded_text == "passage: abc"


def test_bge_instruction_prefix_and_no_document_prefix():
    session = EncodingSession(FakeEncoder(prefix_scheme=PrefixScheme.from_spec(BGE_SMALL_EN)))
    assert session.queries(["abc"])[0].embedded_text == BGE_INSTRUCTION + "abc"
    assert session.documents(["abc"])[0].embedded_text == "abc"


def test_prefix_changes_the_vector():
    plain = EncodingSession(FakeEncoder()).queries(["daily auto test"])[0]
    e5 = EncodingSession(FakeEncoder(prefix_scheme=PrefixScheme.from_spec(E5_SMALL))).queries(["daily auto test"])[0]
    assert plain.vector != e5.vector and plain.raw_text == e5.raw_text == "daily auto test"


def test_prefix_scheme_mismatch_rejected():
    e5 = FakeEncoder(prefix_scheme=PrefixScheme.from_spec(E5_SMALL)).identity
    bge = FakeEncoder(prefix_scheme=PrefixScheme.from_spec(BGE_SMALL_EN)).identity
    with pytest.raises(PrefixSchemeMismatch):
        require_same_identity(e5, bge)
    with pytest.raises(EncoderError):
        require_same_identity(e5, FakeEncoder(dim=32, prefix_scheme=PrefixScheme.from_spec(E5_SMALL)).identity)
    require_same_identity(e5, FakeEncoder(prefix_scheme=PrefixScheme.from_spec(E5_SMALL)).identity)


def test_real_identity_must_use_the_approved_scheme():
    good = dict(kind="sentence_transformers", model_name=E5_SMALL.name, revision=PLACEHOLDER_SHA, embedding_dim=384,
                max_seq_length=512, pooling="mean", prefix_scheme=PrefixScheme.from_spec(E5_SMALL))
    EncoderIdentity(**good)
    for change, match in ((dict(prefix_scheme=PrefixScheme.from_spec(BGE_SMALL_EN)), "prefix scheme"),
                          (dict(prefix_scheme=NO_PREFIX), "prefix scheme"),
                          (dict(embedding_dim=768), "approved spec"), (dict(pooling="cls"), "approved spec"),
                          (dict(model_name="some/other-model"), "not an approved")):
        with pytest.raises(ValueError, match=match):
            EncoderIdentity(**{**good, **change})


# ---- fail-closed output validation -----------------------------------------------------------------------------
IDENT = FakeEncoder(dim=8, max_seq_length=4).identity
UNIT = [1.0] + [0.0] * 7


@pytest.mark.parametrize("raw,match", [
    ([RawEncoding(UNIT[:7], 1)], "dimension 7"),
    ([RawEncoding([float("nan")] + [0.0] * 7, 1)], "NaN or Inf"),
    ([RawEncoding([float("inf")] + [0.0] * 7, 1)], "NaN or Inf"),
    ([RawEncoding([2.0] + [0.0] * 7, 1)], "not L2-normalised"),
    ([RawEncoding([0.0] * 8, 1)], "not L2-normalised"),
    ([RawEncoding(UNIT, None)], "token count"),
    ([RawEncoding(UNIT, 1), RawEncoding(UNIT, 1)], "2 vectors for 1 texts"),
])
def test_invalid_encodings_are_rejected(raw, match):
    with pytest.raises(EncoderError, match=match):
        validate_encodings(IDENT, ["t"], raw)


def test_truncation_is_derived_from_token_counts():
    checked = validate_encodings(IDENT, ["a", "b"], [RawEncoding(UNIT, 4), RawEncoding(UNIT, 5)])
    assert [t for _, _, t in checked] == [False, True]
    enc = EncodingSession(FakeEncoder(max_seq_length=3)).queries(["one two three", "one two three four"])
    assert [(e.token_count, e.truncated) for e in enc] == [(3, False), (4, True)]


# ---- real adapters: fail closed without a real model ------------------------------------------------------------
class _Pooling:
    def __init__(self, mode):
        self.mode = mode

    def get_pooling_mode_str(self):
        return self.mode


class StandInBackend:
    """Mimics the sentence-transformers surface used by the adapter. No model, no weights."""

    def __init__(self, dim=384, max_len=512, pooling="mean", prompt=None, tokenizer=True, vector_fn=None):
        self.dim, self.max_seq_length, self.default_prompt_name = dim, max_len, prompt
        self._pooling, self.seen = pooling, []
        self.tokenizer = self._tokenize if tokenizer else None
        self._vector_fn = vector_fn or (lambda i: [1.0 if j == i % dim else 0.0 for j in range(dim)])

    def get_sentence_embedding_dimension(self):
        return self.dim

    def __iter__(self):
        return iter([object(), _Pooling(self._pooling)])

    def encode(self, texts, **kwargs):
        assert kwargs.get("normalize_embeddings") is True
        self.seen.extend(texts)
        return [self._vector_fn(i) for i, _ in enumerate(texts)]

    def _tokenize(self, texts, **kwargs):
        assert kwargs.get("truncation") is False
        return {"input_ids": [[0] * (len(t.split()) + 2) for t in texts]}


def test_adapters_require_pinned_commit_sha():
    with pytest.raises(UnpinnedRevisionError):
        SentenceTransformerEncoder(E5_SMALL)
    with pytest.raises(UnpinnedRevisionError):
        SentenceTransformerEncoder(BGE_SMALL_EN)
    for bad in ("main", "v1.5", "A" * 40, "0" * 39):
        with pytest.raises(ValueError):
            real_encoder("e5-small", bad)


def test_adapter_rejects_modified_prefixes_or_unknown_models():
    tampered = E5_SMALL.model_copy(update={"query_prefix": "search_query: "}).with_revision(PLACEHOLDER_SHA)
    with pytest.raises(PrefixSchemeMismatch):
        SentenceTransformerEncoder(tampered)
    with pytest.raises(EncoderUnavailable):
        real_encoder("e5-large", PLACEHOLDER_SHA)


def test_adapter_load_fails_closed(tmp_path, monkeypatch):
    from ai.evaluation.xling.model_artifacts import verify_model_artifact
    from ai.evaluation.xling.tests.builders import make_fake_snapshot
    make_fake_snapshot(tmp_path, "e5-small", PLACEHOLDER_SHA)            # SYNTHETIC files, not weights
    artifact = verify_model_artifact(tmp_path, "e5-small", PLACEHOLDER_SHA)
    enc = real_encoder("e5-small", PLACEHOLDER_SHA, artifact=artifact)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    with pytest.raises(EncoderUnavailable, match="offline"):
        enc.load()
    with network_disabled():
        no_artifact = real_encoder("bge-small-en", PLACEHOLDER_SHA)
        with pytest.raises(EncoderUnavailable, match="VerifiedModelArtifact is required"):
            no_artifact.load()
        monkeypatch.setitem(sys.modules, "sentence_transformers", None)   # force ImportError
        with pytest.raises(EncoderUnavailable, match="not installed"):
            enc.load()
        with pytest.raises(EncoderUnavailable):
            enc.encode(["x"])


@pytest.mark.parametrize("backend,match", [
    (StandInBackend(dim=768), "dimension 768"),
    (StandInBackend(max_len=256), "max_seq_length 256"),
    (StandInBackend(prompt="query"), "default prompt"),
    (StandInBackend(pooling="cls"), "pooling mode"),
    (StandInBackend(tokenizer=False), "no tokenizer"),
])
def test_adapter_verifies_backend_metadata(backend, match):
    with pytest.raises(EncoderError, match=match):
        SentenceTransformerEncoder(E5_SMALL.with_revision(PLACEHOLDER_SHA), _backend=backend)


def test_adapter_applies_exact_prefixes_through_the_session():
    backend = StandInBackend()
    enc = SentenceTransformerEncoder(E5_SMALL.with_revision(PLACEHOLDER_SHA), _backend=backend)
    session = EncodingSession(enc)
    q = session.queries(["daily auto test"])[0]
    d = session.documents(["chunk text"])[0]
    assert backend.seen == ["query: daily auto test", "passage: chunk text"]
    # tokens are counted on the EMBEDDED text: "query:" + 3 words + 2 special tokens (prefixes use sequence length)
    assert (q.token_count, q.truncated) == (6, False)
    bge_backend = StandInBackend(pooling="cls")
    bge = EncodingSession(SentenceTransformerEncoder(BGE_SMALL_EN.with_revision(PLACEHOLDER_SHA), _backend=bge_backend))
    bge.queries(["x"])
    bge.documents(["y"])
    assert bge_backend.seen == [BGE_INSTRUCTION + "x", "y"]
    assert d.vector[0] == 1.0


def test_adapter_outputs_are_validated():
    for vector_fn, match in ((lambda i: [0.5] * 384, "not L2-normalised"),
                             (lambda i: [float("nan")] * 384, "NaN"),
                             (lambda i: [1.0] + [0.0] * 383 + [0.0], "dimension 385")):
        enc = SentenceTransformerEncoder(E5_SMALL.with_revision(PLACEHOLDER_SHA),
                                         _backend=StandInBackend(vector_fn=vector_fn))
        with pytest.raises(EncoderError, match=match):
            EncodingSession(enc).queries(["x"])


class _Pooling6:
    """sentence-transformers 6.x surface: `pooling_mode` attribute, no get_pooling_mode_str()."""
    def __init__(self, mode):
        self.pooling_mode = mode


class StandInBackend6(StandInBackend):
    def __iter__(self):
        return iter([object(), _Pooling6(self._pooling)])


@pytest.mark.parametrize("mode,ok", [("mean", True), ("mean_tokens", True), ("cls", False), ("weightedmean", False)])
def test_pooling_check_supports_the_6x_attribute_api(mode, ok):
    spec = E5_SMALL.with_revision(PLACEHOLDER_SHA)
    if ok:
        SentenceTransformerEncoder(spec, _backend=StandInBackend6(pooling=mode))
    else:
        with pytest.raises(EncoderError, match="pooling mode"):
            SentenceTransformerEncoder(spec, _backend=StandInBackend6(pooling=mode))
