"""
IMedora semantic RAG benchmark: runs the EXISTING retrieval pipeline end to end on a synthetic corpus and reports
retrieval metrics by language. Nothing here replaces production code:

    corpus.json --(written to a temp data dir)--> ai.services.rag.ingest.IngestionPipeline (real chunker, embedder,
    LocalVectorStore) --> ai.tools.rag_tools.search_documents through a real ToolSession (documents:read check,
    argument validation, placeholder filters, the one-time unfiltered fallback) --> metrics.

Embedders (the only thing that changes between runs):
    mock - MockEmbeddingService(512): hashed bag-of-words. LEXICAL matching, not semantic. The repository default.
    e5   - LocalEmbeddingService("intfloat/multilingual-e5-small", pinned revision, "query: " / "passage: "
           prefixes, local files only): a dense multilingual SEMANTIC model. A P18 CANDIDATE, not production-approved.
           Needs sentence-transformers (D:\\imedora\\venvs\\ai-embed) and the model in the local cache: nothing is
           downloaded.

Metrics (document level; every synthetic document is one chunk):
    Recall@k     share of a query's relevant documents found in the top k (averaged over answerable queries)
    Hit@k        whether at least one relevant document is in the top k
    Precision@5  relevant documents in the top 5, divided by 5 (at most 0.2-0.4 here: queries have 1-2 relevant)
    MRR          1 / rank of the first relevant document within the top 10 (0 if none)
    no-answer    the tool always returns its top_k: "abstained" counts results with zero passages; the top-1 score
                 is reported for answerable vs unanswerable queries to show whether a threshold could separate them
    filters      every passage returned for a filtered query satisfies the filters, or the result says it came
                 from the documented one-time unfiltered fallback
"""
import contextlib
import json
import statistics
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
CORPUS_FILE = HERE / "corpus.json"
QUERIES_FILE = HERE / "queries.json"
TOP_K = 10
CUTOFFS = (1, 3, 5)
E5_MODEL = "intfloat/multilingual-e5-small"
E5_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
E5_QUERY_PREFIX, E5_DOCUMENT_PREFIX = "query: ", "passage: "
LANGUAGES = ("en", "ar", "mixed")


@dataclass(frozen=True)
class Query:
    id: str
    language: str
    kinds: Tuple[str, ...]
    query: str
    relevant: Tuple[str, ...]
    filters: Dict[str, str] = field(default_factory=dict)

    @property
    def answerable(self) -> bool:
        return bool(self.relevant)


def load_corpus() -> Dict[str, Any]:
    return json.loads(CORPUS_FILE.read_text(encoding="utf-8"))


def load_queries() -> List[Query]:
    raw = json.loads(QUERIES_FILE.read_text(encoding="utf-8"))
    return [Query(q["id"], q["language"], tuple(q["kinds"]), q["query"], tuple(q["relevant"]), dict(q.get("filters", {})))
            for q in raw["queries"]]


def document_ids(corpus: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """document_id (as the ingestion pipeline names it) -> corpus entry."""
    from ai.services.rag.ingest import doc_id_for
    return {doc_id_for(d["path"]): d for d in corpus["documents"]}


def materialize(corpus: Dict[str, Any], data_dir: Path) -> None:
    """Write the synthetic corpus as an ordinary IMedora data directory (manuals/<category>/, sops/, manifest)."""
    manifest: Dict[str, Dict[str, Any]] = {}
    for doc in corpus["documents"]:
        path = data_dir / doc["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(doc["text"], encoding="utf-8")
        manifest[doc["path"]] = {"manufacturer": doc.get("manufacturer"), "model": doc.get("model"),
                                 "title": doc.get("title"), "source": "synthetic: ai/benchmarks/semantic_rag"}
    (data_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")


def make_embedder(kind: str, cache_folder: Optional[str] = None) -> Any:
    if kind == "mock":
        from ai.services.rag.embeddings import MockEmbeddingService
        return MockEmbeddingService(512)
    if kind == "e5":
        from ai.services.rag.embeddings import LocalEmbeddingService
        return LocalEmbeddingService(E5_MODEL, revision=E5_REVISION, local_files_only=True,
                                     query_prefix=E5_QUERY_PREFIX, document_prefix=E5_DOCUMENT_PREFIX,
                                     cache_folder=cache_folder)
    raise ValueError(f"unknown embedder {kind!r} (use mock or e5)")


def build_runtime(embedder: Any, work_dir: Path) -> Tuple[Any, float, int]:
    """(RagRuntime, seconds to index, chunks) for the corpus, built by the production ingestion pipeline."""
    from ai.services.rag.factory import RagRuntime
    from ai.services.rag.ingest import IngestionPipeline, load_registry
    from ai.services.rag.retriever import RAGRetriever
    from ai.services.rag.vector_store import LocalVectorStore
    data_dir, processed = work_dir / "data", work_dir / "data" / "processed"
    materialize(load_corpus(), data_dir)
    store = LocalVectorStore(processed)
    started = time.perf_counter()
    IngestionPipeline(data_dir, processed, embedder, store).run()
    seconds = time.perf_counter() - started
    return RagRuntime(RAGRetriever(embedder, store), store, load_registry(processed)), seconds, store.count()


@contextlib.contextmanager
def serving(runtime: Any) -> Iterator[None]:
    """The search_documents tool reads its runtime through this module function: point it at the benchmark index."""
    from ai.tools.rag_tools import rag_tools
    original = rag_tools.get_rag_runtime
    rag_tools.get_rag_runtime = lambda: runtime
    try:
        yield
    finally:
        rag_tools.get_rag_runtime = original


def _session(with_documents_access: bool = True) -> Any:
    from ai.security.permissions import CROSS_HOSPITAL_READ, KNOWLEDGE_READ
    from ai.security.testing import LocalContextIssuer
    from ai.services.data.mock_provider import MockDataProvider
    from ai.tools.registry import build_registry
    issuer = LocalContextIssuer()
    trusted = issuer.trusted() if with_documents_access else issuer.trusted(
        organization_permissions=[KNOWLEDGE_READ, CROSS_HOSPITAL_READ])
    return build_registry(MockDataProvider()).session(trusted)


def search(session: Any, q: Query) -> Dict[str, Any]:
    started = time.perf_counter()
    result = session.execute("search_documents", {"query": q.query, "top_k": TOP_K, **q.filters})
    ms = (time.perf_counter() - started) * 1000
    data = result.data or {}
    items = data.get("items") or []
    ranked: List[str] = []
    for item in items:  # document level, first appearance wins
        if item["document_id"] not in ranked:
            ranked.append(item["document_id"])
    return {"id": q.id, "success": result.success, "error_code": result.error_code.value if result.error_code else None,
            "ranked": ranked, "scores": [item.get("score") for item in items],
            "items": [{k: item.get(k) for k in ("document_id", "chunk_id", "device_category", "manufacturer", "model")}
                      for item in items],
            "retrieval": data.get("retrieval"), "filters_applied": data.get("filters_applied"), "ms": ms}


# ---------------------------------------------------------------------------------------------------------- metrics
def _filters_respected(q: Query, r: Dict[str, Any]) -> bool:
    from ai.services.text_utils import slugify
    if not q.filters:
        return True
    if (r.get("retrieval") or {}).get("fallback_used"):
        return r.get("filters_applied") == {}  # results declared unfiltered (the documented fallback)
    return all(slugify(str(item.get(name) or "")) == slugify(value)
               for item in r["items"] for name, value in q.filters.items())


def score_query(q: Query, r: Dict[str, Any]) -> Dict[str, Any]:
    ranked = r["ranked"]
    out: Dict[str, Any] = {"id": q.id, "top": ranked[:5], "relevant": list(q.relevant),
                           "top1_score": r["scores"][0] if r["scores"] else None, "ms": r["ms"]}
    if q.answerable:
        rel = set(q.relevant)
        for k in CUTOFFS:
            found = rel & set(ranked[:k])
            out[f"recall@{k}"] = len(found) / len(rel)
            out[f"hit@{k}"] = 1.0 if found else 0.0
        out["precision@5"] = len(rel & set(ranked[:5])) / 5
        first = next((i for i, d in enumerate(ranked[:TOP_K], 1) if d in rel), None)
        out["mrr"] = 1.0 / first if first else 0.0
        out["first_relevant_rank"] = first
    else:
        out["abstained"] = not ranked
    if q.filters:
        out["filters_respected"] = _filters_respected(q, r)
        out["fallback_used"] = bool((r.get("retrieval") or {}).get("fallback_used"))
    return out


def summarize(queries: Sequence[Query], scored: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = [f"recall@{k}" for k in CUTOFFS] + [f"hit@{k}" for k in CUTOFFS] + ["precision@5", "mrr"]
    answerable = [s for q, s in zip(queries, scored) if q.answerable]
    unanswerable = [s for q, s in zip(queries, scored) if not q.answerable]
    out: Dict[str, Any] = {"queries": len(scored), "answerable": len(answerable), "no_answer": len(unanswerable),
                           "relevant_labels": sum(len(q.relevant) for q in queries)}
    for key in keys:
        out[key] = round(statistics.mean(s[key] for s in answerable), 3) if answerable else None
    if unanswerable:
        out["abstained"] = sum(1 for s in unanswerable if s["abstained"])
        out["no_answer_top1_mean"] = _mean_score(unanswerable)
    out["answerable_top1_mean"] = _mean_score(answerable)
    filtered = [s for s in scored if "filters_respected" in s]
    if filtered:
        out["filtered"] = len(filtered)
        out["filters_respected"] = sum(1 for s in filtered if s["filters_respected"])
    times = [s["ms"] for s in scored]
    out["ms_mean"], out["ms_max"] = round(statistics.mean(times), 1), round(max(times), 1)
    return out


def _mean_score(rows: Sequence[Dict[str, Any]]) -> Optional[float]:
    values = [s["top1_score"] for s in rows if s["top1_score"] is not None]
    return round(statistics.mean(values), 4) if values else None


def threshold_separability(queries: Sequence[Query], scored: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Could ONE top-1 score threshold tell answered (top-1 relevant) from unanswerable queries? Diagnostic only."""
    positives = [s["top1_score"] for q, s in zip(queries, scored) if q.answerable and s.get("hit@1")]
    negatives = [s["top1_score"] for q, s in zip(queries, scored) if not q.answerable]
    if not positives or not negatives:
        return {}
    best = (0.0, None)
    for t in sorted(set(positives + negatives)):
        tpr = sum(p >= t for p in positives) / len(positives)
        tnr = sum(n < t for n in negatives) / len(negatives)
        best = max(best, ((tpr + tnr) / 2, t), key=lambda x: x[0])
    return {"best_balanced_accuracy": round(best[0], 3), "threshold": best[1],
            "positives_min": round(min(positives), 4), "negatives_max": round(max(negatives), 4)}


def evaluate(queries: Sequence[Query], results: Sequence[Dict[str, Any]], corpus: Dict[str, Any]) -> Dict[str, Any]:
    docs = document_ids(corpus)
    scored = [score_query(q, r) for q, r in zip(queries, results)]

    def subset(pred):
        pairs = [(q, s) for q, s in zip(queries, scored) if pred(q)]
        return summarize([p[0] for p in pairs], [p[1] for p in pairs]) if pairs else None

    def cross(q: Query) -> bool:  # an Arabic query whose answer is English, or the reverse
        return q.language in ("en", "ar") and q.answerable and any(docs[d]["language"] != q.language for d in q.relevant)

    kinds = sorted({k for q in queries for k in q.kinds})
    return {
        "overall": summarize(queries, scored),
        "by_language": {lang: subset(lambda q, lang=lang: q.language == lang) for lang in LANGUAGES},
        "cross_lingual": subset(cross),
        "same_language": subset(lambda q: q.language in ("en", "ar") and q.answerable and not cross(q)),
        "by_kind": {k: subset(lambda q, k=k: k in q.kinds) for k in kinds},
        "no_answer_threshold": threshold_separability(queries, scored),
        "per_query": scored,
    }


def run(kind: str, cache_folder: Optional[str] = None, work_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Index the corpus with the chosen embedder and run every query through the real search tool."""
    queries, corpus = load_queries(), load_corpus()
    started = time.perf_counter()
    embedder = make_embedder(kind, cache_folder)
    load_seconds = time.perf_counter() - started
    with contextlib.ExitStack() as stack:
        base = Path(work_dir) if work_dir else Path(stack.enter_context(tempfile.TemporaryDirectory()))
        runtime, index_seconds, chunks = build_runtime(embedder, base)
        with serving(runtime):
            session = _session()
            search(session, queries[0])  # warm-up (first-call model initialisation is not a per-query cost)
            results = [search(session, q) for q in queries]
            denied = _session(with_documents_access=False).execute("search_documents", {"query": "alarm"})
    report = evaluate(queries, results, corpus)
    report["run"] = {
        "embedder": kind, "embedder_identifier": embedder.identifier,
        "retrieval_kind": "lexical (hashed bag-of-words mock embedder) - NOT semantic" if kind == "mock"
        else "semantic (dense multilingual embeddings; P18 candidate, not production-approved)",
        "documents": len(corpus["documents"]), "chunks": chunks, "top_k": TOP_K,
        "model_load_seconds": round(load_seconds, 2), "index_seconds": round(index_seconds, 2),
        "access_control_without_documents_read": result_code(denied),
        "corpus_version": corpus["version"], "queries_version": json.loads(QUERIES_FILE.read_text(encoding="utf-8"))["version"],
    }
    report["results"] = results
    return report


def result_code(result: Any) -> str:
    return result.error_code.value if result.error_code else ("ok" if result.success else "failed")


def markdown(report: Dict[str, Any]) -> str:
    run_info = report["run"]
    lines = [f"### {run_info['embedder']}: {run_info['retrieval_kind']}", "",
             f"Embedder `{run_info['embedder_identifier']}` - {run_info['documents']} documents / {run_info['chunks']} "
             f"chunks - indexed in {run_info['index_seconds']} s - model load {run_info['model_load_seconds']} s", "",
             "| Group | Queries | R@1 | R@3 | R@5 | Hit@5 | P@5 | MRR | ms/query |", "|---|---|---|---|---|---|---|---|---|"]

    def row(name, s):
        if not s:
            return
        lines.append(f"| {name} | {s['answerable']} | {s['recall@1']} | {s['recall@3']} | {s['recall@5']} | "
                     f"{s['hit@5']} | {s['precision@5']} | {s['mrr']} | {s['ms_mean']} |")
    row("overall", report["overall"])
    for lang in LANGUAGES:
        row(lang, report["by_language"][lang])
    row("cross-lingual (ar<->en)", report["cross_lingual"])
    row("same language", report["same_language"])
    for kind, s in report["by_kind"].items():
        if kind != "no_answer":
            row(f"kind: {kind}", s)
    o = report["overall"]
    lines += ["", f"No-answer queries: {o.get('no_answer')} - abstained {o.get('abstained')} - mean top-1 score "
                  f"{o.get('no_answer_top1_mean')} vs answerable {o.get('answerable_top1_mean')}; threshold diagnostic "
                  f"{report['no_answer_threshold']}",
              f"Filtered queries: {o.get('filtered')} - filters respected {o.get('filters_respected')}; "
              f"access without documents:read -> {run_info['access_control_without_documents_read']}"]
    return "\n".join(lines)
