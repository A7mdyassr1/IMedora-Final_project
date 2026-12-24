"""Reviewer operations (Stage 8.3): a linear, crash-safe review workspace and merging of parallel blind copies.

Workspace (outside ai/, normally under the git-ignored evaluation-private/):

    <ws>/ledger/base.json                     the base dataset version (write-once)
    <ws>/ledger/claims/<version_id>.json      every claim attempt, written completely (write-once) before publishing
    <ws>/ledger/children/<parent_sha256>.json the ONE successor of a version: a claim published by exclusive hard link
    <ws>/versions/BASE/                       copy of the base dataset + COMPLETE.json
    <ws>/versions/<version_id>/               dataset.json, import_record.json, packet/, COMPLETE.json (last)

Every import or status change (1) loads the current head and refuses any other parent, (2) writes the new version
completely and seals it with COMPLETE.json, and only then (3) claims the parent's successor slot: the claim record is
written in full under ledger/claims/ and then published as ledger/children/<parent>.json by an exclusive hard link,
which appears atomically with its whole content or not at all (a process terminated mid-claim can never leave a
truncated successor record that blocks the workspace). So a replayed or concurrent import can never fork the
history: exactly one claim per parent wins, a losing or interrupted attempt stays on disk as a visible orphan /
incomplete version, and nothing already written is ever modified or deleted. Recovery is always: fix the cause and
retry with a NEW version id. Cross-process claims are verified on local Windows NTFS only (Stage 8.3.1); network
shares, synced folders and other operating systems are not verified.

Merging: reviewers of one packet each fill their OWN copy (so nobody sees another reviewer's decisions). The
coordinator merges the copies; a row filled in more than one copy is a conflict and nothing is merged. The merge
record names copies by position only, never by folder name (folder names may contain real names).
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai.evaluation.xling.artifacts import ArtifactWriteError, create_new_dir, link_new, write_new_bytes
from ai.evaluation.xling.dataset import LoadedDataset, load_dataset
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.review_workflow import (
    FILES, PACKET_SCHEMA, PREFILLED, ImportResult, ReviewWorkflowError, _csv_text, _iso, _read_table,
    apply_status_change, import_packet, parent_integrity_problems, write_import,
)

BASE_ID = "BASE"
COMPLETE = "COMPLETE.json"


class WorkspaceError(ReviewWorkflowError):
    pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def _seal(version_dir: Path, version_id: str, names: Sequence[str]) -> None:
    files = {n: _sha((version_dir / n).read_bytes()) for n in names}
    write_new_bytes(version_dir / COMPLETE, _json({"version_id": version_id, "files": files}))


def _sealed(version_dir: Path) -> bool:
    try:
        seal = json.loads((version_dir / COMPLETE).read_bytes())
        return all(_sha((version_dir / n).read_bytes()) == h for n, h in seal["files"].items())
    except (OSError, ValueError, KeyError, TypeError):
        return False


def init_workspace(workspace: Path, base: LoadedDataset, at: datetime) -> Path:
    data = Path(base.path).read_bytes()
    if _sha(data) != base.sha256:
        raise WorkspaceError(["the base dataset file changed after it was loaded"])
    root = create_new_dir(Path(workspace))
    for sub in ("ledger", "ledger/children", "ledger/claims", "versions"):
        create_new_dir(root / sub)
    vdir = create_new_dir(root / "versions" / BASE_ID)
    write_new_bytes(vdir / "dataset.json", data)
    _seal(vdir, BASE_ID, ["dataset.json"])
    write_new_bytes(root / "ledger" / "base.json", _json({
        "dataset_id": base.dataset.dataset_id, "dataset_sha256": base.sha256, "version_id": BASE_ID,
        "at": _iso(at)}))
    return root


def _chain(workspace: Path) -> List[Dict[str, Any]]:
    root = Path(workspace)
    try:
        base = json.loads((root / "ledger" / "base.json").read_bytes())
    except (OSError, ValueError) as exc:
        raise WorkspaceError([f"not a review workspace (ledger/base.json unreadable: {type(exc).__name__})"]) from None
    chain = [{"version_id": BASE_ID, "child_sha256": base["dataset_sha256"], "parent_sha256": None, "kind": "base"}]
    seen = {base["dataset_sha256"]}
    while True:
        entry_path = root / "ledger" / "children" / f"{chain[-1]['child_sha256']}.json"
        if not entry_path.is_file():
            return chain
        entry = json.loads(entry_path.read_bytes())
        if entry["child_sha256"] in seen:
            raise WorkspaceError(["the ledger contains a cycle"])
        seen.add(entry["child_sha256"])
        chain.append(entry)


def head(workspace: Path, corpus) -> LoadedDataset:
    """The current head version, verified (sealed, hash equal to the ledger)."""
    entry = _chain(workspace)[-1]
    vdir = Path(workspace) / "versions" / entry["version_id"]
    if not _sealed(vdir) or _sha((vdir / "dataset.json").read_bytes()) != entry["child_sha256"]:
        raise WorkspaceError([f"head version {entry['version_id']} is not intact (seal or hash mismatch)"])
    return load_dataset(vdir / "dataset.json", corpus)


def _claims_dir(ledger: Path) -> Path:
    """ledger/claims/ (workspaces created before Stage 8.3.1 lack it; concurrent creators are both fine)."""
    path = ledger / "claims"
    try:
        return create_new_dir(path)
    except ArtifactWriteError:
        if path.is_dir():
            return path
        raise


def _claim(workspace: Path, parent_sha: str, entry: Dict[str, Any]) -> None:
    ledger = Path(workspace) / "ledger"
    staged = write_new_bytes(_claims_dir(ledger) / f"{entry['version_id']}.json", _json(entry))   # complete first
    try:
        link_new(staged, ledger / "children" / f"{parent_sha}.json")      # then published atomically, exclusively
    except ArtifactWriteError:
        raise WorkspaceError([f"a successor of this version was already recorded (concurrent or repeated import); "
                              f"attempt {entry['version_id']} is left on disk as an orphan and was NOT applied"]) \
            from None


def _consumed_by(workspace: Path, manifest_sha: str) -> Optional[str]:
    for entry in _chain(workspace)[1:]:
        if entry.get("packet_manifest_sha256") == manifest_sha:
            return entry["version_id"]
    return None


def import_into_workspace(workspace: Path, corpus, packet_dir: Path, version_id: str,
                          at: datetime) -> Tuple[Path, ImportResult]:
    root = Path(workspace)
    parent = head(root, corpus)
    integrity = parent_integrity_problems(parent)       # Stage 8.4.2: fail closed before the packet is even read
    if integrity:
        raise WorkspaceError(integrity)
    try:
        manifest = json.loads((Path(packet_dir) / "export_manifest.json").read_bytes())
        manifest_sha = manifest["manifest_sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        raise WorkspaceError(["the packet has no readable export_manifest.json (interrupted export or corrupted "
                              "manifest): re-export it into a new folder"]) from None
    used = _consumed_by(root, manifest_sha)
    if used:
        raise WorkspaceError([f"this packet was already consumed by version {used}; it can never be imported again"])
    result = import_packet(parent, corpus, packet_dir, version_id, at)
    vdir = write_import(result, root / "versions" / version_id)
    _seal(vdir, version_id, ["dataset.json", "import_record.json"])
    _claim(root, parent.sha256, {"version_id": version_id, "kind": "review_import", "parent_sha256": parent.sha256,
                                 "child_sha256": result.child_sha256, "packet_manifest_sha256": manifest_sha,
                                 "at": _iso(at)})
    return vdir, result


def status_change_into_workspace(workspace: Path, corpus, topic_id: str, status: str, by: str, version_id: str,
                                 at: datetime) -> Path:
    root = Path(workspace)
    parent = head(root, corpus)
    data = apply_status_change(parent, topic_id, status, by, at)
    vdir = create_new_dir(root / "versions" / version_id)
    write_new_bytes(vdir / "dataset.json", data)
    record = {"kind": "status_change", "version_id": version_id, "topic_id": topic_id, "status": status, "by": by,
              "parent_sha256": parent.sha256, "child_sha256": _sha(data), "at": _iso(at), "record_sha256": "0" * 64}
    record["record_sha256"] = content_sha256(record, "record_sha256")
    write_new_bytes(vdir / "import_record.json", _json(record))
    _seal(vdir, version_id, ["dataset.json", "import_record.json"])
    _claim(root, parent.sha256, {"version_id": version_id, "kind": "status_change", "parent_sha256": parent.sha256,
                                 "child_sha256": record["child_sha256"], "packet_manifest_sha256": None,
                                 "at": _iso(at)})
    return vdir


def verify_workspace(workspace: Path) -> List[str]:
    """Every integrity problem of the recorded history (seals, hashes, lineage links)."""
    root, problems = Path(workspace), []
    chain = _chain(root)
    for prev, entry in zip([None] + chain[:-1], chain):
        vid = entry["version_id"]
        vdir = root / "versions" / vid
        if not _sealed(vdir):
            problems.append(f"{vid}: seal missing or files changed after sealing")
            continue
        data = (vdir / "dataset.json").read_bytes()
        if _sha(data) != entry["child_sha256"]:
            problems.append(f"{vid}: dataset hash differs from the ledger")
            continue
        if prev is None:
            continue
        lineage = json.loads(data).get("lineage") or []
        if not lineage or lineage[-1]["parent_sha256"] != prev["child_sha256"]:
            problems.append(f"{vid}: dataset lineage does not name the previous version (lineage mismatch)")
        record = json.loads((vdir / "import_record.json").read_bytes())
        if (record.get("parent_sha256"), record.get("child_sha256")) != (prev["child_sha256"], entry["child_sha256"]):
            problems.append(f"{vid}: import record does not match the ledger")
    return problems


def workspace_status(workspace: Path) -> Dict[str, Any]:
    root = Path(workspace)
    chain = _chain(root)
    in_chain = {e["version_id"] for e in chain}
    incomplete, orphans, deferred = [], [], []
    for vdir in sorted(p for p in (root / "versions").iterdir() if p.is_dir()):
        if vdir.name in in_chain:
            continue
        (orphans if _sealed(vdir) else incomplete).append(vdir.name)
    for entry in chain[1:]:
        try:
            record = json.loads((root / "versions" / entry["version_id"] / "import_record.json").read_bytes())
        except (OSError, ValueError):
            continue
        deferred += [{"version_id": entry["version_id"], "decision": d} for d in record.get("deferred", [])]
    return {"head_version": chain[-1]["version_id"], "head_sha256": chain[-1]["child_sha256"],
            "chain": [{"version_id": e["version_id"], "kind": e["kind"], "sha256": e["child_sha256"]} for e in chain],
            "incomplete_versions": incomplete, "orphan_versions": orphans, "deferred_decisions": deferred,
            "integrity_problems": verify_workspace(root)}


# ---------------------------------------------------------------------------------------------------------------
# Merging parallel copies of one packet
# ---------------------------------------------------------------------------------------------------------------
_PREFILL_SOURCE = {"final_query_text": "ai_draft_text", "final_dialect": "ai_draft_dialect",
                   "final_code_switched_terms": "ai_draft_code_switched_terms"}


def _touched(row: Dict[str, str], editable: Sequence[str]) -> bool:
    for col in editable:
        value = row[col].strip()
        if col in PREFILLED:
            if value != row[_PREFILL_SOURCE[col]].strip():
                return True
        elif value:
            return True
    return False


def merge_packets(copies: Sequence[Path], out_dir: Path) -> Path:
    if len(copies) < 2:
        raise WorkspaceError(["merging needs at least two filled copies"])
    raws = []
    for i, c in enumerate(copies, 1):
        try:
            raws.append((Path(c) / "export_manifest.json").read_bytes())
        except OSError:
            raise WorkspaceError([f"copy #{i} has no export_manifest.json"]) from None
    manifest = json.loads(raws[0])
    if manifest.get("schema_version") != PACKET_SCHEMA or \
            content_sha256(manifest, "manifest_sha256") != manifest.get("manifest_sha256"):
        raise WorkspaceError(["copy #1: export_manifest.json was modified (manifest hash mismatch)"])
    for i, raw in enumerate(raws[1:], 2):
        if raw != raws[0]:
            raise WorkspaceError([f"copy #{i} belongs to a different packet or its manifest was modified"])
    problems: List[str] = []
    merged: Dict[str, str] = {}
    contributed: Dict[str, int] = {}
    copy_hashes: List[Dict[str, str]] = []
    for name, (fixed, editable) in FILES[manifest["kind"]].items():
        spec = manifest["files"][name]
        per_copy = []
        for i, c in enumerate(copies, 1):
            try:
                data = (Path(c) / name).read_bytes()
            except OSError:
                problems.append(f"copy #{i}: {name} is missing")
                continue
            if len(copy_hashes) < i:
                copy_hashes.append({})
            copy_hashes[i - 1][name] = _sha(data)
            rows = _read_table(data, name, spec, manifest["packet_id"], problems)
            per_copy.append((i, {r["row_id"]: r for r in rows}))
        out_rows = []
        for row_id in spec["rows"]:
            filled = [(i, rows[row_id]) for i, rows in per_copy if row_id in rows and _touched(rows[row_id], editable)]
            if len(filled) > 1:
                problems.append(f"{name}: row {row_id} was filled in copies "
                                f"{', '.join('#' + str(i) for i, _ in filled)} (conflict - resolve with the reviewers)")
                continue
            if filled:
                contributed[row_id] = filled[0][0]
                source = filled[0][1]
            else:
                source = next((rows[row_id] for _, rows in per_copy if row_id in rows), None)
            if source is not None:
                out_rows.append([source[col] for col in spec["columns"]])
        merged[name] = _csv_text(spec["columns"], out_rows)
    if problems:
        raise WorkspaceError(problems)
    record = {"schema_version": "imedora.xling.packet_merge/1", "packet_id": manifest["packet_id"],
              "packet_manifest_sha256": manifest["manifest_sha256"], "copies": len(copies),
              "copy_file_sha256": copy_hashes, "rows_by_copy": dict(sorted(contributed.items())),
              "record_sha256": "0" * 64}
    record["record_sha256"] = content_sha256(record, "record_sha256")
    target = create_new_dir(Path(out_dir))
    for name, content in sorted(merged.items()):
        write_new_bytes(target / name, content.encode("utf-8"))
    write_new_bytes(target / "MERGE_RECORD.json", _json(record))
    write_new_bytes(target / "export_manifest.json", raws[0])              # last: marks the merged packet complete
    return target
