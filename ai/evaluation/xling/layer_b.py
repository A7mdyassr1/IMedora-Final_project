"""Layer B - planner translation evaluation (Stage 4; deterministic fixture planners only in this stage).

Workflow
  1. `run_layer_b` runs the planner once per expected (topic, repeat) on the user's EXACT authored query (EN, AR or
     MIX) with prompt variant P0 (unchanged production prompts, hashed read-only) or P1 (experimental), and freezes
     everything in a PlannerSnapshot (planner.py): exact input, output text, every tool call and argument, status,
     repeat identity and automated validation. Missing outputs stay `missing_output`; nothing is invented.
  2. The snapshot and a Layer B RunManifest are bound to the dataset, corpus, prompt and harness revision; both are
     written write-once (`write_layer_b_run`).
  3. `derive_queries` turns completed AR / MIX planner outputs into the frozen *_mt_en DerivedQuery records that
     Layer A uses; G0 later verifies every derived text against this snapshot.
  4. Human adequacy / fluency ratings are a SEPARATE artifact (`PlannerHumanRating`), linked to the snapshot hash;
     automated validation never stands in for them.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Dict, List, Literal, Optional, Sequence, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from ai.evaluation.xling.artifacts import create_new_dir, write_frozen
from ai.evaluation.xling.bindings import snapshot_manifest_problems
from ai.evaluation.xling.constants import (
    CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_SHA256, ID_PATTERN, SHA256_PATTERN,
)
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.layer_a import environment_block
from ai.evaluation.xling.planner import (
    Planner, PlannerSnapshot, PlannerStatus, PromptIdentity, execute_planner, sha256_text, verify_snapshot_hash,
)
from ai.evaluation.xling.results import EnvironmentBlock, HarnessInfo, InputVariant, RunManifest
from ai.evaluation.xling.reviews import EnglishOutputReview, english_review_blockers
from ai.evaluation.xling.schemas import DerivedQuery

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]


class LayerBError(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class LayerBRun:
    manifest: RunManifest
    snapshot: PlannerSnapshot


def planner_block(snapshot: PlannerSnapshot) -> Dict[str, Any]:
    p = snapshot.planner
    return {"provider": p.provider, "model": p.model, "model_version": p.model_version, "temperature": p.temperature,
            "prompt_variant": snapshot.prompt.variant.value, "prompt_sha256": snapshot.prompt.manifest_hashes(),
            "repeats": snapshot.repeats}


def run_layer_b(*, run_id: str, config_id: str, snapshot_id: str, loaded: LoadedDataset, corpus: CorpusInfo,
                planner: Planner, prompt: PromptIdentity, input_variant: InputVariant, repeats: int,
                harness: HarnessInfo, created_at: datetime, seed: int, topic_ids: Optional[Sequence[str]] = None,
                environment: Optional[EnvironmentBlock] = None) -> LayerBRun:
    snapshot = execute_planner(layer="B", run_id=run_id, snapshot_id=snapshot_id, loaded=loaded, corpus=corpus,
                               planner=planner, prompt=prompt, input_variant=input_variant, repeats=repeats,
                               harness=harness, created_at=created_at, topic_ids=topic_ids)
    manifest = RunManifest.model_validate({
        "schema_version": "imedora.xling.run/1", "run_id": run_id, "layer": "B", "created_at": created_at,
        "harness": harness.model_dump(mode="json"),
        "corpus": {"sha256": CORPUS_SHA256, "chunk_count": CORPUS_CHUNK_COUNT, "document_count": CORPUS_DOCUMENT_COUNT},
        "dataset": {"dataset_id": loaded.dataset.dataset_id, "sha256": loaded.sha256,
                    "topic_count": len(loaded.dataset.topics), "scored_topic_ids": list(snapshot.scored_topic_ids),
                    "synthetic": loaded.dataset.synthetic},
        "query_config": {"config_id": config_id, "input_variant": input_variant},
        "planner": planner_block(snapshot),
        "environment": (environment or environment_block()).model_dump(mode="json"),
        "seed": seed, "eligible_for_final_gates": not snapshot.final_gate_blockers,
    })
    return LayerBRun(manifest=manifest, snapshot=snapshot)


def check_layer_b(manifest: RunManifest, snapshot: PlannerSnapshot, loaded: LoadedDataset,
                  corpus: CorpusInfo) -> List[str]:
    """Integrity of a Layer B run: snapshot hash, provenance and binding to its manifest."""
    problems = []
    if manifest.layer.value != "B" or snapshot.layer != "B":
        problems.append("not a layer B run / snapshot")
    if not verify_snapshot_hash(snapshot):
        problems.append("planner snapshot was modified after it was frozen")
    if (snapshot.dataset_sha256, snapshot.dataset_id) != (loaded.sha256, loaded.dataset.dataset_id):
        problems.append("planner snapshot was made on a different dataset version")
    if snapshot.corpus_sha256 != corpus.sha256 or manifest.corpus.sha256 != corpus.sha256:
        problems.append("corpus differs from the verified corpus")
    problems.extend(snapshot_manifest_problems(manifest, snapshot))
    return problems


def underivable_records(snapshot: PlannerSnapshot) -> List[str]:
    """Completed records that cannot become a frozen translation (several executed calls, or a blank query)."""
    return [f"{r.key}: {len(r.valid_calls)} executed search calls" if r.single_valid_call is None
            else f"{r.key}: blank search query"
            for r in snapshot.records if r.status is PlannerStatus.COMPLETED
            and (r.single_valid_call is None or not r.single_valid_call.query.strip())]


def layer_b_final_gate_blockers(run: LayerBRun, english_reviews: Sequence[EnglishOutputReview]) -> Tuple[str, ...]:
    """Snapshot blockers plus every executed search query not approved by two English reviewers."""
    return tuple(run.snapshot.final_gate_blockers) + english_review_blockers(run.snapshot, english_reviews)


def derive_queries(snapshot: PlannerSnapshot, frozen_at: datetime) -> List[DerivedQuery]:
    """Frozen *_mt_en records from AR / MIX planner outputs with exactly ONE executed, non-blank search query.
    Records with several executed calls are ambiguous and are never turned into a translation (see
    `underivable_records`)."""
    if snapshot.layer != "B" or snapshot.input_variant == "EN":
        raise LayerBError("derived translations come from a layer B snapshot of AR or MIX inputs")
    if frozen_at < snapshot.created_at:
        raise LayerBError("a derived query cannot be frozen before its planner snapshot")
    variant = f"{snapshot.input_variant}_mt_en"
    out = []
    for r in snapshot.records:
        call = r.single_valid_call
        if r.status is not PlannerStatus.COMPLETED or call is None or not call.query.strip():
            continue
        out.append(DerivedQuery(
            derivation_id=f"{r.input.topic_id}-{snapshot.input_variant}-MT-R{r.input.planner_repeat_id}-"
                          f"{snapshot.prompt.variant.value}",
            variant=variant, source_query_id=r.input.query_id, text=call.query,
            sha256=sha256_text(call.query), frozen_at=frozen_at,
            producer={"layer_b_run_id": snapshot.run_id, "planner_repeat_id": r.input.planner_repeat_id,
                      "prompt_variant": snapshot.prompt.variant},
        ))
    return out


class PlannerHumanRating(_Strict):
    """Human adequacy / fluency rating of ONE planner output. Kept apart from automated validation."""
    schema_version: Literal["imedora.xling.planner_rating/1"]
    rating_id: Identifier
    snapshot_sha256: Sha256
    topic_id: Identifier
    planner_repeat_id: int = Field(ge=1)
    rater_id: Identifier
    native_arabic: bool
    biomedical_role: str = Field(default="", max_length=200)
    adequacy: int = Field(ge=0, le=3)
    fluency: int = Field(ge=0, le=3)
    at: AwareDatetime
    note: str = Field(default="", max_length=1000)


def rating_problems(rating: PlannerHumanRating, snapshot: PlannerSnapshot) -> List[str]:
    problems = []
    if rating.snapshot_sha256 != snapshot.snapshot_sha256:
        problems.append(f"{rating.rating_id}: rates a different planner snapshot")
    record = snapshot.record(rating.topic_id, rating.planner_repeat_id)
    if record is None or record.status is not PlannerStatus.COMPLETED:
        problems.append(f"{rating.rating_id}: no completed planner output for this topic/repeat")
    if snapshot.input_variant in ("AR", "MIX") and not (rating.native_arabic and rating.biomedical_role.strip()):
        problems.append(f"{rating.rating_id}: AR/MIX planner outputs are rated by native-Arabic biomedical reviewers")
    if rating.at < snapshot.created_at:
        problems.append(f"{rating.rating_id}: rating predates the planner snapshot")
    return problems


_VOLATILE = ("created_at", "environment", "resources")


def snapshot_view(snapshot: PlannerSnapshot) -> Dict[str, Any]:
    """Snapshot content without its creation time and the hash that depends on it."""
    return {k: v for k, v in snapshot.model_dump(mode="json").items() if k not in ("created_at", "snapshot_sha256")}


def reproducible_view(run: LayerBRun) -> Dict[str, Any]:
    return {"manifest": {k: v for k, v in run.manifest.model_dump(mode="json").items() if k not in _VOLATILE},
            "snapshot": snapshot_view(run.snapshot)}


LAYER_B_FILES = ("run_manifest.json", "planner_snapshot.json")


def write_layer_b_run(run: LayerBRun, out_dir: Path) -> Path:
    directory = create_new_dir(out_dir)
    write_frozen(directory / LAYER_B_FILES[0], run.manifest)
    write_frozen(directory / LAYER_B_FILES[1], run.snapshot)
    return directory


def read_layer_b_run(directory: Path) -> LayerBRun:
    directory = Path(directory)
    return LayerBRun(
        manifest=RunManifest.model_validate_json((directory / LAYER_B_FILES[0]).read_bytes()),
        snapshot=PlannerSnapshot.model_validate_json((directory / LAYER_B_FILES[1]).read_bytes()),
    )

