"""
Bounding tool results for a prompt (AI-12 Phase 2) - structurally, never by cutting the JSON text.

A result that does not fit its share of the prompt is reduced in this order, stopping as soon as it fits:
  1. long text values (a passage, a description) are shortened, each ending "[... N characters omitted]";
  2. list items are dropped from the end (the existing "items_omitted" count is increased);
  3. the remaining items keep only their identifiers (document_id, chunk_id, page, ids, codes, status...);
  4. a single record keeps only its identifiers.
The JSON stays valid. Top-level metadata (success, error_code, scope / access control) is never touched, and
document ids, chunk ids and pages - the citations - are kept at every step. A reduced result carries
"prompt_omissions", telling the model which parts it was NOT shown, so it cannot claim to have reviewed them.

The reduced copy exists only in the prompt: the tool result itself - used for grounding, sources and the backend
audit - and the indexed documents are unchanged.
"""
import copy
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai.services.llm.budget import estimate_tokens

TEXT_LIMITS = (800, 400, 160)          # successive limits for long text values (characters)
MIN_RESULT_TOKENS = 150                # every result keeps at least this share: room for its identifiers
HISTORY_SHARE = 0.3                    # results come first; history may take at most this share of the free room
ID_KEYS = frozenset({"document_id", "document_name", "chunk_id", "page", "source", "score", "device_id", "device_code",
                     "ticket_id", "part_id", "hospital_id", "id", "code", "name", "status", "date", "found"})
META_KEYS = frozenset({"count", "found", "source_type", "filters_applied", "indexed_documents", "retrieval",
                       "items_omitted", "message"})
OMISSION_NOTE = ("Parts of this result were left out to fit the model's context; you were NOT shown them. Do not say "
                 "you reviewed them, and do not count or conclude beyond what is shown.")


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _shorten(value: Any, limit: int) -> Tuple[Any, int]:
    """Shorten every text value longer than `limit` (identifier keys excepted). Returns (value, how many)."""
    if isinstance(value, str):
        if len(value) > limit:
            return f"{value[:limit]} [... {len(value) - limit} characters omitted]", 1
        return value, 0
    if isinstance(value, dict):
        out, count = {}, 0
        for key, item in value.items():
            if key in ID_KEYS or key in ("retrieval", "filters_applied"):
                out[key] = item
                continue
            out[key], n = _shorten(item, limit)
            count += n
        return out, count
    if isinstance(value, list):
        out_list, count = [], 0
        for item in value:
            shortened, n = _shorten(item, limit)
            out_list.append(shortened)
            count += n
        return out_list, count
    return value, 0


def _identifiers(item: Any) -> Any:
    if isinstance(item, dict):
        return {k: v for k, v in item.items() if k in ID_KEYS}
    return "[omitted]"


def _with_note(payload: Dict[str, Any], omissions: Dict[str, Any]) -> Dict[str, Any]:
    shown = {k: v for k, v in omissions.items() if v}
    if not shown:
        return payload
    return {**payload, "prompt_omissions": {**shown, "note": OMISSION_NOTE}}


def bound_payload(payload: Dict[str, Any], max_tokens: Optional[int] = None,
                  max_chars: Optional[int] = None) -> Dict[str, Any]:
    """`payload` reduced (see the module docstring) until its JSON fits max_tokens / max_chars, or as far as the
    identifiers allow. The input is not modified."""
    def fits(candidate: Dict[str, Any]) -> bool:
        text = dumps(candidate)
        return ((max_chars is None or len(text) <= max_chars)
                and (max_tokens is None or estimate_tokens(text) <= max_tokens))

    if fits(payload):
        return payload
    reduced = copy.deepcopy(payload)
    omissions: Dict[str, Any] = {"text_values_shortened": 0, "items_left_out": 0, "content_left_out": False}
    data = reduced.get("data")
    if not isinstance(data, (dict, list, str)):
        return _with_note(reduced, omissions)

    for limit in TEXT_LIMITS:                                            # 1. long text values
        reduced["data"], n = _shorten(reduced["data"], limit)
        omissions["text_values_shortened"] += n
        if fits(_with_note(reduced, omissions)):
            return _with_note(reduced, omissions)

    data = reduced["data"]
    items = data.get("items") if isinstance(data, dict) and isinstance(data.get("items"), list) else None
    if items is not None:
        removed = 0                                                      # 2. items from the end
        while len(items) > 1 and not fits(_with_note(reduced, {**omissions, "items_left_out": removed})):
            items.pop()
            removed += 1
        if removed:
            omissions["items_left_out"] = removed
            data["items_omitted"] = int(data.get("items_omitted") or 0) + removed
        if fits(_with_note(reduced, omissions)):
            return _with_note(reduced, omissions)
        data["items"] = [_identifiers(item) for item in items]           # 3. identifiers only
        omissions["content_left_out"] = True
        return _with_note(reduced, omissions)

    if isinstance(data, dict):                                           # 4. one record: identifiers only
        kept = {k: v for k, v in data.items() if k in META_KEYS or k in ID_KEYS}
        if isinstance(data.get("item"), dict):
            kept["item"] = _identifiers(data["item"])
        reduced["data"] = kept
    else:
        reduced["data"] = "[omitted]"
    omissions["content_left_out"] = True
    return _with_note(reduced, omissions)


def allocate(sizes: Sequence[int], total: int, minimum: int = MIN_RESULT_TOKENS) -> List[int]:
    """Share `total` tokens between results of the given full sizes: small results keep all they need, the rest
    is split evenly; every result gets at least `minimum`."""
    allocation = [0] * len(sizes)
    remaining = max(0, total)
    order = sorted(range(len(sizes)), key=lambda i: sizes[i])
    for position, index in enumerate(order):
        share = remaining // (len(sizes) - position)
        allocation[index] = max(minimum, min(sizes[index], share))
        remaining -= allocation[index]
    return allocation
