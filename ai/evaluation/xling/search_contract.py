"""The production search contract, reproduced exactly for the isolated evaluation retriever (Stage 4 closure).

Every rule below is taken from production source and is mirrored, not imported (the harness never imports
production code). tests/test_search_contract.py checks the mirror against the production functions.

Argument validation - ai/tools/validation.py (validate_arguments / _check_value), tool `search_documents`:
  - parameters: query (required), top_k=5, device_category, manufacturer, model, min_score=0.0
    (ai/tools/rag_tools/rag_tools.py); unknown names and a missing/null `query` are INVALID_INPUT;
  - a null optional argument means "use the tool's default";
  - containers (dict/list/...) are rejected;
  - int (top_k): bool rejected; integral float -> int; text matching [+-]?\\d{1,9} -> int; range 1..20;
  - float (min_score): bool rejected; number or numeric text -> float; must be finite; range 0.0..1.0;
  - str (query, filters): must be text; stripped; at most 200 characters.
Retrieval - ai/services/rag/retriever.py and vector_store.py:
  - a blank query returns no results (not an error);
  - filters: only non-empty values; a chunk is kept iff slugify(metadata.get(name, "")) == slugify(value) for every
    filter; filtering happens BEFORE top-k;
  - top-k by score, then results with score < min_score are dropped (equivalent to filtering first, then top-k).
Planner execution - ai/agents/chatbot/agent.py (_gather):
  - identical calls (same tool and json.dumps(arguments, sort_keys=True, default=str)) run once;
  - at most max_tool_calls (default 6) distinct calls are executed; later ones are dropped;
  - every executed call's result is shown to the answer step separately: production defines NO ranking-level
    aggregation of several search calls (only document ids are collected for citation).

Known, documented fidelity limits (not reproduced): production ranks with numpy argsort (ties in arbitrary order;
the harness breaks ties by chunk_id) in float32; the harness computes cosine in double precision over float32
vectors, so scores within ~1e-6 of a min_score boundary may fall differently. Only the first planning round is
modelled (production may plan a second round after seeing results).
"""
import json
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

SEARCH_TOOL = "search_documents"
SEARCH_PARAMETERS = ("query", "top_k", "device_category", "manufacturer", "model", "min_score")
REQUIRED_PARAMETERS = ("query",)
FILTER_PARAMETERS = ("device_category", "manufacturer", "model")
TOP_K_DEFAULT = 5
TOP_K_RANGE = (1, 20)
MIN_SCORE_DEFAULT = 0.0
MIN_SCORE_RANGE = (0.0, 1.0)
MAX_TEXT_LENGTH = 200
PRODUCTION_MAX_TOOL_CALLS = 6
_INT_TEXT = re.compile(r"[+-]?\d{1,9}")
_UNDERSCORE = {ord("_"): "-"}


def slugify(value: str) -> str:
    """Mirror of ai/services/text_utils.slugify ('_' -> '-' done with translate, same result)."""
    return re.sub(r"[^\w]+", "-", value.strip().lower().translate(_UNDERSCORE), flags=re.UNICODE).strip("-")


def _check(name: str, value: Any) -> Any:
    if isinstance(value, (dict, list, tuple, set)):
        raise ValueError(f"{name} must be a single value, not a {type(value).__name__}")
    if name == "top_k":
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a whole number")
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        elif isinstance(value, str) and _INT_TEXT.fullmatch(value.strip()):
            value = int(value.strip())
        elif not isinstance(value, int):
            raise ValueError(f"{name} must be a whole number")
    elif name == "min_score":
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a number")
        try:
            value = float(value.strip() if isinstance(value, str) else value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a number") from None
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"{name} must be a finite number")
    else:  # query and the filters are text
        if not isinstance(value, str):
            raise ValueError(f"{name} must be text")
        value = value.strip()
        if len(value) > MAX_TEXT_LENGTH:
            raise ValueError(f"{name} is too long (max {MAX_TEXT_LENGTH} characters)")
    ranges = {"top_k": TOP_K_RANGE, "min_score": MIN_SCORE_RANGE}
    if name in ranges and isinstance(value, (int, float)):
        low, high = ranges[name]
        if not low <= value <= high:
            raise ValueError(f"{name} must be between {low} and {high}")
    return value


def validate_search_arguments(arguments: Mapping[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """(clean arguments, []) when production would accept the call, else (None, problems)."""
    problems: List[str] = []
    unknown = sorted(set(arguments) - set(SEARCH_PARAMETERS), key=str)
    missing = [n for n in REQUIRED_PARAMETERS if arguments.get(n) is None]
    if unknown:
        problems.append(f"unknown argument(s) {', '.join(str(u)[:40] for u in unknown[:5])}")
    if missing:
        problems.append(f"missing required argument(s) {', '.join(missing)}")
    clean: Dict[str, Any] = {}
    for name, value in arguments.items():
        if name in unknown or name in missing or value is None:
            continue
        try:
            clean[name] = _check(name, value)
        except ValueError as exc:
            problems.append(str(exc))
    return (None, problems) if problems else (clean, [])


def effective_search(clean: Mapping[str, Any]) -> Dict[str, Any]:
    """What production's search_documents does with validated arguments (defaults applied, empty filters dropped)."""
    return {
        "query": clean["query"],
        "top_k": int(clean.get("top_k", TOP_K_DEFAULT)),
        "min_score": float(clean.get("min_score", MIN_SCORE_DEFAULT)),
        "filters": {k: clean[k] for k in FILTER_PARAMETERS if clean.get(k)},
    }


def chunk_matches(metadata: Mapping[str, str], filters: Mapping[str, str]) -> bool:
    """Mirror of LocalVectorStore.search_with_scores filtering."""
    wanted = {k: slugify(v) for k, v in filters.items() if v}
    return all(slugify(metadata.get(k, "")) == v for k, v in wanted.items())


def call_key(tool: str, arguments: Mapping[str, Any]) -> Tuple[str, str]:
    """Mirror of the agent's duplicate-call key."""
    return (tool, json.dumps(arguments, sort_keys=True, default=str))
