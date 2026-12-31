"""Binding of runs to the exact planner-output snapshots they depend on (Stage 4).

A RunBundle is what pooling, G0 and scoring receive: a run manifest, its retrieval records, and the planner
snapshots the run depends on:
  - Layer C: exactly one snapshot (layer C, same run_id) - the planner calls of this very run. Every VALID search
    call has exactly one retrieval record (same repeat and call index) that honours the call's exact production
    configuration (effective query, top_k, min_score, metadata filters).
  - Layer A with *_mt_en inputs: the Layer B snapshot(s) that produced every derived query used.
  - Layer A with authored or human-reference inputs: none.

`planner_binding_problems` returns every inconsistency; any problem means the run cannot be pooled or certified.
"""
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple, Union

from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.planner import CallDisposition, PlannerSnapshot, PlannerStatus, sha256_text, verify_snapshot_hash
from ai.evaluation.xling.search_contract import chunk_matches
from ai.evaluation.xling.results import InputVariant, Layer, RetrievalResult, RunManifest

_MT = {InputVariant.AR_MT_EN: "AR", InputVariant.MIX_MT_EN: "MIX"}


@dataclass(frozen=True)
class RunBundle:
    manifest: RunManifest
    results: Tuple[RetrievalResult, ...]
    planner_snapshots: Tuple[PlannerSnapshot, ...] = ()

    @property
    def run_id(self) -> str:
        return self.manifest.run_id

    def snapshot_sha256s(self) -> Tuple[str, ...]:
        return tuple(sorted(s.snapshot_sha256 for s in self.planner_snapshots))


BundleLike = Union[RunBundle, Tuple]


def as_bundle(item: BundleLike) -> RunBundle:
    if isinstance(item, RunBundle):
        return item
    if len(item) == 2:
        return RunBundle(item[0], tuple(item[1]))
    if len(item) == 3:
        return RunBundle(item[0], tuple(item[1]), tuple(item[2]))
    raise TypeError("a run is (manifest, results) or (manifest, results, planner_snapshots) or a RunBundle")


def snapshot_manifest_problems(manifest: RunManifest, snapshot: PlannerSnapshot) -> List[str]:
    rid = manifest.run_id
    p: List[str] = []
    if (snapshot.run_id, snapshot.layer) != (rid, manifest.layer.value):
        p.append(f"{rid}: planner snapshot belongs to run {snapshot.run_id} (layer {snapshot.layer})")
    if snapshot.harness != manifest.harness:
        p.append(f"{rid}: planner snapshot harness revision differs from the run manifest")
    if (snapshot.dataset_id, snapshot.dataset_sha256, snapshot.dataset_synthetic) != \
            (manifest.dataset.dataset_id, manifest.dataset.sha256, manifest.dataset.synthetic):
        p.append(f"{rid}: planner snapshot dataset differs from the run manifest")
    pb = manifest.planner
    if pb is None:
        p.append(f"{rid}: run manifest has no planner block")
        return p
    if (pb.provider, pb.model, pb.model_version, pb.temperature) != \
            (snapshot.planner.provider, snapshot.planner.model, snapshot.planner.model_version,
             snapshot.planner.temperature):
        p.append(f"{rid}: planner identity differs between manifest and snapshot")
    if pb.prompt_variant is not snapshot.prompt.variant or pb.prompt_sha256 != snapshot.prompt.manifest_hashes():
        p.append(f"{rid}: prompt variant or prompt hashes differ between manifest and snapshot")
    if pb.repeats != snapshot.repeats:
        p.append(f"{rid}: repeat count differs between manifest and snapshot")
    if manifest.query_config is None or manifest.query_config.input_variant.value != snapshot.input_variant:
        p.append(f"{rid}: input language variant differs between manifest and snapshot")
    if tuple(sorted(set(manifest.dataset.scored_topic_ids))) != snapshot.scored_topic_ids:
        p.append(f"{rid}: scored topics differ between manifest and snapshot")
    if manifest.eligible_for_final_gates and snapshot.final_gate_blockers:
        p.append(f"{rid}: manifest claims final-gate eligibility but the snapshot is blocked")
    return p


def _common_snapshot_problems(rid: str, snapshot: PlannerSnapshot, loaded: LoadedDataset,
                              corpus: CorpusInfo) -> List[str]:
    p = []
    if not verify_snapshot_hash(snapshot):
        p.append(f"{rid}: planner snapshot {snapshot.snapshot_id} was modified after it was frozen")
    if (snapshot.dataset_sha256, snapshot.dataset_id) != (loaded.sha256, loaded.dataset.dataset_id):
        p.append(f"{rid}: planner snapshot {snapshot.snapshot_id} was made on a different dataset version")
    if snapshot.corpus_sha256 != corpus.sha256:
        p.append(f"{rid}: planner snapshot corpus differs from the verified corpus")
    return p


def layer_c_binding_problems(manifest: RunManifest, results: Sequence[RetrievalResult],
                             snapshot: PlannerSnapshot, corpus: CorpusInfo) -> Tuple[List[str], List[str]]:
    """(problems, instrumentation gaps). Each retrieval record must belong to a VALID search call (same repeat and
    call index), carry SHA-256 of exactly that call's effective query, and respect its top_k, min_score and filters.
    A valid call without a record is an instrumentation gap."""
    rid = manifest.run_id
    problems, gaps = [], []
    seen = set()
    for r in results:
        key = (r.topic_id, r.planner_repeat_id, r.search_call_index)
        where = f"{rid}/{r.topic_id}/repeat {r.planner_repeat_id}/call {r.search_call_index}"
        record = snapshot.record(r.topic_id, r.planner_repeat_id) if r.planner_repeat_id is not None else None
        if record is None:
            problems.append(f"{where}: retrieval record has no planner record")
            continue
        if key in seen:
            problems.append(f"{where}: duplicate retrieval record for one search call")
            continue
        seen.add(key)
        call = next((c for c in record.search_calls if c.call_index == r.search_call_index), None)
        if call is None or call.disposition is not CallDisposition.VALID:
            state = call.disposition.value if call is not None else f"planner status {record.status.value}"
            problems.append(f"{where}: retrieval record exists but the search call is {state}")
            continue
        if r.query_text_sha256 != sha256_text(call.query):
            problems.append(f"{where}: retrieval query is not the planner's exact search query")
        if len(r.results) > call.effective_top_k:
            problems.append(f"{where}: more results than the call's effective top_k {call.effective_top_k}")
        for item in r.results:
            if item.score < call.effective_min_score:
                problems.append(f"{where}: result below the call's min_score {call.effective_min_score}")
                break
        if call.filters:
            for item in r.results:
                chunk = corpus.chunks.get(item.chunk_id)
                if chunk is None or not chunk_matches(chunk.metadata, call.filters):
                    problems.append(f"{where}: result {item.chunk_id} does not satisfy the call's filters")
                    break
    for record in snapshot.records:
        for call in record.valid_calls:
            if (record.input.topic_id, record.input.planner_repeat_id, call.call_index) not in seen:
                gaps.append(f"{rid}/{record.key}/call {call.call_index}: valid search call has no retrieval record "
                            "(instrumentation gap)")
    return problems, gaps


def planner_binding_problems(manifest: RunManifest, results: Sequence[RetrievalResult],
                             snapshots: Sequence[PlannerSnapshot], loaded: LoadedDataset,
                             corpus: CorpusInfo) -> Tuple[List[str], List[str]]:
    """(problems, instrumentation gaps) for one run and the snapshots it is bundled with."""
    rid = manifest.run_id
    problems: List[str] = []
    gaps: List[str] = []
    for s in snapshots:
        problems.extend(_common_snapshot_problems(rid, s, loaded, corpus))
    if len({s.snapshot_sha256 for s in snapshots}) != len(snapshots):
        problems.append(f"{rid}: the same planner snapshot is bundled twice")

    if manifest.layer is Layer.C:
        if len(snapshots) != 1:
            return problems + [f"{rid}: a layer C run needs exactly its own planner snapshot "
                               f"(got {len(snapshots)})"], gaps
        problems.extend(snapshot_manifest_problems(manifest, snapshots[0]))
        p, g = layer_c_binding_problems(manifest, results, snapshots[0], corpus)
        return problems + p, gaps + g

    # Layer A: snapshots must be exactly the Layer B producers of the derived (*_mt_en) queries used.
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    by_run = {s.run_id: s for s in snapshots}
    needed = set()
    for r in results:
        if r.variant not in _MT:
            continue
        topic = topics.get(r.topic_id)
        derived = next((d for d in topic.derived_queries if d.derivation_id == r.derivation_id), None) if topic else None
        if derived is None or derived.producer is None:
            problems.append(f"{rid}/{r.topic_id}: derived query {r.derivation_id} has no planner provenance")
            continue
        producer = derived.producer
        needed.add(producer.layer_b_run_id)
        snapshot = by_run.get(producer.layer_b_run_id)
        if snapshot is None:
            problems.append(f"{rid}/{r.topic_id}: Layer B snapshot {producer.layer_b_run_id} that produced "
                            f"{derived.derivation_id} was not supplied (provenance unverifiable)")
            continue
        record = snapshot.record(r.topic_id, producer.planner_repeat_id)
        if snapshot.layer != "B" or snapshot.input_variant != _MT[r.variant] or \
                snapshot.prompt.variant is not producer.prompt_variant:
            problems.append(f"{rid}/{r.topic_id}: {derived.derivation_id} does not match its producer snapshot "
                            "(layer, language variant or prompt variant)")
        elif record is None or record.status is not PlannerStatus.COMPLETED or record.single_valid_call is None \
                or record.single_valid_call.query != derived.text:
            problems.append(f"{rid}/{r.topic_id}: {derived.derivation_id} text is not the producer's exact "
                            f"single executed search query for repeat {producer.planner_repeat_id}")
        elif derived.frozen_at < snapshot.created_at:
            problems.append(f"{rid}/{r.topic_id}: {derived.derivation_id} was frozen before its producer snapshot")
        if r.query_text_sha256 != sha256_text(derived.text):
            problems.append(f"{rid}/{r.topic_id}: retrieval query is not the frozen derived text")
    extra = sorted(set(by_run) - needed)
    if extra:
        problems.append(f"{rid}: planner snapshots supplied that the run does not use: {extra}")
    return problems, gaps


def derived_review_targets(results: Sequence[RetrievalResult], snapshots: Sequence[PlannerSnapshot],
                           loaded: LoadedDataset) -> List[Tuple[PlannerSnapshot, Tuple[str, int, int]]]:
    """(producer snapshot, (topic, repeat, call_index)) of every planner output a Layer A run used as input."""
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    by_run = {s.run_id: s for s in snapshots}
    out = []
    for r in results:
        if r.variant not in _MT or r.topic_id not in topics:
            continue
        derived = next((d for d in topics[r.topic_id].derived_queries if d.derivation_id == r.derivation_id), None)
        snapshot = by_run.get(derived.producer.layer_b_run_id) if derived and derived.producer else None
        record = snapshot.record(r.topic_id, derived.producer.planner_repeat_id) if snapshot else None
        call = record.single_valid_call if record else None
        if call is not None:
            out.append((snapshot, (r.topic_id, derived.producer.planner_repeat_id, call.call_index)))
    return out
