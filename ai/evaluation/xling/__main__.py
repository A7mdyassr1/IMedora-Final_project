"""Stage 1 commands. Every command runs through `evaluation_command`: network disabled, frozen corpus verified first.

    python -m ai.evaluation.xling verify-corpus
    python -m ai.evaluation.xling validate-dataset PATH [--allow-synthetic]
    python -m ai.evaluation.xling dataset-readiness PATH [--allow-synthetic]
    python -m ai.evaluation.xling review-export PATH --provenance FILE --kind validation|approval --packet-id ID --out NEW_DIR
    python -m ai.evaluation.xling review-import PATH --packet DIR --import-id ID --out NEW_DIR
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
from ai.evaluation.xling.model_artifacts import (
    ModelArtifactError, create_model_manifest, verify_model_artifact, write_model_manifest,
)
from ai.evaluation.xling.preflight import evaluation_command
from ai.evaluation.xling.readiness import dataset_readiness
from ai.evaluation.xling.review_workflow import (
    ReviewWorkflowError, export_packet, import_packet, write_import, write_packet,
)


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
        reasons = final_gate_ineligibility(topic, dataset_synthetic=ds.synthetic)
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


@evaluation_command
def review_export_command(corpus: CorpusInfo, path: Path, provenance: Path, kind: str, packet_id: str,
                          out: Path) -> int:
    from datetime import datetime, timezone
    loaded = load_dataset(path, corpus)
    files = export_packet(loaded, json.loads(Path(provenance).read_text(encoding="utf-8")), kind, packet_id,
                          datetime.now(timezone.utc))
    target = write_packet(files, out)
    print(f"OK review packet {packet_id} ({kind}) for {loaded.dataset.dataset_id}@{loaded.sha256[:12]}: {target}")
    return 0


@evaluation_command
def review_import_command(corpus: CorpusInfo, path: Path, packet: Path, import_id: str, out: Path) -> int:
    from datetime import datetime, timezone
    parent = load_dataset(path, corpus)
    result = import_packet(parent, corpus, packet, import_id, datetime.now(timezone.utc))
    target = write_import(result, out)
    print(f"OK import {import_id}: new dataset version {result.child_sha256} in {target}")
    for line in result.record["applied"]:
        print(f"   applied: {line}")
    for line in result.record["deferred"]:
        print(f"   DEFERRED (not applied): {line}")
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
    rx = sub.add_parser("review-export", help="export a tamper-evident human review packet (write-once)")
    rx.add_argument("path", type=Path)
    rx.add_argument("--provenance", type=Path, required=True)
    rx.add_argument("--kind", choices=("validation", "approval"), required=True)
    rx.add_argument("--packet-id", required=True)
    rx.add_argument("--out", type=Path, required=True)
    ri = sub.add_parser("review-import", help="verify a returned packet and write a NEW dataset version (write-once)")
    ri.add_argument("path", type=Path)
    ri.add_argument("--packet", type=Path, required=True)
    ri.add_argument("--import-id", required=True)
    ri.add_argument("--out", type=Path, required=True)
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
        if args.command == "review-export":
            return review_export_command(args.path, args.provenance, args.kind, args.packet_id, args.out)
        if args.command == "review-import":
            return review_import_command(args.path, args.packet, args.import_id, args.out)
        if args.command == "dataset-readiness":
            return dataset_readiness_command(args.path, allow_synthetic=args.allow_synthetic)
        return validate_dataset(args.path, allow_synthetic=args.allow_synthetic)
    except (CorpusIntegrityError, DatasetValidationError, ModelArtifactError, ArtifactWriteError, ReviewWorkflowError,
            ValueError, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
