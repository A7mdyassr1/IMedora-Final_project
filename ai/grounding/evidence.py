"""
Evidence collection and normalisation (Phase AI-10).

Input: the tool calls the agent made for this request (through the AI-9 ToolSession, so every result is already
authorized and scoped), the user's message and the conversation. Output: EvidenceItems with provenance.

- Records keep the tool name, record type/id, flattened fields, units, hospital/organization and the trusted scope
  the call ran under. Nothing here calls a tool or widens scope: grounding only reads what was already returned.
- Document passages keep document id/title, page (only if the index has one - never guessed), chunk id, score and
  a short excerpt. A passage without a document id cannot be cited and is skipped with a warning.
- Curated knowledge-base results are GENERAL_KNOWLEDGE, never records.
- Every call is also a LOOKUP item (arguments + outcome), so "I checked and found nothing" can be told apart from
  "the lookup failed" and from "nothing was looked up".
- The user's message and the conversation are CONVERSATION items: usable to tell "you said" apart from records,
  never as support for a hospital fact.

Malformed data never raises: it is skipped and listed in `warnings`.
"""
import inspect
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

from ai.grounding.models import EvidenceConflict, EvidenceItem, EvidenceKind, EvidenceReference
from ai.grounding.units import canonical, unit_from_field
from ai.models.agent import ToolErrorCode, ToolResult
from ai.tools.base import has_data, is_placeholder

# (tool name, arguments, result, made by IMedora as a cross-check)
ExecutedCall = Tuple[str, Mapping[str, Any], ToolResult, bool]

# A record's own id decides its type; the first one present wins. Ids that other records only REFER to come last:
# a maintenance record carries the ticket_id of the ticket it closed and a ticket carries a device_id, so ticket_id
# and device_id are checked after the more specific ids (AI-10.1, F4: a maintenance record was typed as a ticket).
OWN_ID_FIELDS = [("record_id", "maintenance_record"), ("schedule_id", "maintenance_schedule"),
                 ("assessment_id", "risk_assessment"), ("qa_id", "qa_record"), ("part_id", "inventory_part"),
                 ("ticket_id", "ticket"), ("device_id", "device")]
ENTITY_FIELDS = {"device_id", "device_code", "serial_number", "qr_identifier", "ticket_id", "record_id",
                 "schedule_id", "assessment_id", "qa_id", "part_id", "part_number"}
NOT_COMPARED = {"data_as_of", "computed_at", "score", "message", "label", "source_type"}
SKIP_TOP_LEVEL = {"message", "source_type", "label", "items", "item", "result", "statistics", "filters_applied",
                  "available_categories", "result_scope", "note", "departments_with_devices", "parts_recorded",
                  "stock_of_recorded_parts"}
MAX_EXCERPT = 300
MAX_FLATTEN_DEPTH = 6


@dataclass
class EvidenceSet:
    items: List[EvidenceItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    conflicts: List[EvidenceConflict] = field(default_factory=list)

    def of(self, *kinds: EvidenceKind) -> List[EvidenceItem]:
        return [e for e in self.items if e.kind in kinds]

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for e in self.items:
            out[e.kind.value] = out.get(e.kind.value, 0) + 1
        return out


def status_of(result: ToolResult) -> str:
    """"ok" when data came back, otherwise the reason (also for results built without an error code)."""
    if result.error_code is not None:
        return result.error_code.value
    if not result.success:
        return ToolErrorCode.TOOL_EXECUTION_ERROR.value
    return "ok" if has_data(result.data) else ToolErrorCode.DATA_NOT_FOUND.value


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool, date, datetime))


def flatten(value: Any, prefix: str = "", depth: int = 0) -> Dict[str, Any]:
    """{"a": {"b": 1}, "c": [{"d": 2}]} -> {"a.b": 1, "c[0].d": 2}. Lists of scalars stay lists."""
    out: Dict[str, Any] = {}
    if depth > MAX_FLATTEN_DEPTH:
        return out
    if isinstance(value, Mapping):
        for k, v in value.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if _scalar(v):
                out[path] = v
            elif isinstance(v, list) and all(_scalar(x) for x in v):
                out[path] = list(v)
            else:
                out.update(flatten(v, path, depth + 1))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            path = f"{prefix}[{i}]"
            if _scalar(v):
                out[path] = v
            else:
                out.update(flatten(v, path, depth + 1))
    return out


def leaf(path: str) -> str:
    return re.sub(r"\[\d+\]", "", path.split(".")[-1])


def _entity_keys(fields: Mapping[str, Any]) -> List[str]:
    return sorted({str(v).lower() for p, v in fields.items() if leaf(p) in ENTITY_FIELDS and isinstance(v, str) and v})


def _record_identity(record: Mapping[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    for id_field, record_type in OWN_ID_FIELDS:
        value = record.get(id_field)
        if isinstance(value, str) and value:
            return record_type, value
    return None, None


@lru_cache(maxsize=1)
def tool_parameters() -> Dict[str, FrozenSet[str]]:
    """Parameter names of every registry tool (read from the tool functions' signatures, not configured by hand)."""
    from ai.tools.registry import ALL_TOOLS  # imported here: grounding must not load the registry at import time

    return {fn.tool_name: frozenset(p for p in inspect.signature(fn.__wrapped__).parameters if p != "provider")
            for fn in ALL_TOOLS}


def _is_echo(path: str) -> bool:
    return any(segment.split("[")[0] == "filters_applied" for segment in path.split("."))


def clean_text(value: Any, limit: int = 120) -> Optional[str]:
    """Untrusted short text (a document title) made safe to store and show: one line, no prompt markers."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", value).replace("<<<", "‹‹‹").replace(">>>", "›››")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] or None


def _list_complete(data: Mapping[str, Any], args: Mapping[str, Any], tool: str) -> Optional[bool]:
    """Whether a list result holds EVERY matching record: not narrowed by a free-text query, not cut by a limit,
    and the count it reports equals the items returned. None for results that are not lists."""
    items = data.get("items")
    if not isinstance(items, list):
        return None
    if data.get("result_scope") == "incomplete" or "query" in args or tool == "search_documents":
        return False  # a search answers "what matches these words", never "everything there is"
    limit = args.get("limit")
    if isinstance(limit, int) and not isinstance(limit, bool) and len(items) >= limit:
        return False
    if "items_omitted" in data or data.get("count") != len(items):
        return False
    return True


def _label_terms(*names: Any) -> List[str]:
    terms: List[str] = []
    for name in names:
        if isinstance(name, str):
            terms += [t for t in re.split(r"[^a-z0-9]+", name.lower()) if t]
    return terms


class EvidenceCollector:
    def __init__(self, category_of: Callable[[str], Optional[str]]):
        self.category_of = category_of

    def collect(self, executed: Sequence[ExecutedCall], question: str = "",
                history: Iterable[Tuple[str, str]] = ()) -> EvidenceSet:
        out = EvidenceSet()
        for index, call in enumerate(executed, 1):
            try:
                self._collect_call(out, index, *call)
            except Exception as exc:  # noqa: BLE001 - malformed evidence must never break an answer
                out.warnings.append(f"result {index}: evidence could not be read ({type(exc).__name__}); skipped")
        n = 0
        for speaker, text in [*history, ("user", question)]:
            if isinstance(text, str) and text.strip():
                n += 1
                out.items.append(EvidenceItem(evidence_id=f"C{n}", kind=EvidenceKind.CONVERSATION,
                                              speaker=speaker, text=text))
        out.conflicts = find_conflicts(out.items)
        return out

    # ---- one tool call ----
    def _collect_call(self, out: EvidenceSet, index: int, tool: str, arguments: Mapping[str, Any],
                      result: ToolResult, cross_check: bool) -> None:
        status = status_of(result)
        category = self.category_of(tool)
        args = {k: v for k, v in dict(arguments or {}).items() if _scalar(v)} if isinstance(arguments, Mapping) else {}
        if category not in ("rag", "knowledge"):  # what the lookup really covered, not what the model typed
            args = {k: v for k, v in args.items() if not is_placeholder(v)}
            applied = result.data.get("filters_applied") if isinstance(result.data, Mapping) else None
            if isinstance(applied, Mapping):
                args.update({k: v for k, v in applied.items() if k in args and _scalar(v)})
        complete = (_list_complete(result.data, args, tool)
                    if result.success and isinstance(result.data, Mapping) else None)
        out.items.append(EvidenceItem(
            evidence_id=f"L{index}", kind=EvidenceKind.LOOKUP, tool_name=result.tool_name or tool, category=category,
            execution_status=status, cross_check=cross_check, result_index=index, arguments=args,
            scope=result.scope, entity_keys=sorted({str(v).lower() for v in args.values() if isinstance(v, str)}),
            complete=complete,
        ))
        if not result.success:
            return
        data = result.data
        if data is None:
            return
        if not isinstance(data, Mapping):
            out.warnings.append(f"result {index} ({tool}): data is not an object; skipped")
            return
        base = dict(tool_name=result.tool_name or tool, category=category, execution_status=status,
                    cross_check=cross_check, result_index=index, scope=result.scope)
        if category == "rag":
            self._documents(out, index, tool, data, args, base)
        elif category == "knowledge":
            self._knowledge(out, index, data, base)
        else:
            self._records(out, index, tool, data, result, base, args)

    def _records(self, out: EvidenceSet, index: int, tool: str, data: Mapping[str, Any], result: ToolResult,
                 base: Dict[str, Any], args: Mapping[str, Any]) -> None:
        records: List[Tuple[Mapping[str, Any], Dict[str, str], List[str]]] = []
        listed: set = set()
        if isinstance(data.get("item"), Mapping):
            records.append((data["item"], {}, []))
        if "items" in data:
            items = data["items"]
            if not isinstance(items, list):
                out.warnings.append(f"result {index} ({tool}): items is not a list; skipped")
                items = []
            for i, item in enumerate(items):
                if isinstance(item, Mapping):
                    listed.add(len(records))
                    records.append((item, {}, []))
                else:
                    out.warnings.append(f"result {index} ({tool}): item {i} is not an object; skipped")
        params = tool_parameters().get(tool, frozenset()) | frozenset(args)
        unit_noun: Dict[int, str] = {}
        if isinstance(data.get("result"), Mapping):  # analytics: AnalyticsResult
            r = data["result"]
            unit = canonical(r.get("unit")) if isinstance(r.get("unit"), str) else None
            value = r.get("value")
            if isinstance(value, Mapping):  # F1: value.<parameter> only repeats an argument (min_tickets, limit...)
                value = {k: v for k, v in value.items() if k not in params}
            fields = flatten(value, "value") if not _scalar(value) else {"value": value}
            units = {p: unit for p, v in fields.items() if unit and isinstance(v, (int, float)) and not isinstance(v, bool)}
            noun = _unit_noun(r.get("unit"), r.get("metric_name"))
            if noun:
                unit_noun[len(records)] = noun
            records.append(({**{k: v for k, v in r.items() if k not in ("value", "filters_applied")}, **fields}, units,
                            _label_terms(r.get("metric_name"))))
        if isinstance(data.get("statistics"), Mapping):
            records.append((flatten(data["statistics"], "statistics"), {}, _label_terms(tool)))
        for row in data.get("stock_of_recorded_parts") or []:  # beside an empty low-stock list: records, never counted
            if isinstance(row, Mapping):
                records.append((dict(row), {}, []))
        # F1: top-level values that only repeat an argument (within_days, query...) are not evidence
        summary = {k: v for k, v in data.items() if k not in SKIP_TOP_LEVEL and k not in params and _scalar(v)}
        if summary:
            records.append((summary, {}, _label_terms(tool)))

        scope = result.scope or {}
        scope_hospitals = scope.get("hospital_ids") if isinstance(scope.get("hospital_ids"), list) else []
        for n, (record, units, terms) in enumerate(records, 1):
            fields = flatten(record) if any(not _scalar(v) for v in record.values()) else dict(record)
            fields = {p: v for p, v in fields.items() if not _is_echo(p)}  # F1: never an argument echo
            for path in fields:
                unit = unit_from_field(path) or units.get(path)  # the field's own name wins over the metric's unit
                if unit:
                    units[path] = unit
            record_type, record_id = _record_identity(record)
            hospital = record.get("hospital_id") if isinstance(record.get("hospital_id"), str) else None
            if hospital is None and len(scope_hospitals) == 1:
                hospital = scope_hospitals[0]
            org = record.get("organization_id") if isinstance(record.get("organization_id"), str) else None
            out.items.append(EvidenceItem(
                evidence_id=f"R{index}.{n}", kind=EvidenceKind.RECORD, record_type=record_type, record_id=record_id,
                entity_keys=_entity_keys(fields), fields=fields, units=units, label_terms=terms,
                hospital_id=hospital, organization_id=org or scope.get("organization_id"), from_list=n - 1 in listed,
                unit_noun=unit_noun.get(n - 1), **base,
            ))

    def _documents(self, out: EvidenceSet, index: int, tool: str, data: Mapping[str, Any], args: Dict[str, Any],
                   base: Dict[str, Any]) -> None:
        items = data.get("items") or []
        if not isinstance(items, list):
            out.warnings.append(f"result {index} ({tool}): items is not a list; skipped")
            return
        for i, item in enumerate(items, 1):
            if not isinstance(item, Mapping):
                out.warnings.append(f"result {index} ({tool}): document item {i} is not an object; skipped")
                continue
            doc_id = item.get("document_id")
            if not isinstance(doc_id, str) or not doc_id.strip():
                out.warnings.append(f"result {index} ({tool}): document item {i} has no document_id; it cannot be cited")
                continue
            page = item.get("page")
            if page is not None and (isinstance(page, bool) or not isinstance(page, int) or page < 1):
                out.warnings.append(f"result {index} ({tool}): document {doc_id} has an invalid page; page ignored")
                page = None
            text = item.get("text")
            listing = tool == "list_documents" or not isinstance(text, str)
            if not listing and not text.strip():
                out.warnings.append(f"result {index} ({tool}): document {doc_id} passage is empty; skipped")
                continue
            out.items.append(EvidenceItem(
                evidence_id=f"D{index}.{i}", kind=EvidenceKind.DOCUMENT, document_id=doc_id,
                document_title=clean_text(item.get("document_name")), page=page,  # D3: cleaned once, here
                chunk_id=item.get("chunk_id") if isinstance(item.get("chunk_id"), str) else None,
                text=None if listing else text, excerpt=None if listing else text[:MAX_EXCERPT],
                listing_only=listing, entity_keys=[doc_id.lower()],
                retrieval={k: item.get(k) for k in ("score", "device_category", "manufacturer", "model", "source")
                           if item.get(k) is not None} | ({"query": args["query"]} if "query" in args else {}),
                **base,
            ))

    @staticmethod
    def _knowledge(out: EvidenceSet, index: int, data: Mapping[str, Any], base: Dict[str, Any]) -> None:
        entries = [data["item"]] if isinstance(data.get("item"), Mapping) else []
        entries += [i for i in data.get("items") or [] if isinstance(i, Mapping)] if isinstance(data.get("items"), list) else []
        for n, entry in enumerate(entries, 1):
            fields = flatten(entry)
            text = " ".join(" ".join(map(str, v)) if isinstance(v, list) else str(v) for v in fields.values() if v)
            out.items.append(EvidenceItem(evidence_id=f"K{index}.{n}", kind=EvidenceKind.GENERAL_KNOWLEDGE,
                                          fields=fields, text=text, **base))


def ref_for(item: EvidenceItem, path: Optional[str] = None, note: Optional[str] = None) -> EvidenceReference:
    return EvidenceReference(
        evidence_id=item.evidence_id, kind=item.kind, tool_name=item.tool_name, record_type=item.record_type,
        record_id=item.record_id, field=path, value=item.fields.get(path) if path else None,
        unit=item.units.get(path) if path else None, document_id=item.document_id,
        document_title=item.document_title, page=item.page, chunk_id=item.chunk_id, hospital_id=item.hospital_id,
        organization_id=item.organization_id, execution_status=item.execution_status, note=note,
        retrieval_score=_number_or_none(item.retrieval.get("score")),
        retrieval_query=item.retrieval.get("query") if isinstance(item.retrieval.get("query"), str) else None,
        scope_level=(item.scope or {}).get("level") if isinstance(item.scope, Mapping) else None,
    )


def _number_or_none(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


NOUN_WORDS = {"devices": "device", "device": "device", "tickets": "ticket", "ticket": "ticket", "parts": "part",
              "part": "part", "units": "unit", "unit": "unit", "records": "record", "record": "record"}


def _unit_noun(unit: Any, metric_name: Any) -> Optional[str]:
    """What an analytics metric counts: its unit word ("devices"), else the noun after ':' in its name
    ("period_comparison:tickets")."""
    for word in (unit, str(metric_name or "").split(":")[-1]):
        if isinstance(word, str) and word.lower() in NOUN_WORDS:
            return NOUN_WORDS[word.lower()]
    return None


def find_conflicts(items: Sequence[EvidenceItem]) -> List[EvidenceConflict]:
    """The same record (type + id + hospital) returned with different values for the same field by different calls."""
    groups: Dict[Tuple[str, str, str], List[EvidenceItem]] = {}
    for e in items:
        if e.kind == EvidenceKind.RECORD and e.record_type and e.record_id:
            groups.setdefault((e.record_type, e.record_id.lower(), e.hospital_id or ""), []).append(e)
    conflicts: List[EvidenceConflict] = []
    for (record_type, record_id, _), records in groups.items():
        if len({r.result_index for r in records}) < 2:
            continue
        shared = set.intersection(*(set(k for k in r.fields if "[" not in k and "." not in k) for r in records))
        for path in sorted(shared - NOT_COMPARED):
            values = {}
            for r in records:
                v = r.fields.get(path)
                if v is not None and _scalar(v):
                    values.setdefault(str(v)[:10] if _is_dateish(v) else str(v).lower(), r)
            if len(values) > 1:
                conflicts.append(EvidenceConflict(
                    subject=f"{path.replace('_', ' ')} of {record_type.replace('_', ' ')} {record_id}", field=path,
                    values=[ref_for(r, path) for r in values.values()],
                ))
    return conflicts


def _is_dateish(value: Any) -> bool:
    return isinstance(value, (date, datetime)) or (isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value) is not None)


def conflicts_from_issues(issues: Iterable[Any], items: Sequence[EvidenceItem]) -> List[EvidenceConflict]:
    """DATA_CONFLICT issues from the AI-8.1 consistency checks, as EvidenceConflicts (already reported to the user)."""
    out: List[EvidenceConflict] = []
    for issue in issues:
        if getattr(issue, "code", None) != ToolErrorCode.DATA_CONFLICT:
            continue
        details = getattr(issue, "details", {}) or {}
        refs = []
        for v in details.get("values", []):
            if isinstance(v, Mapping):
                refs.append(EvidenceReference(evidence_id="check", kind=EvidenceKind.RECORD, field=details.get("field"),
                                              value=v.get("value"), note=str(v.get("source", ""))[:80]))
        if refs:
            out.append(EvidenceConflict(subject=str(getattr(issue, "message", ""))[:200], field=details.get("field"),
                                        values=refs, covered_by_data_checks=True))
    return out
