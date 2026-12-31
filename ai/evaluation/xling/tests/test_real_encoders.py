"""Stage 7.1 real-encoder smoke tests (OPT-IN). Skipped unless IMEDORA_XLING_REAL_MODELS=1 and the evaluation venv
(torch, sentence-transformers) is active. Uses the existing adapter, the pinned revisions and the verified local
cache only, inside network_disabled(). These tests check encoding behaviour; they say NOTHING about retrieval quality.

    set IMEDORA_XLING_REAL_MODELS=1
    D:\\imedora\\venvs\\xling-eval\\Scripts\\python.exe -m pytest ai/evaluation/xling/tests/test_real_encoders.py -p no:cacheprovider
"""
import math
import os
from contextlib import ExitStack
from pathlib import Path

import pytest

if os.environ.get("IMEDORA_XLING_REAL_MODELS") != "1":
    pytest.skip("real-model smoke tests are opt-in: set IMEDORA_XLING_REAL_MODELS=1", allow_module_level=True)
pytest.importorskip("sentence_transformers")
torch = pytest.importorskip("torch")

from ai.evaluation.xling.encoders import EncodingSession, real_encoder  # noqa: E402
from ai.evaluation.xling.model_artifacts import DEFAULT_MODEL_CACHE_DIR, verify_model_artifact  # noqa: E402
from ai.evaluation.xling.model_pins import MANIFEST_SHA256, SETUP_PINS  # noqa: E402
from ai.evaluation.xling.network import network_disabled  # noqa: E402

CACHE = Path(os.environ.get("IMEDORA_XLING_MODEL_CACHE", str(DEFAULT_MODEL_CACHE_DIR)))
EN = ["How do I run the daily auto test on the LIFEPAK 20e defibrillator?",
      "Decommissioning criteria for medical devices", "MRI room safety screening before entry"]
AR = ["كيف أجري الاختبار الذاتي اليومي لجهاز إزالة الرجفان LIFEPAK 20e؟",
      "معايير إخراج الأجهزة الطبية من الخدمة", "فحوصات السلامة قبل دخول غرفة الرنين المغناطيسي"]
TOKENIZER = {"e5-small": "XLMRoberta", "bge-small-en": "Bert"}
POOLING = {"e5-small": "mean", "bge-small-en": "cls"}


@pytest.fixture(scope="module")
def offline():
    with ExitStack() as stack:
        stack.enter_context(network_disabled())      # no network for the whole module; loading must stay local
        yield


@pytest.fixture(scope="module", params=sorted(SETUP_PINS))
def encoder(request, offline):
    key = request.param
    artifact = verify_model_artifact(CACHE, key, SETUP_PINS[key])
    assert artifact.manifest_sha256 == MANIFEST_SHA256[key]
    enc = real_encoder(key, SETUP_PINS[key], artifact=artifact)
    enc.load()                                        # re-verifies every file, loads from the verified directory
    return key, enc


def _l2(v):
    return math.sqrt(sum(x * x for x in v))


def test_loads_offline_with_approved_identity(encoder):
    key, enc = encoder
    backend = enc._backend
    assert backend is not None and enc.identity.revision == SETUP_PINS[key]
    assert backend.get_embedding_dimension() == 384 and backend.max_seq_length == 512
    assert os.environ.get("HF_HUB_OFFLINE") == "1"


def test_tokenizer_and_truncation(encoder):
    key, enc = encoder
    assert type(enc._backend.tokenizer).__name__.startswith(TOKENIZER[key])
    session = EncodingSession(enc)
    short, long_ = session.documents(["daily auto test", " ".join(["maintenance"] * 700)])
    assert not short.truncated and short.token_count < 20
    assert long_.truncated and long_.token_count > 512


def test_pooling_matches_a_direct_computation(encoder):
    key, enc = encoder
    backend = enc._backend
    texts = EN + AR
    embedded = [enc.identity.prefix_scheme.document_text(t) for t in texts]
    adapter = [r.vector for r in enc.encode(embedded)]
    transformer = backend[0]
    batch = transformer.tokenizer(embedded, padding=True, truncation=True, max_length=512, return_tensors="pt")
    with torch.no_grad():
        hidden = transformer.auto_model(**batch).last_hidden_state
    mask = batch["attention_mask"].unsqueeze(-1).float()
    mean = (hidden * mask).sum(1) / mask.sum(1)
    cls = hidden[:, 0]
    expected = torch.nn.functional.normalize(mean if POOLING[key] == "mean" else cls, dim=-1)
    other = torch.nn.functional.normalize(cls if POOLING[key] == "mean" else mean, dim=-1)
    for a, e, o in zip(adapter, expected.tolist(), other.tolist()):
        assert max(abs(x - y) for x, y in zip(a, e)) < 1e-4                 # the approved pooling
        assert sum(x * y for x, y in zip(a, o)) < 0.9999                    # and not the other one


def test_prefixes_are_applied_and_change_the_vector(encoder):
    key, enc = encoder
    session = EncodingSession(enc)
    q, d = session.queries([EN[0]])[0], session.documents([EN[0]])[0]
    if key == "e5-small":
        assert (q.embedded_text, d.embedded_text) == ("query: " + EN[0], "passage: " + EN[0])
    else:
        assert q.embedded_text == "Represent this sentence for searching relevant passages: " + EN[0]
        assert d.embedded_text == EN[0]
    raw = enc.encode([EN[0]])[0].vector
    assert max(abs(x - y) for x, y in zip(q.vector, raw)) > 1e-3


def test_dimensions_finite_and_normalised_in_both_languages(encoder):
    _, enc = encoder
    session = EncodingSession(enc)                    # validates count, 384 dims, finite values, L2 norm (fail closed)
    for e in session.queries(EN + AR) + session.documents(EN + AR):
        assert len(e.vector) == 384 and all(math.isfinite(x) for x in e.vector)
        assert abs(_l2(e.vector) - 1.0) < 1e-3


def test_arabic_tokenisation(encoder):
    key, enc = encoder
    tok = enc._backend.tokenizer
    ids = [i for t in AR for i in tok(t, add_special_tokens=False)["input_ids"]]
    unk = sum(1 for i in ids if i == tok.unk_token_id) / len(ids)
    if key == "e5-small":
        assert unk == 0.0                             # multilingual vocabulary covers the Arabic sample
    else:
        assert 0.0 <= unk <= 1.0                      # recorded only (diagnostic); see the smoke report


def test_repeated_and_batched_encoding_is_stable(encoder):
    _, enc = encoder
    texts = EN + AR
    first = [r.vector for r in enc.encode(texts)]
    second = [r.vector for r in enc.encode(texts)]
    single = [enc.encode([t])[0].vector for t in texts]
    assert max(abs(x - y) for a, b in zip(first, second) for x, y in zip(a, b)) <= 1e-6
    assert max(abs(x - y) for a, b in zip(first, single) for x, y in zip(a, b)) <= 1e-4
