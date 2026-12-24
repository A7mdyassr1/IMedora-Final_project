"""Run orchestration (Stage 6.1): an immutable run plan executed into a write-once, resumable workspace.

Plan (self-hashed `RunPlan`): dataset (path + SHA-256), frozen corpus, harness revision, index builds (encoder spec)
and runs (Layer A / B / C) with their dependencies. A plan id is never reused with different content.

Workspace (outside ai/):
    <workspace>/<plan_id>/plan.json
    <workspace>/<plan_id>/units/<unit_id>/attempt-<n>/STARTED.json     written first
                                                    /output/...        the unit's artifacts (layer writers)
                                                    /COMPLETE.json     written last: SHA-256 of every output file
                                                    /FAILED.json       written instead when the unit raised
    <workspace>/<plan_id>/pools/<pool_id>.json

Unit state (derived from disk, never stored mutably):
    complete     exactly one attempt has COMPLETE.json and every output file still matches it
    failed       latest attempt has FAILED.json (error recorded verbatim) and no attempt is complete
    interrupted  latest attempt has only STARTED.json (the process died mid-run)
    pending      no attempt yet
    corrupt      a COMPLETE attempt whose files no longer match, or more than one complete attempt -> execution
                 stops; corrupt output is never used
    blocked      (report only) a dependency is not complete, so the unit was not attempted
Re-running executes only units that are not complete, each in a NEW attempt directory; earlier attempts are never
touched. Failed, interrupted, blocked and missing units are reported as such and never counted as complete; a pool
can only be built from complete runs. Everything runs inside network_disabled() after the frozen-corpus check.
"""
import hashlib
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Callable, Dict, List, Literal, Optional, Sequence, Tuple, Union

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ai.evaluation.xling.artifacts import (
    create_new_dir, ensure_directory, read_frozen, write_frozen, write_frozen_json,
)
from ai.evaluation.xling.bindings import RunBundle
from ai.evaluation.xling.constants import ID_PATTERN, SHA256_PATTERN
from ai.evaluation.xling.corpus import CorpusInfo, load_frozen_corpus
from ai.evaluation.xling.dataset import LoadedDataset, load_dataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.encoders import NO_PREFIX, FakeEncoder, PrefixScheme, real_encoder
from ai.evaluation.xling.index import build_index, load_index, read_build_resources
from ai.evaluation.xling.layer_a import DerivationSelector, read_layer_a_run, run_layer_a, write_layer_a_run
from ai.evaluation.xling.layer_b import LayerBRun, read_layer_b_run, run_layer_b, write_layer_b_run
from ai.evaluation.xling.layer_c import read_layer_c_bundle, run_layer_c, write_layer_c_run
from ai.evaluation.xling.model_artifacts import verify_model_artifact
from ai.evaluation.xling.model_specs import BGE_SMALL_EN, E5_SMALL
from ai.evaluation.xling.network import network_disabled
from ai.evaluation.xling.planner import (
    FixturePlanner, execute_planner, load_planner_fixture, p0_prompt_identity, p1_prompt_identity,
)
from ai.evaluation.xling.pooling import PoolManifest, build_pool
from ai.evaluation.xling.prompt_variants import PromptVariantId
from ai.evaluation.xling.results import HarnessInfo, InputVariant
from ai.evaluation.xling.schemas import DerivedVariant

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
Clock = Callable[[], datetime]
_MT = {InputVariant.AR_MT_EN, InputVariant.MIX_MT_EN}


class OrchestrationError(RuntimeError):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} orchestration problem(s):\n  - " + "\n  - ".join(problems[:20]))


class PlannerUnavailable(RuntimeError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------------------------------------------
class FakeEncoderSpec(_Strict):
    kind: Literal["fake"]
    dim: int = Field(default=64, ge=8)
    seed: int = 0
    max_seq_length: int = Field(default=512, ge=1)
    prefix_scheme: Literal["none", "e5", "bge"] = "none"


class RealEncoderSpec(_Strict):
    kind: Literal["real"]
    model_key: Literal["e5-small", "bge-small-en"]
    revision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    cache_root: str


EncoderSpec = Annotated[Union[FakeEncoderSpec, RealEncoderSpec], Field(discriminator="kind")]


class FixturePlannerSpec(_Strict):
    kind: Literal["fixture"]
    fixture_path: str


class RealPlannerSpec(_Strict):
    kind: Literal["real"]                    # not approved / not implemented: always fails explicitly


PlannerSpec = Annotated[Union[FixturePlannerSpec, RealPlannerSpec], Field(discriminator="kind")]


class PromptSpec(_Strict):
    variant: PromptVariantId = PromptVariantId.P0
    p1_prompt_id: Optional[Identifier] = None
    p1_prompt_path: Optional[str] = None

    @model_validator(mode="after")
    def _p1(self) -> "PromptSpec":
        if (self.variant is PromptVariantId.P1) != (self.p1_prompt_id is not None and self.p1_prompt_path is not None):
            raise ValueError("P1 needs an experimental prompt id and file; P0 takes neither")
        return self


class IndexSpec(_Strict):
    index_id: Identifier
    encoder: EncoderSpec
    batch_size: int = Field(default=32, ge=1)


class RunSpec(_Strict):
    run_id: Identifier
    layer: Literal["A", "B", "C"]
    config_id: Identifier
    input_variant: InputVariant
    seed: int = 1
    topic_ids: Optional[Tuple[Identifier, ...]] = None
    index_id: Optional[Identifier] = None                     # A, C
    planner: Optional[PlannerSpec] = None                     # B, C
    prompt: Optional[PromptSpec] = None                       # B, C
    repeats: Optional[int] = Field(default=None, ge=1)        # B, C
    selector: Optional[DerivationSelector] = None             # A with *_mt_en
    producer_run_ids: Tuple[Identifier, ...] = ()             # A with *_mt_en: the Layer B runs that produced them

    @model_validator(mode="after")
    def _shape(self) -> "RunSpec":
        embeds, plans = self.layer in ("A", "C"), self.layer in ("B", "C")
        if embeds != (self.index_id is not None):
            raise ValueError(f"{self.run_id}: index_id is required exactly for layers A and C")
        if plans != (self.planner is not None and self.prompt is not None and self.repeats is not None):
            raise ValueError(f"{self.run_id}: planner, prompt and repeats are required exactly for layers B and C")
        if plans and self.input_variant not in (InputVariant.EN, InputVariant.AR, InputVariant.MIX):
            raise ValueError(f"{self.run_id}: the planner receives an authored EN / AR / MIX query")
        mt = self.input_variant in _MT
        if mt != bool(self.producer_run_ids) or (self.layer != "A" and (mt or self.producer_run_ids)):
            raise ValueError(f"{self.run_id}: producer_run_ids are required exactly for layer A *_mt_en runs")
        return self


class RunPlan(_Strict):
    schema_version: Literal["imedora.xling.run_plan/1"]
    plan_id: Identifier
    created_at: AwareDatetime
    dataset_path: str
    dataset_sha256: Sha256
    allow_synthetic: bool = False
    corpus_sha256: Literal["e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"]
    harness: HarnessInfo
    indexes: Tuple[IndexSpec, ...] = ()
    runs: Tuple[RunSpec, ...] = Field(min_length=1)
    plan_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "RunPlan":
        unit_ids = [i.index_id for i in self.indexes] + [r.run_id for r in self.runs]
        if len(unit_ids) != len(set(unit_ids)):
            raise ValueError("index and run ids must be unique across the plan")
        indexes = {i.index_id for i in self.indexes}
        seen_b = set()
        for r in self.runs:
            if r.index_id is not None and r.index_id not in indexes:
                raise ValueError(f"{r.run_id}: unknown index {r.index_id}")
            for producer in r.producer_run_ids:
                if producer not in seen_b:
                    raise ValueError(f"{r.run_id}: producer {producer} must be an earlier layer B run of the plan")
            if r.layer == "B":
                seen_b.add(r.run_id)
        digest = content_sha256(self.model_dump(mode="json"), "plan_sha256")
        if digest != self.plan_sha256:
            raise ValueError(f"plan_sha256 mismatch: content hashes to {digest}")
        return self

    def dependencies(self, unit_id: str) -> Tuple[str, ...]:
        run = next((r for r in self.runs if r.run_id == unit_id), None)
        if run is None:
            return ()
        return tuple(([run.index_id] if run.index_id else []) + list(run.producer_run_ids))


def make_plan(**content) -> RunPlan:
    draft = RunPlan.model_construct(schema_version="imedora.xling.run_plan/1", **content, plan_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    return RunPlan.model_validate({**dumped, "plan_sha256": content_sha256(dumped, "plan_sha256")})


# ---------------------------------------------------------------------------------------------------------------
# Attempts and state
# ---------------------------------------------------------------------------------------------------------------
class AttemptStarted(_Strict):
    unit_id: Identifier
    attempt: int = Field(ge=1)
    plan_sha256: Sha256
    started_at: AwareDatetime


class AttemptComplete(_Strict):
    unit_id: Identifier
    attempt: int
    finished_at: AwareDatetime
    files: Dict[str, Sha256]          # output path (posix, relative to output/) -> SHA-256


class AttemptFailed(_Strict):
    unit_id: Identifier
    attempt: int
    finished_at: AwareDatetime
    error_type: str
    error: str
    traceback_tail: str


UnitState = Literal["complete", "failed", "interrupted", "pending", "corrupt", "blocked"]


@dataclass(frozen=True)
class UnitStatus:
    unit_id: str
    state: UnitState
    attempts: int
    complete_attempt: Optional[int] = None
    detail: str = ""


@dataclass(frozen=True)
class OrchestrationReport:
    plan_id: str
    plan_sha256: str
    units: Tuple[UnitStatus, ...]
    executed: Tuple[str, ...] = ()

    def state(self, unit_id: str) -> UnitState:
        return next(u.state for u in self.units if u.unit_id == unit_id)

    @property
    def all_complete(self) -> bool:
        return all(u.state == "complete" for u in self.units)

    def not_complete(self) -> Dict[str, str]:
        return {u.unit_id: u.state for u in self.units if u.state != "complete"}


def _plan_dir(workspace: Path, plan: RunPlan) -> Path:
    return Path(workspace) / plan.plan_id


def _unit_dir(workspace: Path, plan: RunPlan, unit_id: str) -> Path:
    return _plan_dir(workspace, plan) / "units" / unit_id


def _attempt_dirs(workspace: Path, plan: RunPlan, unit_id: str) -> List[Path]:
    base = _unit_dir(workspace, plan, unit_id)
    if not base.is_dir():
        return []
    dirs = [p for p in base.iterdir() if p.is_dir() and p.name.startswith("attempt-")]
    return sorted(dirs, key=lambda p: int(p.name.split("-", 1)[1]))


def _hash_outputs(output: Path) -> Dict[str, str]:
    return {p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(output.rglob("*")) if p.is_file()}


def unit_status(workspace: Path, plan: RunPlan, unit_id: str) -> UnitStatus:
    attempts = _attempt_dirs(workspace, plan, unit_id)
    if not attempts:
        return UnitStatus(unit_id, "pending", 0)
    complete = [a for a in attempts if (a / "COMPLETE.json").is_file()]
    if len(complete) > 1:
        return UnitStatus(unit_id, "corrupt", len(attempts), detail="more than one complete attempt")
    if complete:
        a = complete[0]
        record = read_frozen(a / "COMPLETE.json", AttemptComplete)
        actual = _hash_outputs(a / "output") if (a / "output").is_dir() else {}
        if actual != record.files:
            changed = sorted(set(actual) ^ set(record.files) | {k for k in actual if record.files.get(k) != actual[k]})
            return UnitStatus(unit_id, "corrupt", len(attempts), record.attempt,
                              f"output differs from COMPLETE.json: {changed[:5]}")
        return UnitStatus(unit_id, "complete", len(attempts), record.attempt)
    latest = attempts[-1]
    if (latest / "FAILED.json").is_file():
        failed = read_frozen(latest / "FAILED.json", AttemptFailed)
        return UnitStatus(unit_id, "failed", len(attempts), detail=f"{failed.error_type}: {failed.error}")
    return UnitStatus(unit_id, "interrupted", len(attempts), detail=f"{latest.name} has no COMPLETE or FAILED record")


def complete_output(workspace: Path, plan: RunPlan, unit_id: str) -> Path:
    status = unit_status(workspace, plan, unit_id)
    if status.state != "complete":
        raise OrchestrationError([f"{unit_id} is {status.state}, not complete ({status.detail})".rstrip(" ()")])
    return _unit_dir(workspace, plan, unit_id) / f"attempt-{status.complete_attempt}" / "output"


# ---------------------------------------------------------------------------------------------------------------
# Unit executors
# ---------------------------------------------------------------------------------------------------------------
_SCHEMES = {"none": NO_PREFIX, "e5": PrefixScheme.from_spec(E5_SMALL), "bge": PrefixScheme.from_spec(BGE_SMALL_EN)}


def _encoder(spec: EncoderSpec):
    if isinstance(spec, FakeEncoderSpec):
        return FakeEncoder(dim=spec.dim, seed=spec.seed, max_seq_length=spec.max_seq_length,
                           prefix_scheme=_SCHEMES[spec.prefix_scheme], pooling="cls" if spec.prefix_scheme == "bge"
                           else "mean")
    artifact = verify_model_artifact(Path(spec.cache_root), spec.model_key, spec.revision)
    return real_encoder(spec.model_key, spec.revision, artifact=artifact)


def _planner(spec: PlannerSpec):
    if isinstance(spec, RealPlannerSpec):
        raise PlannerUnavailable("real planner integration is not approved or implemented; nothing was run")
    return FixturePlanner(load_planner_fixture(Path(spec.fixture_path)))


def _prompt(spec: PromptSpec):
    if spec.variant is PromptVariantId.P0:
        return p0_prompt_identity()
    return p1_prompt_identity(spec.p1_prompt_id, Path(spec.p1_prompt_path).read_text(encoding="utf-8"))


@dataclass
class _Context:
    workspace: Path
    plan: RunPlan
    loaded: LoadedDataset
    corpus: CorpusInfo
    clock: Clock
    encoders: Dict[str, object] = field(default_factory=dict)


def _index_encoder(ctx: _Context, index_id: str):
    if index_id not in ctx.encoders:
        spec = next(i for i in ctx.plan.indexes if i.index_id == index_id)
        ctx.encoders[index_id] = _encoder(spec.encoder)
    return ctx.encoders[index_id]


def _run_index(ctx: _Context, spec: IndexSpec, output: Path) -> None:
    build_index(ctx.corpus, _index_encoder(ctx, spec.index_id), output, index_id=spec.index_id,
                created_at=ctx.clock(), batch_size=spec.batch_size)


def _run_unit(ctx: _Context, spec: RunSpec, output: Path) -> None:
    common = dict(run_id=spec.run_id, config_id=spec.config_id, loaded=ctx.loaded, corpus=ctx.corpus,
                  harness=ctx.plan.harness, created_at=ctx.clock(), seed=spec.seed)
    if spec.layer == "B":
        run = run_layer_b(**common, snapshot_id=f"SNAP-{spec.run_id}", planner=_planner(spec.planner),
                          prompt=_prompt(spec.prompt), input_variant=spec.input_variant, repeats=spec.repeats,
                          topic_ids=spec.topic_ids)
        write_layer_b_run(run, output)
        return
    index_out = complete_output(ctx.workspace, ctx.plan, spec.index_id)
    index = load_index(index_out, ctx.corpus)
    resources = read_build_resources(index_out)
    build_seconds = resources.elapsed_s if resources is not None else 0.0
    encoder = _index_encoder(ctx, spec.index_id)
    if spec.layer == "A":
        run = run_layer_a(**common, variant=spec.input_variant, index=index, encoder=encoder,
                          index_build_seconds=build_seconds, topic_ids=spec.topic_ids,
                          selector=spec.selector or DerivationSelector())
        write_layer_a_run(run, output)
        return
    snapshot = execute_planner(layer="C", run_id=spec.run_id, snapshot_id=f"SNAP-{spec.run_id}", loaded=ctx.loaded,
                               corpus=ctx.corpus, planner=_planner(spec.planner), prompt=_prompt(spec.prompt),
                               input_variant=spec.input_variant, repeats=spec.repeats, harness=ctx.plan.harness,
                               created_at=ctx.clock(), topic_ids=spec.topic_ids)
    run = run_layer_c(**common, index=index, encoder=encoder, snapshot=snapshot, index_build_seconds=build_seconds)
    write_layer_c_run(run, output)


# ---------------------------------------------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------------------------------------------
def _prepare(workspace: Path, plan: RunPlan, corpus: CorpusInfo) -> LoadedDataset:
    if plan.corpus_sha256 != corpus.sha256:
        raise OrchestrationError(["plan corpus differs from the verified corpus"])
    loaded = load_dataset(Path(plan.dataset_path), corpus, allow_synthetic=plan.allow_synthetic)
    if loaded.sha256 != plan.dataset_sha256:
        raise OrchestrationError(["dataset file differs from the one the plan was made for (stale plan)"])
    ensure_directory(Path(workspace))
    plan_dir = ensure_directory(_plan_dir(workspace, plan))
    plan_file = plan_dir / "plan.json"
    if plan_file.exists():
        if read_frozen(plan_file, RunPlan).plan_sha256 != plan.plan_sha256:
            raise OrchestrationError([f"plan id {plan.plan_id} already holds a different plan; use a new plan id"])
    else:
        write_frozen(plan_file, plan)
    ensure_directory(plan_dir / "units")
    return loaded


def statuses(workspace: Path, plan: RunPlan) -> OrchestrationReport:
    units = []
    states: Dict[str, UnitState] = {}
    for unit_id in [i.index_id for i in plan.indexes] + [r.run_id for r in plan.runs]:
        status = unit_status(workspace, plan, unit_id)
        deps = plan.dependencies(unit_id)
        if status.state != "complete" and any(states.get(d) != "complete" for d in deps):
            waiting = [d for d in deps if states.get(d) != "complete"]
            status = UnitStatus(unit_id, "blocked", status.attempts, detail=f"waiting for {waiting}")
        states[unit_id] = status.state
        units.append(status)
    return OrchestrationReport(plan.plan_id, plan.plan_sha256, tuple(units))


def execute_plan(workspace: Path, plan: RunPlan, *, clock: Optional[Clock] = None,
                 only: Optional[Sequence[str]] = None) -> OrchestrationReport:
    """Run every unit that is not complete (or only the named ones), each in a new attempt. Never overwrites."""
    clock = clock or (lambda: datetime.now(timezone.utc))
    executed: List[str] = []
    with network_disabled():
        corpus = load_frozen_corpus()
        loaded = _prepare(workspace, plan, corpus)
        ctx = _Context(Path(workspace), plan, loaded, corpus, clock)
        corrupt = [u for u in statuses(workspace, plan).units if u.state == "corrupt"]
        if corrupt:
            raise OrchestrationError([f"{u.unit_id} is corrupt: {u.detail}" for u in corrupt])
        specs = [(i.index_id, i) for i in plan.indexes] + [(r.run_id, r) for r in plan.runs]
        for unit_id, spec in specs:
            if only is not None and unit_id not in only:
                continue
            current = statuses(workspace, plan)
            if current.state(unit_id) in ("complete", "blocked"):
                continue
            unit_dir = ensure_directory(_unit_dir(workspace, plan, unit_id))
            attempt_no = len(_attempt_dirs(workspace, plan, unit_id)) + 1
            attempt = create_new_dir(unit_dir / f"attempt-{attempt_no}")
            write_frozen(attempt / "STARTED.json", AttemptStarted(unit_id=unit_id, attempt=attempt_no,
                                                                  plan_sha256=plan.plan_sha256, started_at=clock()))
            executed.append(unit_id)
            try:
                if isinstance(spec, IndexSpec):
                    _run_index(ctx, spec, attempt / "output")
                else:
                    _run_unit(ctx, spec, attempt / "output")
            except Exception as exc:  # noqa: BLE001 - recorded verbatim, never converted into success
                write_frozen(attempt / "FAILED.json", AttemptFailed(
                    unit_id=unit_id, attempt=attempt_no, finished_at=clock(), error_type=type(exc).__name__,
                    error=str(exc)[:2000], traceback_tail=traceback.format_exc()[-2000:]))
                continue
            write_frozen(attempt / "COMPLETE.json", AttemptComplete(
                unit_id=unit_id, attempt=attempt_no, finished_at=clock(), files=_hash_outputs(attempt / "output")))
    report = statuses(workspace, plan)
    return OrchestrationReport(report.plan_id, report.plan_sha256, report.units, tuple(executed))


# ---------------------------------------------------------------------------------------------------------------
# Loading verified outputs
# ---------------------------------------------------------------------------------------------------------------
def load_layer_b(workspace: Path, plan: RunPlan, run_id: str) -> LayerBRun:
    return read_layer_b_run(complete_output(workspace, plan, run_id))


def load_bundle(workspace: Path, plan: RunPlan, run_id: str, loaded: LoadedDataset) -> RunBundle:
    """A poolable RunBundle (layer A or C) read from a complete, checksum-verified attempt."""
    spec = next((r for r in plan.runs if r.run_id == run_id), None)
    if spec is None or spec.layer == "B":
        raise OrchestrationError([f"{run_id} is not a layer A or C run of plan {plan.plan_id}"])
    output = complete_output(workspace, plan, run_id)
    if spec.layer == "C":
        return read_layer_c_bundle(output)
    manifest, results = read_layer_a_run(output)
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    used = set()
    for r in results:
        if r.variant in _MT:
            derived = next(d for d in topics[r.topic_id].derived_queries if d.derivation_id == r.derivation_id)
            if derived.variant in (DerivedVariant.AR_MT_EN, DerivedVariant.MIX_MT_EN):
                used.add(derived.producer.layer_b_run_id)
    unknown = sorted(used - set(spec.producer_run_ids))
    if unknown:
        raise OrchestrationError([f"{run_id} used translations from runs outside its plan producers: {unknown}"])
    snapshots = tuple(load_layer_b(workspace, plan, rid).snapshot for rid in sorted(used))
    return RunBundle(manifest, results, snapshots)


def build_plan_pool(workspace: Path, plan: RunPlan, pool_id: str, run_ids: Sequence[str],
                    created_at: datetime) -> PoolManifest:
    """Pool exactly the named runs; every one must be complete. The pool is written write-once."""
    with network_disabled():
        corpus = load_frozen_corpus()
        loaded = _prepare(workspace, plan, corpus)
        not_complete = {r: unit_status(workspace, plan, r).state for r in run_ids}
        not_complete = {r: s for r, s in not_complete.items() if s != "complete"}
        if not_complete:
            raise OrchestrationError([f"{r} is {s}; only complete runs can be pooled" for r, s in not_complete.items()])
        pool = build_pool(pool_id, created_at, loaded, corpus,
                          [load_bundle(workspace, plan, r, loaded) for r in run_ids])
        ensure_directory(_plan_dir(workspace, plan) / "pools")
        write_frozen(_plan_dir(workspace, plan) / "pools" / f"{pool_id}.json", pool)
        return pool


def write_report(workspace: Path, report: OrchestrationReport, name: str) -> Path:
    directory = ensure_directory(Path(workspace) / report.plan_id / "reports")
    return write_frozen_json(directory / f"{name}.json", {
        "plan_id": report.plan_id, "plan_sha256": report.plan_sha256, "executed": list(report.executed),
        "units": [{"unit_id": u.unit_id, "state": u.state, "attempts": u.attempts,
                   "complete_attempt": u.complete_attempt, "detail": u.detail} for u in report.units]})

