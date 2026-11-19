"""Final-gate eligibility and diagnostic-label isolation."""
import copy

import pytest

from ai.evaluation.xling.diagnostics import diagnostic_labels_by_topic
from ai.evaluation.xling.eligibility import (
    GateTopic, SyntheticGateInputError, final_gate_ineligibility, final_gate_topics, to_gate_topic,
)
from ai.evaluation.xling.schemas import Dataset, Topic, TopicStatus
from ai.evaluation.xling.tests.conftest import approved_topic_raw


def test_synthetic_dataset_never_feeds_final_gates(raw_dataset):
    with pytest.raises(SyntheticGateInputError):
        final_gate_topics(Dataset.model_validate(raw_dataset))


def test_every_fixture_topic_is_ineligible(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    for topic in ds.topics:
        reasons = final_gate_ineligibility(topic, dataset_synthetic=ds.synthetic)
        assert "synthetic dataset" in reasons
        assert any("not 'approved'" in r for r in reasons)


def test_only_synthetic_flag_blocks_a_fully_approved_final_topic(raw_dataset):
    """Proves the rest of the rule passes without ever creating a non-synthetic approved dataset."""
    topic = Topic.model_validate(approved_topic_raw(raw_dataset, split="final"))
    assert final_gate_ineligibility(topic, dataset_synthetic=True) == ["synthetic dataset"]


@pytest.mark.parametrize("split", ["pilot", "diagnostic"])
def test_non_final_splits_never_qualify(raw_dataset, split):
    topic = Topic.model_validate(approved_topic_raw(raw_dataset, split=split))
    reasons = final_gate_ineligibility(topic, dataset_synthetic=False)
    assert reasons == [f"split is '{split}', not 'final'"]


@pytest.mark.parametrize("status", ["draft", "in_review", "rejected", "retired"])
def test_unapproved_statuses_never_qualify(raw_dataset, status):
    raw = approved_topic_raw(raw_dataset)
    raw["status"] = status
    raw["review"]["status_history"][-1]["status"] = status
    topic = Topic.model_validate(raw)
    assert f"status is '{status}', not 'approved'" in final_gate_ineligibility(topic, dataset_synthetic=False)


def test_stored_status_alone_is_not_trusted(raw_dataset):
    """A topic forced to 'approved' without passing validation is still ineligible: the rule is re-checked."""
    valid = Topic.model_validate(approved_topic_raw(raw_dataset))
    weak_review = valid.review.model_copy(update={"AR": valid.review.AR[:1]})
    forced = valid.model_copy(update={"review": weak_review})  # model_copy skips validation
    assert forced.status is TopicStatus.APPROVED
    reasons = final_gate_ineligibility(forced, dataset_synthetic=False)
    assert any(r.startswith("AR: 1 qualified") for r in reasons)


def test_gate_view_has_no_diagnostic_or_review_data(raw_dataset):
    assert "diagnostic_labels" not in GateTopic.model_fields
    assert "review" not in GateTopic.model_fields
    assert "status" not in GateTopic.model_fields
    topic = Dataset.model_validate(raw_dataset).topics[0]
    dumped = to_gate_topic(topic).model_dump()
    assert "diagnostic_labels" not in dumped and "review" not in dumped


def test_diagnostic_labels_cannot_change_gate_outcome(raw_dataset):
    a_raw = approved_topic_raw(raw_dataset)
    b_raw = copy.deepcopy(a_raw)
    b_raw["diagnostic_labels"] = {"difficulty": "hard", "lexical_overlap_en": "low", "has_numbers": False,
                                  "transliterated_terms": ["LIFEPAK"], "query_length_bucket": "long", "notes": "x"}
    a, b = Topic.model_validate(a_raw), Topic.model_validate(b_raw)
    assert a.diagnostic_labels != b.diagnostic_labels
    assert to_gate_topic(a) == to_gate_topic(b)
    for synthetic in (True, False):
        assert final_gate_ineligibility(a, dataset_synthetic=synthetic) == \
            final_gate_ineligibility(b, dataset_synthetic=synthetic)


def test_diagnostics_accessor_returns_labels(raw_dataset):
    ds = Dataset.model_validate(raw_dataset)
    labels = diagnostic_labels_by_topic(ds)
    assert labels["SYN-T01"].difficulty == "easy"
    with pytest.raises(TypeError):
        labels["SYN-T01"] = None  # type: ignore[index]
