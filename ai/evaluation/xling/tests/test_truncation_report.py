"""Stage 7.2 truncation accounting regression tests.

Always run: the committed truncation report belongs to the frozen corpus and the pinned models, is internally
consistent, contains no chunk text, and every chunk it lists is still a dot-leader (contents / index) page.
Opt-in (IMEDORA_XLING_REAL_MODELS=1, evaluation venv): the real tokenizers reproduce the report exactly, and the
adapter's own token counts and truncation flags agree with it on the truncated chunks and on chunks near the limit.
"""
import json
import os
import re
from pathlib import Path

import pytest

from ai.evaluation.xling.constants import CORPUS_SHA256
from ai.evaluation.xling.model_pins import MANIFEST_SHA256, PILOT_PINS

REPORT_PATH = Path(__file__).resolve().parents[1] / "setup" / "truncation_report.json"
LEADER = re.compile(r"(?:\.\s?){4,}")
REAL = os.environ.get("IMEDORA_XLING_REAL_MODELS") == "1"


@pytest.fixture(scope="module")
def report():
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def test_report_belongs_to_the_frozen_corpus_and_pinned_models(report):
    assert report["schema_version"] == "imedora.xling.truncation_report/1"
    assert report["corpus_sha256"] == CORPUS_SHA256
    assert set(report["models"]) == set(PILOT_PINS)
    for key, m in report["models"].items():
        assert (m["revision"], m["manifest_sha256"]) == (PILOT_PINS[key], MANIFEST_SHA256[key])
        assert m["max_seq_length"] == 512 and m["n_chunks"] == 4372


def test_report_is_consistent_and_holds_no_text(report, corpus):
    assert '"text"' not in REPORT_PATH.read_text(encoding="utf-8")
    for m in report["models"].values():
        rows = m["truncated"]
        assert m["n_truncated"] == len(rows) == len({r["chunk_id"] for r in rows})
        assert m["max_tokens"] == max(r["tokens"] for r in rows)
        for r in rows:
            chunk = corpus.chunks[r["chunk_id"]]
            assert (chunk.document_id, chunk.page, len(chunk.text)) == (r["document_id"], r["page"], r["chars"])
            assert r["tokens"] > 512 and r["tokens_lost"] == r["tokens"] - 512


def test_every_truncated_chunk_is_a_dot_leader_page(report, corpus):
    for m in report["models"].values():
        assert m["all_truncated_are_dot_leader_pages"] is True
        for r in m["truncated"]:
            assert LEADER.search(corpus.chunks[r["chunk_id"]].text), r["chunk_id"]


def test_recorded_findings(report):
    e5, bge = report["models"]["e5-small"], report["models"]["bge-small-en"]
    assert (e5["n_truncated"], e5["max_tokens"], bge["n_truncated"], bge["max_tokens"]) == (31, 633, 37, 672)
    assert not {r["chunk_id"] for r in e5["truncated"]} & {r["chunk_id"] for r in bge["truncated"]}
    for m in (e5, bge):
        assert m["option_collapse_dot_leaders"]["n_truncated_after"] == 0


@pytest.mark.skipif(not REAL, reason="opt-in: set IMEDORA_XLING_REAL_MODELS=1 (evaluation venv)")
def test_real_tokenizers_reproduce_the_report(report):
    pytest.importorskip("transformers")
    import runpy
    from ai.evaluation.xling.model_artifacts import DEFAULT_MODEL_CACHE_DIR
    build = runpy.run_path(str(REPORT_PATH.with_name("truncation_report.py")), run_name="truncation_report")["build"]
    assert build(DEFAULT_MODEL_CACHE_DIR) == report


@pytest.mark.skipif(not REAL, reason="opt-in: set IMEDORA_XLING_REAL_MODELS=1 (evaluation venv)")
@pytest.mark.parametrize("key", sorted(PILOT_PINS))
def test_adapter_truncation_flags_agree_with_the_report(report, corpus, key):
    pytest.importorskip("sentence_transformers")
    from ai.evaluation.xling.encoders import EncodingSession, real_encoder
    from ai.evaluation.xling.model_artifacts import DEFAULT_MODEL_CACHE_DIR, verify_model_artifact
    from ai.evaluation.xling.network import network_disabled
    rows = {r["chunk_id"]: r["tokens"] for r in report["models"][key]["truncated"]}
    with network_disabled():
        enc = real_encoder(key, PILOT_PINS[key], artifact=verify_model_artifact(DEFAULT_MODEL_CACHE_DIR, key,
                                                                                  PILOT_PINS[key]))
        enc.load()
        tok, scheme = enc._backend.tokenizer, enc.identity.prefix_scheme
        near = sorted((c for c in corpus.chunks
                       if 480 <= len(tok(scheme.document_text(corpus.chunks[c].text))["input_ids"]) <= 512))[:10]
        ids = sorted(rows) + near
        encoded = EncodingSession(enc).documents([corpus.chunks[c].text for c in ids])
    for chunk_id, e in zip(ids, encoded):
        if chunk_id in rows:
            assert e.truncated and e.token_count == rows[chunk_id]
        else:
            assert not e.truncated and e.token_count <= 512
