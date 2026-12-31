"""Stage 7.2 dataset readiness report: SYNTHETIC fixture only. It reports existing rules and never approves anything."""
import copy
import json

from ai.evaluation.xling.__main__ import main
from ai.evaluation.xling.readiness import PLANNED_PILOT_QUERIES, PLANNED_PILOT_TOPICS, dataset_readiness

FIXTURE = "ai/evaluation/xling/fixtures/synthetic_dataset.json"


def test_counts_and_coverage(loaded):
    r = dataset_readiness(loaded)
    assert r["synthetic"] is True and (r["topics"], r["queries"]) == (5, 15)
    assert (PLANNED_PILOT_TOPICS, PLANNED_PILOT_QUERIES) == (18, 54)
    assert r["by_split"] == {"diagnostic": 1, "final": 1, "pilot": 3}
    assert r["dialects"] == {"AR": {"msa": 5}, "MIX": {"egyptian": 2, "gulf": 2, "msa": 1}}
    assert r["negatives"]["by_role"] == {"clean_negative": 1, "excluded_ambiguous": 1, "positive": 3}
    assert r["gold_pages"] == {"approved": 2, "undecided": 2}
    assert r["final_gate_eligible_topics"] == 0 and r["final_gate_ineligibility_reasons"]["synthetic dataset"] == 5


def test_missing_decisions_are_listed_not_filled(loaded):
    before = loaded.dataset.model_dump_json()
    r = dataset_readiness(loaded)
    assert loaded.dataset.model_dump_json() == before                      # read-only
    assert set(r["missing_human_decisions"]) == {f"SYN-T0{i}" for i in range(1, 6)}
    t02 = r["missing_human_decisions"]["SYN-T02"]
    assert "answerable topic has no approved gold page" in t02
    assert any(m.startswith("gold page sops-decommissioning-medical-devices p29") for m in t02)
    assert any("adjudication missing" in m for m in r["missing_human_decisions"]["SYN-T05"])
    assert all(any(m.startswith("AR: ") for m in needs) for needs in r["missing_human_decisions"].values())


def test_non_primary_dialects_are_reported(loaded):
    data = copy.deepcopy(loaded.dataset.model_dump(mode="json"))
    data["topics"][0]["queries"]["MIX"]["dialect"] = "levantine"
    from ai.evaluation.xling.schemas import Dataset
    altered = type(loaded)(dataset=Dataset.model_validate(data), path=loaded.path, sha256=loaded.sha256)
    r = dataset_readiness(altered)
    assert r["non_primary_dialect_topics"] == [data["topics"][0]["topic_id"]]


def test_cli_reports_json_and_refuses_synthetic_without_flag(capsys):
    assert main(["dataset-readiness", FIXTURE, "--allow-synthetic"]) == 0
    assert json.loads(capsys.readouterr().out)["dataset_id"] == "synthetic-stage1-fixture"
    assert main(["dataset-readiness", FIXTURE]) == 2
