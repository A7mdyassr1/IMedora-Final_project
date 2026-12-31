"""Layer C - end-to-end retrieval: user query -> planner -> search_documents(...) -> isolated retriever (Stage 4).

Fixture planners and FakeEncoder only in this stage; no production tool, service or retriever is called. The
production search contract is reproduced by search_contract.py.

For every expected (topic, repeat) of the run's PlannerSnapshot (layer C, same run_id), every search call is
processed in its ORIGINAL ORDER (planner.SearchCall):
  valid        executed independently against the isolated retriever with the call's production configuration:
               effective (stripped) query - a blank query returns no results, as in production; filters applied
               before ranking (exact production semantics on the corpus metadata); top_k = the planner's validated
               top_k (default 5) capped at the evaluation depth POOL_DEPTH (requested and effective are recorded,
               missing positions stay empty); min_score (default 0.0) applied as production does.
               One RetrievalResult per valid call (keyed by repeat and call index).
  invalid      not executed (production returns INVALID_INPUT); recorded
  duplicate    not executed (production runs an identical call once); recorded with the call it duplicates
  over_budget  not executed (production drops it); recorded
Repeat status: scored / empty_results (one executed call), failed_tool_call (no executed call: none issued, all
invalid or dropped), missing_result (no planner output; NEVER replaced by another language's query), or
multiple_calls_unaggregated (several executed calls: production defines no ranking aggregation, so no topic-level
score is invented; every call's ranking is kept for audit and the run is blocked from final gates).

The query encoder's prefix scheme is applied by EncodingSession. The production embedding service does not apply
prefixes today: that is reported as a PRODUCTION compatibility blocker, separate from evaluation eligibility.
"""
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from ai.evaluation.xling.artifacts import create_new_dir, write_frozen, write_frozen_json
from ai.evaluation.xling.bindings import RunBundle
from ai.evaluation.xling.constants import (
    CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_SHA256, POOL_DEPTH,
)
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.encoders import (
    Encoder, EncodingSession, production_compatibility_blockers, require_same_identity,
)
from ai.evaluation.xling.index import EvalIndex
from ai.evaluation.xling.layer_a import environment_block
from ai.evaluation.xling.layer_b import planner_block, snapshot_view
from ai.evaluation.xling.planner import (
    CallDisposition, PlannerSnapshot, PlannerStatus, detect_language, verify_snapshot_hash,
)
from ai.evaluation.xling.resources import ResourceMonitor, ResourceReport
from ai.evaluation.xling.results import (
    EnvironmentBlock, HarnessInfo, LatencyBlock, ResourceBlock, RetrievalResult, RunManifest,
)
from ai.evaluation.xling.retrieval import cosine_search
from ai.evaluation.xling.search_contract import chunk_matches
from ai.evaluation.xling.stats import quantile_type7

RepeatStatus = Literal["scored", "empty_results", "failed_tool_call", "missing_result", "multiple_calls_unaggregated"]
CallRetrievalStatus = Literal["scored", "empty_results", "not_executed"]


class LayerCError(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CallTrace(_Strict):
    call_index: int
    tool_name: str
    arguments: Dict[str, Any]                       # exactly as the planner sent them
    disposition: str                                # valid / invalid / duplicate / over_budget
    duplicate_of: Optional[int] = None
    problems: Tuple[str, ...] = ()
    retrieval_status: CallRetrievalStatus
    retriever_query: Optional[str] = None           # effective query passed to the retriever
    retriever_query_sha256: Optional[str] = None
    query_language: Optional[str] = None
    embedded_text: Optional[str] = None
    embedded_text_sha256: Optional[str] = None
    query_tokens: Optional[int] = None
    query_truncated: Optional[bool] = None
    requested_top_k: Optional[Any] = None
    validated_top_k: Optional[int] = None
    effective_top_k: Optional[int] = None
    top_k_capped: bool = False
    effective_min_score: Optional[float] = None
    filters: Dict[str, str] = {}
    n_candidates: Optional[int] = None              # chunks that pass the filters
    ranking: Tuple[Tuple[str, float], ...] = ()
    latency_ms: Optional[Dict[str, float]] = None


class LayerCTrace(_Strict):
    topic_id: str
    planner_repeat_id: int
    input_variant: Literal["EN", "AR", "MIX"]
    user_message: str
    planner_status: str
    repeat_status: RepeatStatus
    calls: Tuple[CallTrace, ...] = ()


class LayerCReport(_Strict):
    run_id: str
    planner_snapshot_sha256: str
    counts: Dict[str, int]                          # repeat-level statuses
    call_counts: Dict[str, int]                     # call-level dispositions / outcomes
    final_gate_blockers: Tuple[str, ...]
    production_compatibility_blockers: Tuple[str, ...] = ()
    resources: ResourceReport


@dataclass(frozen=True)
class LayerCRun:
    manifest: RunManifest
    snapshot: PlannerSnapshot
    results: Tuple[RetrievalResult, ...]
    traces: Tuple[LayerCTrace, ...]
    report: LayerCReport


def _repeat_status(planner_status: PlannerStatus, executed: List[CallTrace]) -> RepeatStatus:
    if planner_status is PlannerStatus.MISSING_OUTPUT:
        return "missing_result"
    if not executed:
        return "failed_tool_call"
    if len(executed) > 1:
        return "multiple_calls_unaggregated"
    return executed[0].retrieval_status  # type: ignore[return-value]


def run_layer_c(*, run_id: str, config_id: str, loaded: LoadedDataset, corpus: CorpusInfo, index: EvalIndex,
                encoder: Encoder, snapshot: PlannerSnapshot, harness: HarnessInfo, created_at: datetime, seed: int,
                index_build_seconds: float, batch_size: int = 32, device: str = "cpu", threads: int = 1,
                environment: Optional[EnvironmentBlock] = None,
                monitor: Optional[ResourceMonitor] = None) -> LayerCRun:
    if snapshot.layer != "C" or snapshot.run_id != run_id:
        raise LayerCError("layer C needs its own planner snapshot (layer C, same run_id)")
    if not verify_snapshot_hash(snapshot):
        raise LayerCError("planner snapshot was modified after it was frozen")
    if (snapshot.dataset_sha256, snapshot.corpus_sha256) != (loaded.sha256, corpus.sha256) or \
            index.manifest.corpus_sha256 != corpus.sha256 or corpus.sha256 != CORPUS_SHA256:
        raise LayerCError("snapshot / index / dataset do not belong to the verified corpus and dataset")
    if snapshot.harness != harness:
        raise LayerCError("planner snapshot was produced by a different harness revision")
    require_same_identity(index.identity, encoder.identity)

    monitor = monitor or ResourceMonitor()
    monitor.sample("layer_c:start")
    load_started = time.perf_counter()
    if hasattr(encoder, "load"):
        encoder.load()
    model_load_s = time.perf_counter() - load_started
    session = EncodingSession(encoder, batch_size=batch_size)

    results: List[RetrievalResult] = []
    traces: List[LayerCTrace] = []
    latencies: List[float] = []
    for rec in snapshot.records:
        call_traces: List[CallTrace] = []
        for call in rec.search_calls:
            raw = rec.tool_calls[call.call_index]
            base = dict(call_index=call.call_index, tool_name=raw.tool, arguments=dict(raw.arguments),
                        disposition=call.disposition.value, duplicate_of=call.duplicate_of, problems=call.problems,
                        requested_top_k=call.requested_top_k)
            if call.disposition is not CallDisposition.VALID:
                call_traces.append(CallTrace(**base, retrieval_status="not_executed"))
                continue
            candidates = None
            if call.filters:
                candidates = frozenset(c for c, ch in corpus.chunks.items() if chunk_matches(ch.metadata, call.filters))
            t0 = time.perf_counter()
            embedded = token_count = truncated = None
            hits = []
            if call.query.strip():                    # production: a blank query returns no results
                enc = session.queries([call.query])[0]
                embedded, token_count, truncated = enc.embedded_text, enc.token_count, enc.truncated
                t1 = time.perf_counter()
                hits = cosine_search(index, enc.vector, call.effective_top_k, call.effective_min_score, candidates)
            else:
                t1 = time.perf_counter()
            t2 = time.perf_counter()
            latency = {"embed": (t1 - t0) * 1000.0, "search": (t2 - t1) * 1000.0, "total": (t2 - t0) * 1000.0}
            latencies.append(latency["total"])
            results.append(RetrievalResult.model_validate({
                "schema_version": "imedora.xling.retrieval_result/1", "run_id": run_id, "config_id": config_id,
                "topic_id": rec.input.topic_id, "query_id": rec.input.query_id, "variant": snapshot.input_variant,
                "derivation_id": None, "planner_repeat_id": rec.input.planner_repeat_id,
                "search_call_index": call.call_index, "query_text_sha256": _sha(call.query),
                "embedded_text_sha256": _sha(embedded if embedded is not None else ""),
                "query_tokens": token_count or 0, "query_truncated": bool(truncated),
                "results": [{"rank": h.rank, "chunk_id": h.chunk_id,
                             "document_id": corpus.chunks[h.chunk_id].document_id,
                             "page": corpus.chunks[h.chunk_id].page, "score": h.score} for h in hits],
                "latency_ms": latency,
            }))
            call_traces.append(CallTrace(
                **base, retrieval_status="scored" if hits else "empty_results", retriever_query=call.query,
                retriever_query_sha256=_sha(call.query), query_language=detect_language(call.query),
                embedded_text=embedded, embedded_text_sha256=_sha(embedded) if embedded is not None else None,
                query_tokens=token_count, query_truncated=truncated, validated_top_k=call.validated_top_k,
                effective_top_k=call.effective_top_k, top_k_capped=call.top_k_capped,
                effective_min_score=call.effective_min_score, filters=dict(call.filters),
                n_candidates=len(candidates) if candidates is not None else len(corpus.chunks),
                ranking=tuple((h.chunk_id, h.score) for h in hits), latency_ms=latency,
            ))
        executed = [c for c in call_traces if c.retrieval_status != "not_executed"]
        traces.append(LayerCTrace(
            topic_id=rec.input.topic_id, planner_repeat_id=rec.input.planner_repeat_id,
            input_variant=snapshot.input_variant, user_message=rec.input.user_message,
            planner_status=rec.status.value, repeat_status=_repeat_status(rec.status, executed),
            calls=tuple(call_traces)))
    monitor.sample("layer_c:done")
    resource_report = monitor.report()

    blockers = list(snapshot.final_gate_blockers)
    if encoder.identity.is_fake:
        blockers.append("fake encoder (SYNTHETIC)")
    resources = None
    if resource_report.peak_rss_mb is not None and latencies:
        ordered = sorted(latencies)
        resources = ResourceBlock(
            model_load_s=model_load_s, peak_rss_mb=resource_report.peak_rss_mb,
            query_latency_ms=LatencyBlock(cold_first=latencies[0], p50=quantile_type7(ordered, 0.5),
                                          p95=quantile_type7(ordered, 0.95), p99=quantile_type7(ordered, 0.99),
                                          warmup_n=0))
    ident = encoder.identity
    manifest = RunManifest.model_validate({
        "schema_version": "imedora.xling.run/1", "run_id": run_id, "layer": "C", "created_at": created_at,
        "harness": harness.model_dump(mode="json"),
        "corpus": {"sha256": CORPUS_SHA256, "chunk_count": CORPUS_CHUNK_COUNT, "document_count": CORPUS_DOCUMENT_COUNT},
        "dataset": {"dataset_id": loaded.dataset.dataset_id, "sha256": loaded.sha256,
                    "topic_count": len(loaded.dataset.topics), "scored_topic_ids": list(snapshot.scored_topic_ids),
                    "synthetic": loaded.dataset.synthetic},
        "model": {"name": ident.model_name, "revision": ident.revision, "embedding_dim": ident.embedding_dim,
                  "max_seq_length": ident.max_seq_length, "pooling": ident.pooling, "normalize": True},
        "encoding": {"document_prefix": ident.prefix_scheme.document_prefix,
                     "query_prefix": ident.prefix_scheme.query_prefix,
                     "query_instruction": ident.prefix_scheme.query_instruction, "batch_size": batch_size,
                     "dtype": "float32", "device": device, "threads": threads},
        "query_config": {"config_id": config_id, "input_variant": snapshot.input_variant},
        "index": {"sha256": index.manifest.index_sha256, "built_from_corpus_sha256": index.manifest.corpus_sha256,
                  "truncated_documents": index.manifest.n_truncated_documents,
                  "truncated_chunk_ids": list(index.manifest.truncated_chunk_ids), "build_seconds": index_build_seconds},
        "planner": planner_block(snapshot),
        "resources": resources.model_dump(mode="json") if resources else None,
        "environment": (environment or environment_block()).model_dump(mode="json"),
        "top_k": POOL_DEPTH, "seed": seed, "eligible_for_final_gates": not blockers,
    })
    statuses = ("scored", "empty_results", "failed_tool_call", "missing_result", "multiple_calls_unaggregated")
    counts = {s: sum(1 for t in traces if t.repeat_status == s) for s in statuses}
    all_calls = [c for t in traces for c in t.calls]
    call_counts = {d.value: sum(1 for c in all_calls if c.disposition == d.value) for d in CallDisposition}
    call_counts.update({f"executed_{s}": sum(1 for c in all_calls if c.retrieval_status == s)
                        for s in ("scored", "empty_results")})
    report = LayerCReport(run_id=run_id, planner_snapshot_sha256=snapshot.snapshot_sha256, counts=counts,
                          call_counts=call_counts, final_gate_blockers=tuple(blockers),
                          production_compatibility_blockers=production_compatibility_blockers(ident),
                          resources=resource_report)
    return LayerCRun(manifest=manifest, snapshot=snapshot, results=tuple(results), traces=tuple(traces),
                     report=report)


def bundle(run: LayerCRun) -> RunBundle:
    """The RunBundle pooling and G0 need: manifest, results and the run's own planner snapshot."""
    return RunBundle(run.manifest, run.results, (run.snapshot,))


_VOLATILE_MANIFEST = ("created_at", "environment", "resources")


def _drop_latency(trace: Dict[str, Any]) -> Dict[str, Any]:
    return {**trace, "calls": [{k: v for k, v in c.items() if k != "latency_ms"} for c in trace["calls"]]}


def reproducible_view(run: LayerCRun) -> Dict[str, Any]:
    manifest = {k: v for k, v in run.manifest.model_dump(mode="json").items() if k not in _VOLATILE_MANIFEST}
    manifest["index"] = {k: v for k, v in manifest["index"].items() if k != "build_seconds"}
    return {
        "manifest": manifest,
        "snapshot": snapshot_view(run.snapshot),
        "results": [{k: v for k, v in r.model_dump(mode="json").items() if k != "latency_ms"} for r in run.results],
        "traces": [_drop_latency(t.model_dump(mode="json")) for t in run.traces],
        "report": {k: v for k, v in run.report.model_dump(mode="json").items()
                   if k not in ("resources", "planner_snapshot_sha256")},
    }


LAYER_C_FILES = ("run_manifest.json", "planner_snapshot.json", "retrieval_results.json", "layer_c_traces.json",
                 "layer_c_report.json")


def write_layer_c_run(run: LayerCRun, out_dir: Path) -> Path:
    directory = create_new_dir(out_dir)
    write_frozen(directory / LAYER_C_FILES[0], run.manifest)
    write_frozen(directory / LAYER_C_FILES[1], run.snapshot)
    write_frozen_json(directory / LAYER_C_FILES[2], [r.model_dump(mode="json") for r in run.results])
    write_frozen_json(directory / LAYER_C_FILES[3], [t.model_dump(mode="json") for t in run.traces])
    write_frozen(directory / LAYER_C_FILES[4], run.report)
    return directory


def read_layer_c_bundle(directory: Path) -> RunBundle:
    directory = Path(directory)
    manifest = RunManifest.model_validate_json((directory / LAYER_C_FILES[0]).read_bytes())
    snapshot = PlannerSnapshot.model_validate_json((directory / LAYER_C_FILES[1]).read_bytes())
    raw = json.loads((directory / LAYER_C_FILES[2]).read_text(encoding="utf-8"))
    return RunBundle(manifest, tuple(RetrievalResult.model_validate(r) for r in raw), (snapshot,))

