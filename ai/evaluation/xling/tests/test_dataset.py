"""Dataset loader: strict JSON, synthetic refusal, gold candidates checked against the frozen corpus."""
import hashlib
import json

import pytest

from ai.evaluation.xling.dataset import DatasetValidationError, SyntheticDataError, load_dataset
from ai.evaluation.xling.tests.conftest import FIXTURE_PATH, topic_by_id


def _write(tmp_path, raw) -> "Path":  # noqa: F821
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path


def test_fixture_loads_only_when_synthetic_is_allowed(corpus, fixture_bytes):
    loaded = load_dataset(FIXTURE_PATH, corpus, allow_synthetic=True)
    assert loaded.sha256 == hashlib.sha256(fixture_bytes).hexdigest()
    assert len(loaded.dataset.topics) == 5
    with pytest.raises(SyntheticDataError):
        load_dataset(FIXTURE_PATH, corpus)


def test_loader_requires_verified_corpus(tmp_path):
    with pytest.raises(TypeError):
        load_dataset(FIXTURE_PATH, object(), allow_synthetic=True)  # type: ignore[arg-type]


def test_bom_rejected(tmp_path, corpus, fixture_bytes):
    path = tmp_path / "bom.json"
    path.write_bytes(b"\xef\xbb\xbf" + fixture_bytes)
    with pytest.raises(DatasetValidationError, match="BOM"):
        load_dataset(path, corpus, allow_synthetic=True)


def test_duplicate_json_keys_rejected(tmp_path, corpus, fixture_bytes):
    text = fixture_bytes.decode("utf-8").replace('"synthetic": true,', '"synthetic": true, "synthetic": false,', 1)
    path = tmp_path / "dup.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="duplicate JSON key"):
        load_dataset(path, corpus, allow_synthetic=True)


def test_nan_rejected(tmp_path, corpus):
    path = tmp_path / "nan.json"
    path.write_text('{"x": NaN}', encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="NaN"):
        load_dataset(path, corpus, allow_synthetic=True)


def test_schema_errors_are_reported_with_location(tmp_path, corpus, raw_dataset):
    raw_dataset["topics"][0]["status"] = "done"
    with pytest.raises(DatasetValidationError, match=r"topics\.0\.status"):
        load_dataset(_write(tmp_path, raw_dataset), corpus, allow_synthetic=True)


def test_unknown_gold_document_rejected(tmp_path, corpus, raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["gold_candidates"]["documents"][0]["document_id"] = "manuals-unknown"
    topic_by_id(raw_dataset, "SYN-T01")["gold_page_approvals"] = []  # its approval would no longer match a candidate
    with pytest.raises(DatasetValidationError, match="not in the frozen corpus"):
        load_dataset(_write(tmp_path, raw_dataset), corpus, allow_synthetic=True)


def test_gold_page_without_chunks_rejected(tmp_path, corpus, raw_dataset):
    doc = "manuals-lifepak-lifepak-20e"
    pages = corpus.pages_by_document[doc]
    empty_page = next(p for p in range(1, max(pages) + 1) if p not in pages)
    topic_by_id(raw_dataset, "SYN-T01")["gold_candidates"]["documents"][0]["pages"] = [{"page": empty_page}]
    topic_by_id(raw_dataset, "SYN-T01")["gold_page_approvals"] = []  # its approval would no longer match a candidate
    with pytest.raises(DatasetValidationError, match=f"page {empty_page} has no chunks"):
        load_dataset(_write(tmp_path, raw_dataset), corpus, allow_synthetic=True)


def test_fixture_gold_pages_exist_in_corpus(corpus, raw_dataset):
    for topic in raw_dataset["topics"]:
        for doc in topic["gold_candidates"]["documents"]:
            for ref in doc["pages"]:
                assert corpus.has_page(doc["document_id"], ref["page"])


def test_weak_patient_signals_are_returned_as_warnings(tmp_path, corpus, raw_dataset):
    topic_by_id(raw_dataset, "SYN-T01")["diagnostic_labels"]["notes"] = "part 3200497-000, vendor service@example.org"
    loaded = load_dataset(_write(tmp_path, raw_dataset), corpus, allow_synthetic=True)
    joined = " | ".join(loaded.warnings)
    assert "long digit sequence" in joined and "email address" in joined


def test_en_reviewer_background_is_advisory_only(corpus, raw_dataset):
    from ai.evaluation.xling.rules import approval_advisories
    from ai.evaluation.xling.schemas import Topic
    from ai.evaluation.xling.tests.conftest import approved_topic_raw
    raw = approved_topic_raw(raw_dataset)
    raw["review"]["EN"][0]["biomedical_role"] = "SYNTHETIC technical writer"
    topic = Topic.model_validate(raw)  # still valid: the background is preferred, not required
    assert approval_advisories(topic) == [
        "EN: no approver records a Biomedical or Clinical Engineering background (preferred)"]
    raw["review"]["EN"][0]["biomedical_role"] = "SYNTHETIC Clinical Engineering"
    assert approval_advisories(Topic.model_validate(raw)) == []
