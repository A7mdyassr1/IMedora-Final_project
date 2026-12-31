"""Model artifact integrity (Stage 6.4): pinned local model cache, checksum manifests, offline verification.

A model name or revision label is never accepted as proof of what is on disk. A model may be loaded only from a
directory whose every file matches a self-hashed manifest (path, size, SHA-256) - nothing missing, nothing extra,
nothing modified - and whose identity (registry key, model name, 40-hex commit) matches the encoder that loads it.

Cache layout (outside the repository; model weights are never committed):
    <cache_root>/hub/models--<org>--<name>/snapshots/<revision>/...   the files, in the standard Hugging Face hub
                                                                     layout (HF_HUB_CACHE=<cache_root>/hub), so a
                                                                     future, separately approved
                                                                     snapshot_download(repo, revision=<sha>,
                                                                     cache_dir=<cache_root>/hub) lands here
    <cache_root>/manifests/<model_key>@<revision>.json             the checksum manifest (write-once)

Files in the snapshot may be links into the hub's blob store; they are read through, but must resolve inside the
cache root. Nothing here downloads, imports a model library or touches the network.
"""
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, List, Literal, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ai.evaluation.xling.artifacts import write_frozen
from ai.evaluation.xling.constants import AI_PACKAGE_DIR, SHA256_PATTERN
from ai.evaluation.xling.determinism import content_sha256
from ai.evaluation.xling.model_specs import MODEL_REGISTRY, validate_commit_sha

Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
REPO_ROOT = AI_PACKAGE_DIR.parent
DEFAULT_MODEL_CACHE_DIR = REPO_ROOT.parent.parent / "imedora-model-cache"   # D:\imedora-model-cache; never created automatically
TOOL_ID = "ai.evaluation.xling.model_artifacts/1"
_CHUNK = 1 << 20
_VERIFIED = object()


class ModelArtifactError(RuntimeError):
    def __init__(self, problems: List[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} model artifact problem(s):\n  - " + "\n  - ".join(problems[:30]))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelFileEntry(_Strict):
    path: str            # posix, relative to the snapshot directory
    size: int = Field(ge=0)
    sha256: Sha256

    @model_validator(mode="after")
    def _safe(self) -> "ModelFileEntry":
        p = PurePosixPath(self.path)
        if not self.path or p.is_absolute() or ".." in p.parts or "\\" in self.path or self.path != p.as_posix():
            raise ValueError(f"unsafe manifest path {self.path!r}")
        return self


class ModelManifest(_Strict):
    schema_version: Literal["imedora.xling.model_manifest/1"]
    model_key: str
    model_name: str
    revision: str
    source: Literal["huggingface"] = "huggingface"
    layout: Literal["hf-snapshot"] = "hf-snapshot"
    files: Tuple[ModelFileEntry, ...] = Field(min_length=1)
    total_bytes: int = Field(ge=0)
    created_at: AwareDatetime
    created_by_tool: Literal["ai.evaluation.xling.model_artifacts/1"] = TOOL_ID
    manifest_sha256: Sha256

    @model_validator(mode="after")
    def _verify(self) -> "ModelManifest":
        validate_commit_sha(self.revision)
        spec = MODEL_REGISTRY.get(self.model_key)
        if spec is None or spec.name != self.model_name:
            raise ValueError(f"{self.model_key}/{self.model_name} is not an approved evaluation model")
        paths = [f.path for f in self.files]
        if paths != sorted(set(paths)):
            raise ValueError("manifest files must be unique and sorted by path")
        if sum(f.size for f in self.files) != self.total_bytes:
            raise ValueError("total_bytes does not match the file sizes")
        digest = content_sha256(self.model_dump(mode="json"), "manifest_sha256")
        if digest != self.manifest_sha256:
            raise ValueError(f"manifest_sha256 mismatch: content hashes to {digest}")
        return self


@dataclass(frozen=True)
class VerifiedModelArtifact:
    """Proof that a directory matched its manifest at verification time. Only verify_model_artifact creates it."""
    model_key: str
    model_name: str
    revision: str
    directory: Path
    cache_root: Path
    manifest_sha256: str
    file_count: int
    total_bytes: int
    _token: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._token is not _VERIFIED:
            raise ModelArtifactError(["a VerifiedModelArtifact can only be created by verify_model_artifact()"])


# ---------------------------------------------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------------------------------------------
def _check_cache_root(cache_root: Path) -> Path:
    root = Path(cache_root).resolve()
    repo = REPO_ROOT.resolve()
    if root == repo or repo in root.parents:
        raise ModelArtifactError([f"model cache must be outside the repository (weights are never committed): {root}"])
    return root


def snapshot_dir(cache_root: Path, model_name: str, revision: str) -> Path:
    org, _, name = model_name.partition("/")
    return Path(cache_root) / "hub" / f"models--{org}--{name}" / "snapshots" / validate_commit_sha(revision)


def manifest_path(cache_root: Path, model_key: str, revision: str) -> Path:
    return Path(cache_root) / "manifests" / f"{model_key}@{validate_commit_sha(revision)}.json"


def _spec(model_key: str):
    spec = MODEL_REGISTRY.get(model_key)
    if spec is None:
        raise ModelArtifactError([f"{model_key} is not an approved evaluation model"])
    return spec


# ---------------------------------------------------------------------------------------------------------------
# Scanning and manifests
# ---------------------------------------------------------------------------------------------------------------
def _sha256_file(path: Path) -> Tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK), b""):
            h.update(block)
            size += len(block)
    return h.hexdigest(), size


def scan_directory(directory: Path, cache_root: Path) -> Tuple[List[ModelFileEntry], List[str]]:
    """Every file under `directory` (links are read through but must resolve inside the cache root)."""
    problems: List[str] = []
    entries: List[ModelFileEntry] = []
    root = Path(cache_root).resolve()
    for path in sorted(Path(directory).rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(directory).as_posix()
        target = path.resolve()
        if target != root and root not in target.parents:
            problems.append(f"{rel}: resolves outside the model cache ({target})")
            continue
        if not target.is_file():
            problems.append(f"{rel}: is not a regular file (dangling link?)")
            continue
        digest, size = _sha256_file(path)
        entries.append(ModelFileEntry(path=rel, size=size, sha256=digest))
    # Order by the posix path STRING: Path ordering is case-insensitive on Windows ("README.md" vs "config.json").
    entries.sort(key=lambda e: e.path)
    return entries, problems


def create_model_manifest(cache_root: Path, model_key: str, revision: str, created_at: datetime) -> ModelManifest:
    """Checksum every file of a pinned snapshot that is ALREADY present locally (after an approved download)."""
    root = _check_cache_root(cache_root)
    spec = _spec(model_key)
    directory = snapshot_dir(root, spec.name, revision)
    if not directory.is_dir():
        raise ModelArtifactError([f"snapshot directory not found: {directory}"])
    entries, problems = scan_directory(directory, root)
    if problems or not entries:
        raise ModelArtifactError(problems or [f"snapshot directory is empty: {directory}"])
    content = dict(schema_version="imedora.xling.model_manifest/1", model_key=model_key, model_name=spec.name,
                   revision=revision, files=tuple(entries), total_bytes=sum(e.size for e in entries),
                   created_at=created_at)
    draft = ModelManifest.model_construct(**content, manifest_sha256="0" * 64)
    dumped = draft.model_dump(mode="json")
    return ModelManifest.model_validate({**dumped, "manifest_sha256": content_sha256(dumped, "manifest_sha256")})


def write_model_manifest(cache_root: Path, manifest: ModelManifest) -> Path:
    """Write-once (an existing manifest is never replaced). The manifests/ directory must already exist."""
    root = _check_cache_root(cache_root)
    return write_frozen(manifest_path(root, manifest.model_key, manifest.revision), manifest)


def read_model_manifest(cache_root: Path, model_key: str, revision: str) -> ModelManifest:
    path = manifest_path(_check_cache_root(cache_root), model_key, revision)
    if not path.is_file():
        raise ModelArtifactError([f"no manifest for {model_key}@{revision}: {path}"])
    try:
        return ModelManifest.model_validate_json(path.read_bytes())
    except ValueError as exc:
        raise ModelArtifactError([f"manifest {path.name} is invalid or tampered: {exc}"]) from None


def verify_model_artifact(cache_root: Path, model_key: str, revision: str) -> VerifiedModelArtifact:
    root = _check_cache_root(cache_root)
    spec = _spec(model_key)
    validate_commit_sha(revision)
    manifest = read_model_manifest(root, model_key, revision)
    problems: List[str] = []
    if (manifest.model_key, manifest.model_name, manifest.revision) != (model_key, spec.name, revision):
        problems.append(f"manifest identity {manifest.model_key}/{manifest.model_name}@{manifest.revision} does not "
                        f"match the requested {model_key}/{spec.name}@{revision}")
    directory = snapshot_dir(root, spec.name, revision)
    if not directory.is_dir():
        raise ModelArtifactError(problems + [f"snapshot directory not found: {directory}"])
    entries, scan_problems = scan_directory(directory, root)
    problems.extend(scan_problems)
    expected = {f.path: f for f in manifest.files}
    actual = {e.path: e for e in entries}
    for path in sorted(set(expected) - set(actual)):
        problems.append(f"missing file: {path}")
    for path in sorted(set(actual) - set(expected)):
        problems.append(f"extra file not in the manifest: {path}")
    for path in sorted(set(expected) & set(actual)):
        e, a = expected[path], actual[path]
        if e.size != a.size:
            problems.append(f"size mismatch: {path} ({a.size} bytes, manifest says {e.size})")
        elif e.sha256 != a.sha256:
            problems.append(f"checksum mismatch: {path}")
    if problems:
        raise ModelArtifactError(problems)
    return VerifiedModelArtifact(model_key=model_key, model_name=spec.name, revision=revision, directory=directory,
                                 cache_root=root, manifest_sha256=manifest.manifest_sha256,
                                 file_count=len(entries), total_bytes=manifest.total_bytes, _token=_VERIFIED)


def manifest_reproduces(cache_root: Path, model_key: str, revision: str) -> bool:
    """True iff re-scanning the snapshot (with the stored creation time) yields exactly the stored manifest."""
    stored = read_model_manifest(cache_root, model_key, revision)
    return create_model_manifest(cache_root, model_key, revision, stored.created_at) == stored


def reverify(artifact: VerifiedModelArtifact) -> VerifiedModelArtifact:
    """Verify again (e.g. immediately before loading) and require the same manifest."""
    again = verify_model_artifact(artifact.cache_root, artifact.model_key, artifact.revision)
    if again.manifest_sha256 != artifact.manifest_sha256:
        raise ModelArtifactError(["manifest changed since the artifact was verified"])
    return again

