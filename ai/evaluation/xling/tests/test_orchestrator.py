"""Stage 6.1: run orchestration - immutable plans, write-once resumable attempts, explicit failure states, and a full
SYNTHETIC end-to-end plan (fake index, fixture planner) through pooling, judging, G0 and scoring."""
import json
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling import orchestrator as orch
from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.coverage import certify_g0
from ai.evaluation.xling.metrics import score_run
from ai.evaluation.xling.orchestrator import (
    FakeEncoderSpec, FixturePlannerSpec, IndexSpec, OrchestrationError, PromptSpec, RealEncoderSpec,
    RealPlannerSpec, RunPlan, RunSpec, build_plan_pool, execute_plan, load_bundle, load_layer_b, make_plan,
    statuses, write_report,
)
from ai.evaluation.xling.results import InputVariant
from ai.evaluation.xling.tests.builders import PLANNER_FIXTURE, SYN_HARNESS, T0, run_pipeline
from ai.evaluation.xling.tests.conftest import FIXTURE_PATH

CLOCK = lambda: T0 - timedelta(hours=1)        # noqa: E731 - fixed, so Layer B predates the frozen translations
FIXTURE_PLANNER = FixturePlannerSpec(kind="fixture", fixture_path=str(PLANNER_FIXTURE))


def _runs(planner=FIXTURE_PLANNER):
    return (
        RunSpec(run_id="SYN-LAYERB-RUN-0001", layer="B", config_id="B-AR", input_variant=InputVariant.AR,
                topic_ids=("SYN-T04",), planner=planner, prompt=PromptSpec(), repeats=2),
        RunSpec(run_id="R-A-EN", layer="A", config_id="A6", input_variant=InputVariant.EN, index_id="IDX-E5",
                topic_ids=("SYN-T01", "SYN-T02")),
        RunSpec(run_id="R-A-MT", layer="A", config_id="A9", input_variant=InputVariant.AR_MT_EN, index_id="IDX-E5",
                topic_ids=("SYN-T04",), producer_run_ids=("SYN-LAYERB-RUN-0001",)),
        RunSpec(run_id="R-C-AR", layer="C", config_id="C-AR", input_variant=InputVariant.AR, index_id="IDX-E5",
                topic_ids=("SYN-T01", "SYN-T02", "SYN-T04"), planner=planner, prompt=PromptSpec(), repeats=3),
    )


def _plan(loaded, plan_id="SYN-PLAN-1", runs=None, indexes=None, **kw):
    return make_plan(plan_id=plan_id, created_at=T0, dataset_path=str(FIXTURE_PATH), dataset_sha256=loaded.sha256,
                     allow_synthetic=True, corpus_sha256=loaded.dataset.corpus_sha256, harness=SYN_HARNESS,
                     indexes=indexes or (IndexSpec(index_id="IDX-E5", encoder=FakeEncoderSpec(
                         kind="fake", dim=32, seed=3, prefix_scheme="e5")),),
                     runs=runs or _runs(), **kw)


@pytest.fixture
def plan(loaded):
    return _plan(loaded)


# ---- plan validation -------------------------------------------------------------------------------------------
def test_plan_is_self_hashed_and_validated(loaded, plan):
    raw = json.loads(plan.model_dump_json())
    assert RunPlan.model_validate(raw) == plan
    raw["runs"][1]["seed"] = 2
    with pytest.raises(ValidationError, match="plan_sha256 mismatch"):
        RunPlan.model_validate(raw)
    runs = _runs()
    with pytest.raises(ValidationError, match="unknown index"):
        _plan(loaded, runs=runs[:1] + (runs[1].model_copy(update={"index_id": "IDX-NOPE"}),))
    with pytest.raises(ValidationError, match="earlier layer B run"):
        _plan(loaded, runs=(runs[2], runs[0]))
    with pytest.raises(ValidationError, match="unique"):
        _plan(loaded, runs=runs + (runs[1],))


@pytest.mark.parametrize("kwargs,match", [
    (dict(layer="A", input_variant=InputVariant.EN), "index_id is required"),
    (dict(layer="B", input_variant=InputVariant.AR, planner=FIXTURE_PLANNER, prompt=PromptSpec()), "repeats"),
    (dict(layer="B", input_variant=InputVariant.AR_MT_EN, planner=FIXTURE_PLANNER, prompt=PromptSpec(), repeats=1),
     "authored"),
    (dict(layer="A", input_variant=InputVariant.AR_MT_EN, index_id="IDX"), "producer_run_ids"),
])
def test_run_spec_shapes(kwargs, match):
    with pytest.raises(ValidationError, match=match):
        RunSpec(run_id="R", config_id="C", **kwargs)


# ---- end to end ------------------------------------------------------------------------------------------------
def test_full_synthetic_plan_end_to_end(tmp_path, loaded, corpus, plan):
    report = execute_plan(tmp_path, plan, clock=CLOCK)
    assert report.all_complete and report.executed == ("IDX-E5", "SYN-LAYERB-RUN-0001", "R-A-EN", "R-A-MT", "R-C-AR")
    assert execute_plan(tmp_path, plan, clock=CLOCK).executed == ()          # nothing re-run
    lb = load_layer_b(tmp_path, plan, "SYN-LAYERB-RUN-0001")
    assert lb.snapshot.record("SYN-T04", 1).emitted_query == "MAGNETOM MRI room safety checks before entry"
    bundles = [load_bundle(tmp_path, plan, r, loaded) for r in ("R-A-EN", "R-A-MT", "R-C-AR")]
    assert [len(b.planner_snapshots) for b in bundles] == [0, 1, 1]
    pool = build_plan_pool(tmp_path, plan, "SYN-POOL-ORCH", ["R-A-EN", "R-A-MT", "R-C-AR"], T0)
    p = run_pipeline(loaded, corpus, bundles)
    assert p.pool.items() == pool.items()
    cert = certify_g0(p.pool, p.labels, loaded, corpus, bundles)
    for b in bundles:
        assert score_run(b.manifest, b.results, cert).topics
        assert cert.report.final_gate_ineligibility[b.run_id]             # synthetic: never final-eligible
    with pytest.raises(ArtifactWriteError):
        build_plan_pool(tmp_path, plan, "SYN-POOL-ORCH", ["R-A-EN"], T0)  # pools are write-once


def test_outputs_are_deterministic_across_workspaces(tmp_path, loaded, plan):
    rankings = []
    for ws in ("w1", "w2"):
        execute_plan(tmp_path / ws, plan, clock=CLOCK)
        b = load_bundle(tmp_path / ws, plan, "R-C-AR", loaded)
        rankings.append([[(h.chunk_id, h.score) for h in r.results] for r in b.results])
        assert b.planner_snapshots[0].snapshot_sha256 == load_bundle(tmp_path / "w1", plan, "R-C-AR", loaded) \
            .planner_snapshots[0].snapshot_sha256
    assert rankings[0] == rankings[1]


# ---- failures, blocking, resume ---------------------------------------------------------------------------------
def test_failure_is_recorded_and_dependents_are_blocked_then_resumed(tmp_path, loaded):
    fixture = tmp_path / "later_fixture.json"                               # does not exist yet
    runs = _runs(planner=FixturePlannerSpec(kind="fixture", fixture_path=str(fixture)))
    plan = _plan(loaded, runs=runs)
    report = execute_plan(tmp_path / "ws", plan, clock=CLOCK)
    assert report.state("SYN-LAYERB-RUN-0001") == "failed" and "FileNotFoundError" in \
        next(u.detail for u in report.units if u.unit_id == "SYN-LAYERB-RUN-0001")
    assert report.state("R-A-MT") == "blocked" and report.state("R-C-AR") == "failed"
    assert report.state("R-A-EN") == "complete" and not report.all_complete
    with pytest.raises(OrchestrationError, match="only complete runs can be pooled"):
        build_plan_pool(tmp_path / "ws", plan, "P", ["R-A-EN", "R-C-AR"], T0)
    fixture.write_bytes(PLANNER_FIXTURE.read_bytes())
    again = execute_plan(tmp_path / "ws", plan, clock=CLOCK)
    assert again.all_complete and set(again.executed) == {"SYN-LAYERB-RUN-0001", "R-A-MT", "R-C-AR"}
    unit = tmp_path / "ws" / plan.plan_id / "units" / "SYN-LAYERB-RUN-0001"
    assert (unit / "attempt-1" / "FAILED.json").is_file() and (unit / "attempt-2" / "COMPLETE.json").is_file()


def test_real_planner_and_unverified_models_fail_explicitly(tmp_path, loaded):
    runs = _runs(planner=RealPlannerSpec(kind="real"))
    report = execute_plan(tmp_path / "a", _plan(loaded, runs=runs), clock=CLOCK)
    assert "PlannerUnavailable" in next(u.detail for u in report.units if u.unit_id == "SYN-LAYERB-RUN-0001")
    real = (IndexSpec(index_id="IDX-E5", encoder=RealEncoderSpec(kind="real", model_key="e5-small", revision="a" * 40,
                                                                 cache_root=str(tmp_path / "no-cache"))),)
    report = execute_plan(tmp_path / "b", _plan(loaded, plan_id="SYN-PLAN-REAL", indexes=real), clock=CLOCK)
    assert report.state("IDX-E5") == "failed" and "ModelArtifactError" in report.units[0].detail
    assert {report.state(r) for r in ("R-A-EN", "R-A-MT", "R-C-AR")} == {"blocked"}


def test_interrupted_attempt_is_kept_and_resumed(tmp_path, loaded, plan, monkeypatch):
    real_run_unit = orch._run_unit

    def crash_once(ctx, spec, output):
        if spec.run_id == "R-C-AR":
            raise KeyboardInterrupt
        return real_run_unit(ctx, spec, output)

    monkeypatch.setattr(orch, "_run_unit", crash_once)
    with pytest.raises(KeyboardInterrupt):
        execute_plan(tmp_path, plan, clock=CLOCK)
    assert statuses(tmp_path, plan).state("R-C-AR") == "interrupted"
    monkeypatch.setattr(orch, "_run_unit", real_run_unit)
    report = execute_plan(tmp_path, plan, clock=CLOCK)
    assert report.all_complete and report.executed == ("R-C-AR",)
    unit = tmp_path / plan.plan_id / "units" / "R-C-AR"
    assert sorted(p.name for p in (unit / "attempt-1").iterdir()) == ["STARTED.json"]   # untouched
    assert next(u for u in report.units if u.unit_id == "R-C-AR").complete_attempt == 2


def test_corrupt_output_is_never_used(tmp_path, loaded, plan):
    execute_plan(tmp_path, plan, clock=CLOCK)
    out = tmp_path / plan.plan_id / "units" / "R-A-EN" / "attempt-1" / "output" / "retrieval_results.json"
    out.write_text(out.read_text("utf-8").replace('"rank": 1', '"rank": 1 '), encoding="utf-8")
    assert statuses(tmp_path, plan).state("R-A-EN") == "corrupt"
    with pytest.raises(OrchestrationError, match="corrupt"):
        execute_plan(tmp_path, plan, clock=CLOCK)
    with pytest.raises(OrchestrationError, match="not complete"):
        load_bundle(tmp_path, plan, "R-A-EN", loaded)


def test_plan_ids_and_datasets_are_immutable(tmp_path, loaded, plan):
    execute_plan(tmp_path, plan, clock=CLOCK, only=["IDX-E5"])
    other = _plan(loaded, runs=_runs()[:2])                                 # same id, different content
    with pytest.raises(OrchestrationError, match="already holds a different plan"):
        execute_plan(tmp_path, other, clock=CLOCK)
    stale = make_plan(**{**{k: getattr(plan, k) for k in RunPlan.model_fields
                            if k not in ("schema_version", "plan_sha256")},
                         "plan_id": "SYN-PLAN-STALE", "dataset_sha256": "0" * 64})
    with pytest.raises(OrchestrationError, match="stale plan"):
        execute_plan(tmp_path, stale, clock=CLOCK)


def test_only_runs_named_units_and_reports_are_write_once(tmp_path, loaded, plan):
    report = execute_plan(tmp_path, plan, clock=CLOCK, only=["IDX-E5", "R-A-EN"])
    assert report.executed == ("IDX-E5", "R-A-EN")
    assert report.not_complete() == {"SYN-LAYERB-RUN-0001": "pending", "R-A-MT": "blocked", "R-C-AR": "pending"}
    path = write_report(tmp_path, report, "after-first-pass")
    assert json.loads(path.read_text("utf-8"))["units"][0]["state"] == "complete"
    with pytest.raises(ArtifactWriteError):
        write_report(tmp_path, report, "after-first-pass")
