"""Human review workflow for draft datasets (Stage 8.2): versioned derivation, packet export and verified import.

Nothing here approves anything by itself. Every decision comes from a filled review packet; the importer only checks
it and records it. A dataset is never edited in place: every step produces a NEW dataset version (new bytes, new
SHA-256, a `lineage` entry naming the parent) written write-once through `artifacts.py`, outside `ai/`.

Packet kinds
  validation  query_validation.csv   AI-drafted queries: verify, edit if needed, accept responsibility (or reject)
              gold_page_decisions.csv one decision per gold candidate page
              negative_decisions.csv  ambiguous: adjudicate clean_negative|exclude; others: confirm|reclassify
  approval    query_approval.csv     independent approvals of the CURRENT text of every non-draft query
                                     (EN: 1 slot; AR / MIX: 2 native-Arabic slots)

Tamper evidence: `export_manifest.json` is self-hashed and binds the parent dataset SHA-256; every row carries a row id
whose digest covers the packet id and every fixed (non-editable) cell. Spreadsheet re-saving is tolerated (cells are
compared, not bytes); any change to a fixed cell, an unknown or duplicate row id, a changed header, a manifest edit or
a packet for another dataset version is refused, and the whole import fails - nothing partial is ever written.
"""
import csv
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pydantic import ValidationError

from ai.evaluation.xling.artifacts import create_new_dir, write_new_bytes
from ai.evaluation.xling.constants import MIN_EN_APPROVERS, MIN_NATIVE_ARABIC_APPROVERS
from ai.evaluation.xling.dataset import LoadedDataset, corpus_reference_errors
from ai.evaluation.xling.determinism import canonical_sha256, content_sha256
from ai.evaluation.xling.rules import (
    dataset_coordinators, role_conflict_categories, role_conflicts, topic_roles, trivial_rationale,
)
from ai.evaluation.xling.schemas import Dataset, Topic

PACKET_SCHEMA = "imedora.xling.review_packet/1"
IMPORT_SCHEMA = "imedora.xling.review_import/1"
PSEUDONYM_RE = re.compile(r"^[A-Z][A-Z0-9]{0,7}-[0-9]{2,4}$")      # e.g. REV-07; never a name or e-mail
RESPONSIBILITY_STATEMENT = "I accept responsibility for this final query"

# Stage 8.3 privacy screen for reviewer free text. Values are never echoed in errors.
_DIRECT_IDENTIFIERS = (
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                                         # e-mail address
    re.compile(r"(?:\+|\b00)\d[\d\s().-]{7,}\d|\b\d{3,4}[\s.-]\d{3,4}[\s.-]\d{3,4}\b"),  # phone number
    re.compile(r"\b(?:Dr|Eng|Prof|Mr|Mrs|Ms|Miss)\.?\s+[A-Z][a-z]+"),                    # title + name
    re.compile(r"(?:الدكتورة?|المهندسة?|الأستاذة?|د\.|م\.)\s*[\u0621-\u064A]{2,}"),        # Arabic title + name
)
FREE_TEXT_COLUMNS = ("biomedical_role", "rationale", "note", "final_query_text", "final_code_switched_terms",
                     "evidence_checked (document_id pN; ...)", "flags_acknowledged (flag ids; ...)")


def contains_direct_identifier(text: str) -> bool:
    return any(p.search(text or "") for p in _DIRECT_IDENTIFIERS)


def _screen(row: Dict[str, str], rid: str, problems: List[str]) -> bool:
    """False (and a problem without the value) when a free-text cell looks like it holds a direct identifier."""
    bad = [c.split(" (")[0] for c in FREE_TEXT_COLUMNS if c in row and contains_direct_identifier(row[c])]
    for column in bad:
        problems.append(f"{rid}: {column} appears to contain a direct identifier (e-mail, phone number or title + "
                        "name); remove it - value withheld")
    return not bad
VARIANTS = ("EN", "AR", "MIX")


class ReviewWorkflowError(ValueError):
    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__(f"{len(self.problems)} problem(s): " + "; ".join(self.problems[:20]))


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dataset_bytes(obj: Dict[str, Any]) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validated(obj: Dict[str, Any]) -> Dataset:
    try:
        return Dataset.model_validate(obj)
    except ValidationError as exc:
        raise ReviewWorkflowError([f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]) from None


# ---------------------------------------------------------------------------------------------------------------
# Lineage: what may change between a parent version and its child
# ---------------------------------------------------------------------------------------------------------------
_FROZEN_TOPIC_FIELDS = ("split", "category", "information_need", "gold_candidates", "required_concepts",
                        "required_entities", "derived_queries", "diagnostic_labels")


def _prefix(old: Sequence[Any], new: Sequence[Any]) -> bool:
    return list(new[:len(old)]) == list(old)


def provenance_violations(parent: LoadedDataset, child: Dataset) -> List[str]:
    """Every way `child` fails to be a legitimate next version of `parent` (append-only history, preserved drafts)."""
    p, c = parent.dataset.model_dump(mode="json"), child.model_dump(mode="json")
    out: List[str] = []
    for key in ("schema_version", "synthetic", "corpus_sha256", "contains_patient_information"):
        if p[key] != c[key]:
            out.append(f"dataset {key} changed")
    if not _prefix(p["lineage"], c["lineage"]) or len(c["lineage"]) != len(p["lineage"]) + 1:
        out.append("lineage must extend the parent's lineage by exactly one entry")
    elif c["lineage"][-1]["parent_sha256"] != parent.sha256 or \
            c["lineage"][-1]["parent_dataset_id"] != p["dataset_id"]:
        out.append("the new lineage entry does not name the parent version")
    elif c["dataset_id"] != p["dataset_id"] and c["lineage"][-1]["change"] != "structured_review_flags":
        out.append("dataset_id may only change in a structured_review_flags derivation")
    if [t["topic_id"] for t in p["topics"]] != [t["topic_id"] for t in c["topics"]]:
        return out + ["topics were added, removed or reordered"]
    for pt, ct in zip(p["topics"], c["topics"]):
        tid = pt["topic_id"]
        for key in _FROZEN_TOPIC_FIELDS:
            if pt[key] != ct[key]:
                out.append(f"{tid}: {key} changed")
        if (pt["negative"]["negative_class"], pt["negative"]["expected"]) != \
                (ct["negative"]["negative_class"], ct["negative"]["expected"]):
            out.append(f"{tid}: negative classification changed (a negative never silently becomes answerable)")
        if pt["negative"]["adjudication"] is not None and pt["negative"]["adjudication"] != ct["negative"]["adjudication"]:
            out.append(f"{tid}: an existing negative adjudication was changed")
        if pt["review_flags"] and pt["review_flags"] != ct["review_flags"]:
            out.append(f"{tid}: review flags changed")
        if not _prefix(pt["gold_page_approvals"], ct["gold_page_approvals"]):
            out.append(f"{tid}: gold page decisions are append-only")
        for key in VARIANTS + ("status_history",):
            if not _prefix(pt["review"][key], ct["review"][key]):
                out.append(f"{tid}: review.{key} is append-only")
        if not set(pt["review"]["gold_reviewer_ids"]) <= set(ct["review"]["gold_reviewer_ids"]):
            out.append(f"{tid}: gold reviewers were removed")
        for v in VARIANTS:
            pq, cq = pt["queries"][v], ct["queries"][v]
            if pq["query_id"] != cq["query_id"]:
                out.append(f"{tid}-{v}: query id changed (variants stay linked to their topic)")
            if pq["origin"] != "ai_draft" or cq["origin"] == "ai_draft":
                if pq != cq:
                    out.append(f"{tid}-{v}: a {pq['origin']} query is immutable")
                continue
            if cq["origin"] != "ai_assisted_human_validated":
                out.append(f"{tid}-{v}: an AI draft may only become ai_assisted_human_validated, not {cq['origin']}")
                continue
            d = cq["ai_draft"]
            if (d["text"], d["author_id"], d["dialect"], d["code_switched_terms"]) != \
                    (pq["text"], pq["author_id"], pq["dialect"], pq["code_switched_terms"]):
                out.append(f"{tid}-{v}: the original AI draft was not preserved verbatim")
            if (d["source_dataset_id"], d["source_dataset_sha256"]) != (p["dataset_id"], parent.sha256):
                out.append(f"{tid}-{v}: the AI draft does not name the dataset version it was validated from")
    return out


def _child(parent: LoadedDataset, obj: Dict[str, Any]) -> Tuple[Dataset, bytes]:
    child = _validated(obj)
    problems = provenance_violations(parent, child)
    if problems:
        raise ReviewWorkflowError(problems)
    return child, dataset_bytes(obj)


def derive_with_review_flags(parent: LoadedDataset, flags: Dict[str, Sequence[Tuple[str, str]]], dataset_id: str,
                             description: str, at: datetime) -> bytes:
    """New version carrying structured topic review flags; everything else unchanged."""
    obj = parent.dataset.model_dump(mode="json")
    known = {t["topic_id"] for t in obj["topics"]}
    if set(flags) - known:
        raise ReviewWorkflowError([f"unknown topic {t}" for t in sorted(set(flags) - known)])
    for t in obj["topics"]:
        if t["topic_id"] in flags:
            if t["review_flags"]:
                raise ReviewWorkflowError([f"{t['topic_id']} already has review flags"])
            t["review_flags"] = [{"flag_id": fid, "message": msg} for fid, msg in flags[t["topic_id"]]]
    obj.update(dataset_id=dataset_id, description=description, created_at=_iso(at))
    obj["lineage"] = obj["lineage"] + [{"parent_dataset_id": parent.dataset.dataset_id, "parent_sha256": parent.sha256,
                                        "change": "structured_review_flags", "import_id": None,
                                        "packet_manifest_sha256": None, "at": _iso(at)}]
    return _child(parent, obj)[1]


def apply_status_change(parent: LoadedDataset, topic_id: str, status: str, by: str, at: datetime) -> bytes:
    """Coordinator step. `approved` is refused by the schema unless every approval rule is met. Stage 8.4.3: like an
    import, it fails closed on a parent whose stored history already breaks reviewer independence."""
    integrity = parent_integrity_problems(parent, "status change")
    if integrity:                                       # checked first: nothing is computed or written
        raise ReviewWorkflowError(integrity)
    if not PSEUDONYM_RE.match(by):
        raise ReviewWorkflowError([f"{by!r} is not a pseudonymous alias"])
    obj = parent.dataset.model_dump(mode="json")
    topic = next((t for t in obj["topics"] if t["topic_id"] == topic_id), None)
    if topic is None:
        raise ReviewWorkflowError([f"unknown topic {topic_id}"])
    reviewing = sorted(t.topic_id for t in parent.dataset.topics if by in topic_roles(t)[0])
    if reviewing:                                       # Stage 8.4.1: the coordinator never reviews in the pilot
        raise ReviewWorkflowError([f"{by} is a validator, approver or gold reviewer of {', '.join(reviewing)}; the "
                                   "coordinator must not review (coordinator independence)"])
    topic["status"] = status
    topic["review"]["status_history"].append({"status": status, "by": by, "at": _iso(at)})
    obj["lineage"] = obj["lineage"] + [{"parent_dataset_id": obj["dataset_id"], "parent_sha256": parent.sha256,
                                        "change": "status_change", "import_id": None, "packet_manifest_sha256": None,
                                        "at": _iso(at)}]
    return _child(parent, obj)[1]


# ---------------------------------------------------------------------------------------------------------------
# Packet export
# ---------------------------------------------------------------------------------------------------------------
VALIDATION_FIXED = ["row_id", "topic_id", "query_id", "variant", "information_need_en", "information_need_ar",
                    "ai_draft_text", "ai_draft_dialect", "ai_draft_code_switched_terms", "gold_candidate_pages",
                    "evidence_chunk_ids", "review_flags"]
VALIDATION_EDITABLE = ["final_query_text", "final_dialect", "final_code_switched_terms", "validator_alias",
                       "native_arabic (yes|no)", "biomedical_role", "information_need_verified (yes|no)",
                       "answerability_verified (yes|no)", "technical_correctness_verified (yes|no)",
                       "language_dialect_verified (yes|no)", "evidence_checked (document_id pN; ...)",
                       "flags_acknowledged (flag ids; ...)", "responsibility_statement", "decision (validate|reject)",
                       "rationale", "validated_at (ISO 8601 UTC)"]
PREFILLED = {"final_query_text", "final_dialect", "final_code_switched_terms"}
GOLD_FIXED = ["row_id", "topic_id", "information_need_en", "document_id", "page", "evidence_chunk_ids",
              "why_possibly_relevant (AI proposal)"]
GOLD_EDITABLE = ["reviewer_alias", "decision (approved|rejected)", "note", "decided_at (ISO 8601 UTC)"]
NEG_FIXED = ["row_id", "topic_id", "negative_class", "allowed_decisions", "information_need_en", "en_query",
             "pages_to_check"]
NEG_EDITABLE = ["reviewer_alias", "decision", "rationale", "decided_at (ISO 8601 UTC)"]
APPROVAL_FIXED = ["row_id", "topic_id", "query_id", "variant", "slot", "information_need_en", "information_need_ar",
                  "en_query", "query_text", "query_text_sha256", "origin", "author_alias", "ai_draft_text", "dialect",
                  "code_switched_terms"]
APPROVAL_EDITABLE = ["reviewer_alias", "native_arabic (yes|no)", "biomedical_role", "decision (approve|revise|reject)",
                     "equivalent_to_en (yes|no)", "natural (yes|no)", "note", "reviewed_at (ISO 8601 UTC)"]
FILES = {"validation": {"query_validation.csv": (VALIDATION_FIXED, VALIDATION_EDITABLE),
                        "gold_page_decisions.csv": (GOLD_FIXED, GOLD_EDITABLE),
                        "negative_decisions.csv": (NEG_FIXED, NEG_EDITABLE)},
         "approval": {"query_approval.csv": (APPROVAL_FIXED, APPROVAL_EDITABLE)}}


def _row_digest(packet_id: str, fixed: Sequence[str]) -> str:
    return canonical_sha256([packet_id] + [str(v) for v in fixed])


def _csv_text(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return "﻿" + buf.getvalue()


def _provenance_topics(loaded: LoadedDataset, provenance: Dict[str, Any]) -> Dict[str, Any]:
    allowed = {loaded.dataset.dataset_id} | {e.parent_dataset_id for e in loaded.dataset.lineage}
    if provenance.get("dataset_id") not in allowed:
        raise ReviewWorkflowError(["provenance belongs to a different dataset"])
    return provenance["topics"]


def export_packet(loaded: LoadedDataset, provenance: Dict[str, Any], kind: str, packet_id: str,
                  exported_at: datetime) -> Dict[str, str]:
    if kind not in FILES:
        raise ReviewWorkflowError([f"unknown packet kind {kind!r}"])
    prov = _provenance_topics(loaded, provenance)
    topics = loaded.dataset.topics
    tables: Dict[str, List[List[Any]]] = {name: [] for name in FILES[kind]}
    if kind == "validation":
        for t in topics:
            gold = [(d.document_id, p.page) for d in t.gold_candidates.documents for p in d.pages]
            chunk_ids = [c for g in prov.get(t.topic_id, {}).get("gold_candidates", []) for c in g["chunk_ids"]]
            flags = " | ".join(f"{f.flag_id}: {f.message}" for f in t.review_flags)
            for v in VARIANTS:
                q = getattr(t.queries, v)
                if q.origin.value != "ai_draft":
                    continue
                terms = "; ".join(q.code_switched_terms)
                fixed = [f"VAL-{q.query_id}", t.topic_id, q.query_id, v, t.information_need.en, t.information_need.ar,
                         q.text, q.dialect.value if q.dialect else "", terms,
                         "; ".join(f"{d} p{p}" for d, p in gold), " ".join(chunk_ids), flags]
                tables["query_validation.csv"].append(
                    fixed + [q.text, q.dialect.value if q.dialect else "", terms] + [""] * 13)
            for d in t.gold_candidates.documents:
                for p in d.pages:
                    g = next((x for x in prov.get(t.topic_id, {}).get("gold_candidates", [])
                              if (x["document_id"], x["page"]) == (d.document_id, p.page)), {})
                    tables["gold_page_decisions.csv"].append(
                        [f"GOLD-{t.topic_id}-{d.document_id}-p{p.page}", t.topic_id, t.information_need.en,
                         d.document_id, p.page, " ".join(g.get("chunk_ids", [])),
                         g.get("why_possibly_relevant", p.note)] + [""] * len(GOLD_EDITABLE))
            if t.negative.negative_class.value != "none" and t.negative.adjudication is None:
                pages = prov.get(t.topic_id, {}).get("pages_to_check_for_an_answer", [])
                ambiguous = t.negative.negative_class.value == "ambiguous"
                tables["negative_decisions.csv"].append(
                    [f"NEG-{t.topic_id}", t.topic_id, t.negative.negative_class.value,
                     "clean_negative|exclude (adjudication)" if ambiguous else "confirm|reclassify",
                     t.information_need.en, t.queries.EN.text,
                     "; ".join(f"{p['document_id']} p{p['page']}" for p in pages)] + [""] * len(NEG_EDITABLE))
    else:
        for t in topics:
            for v in VARIANTS:
                q = getattr(t.queries, v)
                if q.origin.value == "ai_draft":
                    continue                      # validate first: an approval must bind the final text
                slots = MIN_EN_APPROVERS if v == "EN" else MIN_NATIVE_ARABIC_APPROVERS
                for slot in range(1, slots + 1):
                    tables["query_approval.csv"].append(
                        [f"APR-{q.query_id}-R{slot}", t.topic_id, q.query_id, v, f"R{slot}", t.information_need.en,
                         t.information_need.ar, t.queries.EN.text, q.text, text_sha256(q.text), q.origin.value,
                         q.author_id, q.ai_draft.text if q.ai_draft else "", q.dialect.value if q.dialect else "",
                         "; ".join(q.code_switched_terms)] + [""] * len(APPROVAL_EDITABLE))
    files: Dict[str, str] = {}
    manifest_files = {}
    for name, (fixed_cols, editable_cols) in FILES[kind].items():
        rows = tables[name]
        manifest_files[name] = {"columns": fixed_cols + editable_cols, "fixed_columns": fixed_cols,
                                "rows": {r[0]: _row_digest(packet_id, r[:len(fixed_cols)]) for r in rows}}
        files[name] = _csv_text(fixed_cols + editable_cols, rows)
    manifest = {"schema_version": PACKET_SCHEMA, "packet_id": packet_id, "kind": kind,
                "dataset_id": loaded.dataset.dataset_id, "dataset_sha256": loaded.sha256,
                "exported_at": _iso(exported_at), "files": manifest_files, "manifest_sha256": "0" * 64}
    manifest["manifest_sha256"] = content_sha256(manifest, "manifest_sha256")
    files["export_manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    files["README.md"] = _packet_readme(kind, packet_id, loaded, {n: len(r) for n, r in tables.items()})
    return files


def _packet_readme(kind: str, packet_id: str, loaded: LoadedDataset, counts: Dict[str, int]) -> str:
    lines = [f"# Review packet {packet_id} ({kind})", "",
             f"Dataset `{loaded.dataset.dataset_id}` SHA-256 `{loaded.sha256}`. Instructions: "
             "`ai/evaluation/xling/review/REVIEWER_INSTRUCTIONS.md`.", "",
             "Edit ONLY the editable columns (the right-hand ones). Never change a fixed column, a row id or the header,",
             "and never edit `export_manifest.json`: the import refuses tampered packets. Leave `decision` blank for a",
             "row you do not decide. Use your pseudonymous alias only (for example REV-07).", ""]
    lines += [f"- `{name}`: {n} row(s)" for name, n in sorted(counts.items())]
    if kind == "validation":
        lines += ["", f"To validate an AI draft you must type exactly: \"{RESPONSIBILITY_STATEMENT}\"."]
    return "\n".join(lines) + "\n"


def write_packet(files: Dict[str, str], out_dir: Path) -> Path:
    """Write-once. `export_manifest.json` is written LAST: an interrupted export leaves a folder without a manifest,
    which the import refuses; re-export into a new folder (the partial one is left untouched)."""
    target = create_new_dir(Path(out_dir))
    for name, content in sorted(files.items(), key=lambda kv: (kv[0] == "export_manifest.json", kv[0])):
        write_new_bytes(target / name, content.encode("utf-8"))
    return target


# ---------------------------------------------------------------------------------------------------------------
# Packet import
# ---------------------------------------------------------------------------------------------------------------
@dataclass
class ImportResult:
    dataset_bytes: bytes
    child_sha256: str
    record: Dict[str, Any]
    filled_files: Dict[str, bytes] = field(default_factory=dict)


def _yes_no(value: str, column: str, row: str, problems: List[str]) -> Optional[bool]:
    v = value.strip().lower()
    if v in ("yes", "y", "true"):
        return True
    if v in ("no", "n", "false"):
        return False
    problems.append(f"{row}: {column} must be yes or no")
    return None


def _timestamp(value: str, column: str, row: str, lower: datetime, upper: datetime,
               problems: List[str]) -> Optional[datetime]:
    try:
        ts = datetime.fromisoformat(value.strip())
    except ValueError:
        problems.append(f"{row}: {column} is not an ISO 8601 timestamp")
        return None
    if ts.tzinfo is None:
        problems.append(f"{row}: {column} needs a UTC offset")
        return None
    if not lower <= ts <= upper:
        problems.append(f"{row}: {column} is outside the packet window (between export and import)")
        return None
    return ts


def _alias(value: str, row: str, problems: List[str]) -> Optional[str]:
    v = value.strip()
    if not PSEUDONYM_RE.match(v):
        problems.append(f"{row}: reviewer alias is not a pseudonym of the form REV-07 (value withheld for privacy)")
        return None
    return v


def _read_table(raw: bytes, name: str, spec: Dict[str, Any], packet_id: str,
                problems: List[str]) -> List[Dict[str, str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        problems.append(f"{name}: not UTF-8 text (an ANSI / Windows-1256 save); save it again as 'CSV UTF-8'")
        return []
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows or rows[0] != spec["columns"]:
        if rows and len(rows[0]) == 1 and next(csv.reader(io.StringIO(text), delimiter=";"), []) == spec["columns"]:
            problems.append(f"{name}: saved with ';' as the separator; save it again as 'CSV UTF-8 (comma delimited)'")
        else:
            problems.append(f"{name}: header changed (tampered packet)")
        return []
    seen, out = set(), []
    n_fixed = len(spec["fixed_columns"])
    for cells in rows[1:]:
        if not any(c.strip() for c in cells):
            continue
        if len(cells) != len(spec["columns"]):
            problems.append(f"{name}: a row has {len(cells)} cells, expected {len(spec['columns'])}")
            continue
        row_id = cells[0]
        if row_id in seen:
            problems.append(f"{name}: duplicate row {row_id}")
            continue
        seen.add(row_id)
        expected = spec["rows"].get(row_id)
        if expected is None:
            problems.append(f"{name}: unknown row {row_id} (tampered packet)")
            continue
        if _row_digest(packet_id, cells[:n_fixed]) != expected:
            problems.append(f"{name}: fixed cells of {row_id} were changed (tampered packet)")
            continue
        out.append(dict(zip(spec["columns"], cells)))
    return out


def _undecided(row: Dict[str, str], editable: Sequence[str], decision_col: str, name: str,
               problems: List[str]) -> bool:
    if row[decision_col].strip():
        return False
    filled = [c for c in editable if c not in PREFILLED and c != decision_col and row[c].strip()]
    if filled:
        problems.append(f"{name}: {row['row_id']} has entries but no decision (incomplete)")
    return True


def parent_integrity_problems(parent: LoadedDataset, action: str = "import") -> List[str]:
    """Stage 8.4.2 / 8.4.3 fail-closed check: the parent's WHOLE stored review history, under the same rules as gate G2
    (rules.role_conflicts, including unverifiable or inconsistent history). Any existing problem - possible only
    through an edit outside the workflow - refuses every import and every status change; read-only inspection
    (status, readiness, validation) stays available. The message names topics and categories, never an alias."""
    coordinators = dataset_coordinators(parent.dataset.topics)
    found = [f"{t.topic_id}: {c}" for t in parent.dataset.topics for c in role_conflict_categories(t, coordinators)]
    if not found:
        return []
    where = "before the packet is read " if action == "import" else ""
    return [f"the parent dataset version already breaks reviewer independence ({'; '.join(found)}); the {action} is "
            f"refused {where}and nothing was written - the dataset owner must correct the history outside the review "
            "workflow"]


def import_packet(parent: LoadedDataset, corpus, packet_dir: Path, import_id: str,
                  imported_at: datetime) -> ImportResult:
    integrity = parent_integrity_problems(parent)
    if integrity:                                       # fail closed: nothing is read, consumed or written
        raise ReviewWorkflowError(integrity)
    packet_dir = Path(packet_dir)
    problems: List[str] = []
    try:
        manifest_raw = (packet_dir / "export_manifest.json").read_bytes()
        manifest = json.loads(manifest_raw.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ReviewWorkflowError([f"cannot read export_manifest.json: {exc}"]) from None
    if manifest.get("schema_version") != PACKET_SCHEMA or \
            content_sha256(manifest, "manifest_sha256") != manifest.get("manifest_sha256"):
        raise ReviewWorkflowError(["export_manifest.json was modified (manifest hash mismatch)"])
    if (manifest["dataset_id"], manifest["dataset_sha256"]) != (parent.dataset.dataset_id, parent.sha256):
        raise ReviewWorkflowError(["packet was exported from a different dataset version (stale or mismatched)"])
    kind, packet_id = manifest["kind"], manifest["packet_id"]
    if kind not in FILES or set(manifest["files"]) != set(FILES[kind]):
        raise ReviewWorkflowError(["packet kind / file list does not match the packet schema"])
    for name, (fixed_cols, editable_cols) in FILES[kind].items():
        if manifest["files"][name]["columns"] != fixed_cols + editable_cols:
            raise ReviewWorkflowError([f"{name}: manifest columns differ from the packet schema"])
    exported_at = datetime.fromisoformat(manifest["exported_at"])
    if imported_at < exported_at:
        raise ReviewWorkflowError(["import time precedes the export time"])

    filled: Dict[str, bytes] = {}
    tables: Dict[str, List[Dict[str, str]]] = {}
    for name in FILES[kind]:
        try:
            filled[name] = (packet_dir / name).read_bytes()
        except OSError:
            problems.append(f"{name}: missing from the returned packet")
            continue
        tables[name] = _read_table(filled[name], name, manifest["files"][name], packet_id, problems)
    if problems:
        raise ReviewWorkflowError(problems)

    obj = parent.dataset.model_dump(mode="json")
    topics = {t["topic_id"]: t for t in obj["topics"]}
    applied: List[str] = []
    deferred: List[str] = []
    window = (exported_at, imported_at)

    declared = _declared_native(obj["topics"])
    for name, rows in tables.items():
        for row in rows:
            _screen(row, row["row_id"], problems)
    if problems:
        raise ReviewWorkflowError(problems)
    if kind == "validation":
        _apply_validations(tables["query_validation.csv"], topics, parent, packet_id, window, applied, problems,
                           declared)
        _apply_gold(tables["gold_page_decisions.csv"], topics, window, applied, problems)
        _apply_negatives(tables["negative_decisions.csv"], topics, window, applied, deferred, problems)
    else:
        _apply_approvals(tables["query_approval.csv"], topics, window, applied, problems, declared)
    if not problems:
        problems.extend(_new_independence_conflicts(parent, topics))
    if problems:
        raise ReviewWorkflowError(problems)
    if not applied and not deferred:
        raise ReviewWorkflowError(["the packet contains no decisions; nothing to import"])

    manifest_sha = manifest["manifest_sha256"]
    obj["lineage"] = obj["lineage"] + [{"parent_dataset_id": parent.dataset.dataset_id, "parent_sha256": parent.sha256,
                                        "change": "review_import", "import_id": import_id,
                                        "packet_manifest_sha256": manifest_sha, "at": _iso(imported_at)}]
    child, data = _child(parent, obj)
    errors = corpus_reference_errors(child, corpus)
    if errors:
        raise ReviewWorkflowError(errors)
    record = {"schema_version": IMPORT_SCHEMA, "import_id": import_id, "packet_id": packet_id, "kind": kind,
              "packet_manifest_sha256": manifest_sha, "parent_dataset_id": parent.dataset.dataset_id,
              "parent_sha256": parent.sha256, "child_sha256": hashlib.sha256(data).hexdigest(),
              "imported_at": _iso(imported_at),
              "filled_files": {n: hashlib.sha256(b).hexdigest() for n, b in sorted(filled.items())},
              "applied": applied, "deferred": deferred, "record_sha256": "0" * 64}
    record["record_sha256"] = content_sha256(record, "record_sha256")
    extra = {}
    if (packet_dir / "MERGE_RECORD.json").is_file():
        extra["MERGE_RECORD.json"] = (packet_dir / "MERGE_RECORD.json").read_bytes()
        record["merge_record_sha256"] = hashlib.sha256(extra["MERGE_RECORD.json"]).hexdigest()
        record["record_sha256"] = content_sha256(record, "record_sha256")
    return ImportResult(dataset_bytes=data, child_sha256=record["child_sha256"], record=record,
                        filled_files={**filled, **extra, "export_manifest.json": manifest_raw})


def _new_independence_conflicts(parent: LoadedDataset, topics: Dict[str, Dict[str, Any]]) -> List[str]:
    """Stage 8.4.1: the SAME rule as gate G2 (rules.role_conflicts), applied to the would-be child. Roles come from the
    packet assignment (validation rows -> validator, approval rows -> approver, gold / negative rows -> gold
    reviewer) whatever the decision; coordinators are everyone who changed a topic's status. Only conflicts that the
    parent does not already have are reported, so a packet is refused exactly when it would create one."""
    coordinators = dataset_coordinators(parent.dataset.topics)
    before = {t.topic_id: set(role_conflicts(t, coordinators)) for t in parent.dataset.topics}
    out = []
    for tid, raw in topics.items():
        try:
            topic = Topic.model_validate(raw)
        except ValidationError:
            continue                                    # reported with its location when the child is validated
        out += [f"{tid}: {c}" for c in role_conflicts(topic, coordinators) if c not in before.get(tid, set())]
    return out


def write_import(result: ImportResult, out_dir: Path) -> Path:
    """Write-once: <out_dir>/dataset.json, import_record.json and the returned packet files under packet/."""
    target = create_new_dir(Path(out_dir))
    write_new_bytes(target / "dataset.json", result.dataset_bytes)
    write_new_bytes(target / "import_record.json",
                    (json.dumps(result.record, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    packet = create_new_dir(target / "packet")
    for name, data in sorted(result.filled_files.items()):
        write_new_bytes(packet / name, data)
    return target


def _evidence(value: str, row: str, problems: List[str]) -> List[Dict[str, Any]]:
    refs = []
    for i, part in enumerate([p.strip() for p in value.split(";") if p.strip()], 1):
        m = re.fullmatch(r"(\S+)\s+p(\d+)", part)
        if not m:
            problems.append(f"{row}: evidence entry {i} must look like 'document_id pN'")
            continue
        refs.append({"document_id": m.group(1), "page": int(m.group(2))})
    if not refs:
        problems.append(f"{row}: evidence_checked is required (which pages did you check?)")
    return refs


def _declared_native(topics: Sequence[Dict[str, Any]]) -> Dict[str, bool]:
    """alias -> self-declared native_arabic, from every earlier validation and review record."""
    out: Dict[str, bool] = {}
    for t in topics:
        for v in VARIANTS:
            val = t["queries"][v].get("validation")
            if val:
                out.setdefault(val["validator_id"], val["native_arabic"])
            for r in t["review"][v]:
                out.setdefault(r["reviewer_id"], r["native_arabic"])
    return out


def _consistent(alias: str, native: bool, declared: Dict[str, bool], rid: str, problems: List[str]) -> bool:
    earlier = declared.setdefault(alias, native)
    if earlier != native:
        problems.append(f"{rid}: alias {alias} declares native_arabic differently from its earlier records (alias "
                        "conflict: one alias may be shared by two people - check the private roster)")
        return False
    return True


_INVISIBLE_CATEGORIES = ("Cc", "Cf")       # control characters; invisible format / direction marks (e.g. U+202E)


def _invisible_characters(text: str) -> List[str]:
    return sorted({f"U+{ord(c):04X}" for c in text if unicodedata.category(c) in _INVISIBLE_CATEGORIES})


def _apply_validations(rows, topics, parent, packet_id, window, applied, problems, declared) -> None:
    cols = VALIDATION_EDITABLE
    for row in rows:
        rid = row["row_id"]
        if _undecided(row, cols, "decision (validate|reject)", "query_validation.csv", problems):
            continue
        topic, variant = topics[row["topic_id"]], row["variant"]
        query = topic["queries"][variant]
        if query["origin"] != "ai_draft":
            problems.append(f"{rid}: {query['query_id']} is no longer an AI draft (already validated?)")
            continue
        decision = row["decision (validate|reject)"].strip().lower()
        alias = _alias(row["validator_alias"], rid, problems)
        native = _yes_no(row["native_arabic (yes|no)"], "native_arabic", rid, problems)
        at = _timestamp(row["validated_at (ISO 8601 UTC)"], "validated_at", rid, *window, problems)
        rationale = row["rationale"].strip()
        if alias is None or native is None or at is None or not _consistent(alias, native, declared, rid, problems):
            continue
        if decision == "reject":
            if trivial_rationale(rationale):
                problems.append(f"{rid}: a rejection needs a substantive rationale")
                continue
            topic["review"][variant].append({
                "reviewer_id": alias, "native_arabic": native, "biomedical_role": row["biomedical_role"].strip(),
                "decision": "reject", "equivalent_to_en": None, "natural": None, "at": _iso(at), "note": rationale,
                "reviewed_text_sha256": text_sha256(query["text"]), "role": "validator"})
            applied.append(f"{query['query_id']}: AI draft rejected by {alias}")
            continue
        if decision != "validate":
            problems.append(f"{rid}: decision must be validate or reject")
            continue
        if row["responsibility_statement"].strip().rstrip(".").lower() != RESPONSIBILITY_STATEMENT.lower():
            problems.append(f"{rid}: the responsibility statement must read exactly: {RESPONSIBILITY_STATEMENT}")
            continue
        checks = {}
        for key, col in (("information_need_verified", "information_need_verified (yes|no)"),
                         ("answerability_verified", "answerability_verified (yes|no)"),
                         ("technical_correctness_verified", "technical_correctness_verified (yes|no)"),
                         ("language_dialect_verified", "language_dialect_verified (yes|no)")):
            checks[key] = _yes_no(row[col], key, rid, problems)
        if None in checks.values():
            continue
        evidence = _evidence(row["evidence_checked (document_id pN; ...)"], rid, problems)
        final_text = row["final_query_text"].strip()
        dialect = row["final_dialect"].strip() or None
        terms = [t.strip() for t in row["final_code_switched_terms"].split(";") if t.strip()]
        flags = [f.strip() for f in row["flags_acknowledged (flag ids; ...)"].split(";") if f.strip()]
        hidden = _invisible_characters(final_text + "".join(terms))
        if hidden:                             # displayed text would differ from the evaluated text: never accepted
            problems.append(f"{rid}: final_query_text / final_code_switched_terms contain invisible control or "
                            f"direction characters ({', '.join(hidden)}); retype the text without them")
            continue
        if not evidence or not final_text:
            if not final_text:
                problems.append(f"{rid}: final_query_text is empty")
            continue
        topic["queries"][variant] = {
            "query_id": query["query_id"], "text": final_text, "origin": "ai_assisted_human_validated",
            "author_id": alias, "dialect": dialect, "code_switched_terms": terms,
            "ai_draft": {"text": query["text"], "author_id": query["author_id"], "dialect": query["dialect"],
                         "code_switched_terms": query["code_switched_terms"],
                         "source_dataset_id": parent.dataset.dataset_id, "source_dataset_sha256": parent.sha256},
            "validation": {"validator_id": alias, "native_arabic": native,
                           "biomedical_role": row["biomedical_role"].strip(), **checks,
                           "responsibility_accepted": True, "evidence_checked": evidence,
                           "flags_acknowledged": flags, "rationale": rationale, "at": _iso(at),
                           "packet_id": packet_id, "row_digest": canonical_sha256(row)},
        }
        edited = "edited" if final_text != query["text"] else "unchanged text"
        applied.append(f"{query['query_id']}: validated by {alias} ({edited})")
    # per-row schema problems are reported with their row ids
    for t in topics.values():
        try:
            Topic.model_validate(t)
        except ValidationError as exc:
            problems.extend(f"{t['topic_id']}: {e['msg']}" for e in exc.errors())


def _apply_gold(rows, topics, window, applied, problems) -> None:
    for row in rows:
        rid = row["row_id"]
        if _undecided(row, GOLD_EDITABLE, "decision (approved|rejected)", "gold_page_decisions.csv", problems):
            continue
        alias = _alias(row["reviewer_alias"], rid, problems)
        at = _timestamp(row["decided_at (ISO 8601 UTC)"], "decided_at", rid, *window, problems)
        decision = row["decision (approved|rejected)"].strip().lower()
        if decision not in ("approved", "rejected"):
            problems.append(f"{rid}: decision must be approved or rejected")
            continue
        if trivial_rationale(row["note"]):
            problems.append(f"{rid}: a gold page decision needs a note saying what the page does or does not contain")
            continue
        if alias is None or at is None:
            continue
        topic = topics[row["topic_id"]]
        if any(a["document_id"] == row["document_id"] and a["page"] == int(row["page"]) and a["reviewer_id"] == alias
               and a["status"] == decision for a in topic["gold_page_approvals"]):
            problems.append(f"{rid}: {alias} already recorded the same decision for this page (duplicate gold decision)")
            continue
        topic["gold_page_approvals"].append({"topic_id": row["topic_id"], "document_id": row["document_id"],
                                             "page": int(row["page"]), "reviewer_id": alias, "status": decision,
                                             "at": _iso(at), "note": row["note"].strip()[:500]})
        if alias not in topic["review"]["gold_reviewer_ids"]:
            topic["review"]["gold_reviewer_ids"].append(alias)
        applied.append(f"{row['topic_id']}: {row['document_id']} p{row['page']} {decision} by {alias}")


def _apply_negatives(rows, topics, window, applied, deferred, problems) -> None:
    for row in rows:
        rid = row["row_id"]
        if _undecided(row, NEG_EDITABLE, "decision", "negative_decisions.csv", problems):
            continue
        alias = _alias(row["reviewer_alias"], rid, problems)
        at = _timestamp(row["decided_at (ISO 8601 UTC)"], "decided_at", rid, *window, problems)
        decision = row["decision"].strip().lower()
        topic = topics[row["topic_id"]]
        ambiguous = topic["negative"]["negative_class"] == "ambiguous"
        allowed = ("clean_negative", "exclude") if ambiguous else ("confirm", "reclassify")
        if decision not in allowed:
            problems.append(f"{rid}: decision for a {topic['negative']['negative_class']} topic must be one of "
                            f"{'|'.join(allowed)} (clean and ambiguous negatives are decided separately)")
            continue
        if trivial_rationale(row["rationale"]):
            problems.append(f"{rid}: a negative decision needs a substantive rationale")
            continue
        if alias is None or at is None:
            continue
        if decision == "reclassify":
            deferred.append(f"{row['topic_id']}: reclassification requested by {alias} - NOT applied; the "
                            "coordinator must create a new topic version (a negative never silently becomes answerable)")
            continue
        if ambiguous:
            if topic["negative"]["adjudication"] is not None:
                problems.append(f"{rid}: {row['topic_id']} is already adjudicated (conflicting adjudication)")
                continue
            topic["negative"]["adjudication"] = {"decision": decision, "adjudicator_id": alias, "at": _iso(at),
                                                 "rationale": row["rationale"].strip()}
        if alias not in topic["review"]["gold_reviewer_ids"]:
            topic["review"]["gold_reviewer_ids"].append(alias)
        applied.append(f"{row['topic_id']}: negative {decision} by {alias}")


def _apply_approvals(rows, topics, window, applied, problems, declared) -> None:
    seen = set()
    for row in rows:
        rid = row["row_id"]
        if _undecided(row, APPROVAL_EDITABLE, "decision (approve|revise|reject)", "query_approval.csv", problems):
            continue
        topic, variant = topics[row["topic_id"]], row["variant"]
        query = topic["queries"][variant]
        if text_sha256(query["text"]) != row["query_text_sha256"]:
            problems.append(f"{rid}: the query text changed since export (stale packet)")
            continue
        alias = _alias(row["reviewer_alias"], rid, problems)
        native = _yes_no(row["native_arabic (yes|no)"], "native_arabic", rid, problems)
        at = _timestamp(row["reviewed_at (ISO 8601 UTC)"], "reviewed_at", rid, *window, problems)
        decision = row["decision (approve|revise|reject)"].strip().lower()
        if decision not in ("approve", "revise", "reject"):
            problems.append(f"{rid}: decision must be approve, revise or reject")
            continue
        if alias is None or native is None or at is None or not _consistent(alias, native, declared, rid, problems):
            continue
        validator = (query.get("validation") or {}).get("validator_id")
        if alias in (query["author_id"], validator, (query.get("ai_draft") or {}).get("author_id")):
            problems.append(f"{rid}: {alias} authored or validated {query['query_id']} and cannot review it "
                            "(independence)")
            continue
        key = (query["query_id"], alias)
        if key in seen:
            problems.append(f"{rid}: {alias} reviews {query['query_id']} twice in this packet (duplicate)")
            continue
        seen.add(key)
        if any(r["reviewer_id"] == alias and r["at"] == _iso(at) for r in topic["review"][variant]):
            problems.append(f"{rid}: {alias} already has a review of {query['query_id']} at {_iso(at)} (conflict)")
            continue
        if trivial_rationale(row["note"]):
            problems.append(f"{rid}: a review needs a substantive note (what was checked)")
            continue
        eq = nat = None
        if variant != "EN":
            eq = _yes_no(row["equivalent_to_en (yes|no)"], "equivalent_to_en", rid, problems)
            nat = _yes_no(row["natural (yes|no)"], "natural", rid, problems)
            if eq is None or nat is None:
                continue
        topic["review"][variant].append({
            "reviewer_id": alias, "native_arabic": native, "biomedical_role": row["biomedical_role"].strip(),
            "decision": decision, "equivalent_to_en": eq, "natural": nat, "at": _iso(at),
            "note": row["note"].strip()[:1000], "reviewed_text_sha256": text_sha256(query["text"]), "role": "approver"})
        applied.append(f"{query['query_id']}: {decision} by {alias}")
