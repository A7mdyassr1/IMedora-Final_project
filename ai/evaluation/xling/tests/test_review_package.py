"""Stage 8.1 review package: blank templates cover every required decision and nothing is pre-filled."""
import csv
import io
import json
from pathlib import Path

import pytest

from ai.evaluation.xling.__main__ import main
from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.dataset import load_dataset
from ai.evaluation.xling.review_package import build_review_package, write_review_package

XLING = Path(__file__).resolve().parents[1]
DRAFT = XLING / "datasets" / "pilot-draft-v0"
COMMITTED = XLING / "review" / "templates" / "pilot-draft-v0"
DECISION_PREFIXES = ("reviewer_alias", "native_arabic", "biomedical_role", "decision", "equivalent_to_en", "natural",
                     "dialect (", "suggested_rewrite", "note", "reviewed_at", "decided_at", "rationale")


@pytest.fixture(scope="module")
def package(corpus):
    loaded = load_dataset(DRAFT / "dataset.json", corpus)
    return loaded, build_review_package(loaded, json.loads((DRAFT / "provenance.json").read_text(encoding="utf-8")))


def _rows(text):
    assert text.startswith("﻿")
    return list(csv.DictReader(io.StringIO(text[1:])))


def test_every_required_decision_has_a_blank_row(package):
    loaded, files = package
    topics = loaded.dataset.topics
    en, ar = _rows(files["query_review_EN.csv"]), _rows(files["query_review_AR_MIX.csv"])
    gold, neg = _rows(files["gold_page_decisions.csv"]), _rows(files["negative_decisions.csv"])
    assert len(en) == len(topics) == 22
    assert sorted((r["query_id"], r["reviewer_slot"]) for r in ar) == sorted(
        (f"{t.topic_id}-{v}", f"R{s}") for t in topics for v in ("AR", "MIX") for s in (1, 2))
    assert len(gold) == 23 and all(r["evidence_chunk_ids"] for r in gold)
    assert {r["topic_id"]: r["required_decision"].split(" ")[0] for r in neg} == {
        "N01": "CONFIRM", "N02": "CONFIRM", "N03": "ADJUDICATION", "N04": "ADJUDICATION"}
    for rows in (en, ar, gold, neg):
        for r in rows:
            assert all(r[c] == "" for c in r if c.startswith(DECISION_PREFIXES)), r


def test_requirements_summary_counts(package):
    text = package[1]["REVIEW_REQUIREMENTS.md"]
    for fragment in ("| 66 queries |", "| 22 reviews (22 queries) |", "| 88 reviews (44 queries) |",
                     "| 23 pages |", "| 2 ambiguous topics |", "Nothing is approved."):
        assert fragment in text


def test_provenance_must_match_the_dataset(package):
    loaded, _ = package
    with pytest.raises(ValueError, match="different dataset"):
        build_review_package(loaded, {"dataset_id": "other", "topics": {}})


def test_write_once_and_cli(package, tmp_path, capsys):
    _, files = package
    out = write_review_package(files, tmp_path / "pkg")
    assert sorted(p.name for p in out.iterdir()) == sorted(files)
    with pytest.raises(ArtifactWriteError):
        write_review_package(files, tmp_path / "pkg")
    with pytest.raises(ArtifactWriteError, match="inside the ai/ package"):
        write_review_package(files, XLING / "review" / "templates" / "should-never-exist")
    args = ["review-package", str(DRAFT / "dataset.json"), "--provenance", str(DRAFT / "provenance.json")]
    assert main(args + ["--out", str(tmp_path / "cli")]) == 0
    assert main(args + ["--out", str(tmp_path / "cli")]) == 2          # refuses to overwrite


def test_committed_blank_templates_match_the_generator(package):
    _, files = package
    assert sorted(p.name for p in COMMITTED.iterdir()) == sorted(files)
    for name, content in files.items():
        assert (COMMITTED / name).read_bytes() == content.encode("utf-8"), name
