"""
RAG tools (Phase AI-6): search the indexed manuals / SOPs / documents.

Results are `source_type="rag_document"`. When nothing is indexed, or nothing
matches, the tool says so - it never falls back to invented content.
"""
from typing import Optional

from ai.services.data.base import DataProvider
from ai.services.rag.factory import get_rag_runtime
from ai.tools.base import tool

SOURCE_TYPE = "rag_document"
NOT_INDEXED = "No documents have been indexed yet. Add files under ai/data/ and run: python -m ai.services.rag.ingest"


@tool("rag")
def search_documents(
    provider: DataProvider, query: str, top_k: int = 5, device_category: Optional[str] = None,
    manufacturer: Optional[str] = None, model: Optional[str] = None, min_score: float = 0.0,
) -> dict:
    """Search indexed manuals, SOPs and documents; optional filters: device_category, manufacturer, model."""
    runtime = get_rag_runtime()
    filters = {k: v for k, v in dict(device_category=device_category, manufacturer=manufacturer, model=model).items() if v}
    base = {"source_type": SOURCE_TYPE, "filters_applied": filters, "indexed_documents": len(runtime.documents)}
    if runtime.store.count() == 0:
        return {**base, "count": 0, "items": [], "message": NOT_INDEXED}
    hits = runtime.retriever.retrieve(query, int(top_k), device_category, manufacturer, model, float(min_score))
    return {**base, "count": len(hits), "items": [h.model_dump(mode="json") for h in hits],
            "message": None if hits else "No indexed document matched the query and filters."}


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
