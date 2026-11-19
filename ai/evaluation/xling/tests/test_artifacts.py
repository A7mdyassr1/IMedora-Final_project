"""Write-once artifact export: exclusive create, never inside ai/, hash re-verified on read."""
import json

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.artifacts import ArtifactWriteError, read_frozen, write_frozen
from ai.evaluation.xling.constants import AI_PACKAGE_DIR, DEFAULT_ARTIFACT_DIR
from ai.evaluation.xling.pooling import PoolManifest, build_pool
from ai.evaluation.xling.tests.builders import T0, two_runs


@pytest.fixture
def pool(loaded, corpus):
    return build_pool("SYN-POOL-1", T0, loaded, corpus, two_runs(loaded, corpus))


def test_round_trip_preserves_hash(tmp_path, pool):
    path = write_frozen(tmp_path / "pool.json", pool)
    assert read_frozen(path, PoolManifest) == pool


def test_never_overwrites(tmp_path, pool):
    write_frozen(tmp_path / "pool.json", pool)
    with pytest.raises(ArtifactWriteError, match="never overwritten"):
        write_frozen(tmp_path / "pool.json", pool)


def test_refuses_ai_tree_and_missing_parent(tmp_path, pool):
    for target in (AI_PACKAGE_DIR / "data" / "processed" / "pool.json",
                   AI_PACKAGE_DIR / "evaluation" / "xling" / "pool.json"):
        with pytest.raises(ArtifactWriteError, match="inside the ai/ package tree"):
            write_frozen(target, pool)
        assert not target.exists()
    with pytest.raises(ArtifactWriteError, match="parent directory does not exist"):
        write_frozen(tmp_path / "missing" / "pool.json", pool)


def test_tampered_file_fails_on_read(tmp_path, pool):
    path = write_frozen(tmp_path / "pool.json", pool)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["topics"][0]["empty_result_run_ids"] = ["R-INSERTED"]
    edited = tmp_path / "edited.json"
    edited.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        read_frozen(edited, PoolManifest)


def test_default_workspace_is_repo_root_outside_ai():
    assert DEFAULT_ARTIFACT_DIR.name == "evaluation-artifacts"
    assert DEFAULT_ARTIFACT_DIR.parent == AI_PACKAGE_DIR.parent
    assert AI_PACKAGE_DIR not in DEFAULT_ARTIFACT_DIR.parents
