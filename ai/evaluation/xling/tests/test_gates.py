"""Stage 6.3: unified gate report from verified artifacts (SYNTHETIC inputs: never an evaluation result)."""
import json
from datetime import timedelta

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.coverage import certify_g0, check_g0
from ai.evaluation.xling.gates import (
    NO_APPROVAL_REASON, SYNTHETIC_HEADLINE, GateReport, build_gate_report, render_markdown, verify_gate_report,
    write_gate_report,
)
from ai.evaluation.xling.orchestrator import execute_plan, load_bundle
from ai.evaluation.xling.tests.builders import T0, run_pipeline, two_runs
from ai.evaluation.xling.tests.test_orchestrator import CLOCK, _plan

RUNS = ("R-A-EN", "R-A-MT", "R-C-AR")


@pytest.fixture(scope="module")
def evaluated(tmp_path_factory, loaded, corpus):
    workspace = tmp_path_factory.mktemp("gates")
    plan = _plan(loaded)
    assert execute_plan(workspace, plan, clock=CLOCK).all_complete
    bundles = [load_bundle(workspace, plan, r, loaded) for r in RUNS]
    p = run_pipeline(loaded, corpus, bundles)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, bundles)
    return bundles, p, cert


def _report(loaded, corpus, evaluated, **kw):
    bundles, p, cert = evaluated
    args = dict(report_id="SYN-GATE-1", generated_at=T0 + timedelta(days=1), loaded=loaded, corpus=corpus,
                pool=p.pool, labels=p.labels, g0=cert.report, certificate=cert, runs=bundles)
    args.update(kw)
    return build_gate_report(**args)


def test_synthetic_report_never_claims_approval(loaded, corpus, evaluated):
    r = _report(loaded, corpus, evaluated)
    assert r.verification_kind == "synthetic" and r.headline == SYNTHETIC_HEADLINE
    assert r.final_approval is False and r.final_approval_reason == NO_APPROVAL_REASON
    assert [e.run_id for e in r.final_eligibility] == sorted(RUNS)
    assert all(not e.eligible and "synthetic verification" in e.reasons for e in r.final_eligibility)
    assert {f.category for f in r.blockers} >= {"synthetic", "decision"}
    status = {g.gate_id: g.status for g in r.gates}
    assert status == {"G0": "pass", "G1": "pass", "G2-pilot-kappa": "pass", "G2-final": "pending_decision",
                      "G3": "not_evaluable", "G4": "pending_decision", "G5": "pending_decision",
                      "O1-O7": "pending_decision"}
    with pytest.raises(ValidationError):
        GateReport.model_validate({**json.loads(r.model_dump_json()), "final_approval": True})


def test_report_is_reproducible_and_tamper_evident(tmp_path, loaded, corpus, evaluated):
    a = _report(loaded, corpus, evaluated)
    b = _report(loaded, corpus, evaluated, generated_at=T0 + timedelta(days=9))
    assert a.report_sha256 == b.report_sha256 and verify_gate_report(a)
    assert not verify_gate_report(a.model_copy(update={"headline": "APPROVED"}))
    out = write_gate_report(tmp_path, a)
    assert GateReport.model_validate_json((out / "gate_report.json").read_bytes()) == a
    md = (out / "gate_report.md").read_text("utf-8")
    assert md.startswith(f"# {SYNTHETIC_HEADLINE}") and "**Final approval: NO.**" in md
    with pytest.raises(ArtifactWriteError):
        write_gate_report(tmp_path, a)
    with pytest.raises(ValueError, match="does not match"):
        write_gate_report(tmp_path / "x", a.model_copy(update={"headline": "APPROVED"}))


def test_diagnostics_and_comparisons(loaded, corpus, evaluated):
    r = _report(loaded, corpus, evaluated, comparisons=[("self-check", "R-C-AR", "R-C-AR", "ndcg@10"),
                                                         ("unpaired", "R-A-EN", "R-C-AR", "ndcg@10")])
    diag = {d.run_id: d for d in r.run_diagnostics}
    assert set(diag) == set(RUNS) and set(diag["R-C-AR"].metric_means) >= {"ndcg@10", "recall@5", "mrr@10"}
    assert diag["R-C-AR"].record_counts["missing_result"] >= 1               # missing planner output kept visible
    (c,) = r.comparisons
    assert (c.name, c.mean_difference, c.ci_low, c.ci_high) == ("self-check", 0.0, 0.0, 0.0)
    assert "no acceptance threshold" in c.note
    assert any(w.category == "comparison" and "pairing is by topic" in w.message for w in r.warnings)
    assert r.agreement["primary_measure"] == "quadratic_weighted_kappa" and r.agreement["pilot_threshold"] == 0.6
    assert any("PRODUCTION COMPATIBILITY BLOCKER" in p and "'query: '" in p for p in r.production_compatibility)


def test_failed_g0_gives_no_diagnostics(loaded, corpus, evaluated):
    bundles, p, _ = evaluated
    g0 = check_g0(p.pool, p.labels, loaded, corpus, [])                    # fails: no scored runs
    assert not g0.passed and "no scored runs given" in g0.problems
    r = _report(loaded, corpus, evaluated, g0=g0, certificate=None,
                comparisons=[("self-check", "R-C-AR", "R-C-AR", "ndcg@10")])
    assert {g.gate_id: g.status for g in r.gates}["G0"] == "fail"
    assert r.run_diagnostics == () and r.comparisons == ()
    assert any(f.category == "g0" for f in r.blockers)
    assert any("not computed" in w.message for w in r.warnings)
    assert all(not e.eligible for e in r.final_eligibility)


def test_inputs_must_be_the_certified_artifacts(loaded, corpus, evaluated):
    bundles, p, cert = evaluated
    other = run_pipeline(loaded, corpus, bundles[:1])
    with pytest.raises(ValueError, match="does not belong"):
        _report(loaded, corpus, evaluated, pool=other.pool, labels=other.labels)
    changed = bundles[0].__class__(bundles[0].manifest, bundles[0].results[1:], bundles[0].planner_snapshots)
    with pytest.raises(ValueError, match="not certified"):
        _report(loaded, corpus, evaluated, runs=[changed] + bundles[1:])


def test_orchestration_and_model_blockers(loaded, corpus, evaluated):
    r = _report(loaded, corpus, evaluated, orchestration_not_complete={"R-EXTRA": "failed"})
    assert any(f.category == "orchestration" and f.source == "R-EXTRA" for f in r.blockers)
    runs = two_runs(loaded, corpus)                                        # builder manifests name a non-fake model
    p = run_pipeline(loaded, corpus, runs)
    cert = certify_g0(p.pool, p.labels, loaded, corpus, runs)
    r2 = build_gate_report(report_id="SYN-GATE-2", generated_at=T0, loaded=loaded, corpus=corpus, pool=p.pool,
                           labels=p.labels, g0=cert.report, certificate=cert, runs=runs)
    assert any(f.category == "model_artifact" and "no verified model artifact" in f.message for f in r2.blockers)
