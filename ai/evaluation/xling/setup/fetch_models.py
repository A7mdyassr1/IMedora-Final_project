"""One-time, explicitly authorised download of the PINNED evaluation models (Stage 7.1). Not part of the harness:
the harness never downloads and never imports this file. Run from the repository root with the evaluation venv:

    python ai/evaluation/xling/setup/fetch_models.py --allow-network --cache-root D:/imedora-model-cache

For each model in PINS: the pinned commit is fetched (never `main`), only the files the PyTorch sentence-transformers
backend needs are downloaded (FILES), and every downloaded file is verified twice:
  1. against the hub's metadata AT THE PINNED COMMIT - LFS files by their published SHA-256, other files by their
     git blob SHA-1 - and the downloaded set must be exactly the requested set;
  2. by the harness: a write-once checksum manifest is created and immediately re-verified offline
     (ai/evaluation/xling/model_artifacts.py).
A provenance record (repo, commit, licence, file list with hub ids, tool versions) is written write-once to
<cache-root>/records/. Nothing is written inside the repository.
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))

from ai.evaluation.xling.model_pins import SETUP_PINS  # noqa: E402 - after sys.path setup
from ai.evaluation.xling.model_specs import MODEL_REGISTRY  # noqa: E402

PINS = {key: (MODEL_REGISTRY[key].name, sha) for key, sha in SETUP_PINS.items()}
# Exact repository paths (no wildcards): PyTorch sentence-transformers backend + licence/provenance README.
FILES = ("1_Pooling/config.json", "README.md", "config.json", "config_sentence_transformers.json", "model.safetensors",
         "modules.json", "sentence_bert_config.json", "sentencepiece.bpe.model", "special_tokens_map.json",
         "tokenizer.json", "tokenizer_config.json", "vocab.txt")


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(key: str, cache_root: Path) -> dict:
    from huggingface_hub import HfApi, snapshot_download
    import huggingface_hub

    repo, revision = PINS[key]
    api = HfApi()
    info = api.model_info(repo, revision=revision, files_metadata=True)
    if info.sha != revision:
        raise SystemExit(f"{repo}: hub resolved {revision} to {info.sha}")
    siblings = {s.rfilename: s for s in info.siblings}
    wanted = sorted(f for f in FILES if f in siblings)
    directory = Path(snapshot_download(repo, revision=revision, cache_dir=str(cache_root / "hub"),
                                       allow_patterns=wanted))
    present = sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file())
    if present != wanted:
        raise SystemExit(f"{repo}: downloaded set {present} != requested {wanted}")
    files = []
    for rel in wanted:
        data = (directory / rel).read_bytes()
        s = siblings[rel]
        if s.lfs is not None:
            expected, actual, kind = s.lfs.sha256, sha256(data), "lfs-sha256"
        else:
            expected, actual, kind = s.blob_id, git_blob_sha1(data), "git-blob-sha1"
        if actual != expected or (s.size is not None and s.size != len(data)):
            raise SystemExit(f"{repo}/{rel}: hub {kind} {expected} != downloaded {actual}")
        files.append({"path": rel, "size": len(data), "sha256": sha256(data), "hub_check": kind, "hub_id": expected})
    card = getattr(info, "card_data", None) or {}
    return {"model_key": key, "repo": repo, "revision": revision, "last_modified": str(info.last_modified),
            "license": card.get("license") if hasattr(card, "get") else None, "directory": str(directory),
            "files": files, "huggingface_hub": huggingface_hub.__version__,
            "downloaded_at": datetime.now(timezone.utc).isoformat()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-network", action="store_true", help="required: this script downloads")
    parser.add_argument("--cache-root", type=Path, required=True)
    parser.add_argument("--models", nargs="*", default=sorted(PINS))
    args = parser.parse_args()
    if not args.allow_network:
        raise SystemExit("refusing to download without --allow-network")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    cache_root = args.cache_root.resolve()
    if cache_root == REPO_ROOT or REPO_ROOT in cache_root.parents:
        raise SystemExit("the model cache must be outside the repository")
    from ai.evaluation.xling.artifacts import ensure_directory, write_frozen_json
    from ai.evaluation.xling.model_artifacts import create_model_manifest, verify_model_artifact, write_model_manifest
    for sub in ("", "hub", "manifests", "records"):
        ensure_directory(cache_root / sub if sub else cache_root)
    for key in args.models:
        record = fetch(key, cache_root)
        manifest = create_model_manifest(cache_root, key, record["revision"], datetime.now(timezone.utc))
        if {f.path: f.sha256 for f in manifest.files} != {f["path"]: f["sha256"] for f in record["files"]}:
            raise SystemExit(f"{key}: harness manifest disagrees with the hub-verified files")
        write_model_manifest(cache_root, manifest)
        artifact = verify_model_artifact(cache_root, key, record["revision"])
        record["manifest_sha256"] = artifact.manifest_sha256
        write_frozen_json(cache_root / "records" / f"{key}@{record['revision']}.json", record)
        print(f"OK {record['repo']}@{record['revision']}: {len(record['files'])} files, "
              f"{artifact.total_bytes:,} bytes, manifest {artifact.manifest_sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
