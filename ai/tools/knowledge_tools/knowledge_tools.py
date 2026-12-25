"""
Knowledge tools (Phase AI-5): curated GENERAL device knowledge.

Every result carries `source_type="general_knowledge"` and a label, so an
agent can never present it as hospital data. These tools do not use the
DataProvider (the argument is only there for the shared tool signature).
"""
from typing import Literal, Optional

from ai.models.knowledge import KNOWLEDGE_LABEL
from ai.services.data.base import DataProvider
from ai.services.knowledge.knowledge_base import get_knowledge_base
from ai.tools.base import tool

SOURCE_TYPE = "general_knowledge"
# Part of every fault entry that is read, so that no answer depends on the model remembering them.
PATIENT_FIRST = {"en": "If the device is connected to a patient, first arrange a replacement device or manual monitoring",
                 "ar": "إذا كان الجهاز متصلا بمريض، فوفر أولا جهازا بديلا أو مراقبة يدوية للمريض"}
WHEN_TO_STOP = {"en": "Stop and call biomedical engineering if the fault stays after these checks, a check fails, or there is "
                      "damage, heat or a burning smell.",
                "ar": "توقف واتصل بالهندسة الطبية إذا استمر العطل بعد هذه الخطوات، أو ظهر تلف أو سخونة أو رائحة احتراق."}


@tool("knowledge")
def list_knowledge_categories(provider: DataProvider) -> dict:
    """List the device types covered by the general knowledge base."""
    cats = get_knowledge_base().categories()
    return {"count": len(cats), "items": cats, "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
            "message": None if cats else "The knowledge base is empty."}


@tool("knowledge")
def get_device_knowledge(provider: DataProvider, category: str, language: Optional[Literal["en", "ar"]] = None) -> dict:
    """General knowledge for a device type (components, common issues, routine checks, safety notes). Not hospital data."""
    entry = get_knowledge_base().get(category)
    if entry is None:
        return {"found": False, "item": None, "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
                "message": f"No general knowledge is available for '{category}'.",
                "available_categories": get_knowledge_base().categories()}
    item = entry.model_dump(mode="json", exclude={"arabic", "used_on_patients", "manuals"})
    words = "en"
    if language == "ar" and entry.arabic:  # the curated Arabic wording instead of the English one
        words = "ar"
        item = {"category": entry.category, "category_arabic": entry.arabic.category,
                **entry.arabic.model_dump(mode="json", include={"common_issues", "safety_notes"})}
    if entry.used_on_patients:
        item["common_issues"] = [{**i, "first_checks": [PATIENT_FIRST[words], *i["first_checks"]]} for i in item["common_issues"]]
    item["when_to_stop"] = WHEN_TO_STOP[words]
    return {"found": True, "item": item, "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL}


@tool("knowledge")
def search_device_knowledge(provider: DataProvider, query: str, limit: int = 5) -> dict:
    """Keyword search across all general device knowledge (query = the device type and the problem the user asks about). Not hospital data."""
    matches = get_knowledge_base().search(query, int(limit))
    return {"count": len(matches), "items": [m.__dict__ for m in matches], "query": query,
            "source_type": SOURCE_TYPE, "label": KNOWLEDGE_LABEL,
            "message": None if matches else "No general knowledge matched that query."}


TOOLS = [list_knowledge_categories, get_device_knowledge, search_device_knowledge]
