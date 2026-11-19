"""Retrieval metrics over graded relevance labels (0-3), and repeat-aware run scoring.

Definitions (spec section 1.4):
  nDCG@k   graded. gain(g) = 2**g - 1, discount 1/log2(rank + 1). The ideal ranking is built from ALL final labels
           of the topic (the whole judged pool), not only the retrieved items.
  Recall@k |relevant in top-k| / |relevant in the topic's labels|; relevant = grade >= RELEVANCE_THRESHOLD (2).
  MRR@k    1 / rank of the first relevant item in the top-k, else 0.
  Hit@k    1 if any relevant item is in the top-k, else 0.

Unjudged items: NEVER silently treated as non-relevant. If any retrieved item in the evaluated depth has no final
  label, the metric raises UnjudgedItemError. Under G0 (coverage.py) this cannot happen for a certified run.
Ambiguous items: an item whose primary grades conflicted has no final label until adjudicated, so it is unjudged
  (error above). There is no "ambiguous" grade.
Undefined values: when a topic has no relevant label (Recall/MRR/Hit) or no positive grade at all (nDCG), the
  metric is None - the topic cannot be scored for it. Negative topics are therefore never averaged into these
  metrics, and an AMBIGUOUS negative is excluded from every analysis unless adjudicated (eligibility.negative_role).

Run scoring (`score_run`, requires a G0Certificate)
  Expected records: one per scored topic (layer A), or one per scored topic and planner repeat 1..R (layer C).
  Every expected record gets a status:
    scored            the ranking was evaluated
    empty_results     the tool returned nothing: a genuine retrieval failure, evaluated as an empty ranking (0)
    failed_tool_call  layer C, the planner did not call the search tool or called it with unusable arguments
                      (from the certified planner snapshot): counted, scores 0
    missing_result    no retrieval record: missing planner output, or a completed call never retrieved
                      (instrumentation gap): counted, scores 0
    multiple_calls_unaggregated
                      layer C, several search calls were executed for one repeat. Production defines no ranking
                      aggregation, so NO topic-level value is invented: every metric of the repeat is undefined (the
                      topic's summary becomes undefined and is reported as excluded from paired statistics), each
                      call's own metrics are kept in `call_values`, and the run is blocked from final gates.
  Individual repeats are kept (`RecordScores`, traceable by topic / query / derivation / repeat). Per topic, each
  metric is summarised separately from the repeats: mean (all expected records; failures count as 0), best, worst,
  sample standard deviation, and mean_completed (scored + empty_results only). Statistics are topic-level: the
  bootstrap and Wilcoxon helpers below use ONE value per topic (the per-topic mean), never repeats as topics.
"""
import math
from dataclasses import dataclass, field
from enum import Enum
from statistics import fmean, stdev
from typing import TYPE_CHECKING, Dict, List, Mapping, Optional, Sequence, Tuple

from ai.evaluation.xling.constants import (
    BOOTSTRAP_CONFIDENCE, BOOTSTRAP_RESAMPLES, DEFAULT_SEED, GRADES, POOL_DEPTH, RELEVANCE_THRESHOLD,
)
from ai.evaluation.xling.results import Layer
from ai.evaluation.xling.stats import BootstrapResult, WilcoxonResult, paired_bootstrap, wilcoxon_signed_rank

if TYPE_CHECKING:  # pragma: no cover
    from ai.evaluation.xling.coverage import G0Certificate
    from ai.evaluation.xling.results import RetrievalResult, RunManifest


class UnjudgedItemError(ValueError):
    """A retrieved item inside the evaluated depth has no final relevance label."""


def _check(ranked: Sequence[str], labels: Mapping[str, int], k: int) -> Sequence[str]:
    if k < 1:
        raise ValueError("k must be >= 1")
    if len(set(ranked)) != len(ranked):
        raise ValueError("ranking contains duplicate items")
    for grade in labels.values():
        if grade not in GRADES:
            raise ValueError(f"invalid grade {grade!r}; grades are {GRADES}")
    top = list(ranked[:k])
    missing = [c for c in top if c not in labels]
    if missing:
        raise UnjudgedItemError(f"{len(missing)} unjudged item(s) in the top-{k}: {missing[:3]}")
    return top


def gain(grade: int) -> float:
    return float(2 ** grade - 1)


def dcg(grades: Sequence[int]) -> float:
    return sum(gain(g) / math.log2(i + 2) for i, g in enumerate(grades))


def ndcg_at_k(ranked: Sequence[str], labels: Mapping[str, int], k: int = POOL_DEPTH) -> Optional[float]:
    top = _check(ranked, labels, k)
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    if ideal == 0:
        return None
    return dcg([labels[c] for c in top]) / ideal


def _relevant(labels: Mapping[str, int]) -> set:
    return {c for c, g in labels.items() if g >= RELEVANCE_THRESHOLD}


def recall_at_k(ranked: Sequence[str], labels: Mapping[str, int], k: int) -> Optional[float]:
    top = _check(ranked, labels, k)
    relevant = _relevant(labels)
    if not relevant:
        return None
    return len(relevant.intersection(top)) / len(relevant)


def mrr_at_k(ranked: Sequence[str], labels: Mapping[str, int], k: int = POOL_DEPTH) -> Optional[float]:
    top = _check(ranked, labels, k)
    relevant = _relevant(labels)
    if not relevant:
        return None
    return next((1.0 / (i + 1) for i, c in enumerate(top) if c in relevant), 0.0)


def hit_at_k(ranked: Sequence[str], labels: Mapping[str, int], k: int) -> Optional[float]:
    top = _check(ranked, labels, k)
    relevant = _relevant(labels)
    if not relevant:
        return None
    return 1.0 if relevant.intersection(top) else 0.0


METRIC_NAMES = ("ndcg@10", "recall@10", "recall@5", "mrr@10", "hit@5")


def query_metrics(ranked: Sequence[str], labels: Mapping[str, int]) -> Dict[str, Optional[float]]:
    return {
        "ndcg@10": ndcg_at_k(ranked, labels, 10),
        "recall@10": recall_at_k(ranked, labels, 10),
        "recall@5": recall_at_k(ranked, labels, 5),
        "mrr@10": mrr_at_k(ranked, labels, 10),
        "hit@5": hit_at_k(ranked, labels, 5),
    }


# ---------------------------------------------------------------------------------------------------------------
# Run scoring
# ---------------------------------------------------------------------------------------------------------------
class RecordStatus(str, Enum):
    SCORED = "scored"
    EMPTY_RESULTS = "empty_results"
    FAILED_TOOL_CALL = "failed_tool_call"
    MISSING_RESULT = "missing_result"
    MULTIPLE_CALLS_UNAGGREGATED = "multiple_calls_unaggregated"


_COMPLETED = (RecordStatus.SCORED, RecordStatus.EMPTY_RESULTS)


@dataclass(frozen=True)
class RecordScores:
    """One expected record (one repeat for layer C). Never merged away."""
    topic_id: str
    planner_repeat_id: Optional[int]
    status: RecordStatus
    query_id: Optional[str]
    derivation_id: Optional[str]
    values: Mapping[str, Optional[float]]
    planner_status: Optional[str] = None   # layer C: completed / no_tool_call / invalid_tool_call / missing_output
    call_values: Mapping[int, Mapping[str, Optional[float]]] = field(default_factory=dict)  # layer C, per call


@dataclass(frozen=True)
class MetricSummary:
    n_values: int
    mean: Optional[float]            # over all expected records; failures count as 0
    best: Optional[float]
    worst: Optional[float]
    sd: Optional[float]              # sample standard deviation over repeats; None with fewer than 2
    n_completed: int
    mean_completed: Optional[float]  # over scored + empty_results records only


@dataclass(frozen=True)
class TopicScores:
    topic_id: str
    n_expected: int
    n_scored: int
    n_empty_results: int
    n_failed_tool_calls: int
    n_missing_results: int
    summaries: Mapping[str, MetricSummary]
    records: Tuple[RecordScores, ...]

    @property
    def values(self) -> Dict[str, Optional[float]]:
        """Per-topic means (the value used by topic-level statistics)."""
        return {name: s.mean for name, s in self.summaries.items()}


@dataclass(frozen=True)
class RunScores:
    run_id: str
    layer: Layer
    topics: Mapping[str, TopicScores]

    @property
    def records(self) -> Tuple[RecordScores, ...]:
        return tuple(r for t in self.topics.values() for r in t.records)

    def counts(self) -> Dict[str, int]:
        return {status.value: sum(1 for r in self.records if r.status is status) for status in RecordStatus}

    def topic_means(self, metric: str) -> Dict[str, Optional[float]]:
        if metric not in METRIC_NAMES:
            raise ValueError(f"unknown metric {metric!r}")
        return {t: s.summaries[metric].mean for t, s in self.topics.items()}


def _summary(rows: Sequence[RecordScores], metric: str) -> MetricSummary:
    values = [r.values[metric] for r in rows]
    completed = [r.values[metric] for r in rows if r.status in _COMPLETED]
    if any(v is None for v in values):
        return MetricSummary(len(values), None, None, None, None, len(completed), None)
    return MetricSummary(
        n_values=len(values), mean=fmean(values), best=max(values), worst=min(values),
        sd=stdev(values) if len(values) >= 2 else None,
        n_completed=len(completed), mean_completed=fmean(completed) if completed else None,
    )


def score_run(manifest: "RunManifest", results: Sequence["RetrievalResult"], certificate: "G0Certificate") -> RunScores:
    """Per-record and per-topic scores of one certified run.

    Layer C statuses come from the run's CERTIFIED planner snapshot (G0 verified its hash and its binding to every
    retrieval record): missing_output -> missing_result; no_tool_call / invalid_tool_call -> failed_tool_call;
    completed with a retrieval record -> scored / empty_results; completed without one -> missing_result
    (instrumentation gap, also a final-gate blocker); several executed search calls -> multiple_calls_unaggregated
    (no invented aggregation; per-call metrics in call_values).
    """
    labels_by_topic = certificate.labels_for_run(manifest, results)
    layer_c = manifest.layer is Layer.C
    snapshot = certificate.planner_snapshot(manifest.run_id) if layer_c else None
    if layer_c and snapshot is None:
        raise ValueError(f"{manifest.run_id}: layer C scoring needs the certified planner snapshot")
    repeats = manifest.planner.repeats if layer_c else 1
    expected: List[Tuple[str, Optional[int]]] = [
        (t, r if layer_c else None) for t in sorted(set(manifest.dataset.scored_topic_ids)) for r in range(1, repeats + 1)]

    by_key: Dict[Tuple[str, Optional[int], Optional[int]], "RetrievalResult"] = {}
    for record in results:
        key = (record.topic_id, record.planner_repeat_id, record.search_call_index)
        if key in by_key:
            raise ValueError(f"{manifest.run_id}: more than one record for topic {key[0]}"
                             + (f" repeat {key[1]} call {key[2]}" if layer_c
                                else " (layer A scores one input per topic)"))
        by_key[key] = record
    unexpected = sorted({(t, r) for t, r, _ in by_key} - set(expected), key=str)
    if unexpected:
        raise ValueError(f"{manifest.run_id}: records outside the expected (topic, repeat) set: {unexpected[:3]}")

    def ranked(record: "RetrievalResult") -> List[str]:
        return [r.chunk_id for r in sorted(record.results, key=lambda r: r.rank)]

    rows: Dict[str, List[RecordScores]] = {}
    for topic_id, repeat in expected:
        labels = labels_by_topic.get(topic_id, {})
        if not layer_c:
            record = by_key.get((topic_id, None, None))
            if record is None:
                row = RecordScores(topic_id, None, RecordStatus.MISSING_RESULT, None, None, query_metrics([], labels))
            else:
                ranking = ranked(record)
                row = RecordScores(topic_id, None, RecordStatus.SCORED if ranking else RecordStatus.EMPTY_RESULTS,
                                   record.query_id, record.derivation_id, query_metrics(ranking, labels))
            rows.setdefault(topic_id, []).append(row)
            continue

        planned = snapshot.record(topic_id, repeat)
        call_results = {c: r for (t, rp, c), r in by_key.items() if (t, rp) == (topic_id, repeat)}
        valid = {c.call_index for c in planned.valid_calls}
        stray = sorted(set(call_results) - valid)
        if stray:
            raise ValueError(f"{manifest.run_id}/{topic_id}/repeat {repeat}: retrieval records for calls that were "
                             f"not executed: {stray}")
        call_values = {c: query_metrics(ranked(r), labels) for c, r in sorted(call_results.items())}
        undefined = {name: None for name in METRIC_NAMES}
        query_id = planned.input.query_id
        if planned.status.value == "missing_output":
            status, values = RecordStatus.MISSING_RESULT, query_metrics([], labels)
        elif not valid:
            status, values = RecordStatus.FAILED_TOOL_CALL, query_metrics([], labels)
        elif len(valid) > 1:
            status, values = RecordStatus.MULTIPLE_CALLS_UNAGGREGATED, undefined
        else:
            (only,) = valid
            record = call_results.get(only)
            if record is None:   # instrumentation gap: strict 0, also a final-gate blocker in G0
                status, values = RecordStatus.MISSING_RESULT, query_metrics([], labels)
            else:
                ranking = ranked(record)
                status = RecordStatus.SCORED if ranking else RecordStatus.EMPTY_RESULTS
                values = query_metrics(ranking, labels)
        rows.setdefault(topic_id, []).append(RecordScores(
            topic_id, repeat, status, query_id, None, values, planned.status.value, call_values))

    topics = {}
    for topic_id, topic_rows in rows.items():
        count = lambda s: sum(1 for r in topic_rows if r.status is s)  # noqa: E731
        topics[topic_id] = TopicScores(
            topic_id=topic_id, n_expected=len(topic_rows), n_scored=count(RecordStatus.SCORED),
            n_empty_results=count(RecordStatus.EMPTY_RESULTS), n_failed_tool_calls=count(RecordStatus.FAILED_TOOL_CALL),
            n_missing_results=count(RecordStatus.MISSING_RESULT),
            summaries={m: _summary(topic_rows, m) for m in METRIC_NAMES}, records=tuple(topic_rows),
        )
    return RunScores(run_id=manifest.run_id, layer=manifest.layer, topics=topics)


# ---------------------------------------------------------------------------------------------------------------
# Topic-level paired statistics (one value per topic, never per repeat)
# ---------------------------------------------------------------------------------------------------------------
def _paired_topic_means(a: RunScores, b: RunScores, metric: str) -> Tuple[Dict[str, float], Dict[str, float], Tuple[str, ...]]:
    ma, mb = a.topic_means(metric), b.topic_means(metric)
    if set(ma) != set(mb):
        raise ValueError(f"runs {a.run_id} and {b.run_id} score different topics; pairing is by topic")
    excluded = tuple(sorted(t for t in ma if ma[t] is None or mb[t] is None))
    keep = [t for t in sorted(ma) if t not in excluded]
    return {t: ma[t] for t in keep}, {t: mb[t] for t in keep}, excluded


def topic_level_bootstrap(a: RunScores, b: RunScores, metric: str, *, seed: int = DEFAULT_SEED,
                          n_resamples: int = BOOTSTRAP_RESAMPLES,
                          confidence: float = BOOTSTRAP_CONFIDENCE) -> Tuple[BootstrapResult, Tuple[str, ...]]:
    """Paired bootstrap of mean(a - b) over topics. Returns the result and the topics excluded as undefined."""
    xa, xb, excluded = _paired_topic_means(a, b, metric)
    return paired_bootstrap(xa, xb, seed=seed, n_resamples=n_resamples, confidence=confidence), excluded


def topic_level_wilcoxon(a: RunScores, b: RunScores, metric: str) -> Tuple[WilcoxonResult, Tuple[str, ...]]:
    xa, xb, excluded = _paired_topic_means(a, b, metric)
    return wilcoxon_signed_rank(xa, xb), excluded
