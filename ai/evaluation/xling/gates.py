"""Unified evaluation gate report (Stage 6.3). Built from VERIFIED artifacts only; never claims final approval.

Inputs: the verified corpus and dataset, the frozen pool and label set, the G0 report (and certificate when G0
passed), the certified run bundles, optionally the orchestration report and the verified model artifacts.

Every gate gets one status:
  pass / fail          the gate is defined and was evaluated
  not_evaluable        the gate is defined but its inputs are missing or not verified (e.g. no G0 certificate)
  pending_decision     the gate needs a threshold or budget that has NOT been approved (all acceptance thresholds,
                       final agreement, latency/memory budgets) - diagnostics are reported, no verdict is invented
Findings are separated into blockers (prevent any final claim), warnings (need human review) and diagnostics (numbers
for humans, never verdicts). `final_eligibility` is per run; `final_approval` is the constant False until approved
acceptance thresholds exist, and synthetic inputs are labelled SYNTHETIC VERIFICATION - NOT AN EVALUATION RESULT.
The report is self-hashed over everything except its generation time, so identical inputs give an identical hash.
This module reads no diagnostic label.
"""
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

from ai.evaluation.xling.artifacts import create_new_dir, write_frozen, write_new_bytes
from ai.evaluation.xling.bindings import BundleLike, as_bundle
from ai.evaluation.xling.constants import ID_PATTERN, PILOT_KAPPA_THRESHOLD, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.coverage import G0Certificate, G0Report
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.encoders import FAKE_MODEL_PREFIX, PrefixScheme, prefix_compatibility_blockers
from ai.evaluation.xling.judging import FinalLabelSet
from ai.evaluation.xling.metrics import METRIC_NAMES, score_run, topic_level_bootstrap, topic_level_wilcoxon
from ai.evaluation.xling.model_artifacts import VerifiedModelArtifact
from ai.evaluation.xling.model_pins import revision_status
from ai.evaluation.xling.planner import SYNTHETIC_PROVIDER_PREFIX
from ai.evaluation.xling.pooling import PoolManifest, run_manifest_sha256, run_results_sha256
from ai.evaluation.xling.stats import mean_defined

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
GateStatus = Literal["pass", "fail", "not_evaluable", "pending_decision"]
SYNTHETIC_HEADLINE = "SYNTHETIC VERIFICATION - NOT AN EVALUATION RESULT"
REAL_HEADLINE = "EVALUATION REPORT - NO FINAL APPROVAL (acceptance thresholds not approved)"
NO_APPROVAL_REASON = ("Final acceptance thresholds (G4/G5), final agreement requirements and operational budgets have "
                      "not been approved; no run can be finally approved by this harness.")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GateResult(_Strict):
    gate_id: str
    title: str
    kind: Literal["integrity", "pilot_diagnostic", "acceptance", "operational"]
    status: GateStatus
    detail: str


class Finding(_Strict):
    category: str
    source: str
    message: str


class RunInput(_Strict):
    run_id: Identifier
    layer: str
    config_id: str
    model_name: Optional[str]
    model_revision: Optional[str]
    manifest_sha256: Sha256
    results_sha256: Sha256
    planner_snapshot_sha256s: Tuple[Sha256, ...]


class RunDiagnostics(_Strict):
    run_id: Identifier
    record_counts: Dict[str, int]
    metric_means: Dict[str, Optional[float]]
    undefined_topics: Dict[str, int]
    queries_truncated: int
    empty_results: int


class ComparisonDiagnostic(_Strict):
    name: str
    run_a: Identifier
    run_b: Identifier
    metric: str
    n_topics: int
    excluded_topics: Tuple[str, ...]
    mean_difference: Optional[float]
    ci_low: Optional[float]
    ci_high: Optional[float]
    confidence: float
    bootstrap_seed: int
    wilcoxon_p: Optional[float]
    note: str = "diagnostic only: no acceptance threshold is approved"


class RunEligibility(_Strict):
    run_id: Identifier
    eligible: bool
    reasons: Tuple[str, ...]


class GateReport(_Strict):
    schema_version: Literal["imedora.xling.gate_report/1"]
    report_id: Identifier
    generated_at: AwareDatetime
    verification_kind: Literal["synthetic", "real"]
    headline: str
    dataset_id: str
    dataset_sha256: Sha256
    corpus_sha256: Sha256
    pool_sha256: Sha256
    label_set_sha256: Sha256
    runs: Tuple[RunInput, ...]
    gates: Tuple[GateResult, ...]
    blockers: Tuple[Finding, ...]
    warnings: Tuple[Finding, ...]
    run_diagnostics: Tuple[RunDiagnostics, ...]
    comparisons: Tuple[ComparisonDiagnostic, ...]
    agreement: Dict[str, Any]
    production_compatibility: Tuple[str, ...]
    final_eligibility: Tuple[RunEligibility, ...]
    final_approval: Literal[False] = False
    final_approval_reason: str = NO_APPROVAL_REASON
    report_sha256: Sha256


def report_digest(report_dump: Dict[str, Any]) -> str:
    return content_sha256({k: v for k, v in report_dump.items() if k != "generated_at"}, "report_sha256")


def _is_synthetic_run(bundle) -> bool:
    m = bundle.manifest
    fake_model = m.model is not None and m.model.name.startswith(FAKE_MODEL_PREFIX)
    fake_planner = m.planner is not None and m.planner.provider.startswith(SYNTHETIC_PROVIDER_PREFIX)
    return m.dataset.synthetic or fake_model or fake_planner


def build_gate_report(*, report_id: str, generated_at: datetime, loaded: LoadedDataset, corpus: CorpusInfo,
                      pool: PoolManifest, labels: FinalLabelSet, g0: G0Report,
                      certificate: Optional[G0Certificate], runs: Sequence[BundleLike],
                      comparisons: Sequence[Tuple[str, str, str, str]] = (),
                      orchestration_not_complete: Optional[Dict[str, str]] = None,
                      verified_models: Sequence[VerifiedModelArtifact] = (),
                      bootstrap_seed: int = 20261119) -> GateReport:
    bundles = sorted((as_bundle(r) for r in runs), key=lambda b: b.run_id)
    blockers: List[Finding] = []
    warnings: List[Finding] = []

    # ---- input integrity: the report only describes verified, mutually consistent artifacts -----------------
    if certificate is not None:
        if (certificate.pool_sha256, certificate.label_set_sha256, certificate.dataset_sha256) != \
                (pool.pool_sha256, labels.label_set_sha256, loaded.sha256) or certificate.report != g0:
            raise ValueError("G0 certificate does not belong to the supplied pool, labels, dataset or G0 report")
        for b in bundles:
            if certificate.runs.get(b.run_id) != (run_manifest_sha256(b.manifest), run_results_sha256(b.results)):
                raise ValueError(f"{b.run_id} is not certified by the supplied G0 certificate")
    if labels.pool_sha256 != pool.pool_sha256 or pool.dataset_sha256 != loaded.sha256:
        raise ValueError("label set / pool / dataset are not linked")

    synthetic = loaded.dataset.synthetic or any(_is_synthetic_run(b) for b in bundles)
    if synthetic:
        blockers.append(Finding(category="synthetic", source="inputs",
                                message="synthetic dataset, fake encoder or fixture planner: verification only"))

    # ---- G0 -----------------------------------------------------------------------------------------------------
    gates: List[GateResult] = [
        GateResult(gate_id="G0", title="Judgment completeness and run integrity", kind="integrity",
                   status="pass" if g0.passed and certificate is not None else "fail",
                   detail="certified" if g0.passed and certificate is not None else f"{len(g0.problems)} problem(s)"),
        GateResult(gate_id="G1", title="Frozen corpus integrity", kind="integrity",
                   status="pass" if corpus.sha256 == pool.corpus_sha256 == labels.corpus_sha256 else "fail",
                   detail=f"corpus {corpus.sha256[:12]}"),
    ]
    for problem in g0.problems:
        blockers.append(Finding(category="g0", source="coverage", message=problem))
    for warning in g0.warnings:
        warnings.append(Finding(category="classification", source="coverage", message=warning))
    for message in loaded.warnings:
        warnings.append(Finding(category="dataset", source="dataset", message=message))

    # ---- orchestration and models -----------------------------------------------------------------------------
    for unit, state in sorted((orchestration_not_complete or {}).items()):
        blockers.append(Finding(category="orchestration", source=unit, message=f"planned unit is {state}"))
    verified = {(a.model_name, a.revision) for a in verified_models}
    for b in bundles:
        model = b.manifest.model
        if model is not None and not model.name.startswith(FAKE_MODEL_PREFIX):
            if (model.name, model.revision) not in verified:
                blockers.append(Finding(category="model_artifact", source=b.run_id,
                                        message=f"{model.name}@{model.revision} has no verified model artifact"))
            status = revision_status(model.name, model.revision)
            if status != "final_approved":
                blockers.append(Finding(category="model_revision", source=b.run_id,
                                        message=f"{model.name}@{model.revision} is a {status} revision, not "
                                                "approved for final evaluation"))

    # ---- agreement (pilot diagnostic; final requirement not approved) -----------------------------------------
    a = labels.agreement
    gates.append(GateResult(
        gate_id="G2-pilot-kappa", title=f"Pilot agreement: quadratic weighted kappa >= {PILOT_KAPPA_THRESHOLD}",
        kind="pilot_diagnostic",
        status={"meets_threshold": "pass", "below_threshold": "fail"}.get(a.pilot_status.value, "not_evaluable"),
        detail=f"quadratic={a.kappa_quadratic} linear(secondary)={a.kappa_linear}"))
    gates.append(GateResult(gate_id="G2-final", title="Final dataset approval and agreement", kind="acceptance",
                            status="pending_decision", detail="final agreement requirement not approved"))
    gates.append(GateResult(gate_id="G3", title="Reproducibility re-run", kind="integrity", status="not_evaluable",
                            detail="requires a recorded re-run comparison (not part of these inputs)"))
    for gid, title in (("G4", "Cross-lingual retrieval acceptance (G4a-G4f)"), ("G5", "Negative-query acceptance")):
        gates.append(GateResult(gate_id=gid, title=title, kind="acceptance", status="pending_decision",
                                detail="acceptance thresholds not approved; see diagnostics"))
    gates.append(GateResult(gate_id="O1-O7", title="Operational budgets (latency, memory, image, licence, ...)",
                            kind="operational", status="pending_decision", detail="budgets not approved"))
    blockers.append(Finding(category="decision", source="thresholds", message=NO_APPROVAL_REASON))

    # ---- per-run diagnostics, eligibility, compatibility ----------------------------------------------------
    run_inputs, diagnostics, eligibility = [], [], []
    compatibility = set()
    scores = {}
    for b in bundles:
        m = b.manifest
        run_inputs.append(RunInput(run_id=b.run_id, layer=m.layer.value,
                                   config_id=m.query_config.config_id if m.query_config else "",
                                   model_name=m.model.name if m.model else None,
                                   model_revision=m.model.revision if m.model else None,
                                   manifest_sha256=run_manifest_sha256(m), results_sha256=run_results_sha256(b.results),
                                   planner_snapshot_sha256s=b.snapshot_sha256s()))
        if m.encoding is not None and m.model is not None:
            scheme = PrefixScheme(document_prefix=m.encoding.document_prefix, query_prefix=m.encoding.query_prefix,
                                  query_instruction=m.encoding.query_instruction)
            compatibility.update(prefix_compatibility_blockers(scheme, m.model.name))
        reasons = list(g0.final_gate_ineligibility.get(b.run_id, ("not covered by G0",)))
        if synthetic and "synthetic verification" not in reasons:
            reasons.append("synthetic verification")
        eligibility.append(RunEligibility(run_id=b.run_id, eligible=g0.passed and not reasons and not synthetic,
                                          reasons=tuple(reasons)))
        if certificate is None:
            continue
        rs = score_run(m, b.results, certificate)
        scores[b.run_id] = rs
        means, undefined = {}, {}
        for metric in METRIC_NAMES:
            means[metric], undefined[metric] = mean_defined(rs.topic_means(metric))
        counts = rs.counts()
        if counts.get("multiple_calls_unaggregated"):
            warnings.append(Finding(category="multi_call", source=b.run_id,
                                    message=f"{counts['multiple_calls_unaggregated']} repeat(s) with several "
                                            "executed search calls have no topic-level score"))
        truncated = sum(1 for r in b.results if r.query_truncated)
        if truncated:
            warnings.append(Finding(category="truncation", source=b.run_id, message=f"{truncated} truncated quer(ies)"))
        diagnostics.append(RunDiagnostics(run_id=b.run_id, record_counts=counts, metric_means=means,
                                          undefined_topics=undefined, queries_truncated=truncated,
                                          empty_results=sum(1 for r in b.results if not r.results)))

    comparison_rows = []
    for name, run_a, run_b, metric in comparisons:
        if run_a not in scores or run_b not in scores:
            warnings.append(Finding(category="comparison", source=name,
                                    message="not computed: runs not certified or G0 not passed"))
            continue
        try:
            boot, excluded = topic_level_bootstrap(scores[run_a], scores[run_b], metric, seed=bootstrap_seed)
            wil, _ = topic_level_wilcoxon(scores[run_a], scores[run_b], metric)
        except ValueError as exc:   # unpaired topics, or fewer than 2 defined topics: no number is invented
            warnings.append(Finding(category="comparison", source=name, message=f"not computed: {exc}"))
            continue
        comparison_rows.append(ComparisonDiagnostic(
            name=name, run_a=run_a, run_b=run_b, metric=metric, n_topics=boot.n_topics, excluded_topics=excluded,
            mean_difference=boot.observed_mean_diff, ci_low=boot.ci_low, ci_high=boot.ci_high,
            confidence=boot.confidence, bootstrap_seed=bootstrap_seed, wilcoxon_p=wil.p_value))

    content = dict(
        schema_version="imedora.xling.gate_report/1", report_id=report_id, generated_at=generated_at,
        verification_kind="synthetic" if synthetic else "real",
        headline=SYNTHETIC_HEADLINE if synthetic else REAL_HEADLINE,
        dataset_id=loaded.dataset.dataset_id, dataset_sha256=loaded.sha256, corpus_sha256=corpus.sha256,
        pool_sha256=pool.pool_sha256, label_set_sha256=labels.label_set_sha256, runs=tuple(run_inputs),
        gates=tuple(gates), blockers=tuple(blockers), warnings=tuple(warnings), run_diagnostics=tuple(diagnostics),
        comparisons=tuple(comparison_rows),
        agreement={"primary_measure": a.primary_measure, "kappa_quadratic": a.kappa_quadratic,
                   "kappa_linear_secondary": a.kappa_linear, "pilot_threshold": a.pilot_threshold,
                   "pilot_status": a.pilot_status.value, "n_items": a.n_items, "n_adjudicated": a.n_adjudicated},
        production_compatibility=tuple(sorted(compatibility)), final_eligibility=tuple(eligibility),
    )
    draft = GateReport.model_construct(**content, report_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    return GateReport.model_validate({**dumped, "report_sha256": report_digest(dumped)})


def verify_gate_report(report: GateReport) -> bool:
    return report_digest(report.model_dump(mode="json")) == report.report_sha256


def render_markdown(report: GateReport) -> str:
    """Deterministic human-readable rendering (no timestamps other than the recorded generation time)."""
    lines = [f"# {report.headline}", "", f"Report `{report.report_id}` - sha256 `{report.report_sha256}`",
             f"Generated {report.generated_at.isoformat()} - dataset `{report.dataset_id}` "
             f"(`{report.dataset_sha256[:12]}`), pool `{report.pool_sha256[:12]}`, labels "
             f"`{report.label_set_sha256[:12]}`", "", f"**Final approval: NO.** {report.final_approval_reason}", "",
             "## Gates", "", "| Gate | Kind | Status | Detail |", "|---|---|---|---|"]
    lines += [f"| {g.gate_id} {g.title} | {g.kind} | {g.status} | {g.detail} |" for g in report.gates]
    for title, findings in (("Blockers", report.blockers), ("Warnings", report.warnings)):
        lines += ["", f"## {title}", ""] + ([f"- [{f.category}] {f.source}: {f.message}" for f in findings] or ["- none"])
    lines += ["", "## Final eligibility (per run)", ""]
    lines += [f"- {e.run_id}: {'eligible' if e.eligible else 'NOT eligible'}"
              + (f" - {'; '.join(e.reasons)}" if e.reasons else "") for e in report.final_eligibility]
    lines += ["", "## Diagnostics (no verdicts)", ""]
    for d in report.run_diagnostics:
        metrics = ", ".join(f"{k}={'n/a' if v is None else f'{v:.4f}'} (undefined {d.undefined_topics[k]})"
                            for k, v in d.metric_means.items())
        lines.append(f"- {d.run_id}: {metrics}; records {d.record_counts}")
    for c in report.comparisons:
        ci = "n/a" if c.ci_low is None else f"[{c.ci_low:.4f}, {c.ci_high:.4f}]"
        lines.append(f"- {c.name} ({c.metric}, {c.run_a} - {c.run_b}): mean diff "
                     f"{'n/a' if c.mean_difference is None else f'{c.mean_difference:.4f}'}, {c.confidence:.0%} CI {ci},"
                     f" Wilcoxon p {c.wilcoxon_p}, topics {c.n_topics}, excluded {list(c.excluded_topics)} - {c.note}")
    lines += ["", "## Production compatibility", ""] + ([f"- {p}" for p in report.production_compatibility] or ["- none"])
    return "\n".join(lines) + "\n"


def write_gate_report(directory: Path, report: GateReport) -> Path:
    """Write-once: <directory>/<report_id>/gate_report.json and gate_report.md."""
    if not verify_gate_report(report):
        raise ValueError("gate report hash does not match its content")
    out = create_new_dir(Path(directory) / report.report_id)
    write_frozen(out / "gate_report.json", report)
    write_new_bytes(out / "gate_report.md", render_markdown(report).encode("utf-8"))
    return out

