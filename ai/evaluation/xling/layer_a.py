"""Layer A - embedding-only retrieval (Stage 3; FakeEncoder only in this stage).

For each scored topic: pick the query text of the configured input variant, apply the encoder's query prefix
scheme (EncodingSession), embed, and search the isolated evaluation index. No LLM, no production RAG runtime,
no production index.

Records
  - RetrievalResult (Stage 1 schema) per topic with a query; empty rankings are kept as genuine outcomes.
  - EmbeddedQuery per topic: the EXACT embedded text (prefix/instruction included), its hashes, token count and
    truncation flag.
  - Topics whose input is unavailable (e.g. no frozen planner translation for the selected repeat) produce no
    retrieval record; they are listed in the report and later scored as missing results.
  - RunManifest (Stage 1 schema) with model, encoding (prefixes), index and query configuration.
  - Resources are measured separately; a measurement failure leaves `resources` empty and never touches results.

Reproducibility: `reproducible_view` drops exactly the volatile fields (timestamps, environment, resources,
latencies, build time); two runs with the same inputs have identical views.
"""
import hashlib
import json
import platform
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import BaseModel, ConfigDict, Field

from ai.evaluation.xling.artifacts import create_new_dir, write_frozen, write_frozen_json
from ai.evaluation.xling.constants import CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_SHA256, POOL_DEPTH
from ai.evaluation.xling.corpus import CorpusInfo
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.encoders import (
    Encoder, EncodingSession, production_compatibility_blockers, require_same_identity,
)
from ai.evaluation.xling.index import EvalIndex
from ai.evaluation.xling.prompt_variants import PromptVariantId
from ai.evaluation.xling.resources import ResourceMonitor, ResourceReport
from ai.evaluation.xling.results import (
    EnvironmentBlock, HarnessInfo, InputVariant, LatencyBlock, ResourceBlock, RetrievalResult, RunManifest,
)
from ai.evaluation.xling.retrieval import cosine_search
from ai.evaluation.xling.schemas import DerivedVariant, Topic
from ai.evaluation.xling.stats import quantile_type7

_AUTHORED = {InputVariant.EN, InputVariant.AR, InputVariant.MIX}


class LayerAError(ValueError):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DerivationSelector(_Strict):
    """Which frozen derived text to use for *_mt_en / AR_ref_en inputs (spec: Layer B snapshot repeat #1, P0)."""
    prompt_variant: PromptVariantId = PromptVariantId.P0
    planner_repeat_id: int = Field(default=1, ge=1)
    translator_id: Optional[str] = None


class EmbeddedQuery(_Strict):
    topic_id: str
    query_id: str
    variant: InputVariant
    derivation_id: Optional[str] = None
    raw_text: str
    embedded_text: str
    query_text_sha256: str
    embedded_text_sha256: str
    token_count: int
    truncated: bool


class UnavailableQuery(_Strict):
    topic_id: str
    variant: InputVariant
    reason: str


class LayerAReport(_Strict):
    run_id: str
    n_scored_topics: int
    n_records: int
    n_empty_results: int
    n_queries_truncated: int
    n_index_documents_truncated: int
    unavailable: Tuple[UnavailableQuery, ...] = ()
    production_compatibility_blockers: Tuple[str, ...] = ()   # production gaps, not evaluation failures
    resources: ResourceReport


@dataclass(frozen=True)
class LayerARun:
    manifest: RunManifest
    results: Tuple[RetrievalResult, ...]
    embedded_queries: Tuple[EmbeddedQuery, ...]
    report: LayerAReport


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def select_query(topic: Topic, variant: InputVariant,
                 selector: DerivationSelector) -> Tuple[Optional[Tuple[str, Optional[str], str]], str]:
    """((query_id, derivation_id, text), "") or (None, reason)."""
    if variant in _AUTHORED:
        q = getattr(topic.queries, variant.value)
        return (q.query_id, None, q.text), ""
    wanted = DerivedVariant(variant.value)
    candidates = [d for d in topic.derived_queries if d.variant is wanted]
    if wanted is DerivedVariant.AR_REF_EN:
        if selector.translator_id is not None:
            candidates = [d for d in candidates if d.translator_id == selector.translator_id]
    else:
        candidates = [d for d in candidates if d.producer.prompt_variant is selector.prompt_variant
                      and d.producer.planner_repeat_id == selector.planner_repeat_id]
    if not candidates:
        return None, f"no frozen {variant.value} text matching the selector"
    if len(candidates) > 1:
        raise LayerAError(f"{topic.topic_id}: {len(candidates)} {variant.value} texts match the selector; be specific")
    d = candidates[0]
    return (d.source_query_id, d.derivation_id, d.text), ""


def environment_block() -> EnvironmentBlock:
    import pydantic
    return EnvironmentBlock(python=platform.python_version(), os=platform.platform(),
                            cpu=platform.processor() or platform.machine(), ram_gb=0.0,
                            packages={"pydantic": pydantic.VERSION})


def run_layer_a(*, run_id: str, config_id: str, variant: InputVariant, loaded: LoadedDataset, corpus: CorpusInfo,
                index: EvalIndex, encoder: Encoder, harness: HarnessInfo, created_at: datetime, seed: int,
                index_build_seconds: float, topic_ids: Optional[Sequence[str]] = None, top_k: int = POOL_DEPTH,
                min_score: Optional[float] = None, selector: DerivationSelector = DerivationSelector(),
                eligible_for_final_gates: bool = False, batch_size: int = 32, device: str = "cpu", threads: int = 1,
                environment: Optional[EnvironmentBlock] = None,
                monitor: Optional[ResourceMonitor] = None) -> LayerARun:
    if index.manifest.corpus_sha256 != corpus.sha256 or corpus.sha256 != CORPUS_SHA256:
        raise LayerAError("index was not built from the verified frozen corpus")
    require_same_identity(index.identity, encoder.identity)
    if encoder.identity.is_fake and eligible_for_final_gates:
        raise LayerAError("a FakeEncoder run can never be eligible for final gates")
    topics = {t.topic_id: t for t in loaded.dataset.topics}
    selected = sorted(set(topic_ids) if topic_ids is not None else topics)
    unknown = [t for t in selected if t not in topics]
    if unknown or not selected:
        raise LayerAError(f"unknown or empty topic selection: {unknown[:5]}")

    monitor = monitor or ResourceMonitor()
    monitor.sample("layer_a:start")
    load_started = time.perf_counter()
    if hasattr(encoder, "load"):
        encoder.load()
    model_load_s = time.perf_counter() - load_started
    session = EncodingSession(encoder, batch_size=batch_size)

    results: List[RetrievalResult] = []
    embedded: List[EmbeddedQuery] = []
    unavailable: List[UnavailableQuery] = []
    latencies: List[float] = []
    for topic_id in selected:
        chosen, reason = select_query(topics[topic_id], variant, selector)
        if chosen is None:
            unavailable.append(UnavailableQuery(topic_id=topic_id, variant=variant, reason=reason))
            continue
        query_id, derivation_id, text = chosen
        t0 = time.perf_counter()
        enc = session.queries([text])[0]
        t1 = time.perf_counter()
        hits = cosine_search(index, enc.vector, top_k, min_score)
        t2 = time.perf_counter()
        latencies.append((t2 - t0) * 1000.0)
        results.append(RetrievalResult.model_validate({
            "schema_version": "imedora.xling.retrieval_result/1", "run_id": run_id, "config_id": config_id,
            "topic_id": topic_id, "query_id": query_id, "variant": variant, "derivation_id": derivation_id,
            "planner_repeat_id": None, "query_text_sha256": _sha(text),
            "embedded_text_sha256": _sha(enc.embedded_text), "query_tokens": enc.token_count,
            "query_truncated": enc.truncated,
            "results": [{"rank": h.rank, "chunk_id": h.chunk_id, "document_id": corpus.chunks[h.chunk_id].document_id,
                         "page": corpus.chunks[h.chunk_id].page, "score": h.score} for h in hits],
            "latency_ms": {"embed": (t1 - t0) * 1000.0, "search": (t2 - t1) * 1000.0, "total": (t2 - t0) * 1000.0},
        }))
        embedded.append(EmbeddedQuery(
            topic_id=topic_id, query_id=query_id, variant=variant, derivation_id=derivation_id, raw_text=text,
            embedded_text=enc.embedded_text, query_text_sha256=_sha(text), embedded_text_sha256=_sha(enc.embedded_text),
            token_count=enc.token_count, truncated=enc.truncated,
        ))
    monitor.sample("layer_a:done")
    resource_report = monitor.report()

    resources = None
    if resource_report.peak_rss_mb is not None and latencies:
        ordered = sorted(latencies)
        resources = ResourceBlock(
            model_load_s=model_load_s, peak_rss_mb=resource_report.peak_rss_mb,
            query_latency_ms=LatencyBlock(cold_first=latencies[0], p50=quantile_type7(ordered, 0.5),
                                          p95=quantile_type7(ordered, 0.95), p99=quantile_type7(ordered, 0.99),
                                          warmup_n=0),
        )
    ident = encoder.identity
    manifest = RunManifest.model_validate({
        "schema_version": "imedora.xling.run/1", "run_id": run_id, "layer": "A", "created_at": created_at,
        "harness": harness.model_dump(mode="json"),
        "corpus": {"sha256": CORPUS_SHA256, "chunk_count": CORPUS_CHUNK_COUNT, "document_count": CORPUS_DOCUMENT_COUNT},
        "dataset": {"dataset_id": loaded.dataset.dataset_id, "sha256": loaded.sha256, "topic_count": len(topics),
                    "scored_topic_ids": selected, "synthetic": loaded.dataset.synthetic},
        "model": {"name": ident.model_name, "revision": ident.revision, "embedding_dim": ident.embedding_dim,
                  "max_seq_length": ident.max_seq_length, "pooling": ident.pooling, "normalize": True},
        "encoding": {"document_prefix": ident.prefix_scheme.document_prefix,
                     "query_prefix": ident.prefix_scheme.query_prefix,
                     "query_instruction": ident.prefix_scheme.query_instruction, "batch_size": batch_size,
                     "dtype": "float32", "device": device, "threads": threads},
        "query_config": {"config_id": config_id, "input_variant": variant},
        "index": {"sha256": index.manifest.index_sha256, "built_from_corpus_sha256": index.manifest.corpus_sha256,
                  "truncated_documents": index.manifest.n_truncated_documents,
                  "truncated_chunk_ids": list(index.manifest.truncated_chunk_ids), "build_seconds": index_build_seconds},
        "resources": resources.model_dump(mode="json") if resources else None,
        "environment": (environment or environment_block()).model_dump(mode="json"),
        "top_k": top_k, "seed": seed, "eligible_for_final_gates": eligible_for_final_gates,
    })
    report = LayerAReport(
        run_id=run_id, n_scored_topics=len(selected), n_records=len(results),
        n_empty_results=sum(1 for r in results if not r.results),
        n_queries_truncated=sum(1 for e in embedded if e.truncated),
        n_index_documents_truncated=index.manifest.n_truncated_documents,
        unavailable=tuple(unavailable), resources=resource_report,
        production_compatibility_blockers=production_compatibility_blockers(encoder.identity),
    )
    return LayerARun(manifest=manifest, results=tuple(results), embedded_queries=tuple(embedded), report=report)


_VOLATILE_MANIFEST = ("created_at", "environment", "resources")


def reproducible_view(run: LayerARun) -> Dict[str, Any]:
    """Everything except the declared volatile fields (timestamps, environment, resources, latencies, build time)."""
    manifest = {k: v for k, v in run.manifest.model_dump(mode="json").items() if k not in _VOLATILE_MANIFEST}
    manifest["index"] = {k: v for k, v in manifest["index"].items() if k != "build_seconds"}
    results = [{k: v for k, v in r.model_dump(mode="json").items() if k != "latency_ms"} for r in run.results]
    report = {k: v for k, v in run.report.model_dump(mode="json").items() if k != "resources"}
    return {"manifest": manifest, "results": results, "embedded_queries": [e.model_dump(mode="json")
                                                                           for e in run.embedded_queries],
            "report": report}


RUN_FILES = ("run_manifest.json", "retrieval_results.json", "embedded_queries.json", "layer_a_report.json")


def write_layer_a_run(run: LayerARun, out_dir: Path) -> Path:
    directory = create_new_dir(out_dir)   # write-once; refuses ai/ and existing directories
    write_frozen(directory / RUN_FILES[0], run.manifest)
    write_frozen_json(directory / RUN_FILES[1], [r.model_dump(mode="json") for r in run.results])
    write_frozen_json(directory / RUN_FILES[2], [e.model_dump(mode="json") for e in run.embedded_queries])
    write_frozen(directory / RUN_FILES[3], run.report)
    return directory


def read_layer_a_run(directory: Path) -> Tuple[RunManifest, Tuple[RetrievalResult, ...]]:
    directory = Path(directory)
    manifest = RunManifest.model_validate_json((directory / RUN_FILES[0]).read_bytes())
    raw = json.loads((directory / RUN_FILES[1]).read_text(encoding="utf-8"))
    return manifest, tuple(RetrievalResult.model_validate(r) for r in raw)
