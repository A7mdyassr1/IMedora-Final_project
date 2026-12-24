"""Stage 1 commands. Every command runs through `evaluation_command`: network disabled, frozen corpus verified first.

    python -m ai.evaluation.xling verify-corpus
    python -m ai.evaluation.xling validate-dataset PATH [--allow-synthetic]
    python -m ai.evaluation.xling dataset-readiness PATH [--allow-synthetic]
    python -m ai.evaluation.xling review-workspace-init WORKSPACE --base DATASET
    python -m ai.evaluation.xling review-workspace-status WORKSPACE
    python -m ai.evaluation.xling review-export WORKSPACE --provenance FILE --kind validation|approval --packet-id ID --out NEW_DIR
    python -m ai.evaluation.xling review-merge --copies DIR DIR [DIR ...] --out NEW_DIR
    python -m ai.evaluation.xling review-import WORKSPACE --packet DIR --version-id ID
    python -m ai.evaluation.xling review-status-change WORKSPACE --topic ID --status S --by ALIAS --version-id ID
    python -m ai.evaluation.xling create-model-manifest --cache-root DIR --model-key KEY --revision SHA
    python -m ai.evaluation.xling verify-model --cache-root DIR --model-key KEY --revision SHA

create-model-manifest checksums a snapshot that is ALREADY present locally (it never downloads) and writes the
manifest write-once; verify-model checks every file against it.
"""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.corpus import CorpusInfo, CorpusIntegrityError
from ai.evaluation.xling.dataset import DatasetValidationError, load_dataset
from ai.evaluation.xling.eligibility import final_gate_ineligibility
from ai.evaluation.xling.rules import dataset_coordinators
from ai.evaluation.xling.model_artifacts import (
    ModelArtifactError, create_model_manifest, verify_model_artifact, write_model_manifest,
)
from ai.evaluation.xling.preflight import evaluation_command
from ai.evaluation.xling.readiness import dataset_readiness
from ai.evaluation.xling.review_ops import (
    head, import_into_workspace, init_workspace, merge_packets, status_change_into_workspace, workspace_status,
)
from ai.evaluation.xling.review_workflow import ReviewWorkflowError, export_packet, write_packet


@evaluation_command
def verify_corpus(corpus: CorpusInfo) -> int:
    print(f"OK corpus {corpus.path}\n   sha256={corpus.sha256} chunks={corpus.chunk_count} documents={corpus.document_count}")
    return 0


@evaluation_command
def validate_dataset(corpus: CorpusInfo, path: Path, allow_synthetic: bool = False) -> int:
    loaded = load_dataset(path, corpus, allow_synthetic=allow_synthetic)
    ds = loaded.dataset
    print(f"OK dataset {ds.dataset_id} ({'SYNTHETIC - not evaluation data' if ds.synthetic else 'real'}) "
          f"sha256={loaded.sha256} topics={len(ds.topics)}")
    for topic in ds.topics:
        reasons = final_gate_ineligibility(topic, dataset_synthetic=ds.synthetic,
                                           coordinators=dataset_coordinators(ds.topics))
        state = "final-gate eligible" if not reasons else "not final-gate eligible: " + "; ".join(reasons)
        print(f"   {topic.topic_id} split={topic.split.value} status={topic.status.value} -> {state}")
    for warning in loaded.warnings:
        print(f"   WARNING (needs human review, not a rejection): {warning}")
    return 0


@evaluation_command
def dataset_readiness_command(corpus: CorpusInfo, path: Path, allow_synthetic: bool = False) -> int:
    report = dataset_readiness(load_dataset(path, corpus, allow_synthetic=allow_synthetic))
    print(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)


@evaluation_command
def workspace_init_command(corpus: CorpusInfo, workspace: Path, base: Path) -> int:
    root = init_workspace(workspace, load_dataset(base, corpus), _now())
    print(f"OK review workspace {root}")
    return 0


@evaluation_command
def workspace_status_command(corpus: CorpusInfo, workspace: Path) -> int:
    print(json.dumps(workspace_status(workspace), ensure_ascii=False, indent=1))
    return 0


@evaluation_command
def review_export_command(corpus: CorpusInfo, workspace: Path, provenance: Path, kind: str, packet_id: str,
                          out: Path) -> int:
    loaded = head(workspace, corpus)
    files = export_packet(loaded, json.loads(Path(provenance).read_text(encoding="utf-8")), kind, packet_id, _now())
    target = write_packet(files, out)
    print(f"OK review packet {packet_id} ({kind}) for {loaded.dataset.dataset_id}@{loaded.sha256}: {target}")
    return 0


@evaluation_command
def review_merge_command(corpus: CorpusInfo, copies, out: Path) -> int:
    print(f"OK merged packet: {merge_packets(copies, out)}")
    return 0


@evaluation_command
def review_import_command(corpus: CorpusInfo, workspace: Path, packet: Path, version_id: str) -> int:
    vdir, result = import_into_workspace(workspace, corpus, packet, version_id, _now())
    print(f"OK version {version_id} = {result.child_sha256} in {vdir}")
    for line in result.record["applied"]:
        print(f"   applied: {line}")
    for line in result.record["deferred"]:
        print(f"   DEFERRED (not applied): {line}")
    return 0


@evaluation_command
def status_change_command(corpus: CorpusInfo, workspace: Path, topic: str, status: str, by: str,
                          version_id: str) -> int:
    vdir = status_change_into_workspace(workspace, corpus, topic, status, by, version_id, _now())
    print(f"OK version {version_id}: {vdir}")
    return 0


@evaluation_command
def create_manifest_command(corpus: CorpusInfo, cache_root: Path, model_key: str, revision: str) -> int:
    from datetime import datetime, timezone
    manifest = create_model_manifest(cache_root, model_key, revision, datetime.now(timezone.utc))
    path = write_model_manifest(cache_root, manifest)
    print(f"OK manifest {path}\n   files={len(manifest.files)} bytes={manifest.total_bytes} "
          f"manifest_sha256={manifest.manifest_sha256}")
    return 0


@evaluation_command
def verify_model_command(corpus: CorpusInfo, cache_root: Path, model_key: str, revision: str) -> int:
    artifact = verify_model_artifact(cache_root, model_key, revision)
    print(f"OK model {artifact.model_name}@{artifact.revision}\n   files={artifact.file_count} "
          f"bytes={artifact.total_bytes} manifest_sha256={artifact.manifest_sha256}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ai.evaluation.xling")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify-corpus", help="verify the frozen evaluation corpus hash")
    vd = sub.add_parser("validate-dataset", help="validate an evaluation dataset against the schema and corpus")
    vd.add_argument("path", type=Path)
    vd.add_argument("--allow-synthetic", action="store_true", help="accept a synthetic test fixture")
    dr = sub.add_parser("dataset-readiness", help="coverage, approvals and missing human decisions (read-only)")
    dr.add_argument("path", type=Path)
    dr.add_argument("--allow-synthetic", action="store_true", help="accept a synthetic test fixture")
    wi = sub.add_parser("review-workspace-init", help="create a linear review workspace from a base dataset")
    wi.add_argument("workspace", type=Path)
    wi.add_argument("--base", type=Path, required=True)
    ws = sub.add_parser("review-workspace-status", help="head, history, orphans, incomplete versions, deferred")
    ws.add_argument("workspace", type=Path)
    rx = sub.add_parser("review-export", help="export a tamper-evident review packet from the workspace head")
    rx.add_argument("workspace", type=Path)
    rx.add_argument("--provenance", type=Path, required=True)
    rx.add_argument("--kind", choices=("validation", "approval"), required=True)
    rx.add_argument("--packet-id", required=True)
    rx.add_argument("--out", type=Path, required=True)
    rm = sub.add_parser("review-merge", help="merge reviewers' separately filled copies of one packet")
    rm.add_argument("--copies", type=Path, nargs="+", required=True)
    rm.add_argument("--out", type=Path, required=True)
    ri = sub.add_parser("review-import", help="verify a returned packet and record a NEW version in the workspace")
    ri.add_argument("workspace", type=Path)
    ri.add_argument("--packet", type=Path, required=True)
    ri.add_argument("--version-id", required=True)
    rs = sub.add_parser("review-status-change", help="coordinator topic status change as a NEW version")
    rs.add_argument("workspace", type=Path)
    rs.add_argument("--topic", required=True)
    rs.add_argument("--status", required=True)
    rs.add_argument("--by", required=True)
    rs.add_argument("--version-id", required=True)
    for name, text in (("create-model-manifest", "checksum a locally present pinned snapshot (never downloads)"),
                       ("verify-model", "verify a pinned snapshot against its manifest")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--cache-root", type=Path, required=True)
        cmd.add_argument("--model-key", required=True)
        cmd.add_argument("--revision", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "verify-corpus":
            return verify_corpus()
        if args.command == "create-model-manifest":
            return create_manifest_command(args.cache_root, args.model_key, args.revision)
        if args.command == "verify-model":
            return verify_model_command(args.cache_root, args.model_key, args.revision)
        if args.command == "review-workspace-init":
            return workspace_init_command(args.workspace, args.base)
        if args.command == "review-workspace-status":
            return workspace_status_command(args.workspace)
        if args.command == "review-export":
            return review_export_command(args.workspace, args.provenance, args.kind, args.packet_id, args.out)
        if args.command == "review-merge":
            return review_merge_command(args.copies, args.out)
        if args.command == "review-import":
            return review_import_command(args.workspace, args.packet, args.version_id)
        if args.command == "review-status-change":
            return status_change_command(args.workspace, args.topic, args.status, args.by, args.version_id)
        if args.command == "dataset-readiness":
            return dataset_readiness_command(args.path, allow_synthetic=args.allow_synthetic)
        return validate_dataset(args.path, allow_synthetic=args.allow_synthetic)
    except (CorpusIntegrityError, DatasetValidationError, ModelArtifactError, ArtifactWriteError, ReviewWorkflowError,
            ValueError, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
