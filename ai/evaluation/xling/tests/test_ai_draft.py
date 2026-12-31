"""Stage 8.1: AI-drafted queries are schema-valid for review but can never be approved or feed a final gate."""
import copy

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.readiness import dataset_readiness
from ai.evaluation.xling.rules import approval_problems
from ai.evaluation.xling.schemas import Dataset, Topic


def _draft_topic(loaded, variants=("EN", "AR", "MIX")):
    raw = copy.deepcopy(loaded.dataset.topics[0].model_dump(mode="json"))
    for v in variants:
        raw["queries"][v]["origin"] = "ai_draft"
        raw["queries"][v]["author_id"] = "AI-DRAFT"
    return raw


def test_ai_draft_is_valid_for_every_variant_and_blocks_approval(loaded):
    topic = Topic.model_validate(_draft_topic(loaded))
    problems = approval_problems(topic)
    for v in ("EN", "AR", "MIX"):
        assert any(p.startswith(f"{v}: query is an AI draft") for p in problems)
    assert any("AI draft" in r for r in final_gate_ineligibility(topic, dataset_synthetic=False))


def test_an_ai_draft_topic_cannot_be_marked_approved(loaded):
    raw = _draft_topic(loaded, variants=("AR",))
    raw["status"] = "approved"
    with pytest.raises(ValidationError, match="AR: query is an AI draft"):
        Topic.model_validate(raw)


@pytest.mark.parametrize("variant,origin", [("EN", "human_authored_native"), ("AR", "human_authored"),
                                            ("MIX", "human_authored")])
def test_wrong_human_origins_are_still_rejected(loaded, variant, origin):
    raw = _draft_topic(loaded, variants=())
    raw["queries"][variant]["origin"] = origin
    with pytest.raises(ValidationError):
        Topic.model_validate(raw)


def test_readiness_lists_ai_drafts_and_proposed_dialects(loaded):
    data = copy.deepcopy(loaded.dataset.model_dump(mode="json"))
    data["topics"][0] = _draft_topic(loaded)
    data["topics"][0]["diagnostic_labels"]["notes"] = "REVIEW FLAG: wording uncertain"
    altered = type(loaded)(dataset=Dataset.model_validate(data), path=loaded.path, sha256=loaded.sha256)
    r = dataset_readiness(altered)
    tid = data["topics"][0]["topic_id"]
    needs = r["missing_human_decisions"][tid]
    assert any(n.startswith("AR: dialect") and "AI-proposed" in n for n in needs)
    assert any(n.startswith("MIX: dialect") and "AI-proposed" in n for n in needs)
    assert r["dialect_decisions_pending"] == 2
    assert r["query_origins"]["EN"] == {"ai_draft": 1, "human_authored": 4}
    assert r["author_notes"][tid] == "REVIEW FLAG: wording uncertain"
