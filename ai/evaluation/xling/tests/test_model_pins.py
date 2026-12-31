"""Stage 7.2: pilot vs final-approved revisions, manifest reproducibility, and the gate-report revision blocker."""
import pytest

from ai.evaluation.xling.coverage import certify_g0
from ai.evaluation.xling.gates import build_gate_report
from ai.evaluation.xling.model_artifacts import manifest_reproduces, snapshot_dir
from ai.evaluation.xling.model_pins import (
    FINAL_APPROVED_REVISIONS, MANIFEST_SHA256, PILOT_PINS, SETUP_PINS, TOKENIZER_IDENTITY, revision_status,
)
from ai.evaluation.xling.model_specs import MODEL_REGISTRY
from ai.evaluation.xling.tests.builders import T0, make_fake_snapshot, manifest, record, run_pipeline, doc_chunks

E5 = "intfloat/multilingual-e5-small"


def test_pilot_pins_are_recorded_and_nothing_is_final_approved():
    assert PILOT_PINS == {"e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
                          "bge-small-en": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"}
    assert SETUP_PINS is PILOT_PINS and FINAL_APPROVED_REVISIONS == {}
    assert set(MANIFEST_SHA256) == set(TOKENIZER_IDENTITY) == set(PILOT_PINS) <= set(MODEL_REGISTRY)
    assert all(spec.revision is None for spec in MODEL_REGISTRY.values())       # registry carries no approval


@pytest.mark.parametrize("name,revision,expected", [
    ("e5-small", PILOT_PINS["e5-small"], "pilot"), (E5, PILOT_PINS["e5-small"], "pilot"),
    ("BAAI/bge-small-en-v1.5", PILOT_PINS["bge-small-en"], "pilot"),
    (E5, "f" * 40, "unregistered"), ("someone/model", PILOT_PINS["e5-small"], "unregistered"),
])
def test_revision_status(name, revision, expected):
    assert revision_status(name, revision) == expected


def test_final_approval_is_a_recorded_decision(monkeypatch):
    monkeypatch.setitem(FINAL_APPROVED_REVISIONS, "e5-small", PILOT_PINS["e5-small"])
    assert revision_status(E5, PILOT_PINS["e5-small"]) == "final_approved"


def test_manifest_reproducibility(tmp_path):
    rev = "c" * 40                                   # placeholder, not a model commit
    make_fake_snapshot(tmp_path, "bge-small-en", rev)
    assert manifest_reproduces(tmp_path, "bge-small-en", rev)
    (snapshot_dir(tmp_path, "BAAI/bge-small-en-v1.5", rev) / "config.json").write_bytes(b'{"changed": true}')
    assert not manifest_reproduces(tmp_path, "bge-small-en", rev)


def test_gate_report_blocks_runs_on_pilot_revisions(loaded, corpus):
    chunks = doc_chunks(corpus, "manuals-lifepak-lifepak-20e", 5)
    runs = []
    for run_id, revision in (("R-PILOT", PILOT_PINS["e5-small"]), ("R-UNREG", "e" * 40)):
        m = manifest(loaded, run_id, config_id="A6", variant="EN", scored=("SYN-T01",), model_name=E5,
                     model_revision=revision)
        runs.append((m, [record(corpus, run_id, "SYN-T01", chunks, config_id="A6", variant="EN")]))
    p = run_pipeline(loaded, corpus, runs)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    report = build_gate_report(report_id="SYN-GATE-REV", generated_at=T0, loaded=loaded, corpus=corpus, pool=p.pool,
                               labels=p.labels, g0=cert.report, certificate=cert, runs=runs)
    messages = {f.source: f.message for f in report.blockers if f.category == "model_revision"}
    assert "pilot revision" in messages["R-PILOT"] and "unregistered revision" in messages["R-UNREG"]
    assert report.final_approval is False
