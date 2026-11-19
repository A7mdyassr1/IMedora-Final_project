"""Shared fixtures for the Stage 1 harness tests.

- The production corpus/index files are hashed (and their mtimes recorded) at session start and re-checked at
  session end: any test that touched them fails the run.
- `approved_topic_raw()` builds an approved topic IN MEMORY ONLY for rule tests. It is SYN-prefixed, uses
  SYN- placeholder reviewer IDs, is never written to disk, and can never be placed in a dataset (synthetic
  datasets reject approved topics; non-synthetic datasets reject SYN- IDs).
"""
import copy
import hashlib
import json
import os
from pathlib import Path

import pytest

from ai.evaluation.xling.constants import AI_PACKAGE_DIR
from ai.evaluation.xling.corpus import load_frozen_corpus

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_dataset.json"
PROTECTED_FILES = [
    AI_PACKAGE_DIR / "data" / "processed" / "chunks.json",
    AI_PACKAGE_DIR / "data" / "processed" / "vectors.npy",
    AI_PACKAGE_DIR / "data" / "processed" / "ingest_state.json",
    AI_PACKAGE_DIR / "data" / "manifest.json",
    AI_PACKAGE_DIR / "prompts" / "chatbot" / "system.md",   # P0 production prompts: hashed read-only, never changed
    AI_PACKAGE_DIR / "prompts" / "chatbot" / "plan.md",
]


def _fingerprint(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest(), os.stat(path).st_mtime_ns


@pytest.fixture(scope="session", autouse=True)
def production_index_untouched():
    before = {p: _fingerprint(p) for p in PROTECTED_FILES}
    yield
    after = {p: _fingerprint(p) for p in PROTECTED_FILES}
    changed = [str(p) for p in PROTECTED_FILES if before[p] != after[p]]
    assert not changed, f"production corpus/index files changed during the test session: {changed}"


@pytest.fixture(scope="session")
def corpus():
    return load_frozen_corpus()


@pytest.fixture(scope="session")
def loaded(corpus):
    from ai.evaluation.xling.dataset import load_dataset
    return load_dataset(FIXTURE_PATH, corpus, allow_synthetic=True)


def load_variant(tmp_path, corpus, raw: dict, name: str = "variant.json"):
    """Write a modified copy of the synthetic dataset to tmp_path and load it."""
    from ai.evaluation.xling.dataset import load_dataset
    path = tmp_path / name
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return load_dataset(path, corpus, allow_synthetic=True)


@pytest.fixture(scope="session")
def fixture_bytes() -> bytes:
    return FIXTURE_PATH.read_bytes()


@pytest.fixture
def raw_dataset(fixture_bytes) -> dict:
    return json.loads(fixture_bytes.decode("utf-8"))


def topic_by_id(raw: dict, topic_id: str) -> dict:
    return next(t for t in raw["topics"] if t["topic_id"] == topic_id)


T_REVIEW = "2026-11-19T01:00:00Z"


def _arabic_review(reviewer_id: str, **overrides) -> dict:
    record = {"reviewer_id": reviewer_id, "native_arabic": True, "biomedical_role": "SYNTHETIC placeholder role",
              "decision": "approve", "equivalent_to_en": True, "natural": True, "at": T_REVIEW,
              "note": "SYNTHETIC in-memory record"}
    record.update(overrides)
    return record


def approved_topic_raw(raw: dict, split: str = "final") -> dict:
    """In-memory only: SYN-T01 with a review block that satisfies the approval rule."""
    topic = copy.deepcopy(topic_by_id(raw, "SYN-T01"))
    topic["split"] = split
    topic["status"] = "approved"
    topic["review"] = {
        "EN": [{"reviewer_id": "SYN-REVIEWER-EN-01", "native_arabic": False, "biomedical_role": "SYNTHETIC",
                "decision": "approve", "at": T_REVIEW}],
        "AR": [_arabic_review("SYN-REVIEWER-AR-01"), _arabic_review("SYN-REVIEWER-AR-02")],
        "MIX": [_arabic_review("SYN-REVIEWER-AR-01"), _arabic_review("SYN-REVIEWER-AR-02")],
        "gold_reviewer_ids": ["SYN-REVIEWER-GOLD-01"],
        "status_history": [{"status": "draft", "by": "SYN-AUTHOR-EN-01", "at": "2026-11-18T00:00:00Z"},
                           {"status": "in_review", "by": "SYN-AUTHOR-EN-01", "at": "2026-11-18T12:00:00Z"},
                           {"status": "approved", "by": "SYN-REVIEWER-GOLD-01", "at": "2026-11-19T02:00:00Z"}],
    }
    return topic


arabic_review = _arabic_review
