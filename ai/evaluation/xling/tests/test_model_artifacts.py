"""Stage 6.4: model artifact manifests and SHA-256 verification (synthetic snapshot directories, no real weights)."""
import json
import os
import sys

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.__main__ import main as cli
from ai.evaluation.xling.artifacts import ArtifactWriteError
from ai.evaluation.xling.encoders import EncoderUnavailable, real_encoder
from ai.evaluation.xling.model_artifacts import (
    REPO_ROOT, ModelArtifactError, ModelFileEntry, ModelManifest, VerifiedModelArtifact, create_model_manifest,
    manifest_path, reverify, snapshot_dir, verify_model_artifact, write_model_manifest,
)
from ai.evaluation.xling.network import network_disabled
from ai.evaluation.xling.tests.builders import T0, make_fake_snapshot

REV = "a" * 40     # format-valid placeholder, NOT a real model commit
REV2 = "b" * 40


@pytest.fixture
def cache(tmp_path):
    make_fake_snapshot(tmp_path, "e5-small", REV)
    return tmp_path


def _problems(cache_root, key="e5-small", rev=REV):
    with pytest.raises(ModelArtifactError) as exc:
        verify_model_artifact(cache_root, key, rev)
    return " | ".join(exc.value.problems)


def test_layout_and_happy_path(cache):
    directory = snapshot_dir(cache, "intfloat/multilingual-e5-small", REV)
    assert directory == cache / "hub" / "models--intfloat--multilingual-e5-small" / "snapshots" / REV
    assert manifest_path(cache, "e5-small", REV) == cache / "manifests" / f"e5-small@{REV}.json"
    a = verify_model_artifact(cache, "e5-small", REV)
    assert (a.model_name, a.revision, a.file_count, a.directory) == ("intfloat/multilingual-e5-small", REV, 4, directory)
    assert a.total_bytes == sum(p.stat().st_size for p in directory.rglob("*") if p.is_file())


def test_verified_artifact_cannot_be_forged(cache):
    with pytest.raises(ModelArtifactError):
        VerifiedModelArtifact(model_key="e5-small", model_name="intfloat/multilingual-e5-small", revision=REV,
                              directory=cache, cache_root=cache, manifest_sha256="0" * 64, file_count=1, total_bytes=1)


def test_manifest_is_deterministic_and_write_once(cache):
    a = create_model_manifest(cache, "e5-small", REV, T0)
    b = create_model_manifest(cache, "e5-small", REV, T0)
    assert a == b and a.files[0].path == "1_Pooling/config.json"           # sorted posix paths
    with pytest.raises(ArtifactWriteError, match="never overwritten"):
        write_model_manifest(cache, a)


def test_missing_file_detected(cache):
    (snapshot_dir(cache, "intfloat/multilingual-e5-small", REV) / "modules.json").unlink()
    assert "missing file: modules.json" in _problems(cache)


def test_extra_file_detected(cache):
    (snapshot_dir(cache, "intfloat/multilingual-e5-small", REV) / "pytorch_model.bin").write_bytes(b"extra")
    assert "extra file not in the manifest: pytorch_model.bin" in _problems(cache)


def test_modified_same_size_file_detected(cache):
    path = snapshot_dir(cache, "intfloat/multilingual-e5-small", REV) / "model.safetensors"
    data = bytearray(path.read_bytes())
    data[100] ^= 0x01
    path.write_bytes(bytes(data))
    assert "checksum mismatch: model.safetensors" in _problems(cache)


def test_size_mismatch_detected(cache):
    path = snapshot_dir(cache, "intfloat/multilingual-e5-small", REV) / "config.json"
    path.write_bytes(path.read_bytes() + b" ")
    assert "size mismatch: config.json" in _problems(cache)


def test_missing_snapshot_or_manifest(tmp_path):
    with pytest.raises(ModelArtifactError, match="no manifest"):
        verify_model_artifact(tmp_path, "e5-small", REV)
    make_fake_snapshot(tmp_path, "bge-small-en", REV, with_manifest=False)
    with pytest.raises(ModelArtifactError, match="no manifest"):
        verify_model_artifact(tmp_path, "bge-small-en", REV)
    with pytest.raises(ModelArtifactError, match="snapshot directory not found"):
        create_model_manifest(tmp_path, "e5-small", REV2, T0)


def test_tampered_manifest_rejected(cache):
    path = manifest_path(cache, "e5-small", REV)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["files"][0]["size"] += 1
    raw["total_bytes"] += 1
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ModelArtifactError, match="invalid or tampered"):
        verify_model_artifact(cache, "e5-small", REV)


def test_labels_are_not_proof_of_identity(cache):
    """A manifest copied under another revision's name, or another model's name, never verifies."""
    src = manifest_path(cache, "e5-small", REV)
    make_fake_snapshot(cache, "e5-small", REV2, with_manifest=False)
    manifest_path(cache, "e5-small", REV2).write_bytes(src.read_bytes())
    assert "does not match the requested" in _problems(cache, rev=REV2)
    make_fake_snapshot(cache, "bge-small-en", REV, with_manifest=False)
    manifest_path(cache, "bge-small-en", REV).write_bytes(src.read_bytes())
    assert "does not match the requested" in _problems(cache, key="bge-small-en")


@pytest.mark.parametrize("bad", ["../escape", "/abs/path", "a\\b", "", "a/../b"])
def test_unsafe_manifest_paths_rejected(bad):
    with pytest.raises(ValidationError):
        ModelFileEntry(path=bad, size=1, sha256="0" * 64)


def test_unknown_models_and_bad_revisions(cache):
    for key, rev, exc in (("e5-large", REV, ModelArtifactError), ("e5-small", "main", ValueError),
                          ("e5-small", "A" * 40, ValueError)):
        with pytest.raises(exc):
            verify_model_artifact(cache, key, rev)
    raw = json.loads(manifest_path(cache, "e5-small", REV).read_text(encoding="utf-8"))
    with pytest.raises(ValidationError, match="not an approved"):
        ModelManifest.model_validate({**raw, "model_name": "someone/else"})


def test_cache_inside_the_repository_is_refused():
    inside = REPO_ROOT / "evaluation-artifacts" / "model-cache"
    for call in (lambda: verify_model_artifact(inside, "e5-small", REV),
                 lambda: create_model_manifest(inside, "e5-small", REV, T0)):
        with pytest.raises(ModelArtifactError, match="outside the repository"):
            call()
    assert not inside.exists()


def test_links_must_stay_inside_the_cache(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"weights from elsewhere")
    directory = make_fake_snapshot(cache, "e5-small", REV, with_manifest=False)
    try:
        os.symlink(outside, directory / "linked.bin")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this system")
    with pytest.raises(ModelArtifactError, match="resolves outside the model cache"):
        create_model_manifest(cache, "e5-small", REV, T0)


def test_reverify_catches_changes_after_verification(cache):
    artifact = verify_model_artifact(cache, "e5-small", REV)
    assert reverify(artifact).manifest_sha256 == artifact.manifest_sha256
    (artifact.directory / "config.json").write_bytes(b'{"changed": 1}')
    with pytest.raises(ModelArtifactError):
        reverify(artifact)


def test_adapter_binds_to_the_verified_artifact(cache, monkeypatch):
    artifact = verify_model_artifact(cache, "e5-small", REV)
    with pytest.raises(EncoderUnavailable, match="is not"):
        real_encoder("e5-small", REV2, artifact=artifact)                  # other revision
    make_fake_snapshot(cache, "bge-small-en", REV)
    bge = verify_model_artifact(cache, "bge-small-en", REV)
    with pytest.raises(EncoderUnavailable, match="is not"):
        real_encoder("e5-small", REV, artifact=bge)                         # other model
    enc = real_encoder("e5-small", REV, artifact=artifact)
    (artifact.directory / "modules.json").write_bytes(b"[1]")              # changed after verification
    with network_disabled():
        monkeypatch.setitem(sys.modules, "sentence_transformers", None)
        with pytest.raises(EncoderUnavailable, match="re-verification"):
            enc.load()


def test_cli_create_and_verify(tmp_path, capsys):
    make_fake_snapshot(tmp_path, "bge-small-en", REV, with_manifest=False)
    (tmp_path / "manifests").mkdir()
    args = ["--cache-root", str(tmp_path), "--model-key", "bge-small-en", "--revision", REV]
    assert cli(["create-model-manifest", *args]) == 0
    assert cli(["verify-model", *args]) == 0
    assert cli(["create-model-manifest", *args]) == 2                     # write-once
    assert "never overwritten" in capsys.readouterr().err
    path = snapshot_dir(tmp_path, "BAAI/bge-small-en-v1.5", REV) / "config.json"
    path.write_bytes(bytes(len(path.read_bytes())))                         # same size, different bytes
    assert cli(["verify-model", *args]) == 2
    assert "checksum mismatch: config.json" in capsys.readouterr().err


def test_mixed_case_file_names_are_ordered_by_path_string(tmp_path):
    """Regression (found on real snapshots): Windows Path ordering is case-insensitive; manifests use string order."""
    files = {"README.md": b"readme", "config.json": b"{}", "Zeta.txt": b"z", "alpha.txt": b"a",
             "1_Pooling/config.json": b"{}"}
    make_fake_snapshot(tmp_path, "e5-small", REV, files)
    manifest = create_model_manifest(tmp_path, "e5-small", REV, T0)
    assert [f.path for f in manifest.files] == sorted(files)
    assert verify_model_artifact(tmp_path, "e5-small", REV).file_count == 5
