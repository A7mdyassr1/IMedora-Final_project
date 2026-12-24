"""
Knowledge tools (Phase AI-5): curated GENERAL device knowledge.

Every result carries `source_type="general_knowledge"` and a label, so an
agent can never present it as hospital data. These tools do not use the
DataProvider (the argument is only there for the shared tool signature).
"""
from ai.models.knowledge import KNOWLEDGE_LABEL
from ai.services.data.base import DataProvider
from ai.services.knowledge.knowledge_base import get_knowledge_base
from ai.tools.base import tool

SOURCE_TYPE = "general_knowledge"


@tool("knowledge")
def list_knowledge_categories(provider: DataProvider) -> dict:
    """List the device types covered by the general knowledge base."""
    cats = get_knowledge_base().categories()
    return {"count": len(cats), "items": cats, "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
            "message": None if cats else "The knowledge base is empty."}


@tool("knowledge")
def get_device_knowledge(provider: DataProvider, category: str) -> dict:
    """General knowledge for a device type (components, common issues, routine checks, safety notes). Not hospital data."""
    entry = get_knowledge_base().get(category)
    if entry is None:
        return {"found": False, "item": None, "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
                "message": f"No general knowledge is available for '{category}'.",
                "available_categories": get_knowledge_base().categories()}
    return {"found": True, "item": entry.model_dump(mode="json"), "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL}


@tool("knowledge")
def search_device_knowledge(provider: DataProvider, query: str, limit: int = 5) -> dict:
    """Keyword search across all general device knowledge (e.g. 'occlusion alarm', 'battery'). Not hospital data."""
    matches = get_knowledge_base().search(query, int(limit))
    return {"count": len(matches), "items": [m.__dict__ for m in matches], "query": query,
            "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
            "message": None if matches else "No general knowledge matched that query."}


TOOLS = [list_knowledge_categories, get_device_knowledge, search_device_knowledge]
