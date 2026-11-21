"""The ONLY module of the harness that writes to disk: frozen artifacts, write-once.

- Files are created exclusively (mode "xb"): an existing artifact is never overwritten. A complete file may also be
  published under a second name by an exclusive hard link (link_new), which never replaces an existing name.
- Directories are created exclusively, one level at a time (the parent must exist; an existing directory is an
  error), so an artifact directory (e.g. an evaluation index) is always new.
- Nothing is written inside the `ai/` package tree (source code, production corpus/index, Docker build context);
  the default external workspace is `evaluation-artifacts/` at the repository root (constants.DEFAULT_ARTIFACT_DIR).
- Reading a model back re-validates it, which recomputes and checks its self-hash.
"""
import json
import os
from pathlib import Path
from typing import Any, Type, TypeVar

from pydantic import BaseModel

from ai.evaluation.xling.constants import AI_PACKAGE_DIR

M = TypeVar("M", bound=BaseModel)


class ArtifactWriteError(RuntimeError):
    pass


def _check_target(path: Path) -> Path:
    target = Path(path).resolve()
    ai_dir = AI_PACKAGE_DIR.resolve()
    if target == ai_dir or ai_dir in target.parents:
        raise ArtifactWriteError(f"refusing to write inside the ai/ package tree: {target}")
    if not target.parent.is_dir():
        raise ArtifactWriteError(f"parent directory does not exist: {target.parent}")
    return target


def _json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def write_new_bytes(path: Path, data: bytes) -> Path:
    target = _check_target(path)
    try:
        with open(target, "xb") as handle:
            handle.write(data)
    except FileExistsError as exc:
        raise ArtifactWriteError(f"artifact already exists and is never overwritten: {target}") from exc
    return target


def link_new(source: Path, path: Path) -> Path:
    """Publish an already complete write-once file under a second name, exclusively and atomically (a hard link):
    the new name appears with the file's whole content or not at all, and an existing name is never replaced, so
    concurrent publishers of one name have exactly one winner. Verified on local NTFS only (Stage 8.3.1)."""
    origin, target = _check_target(source), _check_target(path)
    try:
        os.link(origin, target)
    except FileExistsError as exc:
        raise ArtifactWriteError(f"artifact already exists and is never overwritten: {target}") from exc
    return target


def create_new_dir(path: Path) -> Path:
    target = _check_target(path)
    try:
        target.mkdir(exist_ok=False)
    except FileExistsError as exc:
        raise ArtifactWriteError(f"artifact directory already exists and is never reused: {target}") from exc
    return target


def ensure_directory(path: Path) -> Path:
    """An existing directory is fine; otherwise it is created (exclusively, parent must exist). Never inside ai/."""
    target = _check_target(path)
    if target.is_dir():
        return target
    return create_new_dir(target)


def write_frozen(path: Path, artifact: BaseModel) -> Path:
    return write_new_bytes(path, _json_bytes(artifact.model_dump(mode="json")))


def write_frozen_json(path: Path, obj: Any) -> Path:
    return write_new_bytes(path, _json_bytes(obj))


def read_frozen(path: Path, model_cls: Type[M]) -> M:
    return model_cls.model_validate_json(Path(path).read_bytes())
