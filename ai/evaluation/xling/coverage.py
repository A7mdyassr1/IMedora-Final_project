"""G0 - judgment completeness and run integrity (spec section 1.3, step 7), on a FROZEN pool and FROZEN labels.

G0 passes only if every check below holds; there is no partial pass and no configurable threshold:
  - the pool and label-set hashes recompute from their content (no edit after freezing);
  - the label set is linked to this pool, this dataset version and the frozen corpus, and was created after the pool;
  - the label set covers exactly the pooled items (no missing label, no label for an item outside the pool);
  - every scored run is in the pool with the SAME manifest and results hashes (a re-generated run is stale);
  - every scored run's records link correctly to dataset, corpus and manifest (pooling.run_link_problems);
  - planner snapshots (Stage 4): every snapshot a run depends on is supplied, hash-verified, made on this dataset and
    corpus, bound to the run (Layer C: identity, prompt, repeats, language, exact search query per record; Layer A:
    exact producer text of every derived query) and is the SAME snapshot that was pooled;
  - 100% of the items in every scored record's top-10 have a final label.

Final-gate eligibility is reported per run and never inferred from G0 passing: a run is ineligible when its manifest
says so, when any of its snapshots carries blockers (missing outputs, invalid search calls, several executed calls
without a production aggregation, synthetic data, P1, dirty harness), when a valid search call has no retrieval
record (instrumentation gap), or when a planner translation it used is not approved by two English reviewers
(reviews.py; reviews are passed in, never inferred).
Such gaps are also scored as missing results (strict metrics), never dropped.

Only `certify_g0` creates a G0Certificate, and metrics.score_run requires one. Classification conflicts (a clean
negative with a relevant-judged chunk, a positive topic with none) are warnings for human review.
"""
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from ai.evaluation.xling.bindings import (
    BundleLike, RunBundle, as_bundle, derived_review_targets, planner_binding_problems,
)
from ai.evaluation.xling.constants import POOL_DEPTH, RELEVANCE_THRESHOLD
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.eligibility import NegativeRole, negative_role
from ai.evaluation.xling.judging import FinalLabelSet, item_id_for
from ai.evaluation.xling.planner import PlannerSnapshot
from ai.evaluation.xling.pooling import (
    PoolManifest, run_link_problems, run_manifest_sha256, run_results_sha256, top_chunk_ids,
)
from ai.evaluation.xling.results import Layer, RetrievalResult, RunManifest
from ai.evaluation.xling.reviews import EnglishOutputReview, english_review_blockers

_CERTIFIED = object()


class G0Failure(RuntimeError):
    def __init__(self, problems: Sequence[str]):
        self.problems = tuple(problems)
        super().__init__(f"G0 FAILED - {len(self.problems)} problem(s):\n  - " + "\n  - ".join(self.problems[:20]))


@dataclass(frozen=True)
class RunCoverage:
    run_id: str
    top_items: int
    labelled: int

    @property
    def coverage(self) -> float:
        return self.labelled / self.top_items if self.top_items else 0.0


@dataclass(frozen=True)
class G0Report:
    passed: bool
    problems: Tuple[str, ...]
    warnings: Tuple[str, ...]
    runs: Tuple[RunCoverage, ...]
    final_gate_ineligibility: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)

    def eligible_for_final_gates(self, run_id: str) -> bool:
        return self.passed and not self.final_gate_ineligibility.get(run_id, ("unknown run",))


@dataclass(frozen=True)
class G0Certificate:
    pool_sha256: str
    label_set_sha256: str
    dataset_sha256: str
    runs: Mapping[str, Tuple[str, str]]  # run_id -> (manifest_sha256, results_sha256)
    report: G0Report
    _labels: Mapping[str, Mapping[str, int]] = field(repr=False, default_factory=dict)
    _snapshots: Mapping[str, Tuple[PlannerSnapshot, ...]] = field(repr=False, default_factory=dict)
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _CERTIFIED:
            raise G0Failure(["a G0Certificate can only be created by certify_g0()"])

    def labels_for_run(self, manifest: RunManifest, results: Sequence[RetrievalResult]) -> Mapping[str, Mapping[str, int]]:
        hashes = (run_manifest_sha256(manifest), run_results_sha256(results))
        if self.runs.get(manifest.run_id) != hashes:
            raise G0Failure([f"{manifest.run_id}: run is not certified by this G0 certificate (or changed since)"])
        return self._labels

    def planner_snapshot(self, run_id: str) -> Optional[PlannerSnapshot]:
        """The certified Layer C snapshot of a run (None for layer A)."""
        own = [s for s in self._snapshots.get(run_id, ()) if s.run_id == run_id and s.layer == "C"]
        return own[0] if own else None


def check_g0(pool: PoolManifest, labels: FinalLabelSet, loaded: LoadedDataset, corpus: CorpusInfo,
             scored_runs: Sequence[BundleLike],
             english_reviews: Sequence[EnglishOutputReview] = ()) -> G0Report:
    bundles: List[RunBundle] = [as_bundle(r) for r in scored_runs]
    problems: List[str] = []
    warnings: List[str] = []
    ineligible: Dict[str, Tuple[str, ...]] = {}

    # 1. frozen artifacts are intact (recomputed even if a caller bypassed validation)
    if content_sha256(pool.model_dump(mode="json"), "pool_sha256") != pool.pool_sha256:
        problems.append("pool hash mismatch: the pool manifest changed after it was frozen")
    if content_sha256(labels.model_dump(mode="json"), "label_set_sha256") != labels.label_set_sha256:
        problems.append("label-set hash mismatch: the final labels changed after they were frozen")

    # 2. linking
    if labels.pool_sha256 != pool.pool_sha256:
        problems.append("label set is linked to a different pool")
    if not (pool.corpus_sha256 == labels.corpus_sha256 == corpus.sha256):
        problems.append("pool / label set / verified corpus hashes differ")
    if not (pool.dataset_sha256 == labels.dataset_sha256 == loaded.sha256):
        problems.append("pool / label set were built from a different dataset version (stale)")
    if labels.created_at < pool.created_at:
        problems.append("label set predates the pool it claims to label")

    # 3. labels cover exactly the pool
    pooled = set(pool.items())
    labelled: Dict[str, Dict[str, int]] = {}
    for label in labels.labels:
        if label.item_id != item_id_for(pool.pool_sha256, label.topic_id, label.chunk_id):
            problems.append(f"{label.item_id}: label is not linked to this pool")
        labelled.setdefault(label.topic_id, {})[label.chunk_id] = label.final_grade
    label_keys = {(t, c) for t, chunks in labelled.items() for c in chunks}
    if pooled - label_keys:
        problems.append(f"{len(pooled - label_keys)} pooled item(s) have no final label")
    if label_keys - pooled:
        problems.append(f"{len(label_keys - pooled)} label(s) refer to items outside the pool")

    # 4. scored runs: pooled, not stale, correctly linked, planner-bound, 100% top-10 coverage
    if not bundles:
        problems.append("no scored runs given")
    if len({b.run_id for b in bundles}) != len(bundles):
        problems.append("the same run is scored twice")
    pooled_runs = {r.run_id: r for r in pool.runs}
    coverages: List[RunCoverage] = []
    for b in bundles:
        manifest, results, rid = b.manifest, b.results, b.run_id
        pooled_run = pooled_runs.get(rid)
        if pooled_run is None:
            problems.append(f"{rid}: run was not part of the pool")
        else:
            if (pooled_run.manifest_sha256, pooled_run.results_sha256) != \
                    (run_manifest_sha256(manifest), run_results_sha256(results)):
                problems.append(f"{rid}: run differs from the version that was pooled (stale)")
            if pooled_run.planner_snapshot_sha256s != b.snapshot_sha256s():
                problems.append(f"{rid}: planner snapshots differ from the ones bound into the pool (stale or swapped)")
        problems.extend(run_link_problems(manifest, results, loaded, corpus))
        binding_problems, gaps = planner_binding_problems(manifest, results, b.planner_snapshots, loaded, corpus)
        problems.extend(binding_problems)

        reasons: List[str] = []
        if not manifest.eligible_for_final_gates:
            reasons.append("run manifest is not final-gate eligible")
        for s in b.planner_snapshots:
            reasons.extend(f"planner snapshot {s.snapshot_id}: {x}" for x in s.final_gate_blockers)
        reasons.extend(gaps)
        if manifest.layer is Layer.C and not b.planner_snapshots:
            reasons.append("layer C run without a planner snapshot")
        for producer, target in derived_review_targets(results, b.planner_snapshots, loaded):
            reasons.extend(english_review_blockers(producer, english_reviews, [target]))
        ineligible[rid] = tuple(reasons)

        total = covered = 0
        for record in results:
            topic_labels = labelled.get(record.topic_id, {})
            for chunk_id in top_chunk_ids(record, POOL_DEPTH):
                total += 1
                covered += chunk_id in topic_labels
        coverages.append(RunCoverage(rid, total, covered))
        if covered != total:
            problems.append(f"{rid}: {total - covered} of {total} top-{POOL_DEPTH} items have no final label "
                            f"(coverage {covered}/{total}; G0 requires 100%)")

    # 5. classification conflicts -> warnings for human review
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    for topic_id, grades in sorted(labelled.items()):
        topic = topics.get(topic_id)
        if topic is None:
            problems.append(f"{topic_id}: labelled topic is not in the dataset")
            continue
        role = negative_role(topic.negative)
        has_relevant = any(g >= RELEVANCE_THRESHOLD for g in grades.values())
        if role is NegativeRole.CLEAN_NEGATIVE and has_relevant:
            warnings.append(f"{topic_id}: negative topic has a chunk judged relevant - review its classification")
        if role is NegativeRole.POSITIVE and not has_relevant:
            warnings.append(f"{topic_id}: positive topic has no chunk judged relevant - Recall/MRR/Hit undefined")

    return G0Report(passed=not problems, problems=tuple(problems), warnings=tuple(warnings), runs=tuple(coverages),
                    final_gate_ineligibility=MappingProxyType(ineligible))


def certify_g0(pool: PoolManifest, labels: FinalLabelSet, loaded: LoadedDataset, corpus: CorpusInfo,
               scored_runs: Sequence[BundleLike],
               english_reviews: Sequence[EnglishOutputReview] = ()) -> G0Certificate:
    bundles = [as_bundle(r) for r in scored_runs]
    report = check_g0(pool, labels, loaded, corpus, bundles, english_reviews)
    if not report.passed:
        raise G0Failure(report.problems)
    by_topic = labels.labels_by_topic()
    return G0Certificate(
        pool_sha256=pool.pool_sha256, label_set_sha256=labels.label_set_sha256, dataset_sha256=loaded.sha256,
        runs=MappingProxyType({b.run_id: (run_manifest_sha256(b.manifest), run_results_sha256(b.results))
                               for b in bundles}),
        report=report,
        _labels=MappingProxyType({t: MappingProxyType(dict(g)) for t, g in by_topic.items()}),
        _snapshots=MappingProxyType({b.run_id: b.planner_snapshots for b in bundles}),
        _token=_CERTIFIED,
    )
