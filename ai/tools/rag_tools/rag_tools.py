"""
RAG tools (Phase AI-6): search the indexed manuals / SOPs / documents.

Results are `source_type="rag_document"`. When nothing is indexed, or nothing
matches, the tool says so - it never falls back to invented content.

AI-12 - search reliability (the arguments usually come from a language model):
- Placeholder filter values ("all", "any", "*", ...) mean "no filter" and are not applied.
- A caller's `min_score` does not cut results: the application's own floor (APPLICATION_MIN_SCORE, unchanged)
  is used. The parameter stays in the signature (the documented search contract), and an ignored value is
  reported in `retrieval`.
- A search with filters that finds nothing is repeated ONCE without the optional filters (device_category,
  manufacturer, model). `retrieval` records which attempt produced the results, and `filters_applied` always
  describes the returned items. The index carries no tenant metadata, so there are no mandatory retrieval
  filters to keep; access is decided before the tool runs (ToolSession: documents:read).
- An empty result never claims that a document is missing from the index.
"""
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ai.services.data.base import DataProvider
from ai.services.rag.factory import get_rag_runtime
from ai.tools.base import tool

SOURCE_TYPE = "rag_document"
NOT_INDEXED = "No documents have been indexed yet. Add files under ai/data/ and run: python -m ai.services.rag.ingest"
FILTER_NAMES = ("device_category", "manufacturer", "model")
PLACEHOLDER_FILTER_VALUES = frozenset({"all", "any", "*", "none", "null", "n/a", "الكل"})
APPLICATION_MIN_SCORE = 0.0  # the retriever's floor; callers cannot raise it
DEFAULT_TOP_K = 5
NO_MATCH = ("No indexed passage matched this query. This does not show that a document is missing from the index "
            "(list_documents shows what is indexed).")
NO_MATCH_WITH_OR_WITHOUT_FILTERS = ("No indexed passage matched this query, with or without the filters. This does "
                                    "not show that a document is missing from the index (list_documents shows what "
                                    "is indexed).")
FALLBACK_USED = ("No indexed passage matched the filters {filters}; the passages below come from one search of all "
                 "indexed documents without those filters.")


def normalise_filter(value: Any) -> Optional[str]:
    """A filter value to apply, or None: empty values and placeholders ("all", "ANY", " * ") are no filter."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    if not text or text.casefold() in PLACEHOLDER_FILTER_VALUES:
        return None
    return text


def search_key(arguments: Mapping[str, Any]) -> Optional[Tuple[Any, ...]]:
    """What a search_documents call effectively searches for, so that two calls that would retrieve the same
    passages run once: query (case and spacing ignored), top_k and the filters that would really be applied.
    min_score is ignored by the tool, so it is not part of the key. None when the arguments can't be read (the
    caller then compares the raw arguments, and validation reports the problem)."""
    try:
        query = " ".join(str(arguments["query"]).split()).casefold()
        raw_top_k = arguments.get("top_k")
        top_k = DEFAULT_TOP_K if raw_top_k is None else int(raw_top_k)
        filters = tuple(sorted((k, f.casefold()) for k in FILTER_NAMES
                               if (f := normalise_filter(arguments.get(k))) is not None))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return ("search_documents", query, top_k, filters)


def indexed_document_names() -> List[str]:
    """Names of the indexed documents (for routing document questions). Reads only the document registry - the
    same file the RAG runtime's `documents` come from - so it never loads vectors or the embedder.
    Never raises: no index -> []."""
    try:
        from ai.config import get_settings
        from ai.services.rag.ingest import load_registry
        return sorted({d.document_name for d in load_registry(get_settings().processed_path).values()
                       if d.document_name})
    except Exception:  # noqa: BLE001 - routing is optional; the search itself reports real faults
        return []


MIN_PASSAGE_CHARS, TITLE_PAGES = 120, 4


@tool("rag")
def search_documents(
    provider: DataProvider, query: str, top_k: int = 5, device_category: Optional[str] = None,
    manufacturer: Optional[str] = None, model: Optional[str] = None, min_score: float = 0.0,
) -> dict:
    """Search indexed manuals, SOPs and documents; optional filters: device_category, manufacturer, model.

    Placeholder filters ("all", "any", "*") are ignored, a caller's min_score does not cut results, and a filtered
    search with no hits is repeated once without the filters (see the module docstring).
    """
    runtime = get_rag_runtime()
    requested = {k: v for k, v in dict(device_category=device_category, manufacturer=manufacturer, model=model).items()
                 if v}
    filters = {k: n for k, v in requested.items() if (n := normalise_filter(v)) is not None}
    retrieval: Dict[str, Any] = {"attempt": "original", "fallback_used": False}
    ignored = sorted(k for k in requested if k not in filters)
    if ignored:
        retrieval["placeholder_filters_ignored"] = ignored
    if min_score:
        retrieval["min_score_ignored"] = min_score
    base = {"source_type": SOURCE_TYPE, "filters_applied": filters, "indexed_documents": len(runtime.documents),
            "retrieval": retrieval}
    if runtime.store.count() == 0:
        return {**base, "count": 0, "items": [], "message": NOT_INDEXED}

    hits = _retrieve(runtime, query, int(top_k), filters)
    message = None if hits else NO_MATCH
    if not hits and filters:  # bounded: at most ONE more retrieval, without the optional filters
        hits = _retrieve(runtime, query, int(top_k), {})
        retrieval.update(attempt="fallback_without_filters", fallback_used=True, filters_requested=filters)
        base["filters_applied"] = {}
        message = FALLBACK_USED.format(filters=filters) if hits else NO_MATCH_WITH_OR_WITHOUT_FILTERS
    return {**base, "count": len(hits), "items": [h.model_dump(mode="json") for h in hits], "message": message}


def _retrieve(runtime: Any, query: str, top_k: int, filters: Dict[str, str]) -> List[Any]:
    """Title pages and headings match a query best and say nothing: they only count when there is nothing else."""
    hits = runtime.retriever.retrieve(query, top_k + TITLE_PAGES, filters.get("device_category"),
                                      filters.get("manufacturer"), filters.get("model"), APPLICATION_MIN_SCORE)
    return ([h for h in hits if len(h.text) >= MIN_PASSAGE_CHARS] or hits)[:top_k]


@tool("rag")
def list_documents(provider: DataProvider, device_category: Optional[str] = None) -> dict:
    """List the manuals, SOPs and documents that are indexed for search (optionally for one device category)."""
    from ai.services.text_utils import slugify

    docs = list(get_rag_runtime().documents.values())
    if device_category:
        docs = [d for d in docs if slugify(d.device_category or "") == slugify(device_category)]
    items = [d.model_dump(mode="json") for d in sorted(docs, key=lambda d: d.document_id)]
    return {"count": len(items), "items": items, "source_type": SOURCE_TYPE,
            "filters_applied": {"device_category": device_category} if device_category else {},
            "message": None if items else "No indexed documents found."}


TOOLS = [search_documents, list_documents]
