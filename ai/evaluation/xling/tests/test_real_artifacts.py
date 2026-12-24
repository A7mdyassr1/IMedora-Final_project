"""Stage 7.2 real model artifacts (OPT-IN: IMEDORA_XLING_REAL_MODELS=1; needs the verified local cache, NOT torch).
Every downloaded file is re-hashed, manifests must reproduce exactly, and tokenizer identity must match the pins."""
import json
import os
from pathlib import Path

import pytest

if os.environ.get("IMEDORA_XLING_REAL_MODELS") != "1":
    pytest.skip("real-model artifact checks are opt-in: set IMEDORA_XLING_REAL_MODELS=1", allow_module_level=True)

from ai.evaluation.xling.model_artifacts import (  # noqa: E402
    DEFAULT_MODEL_CACHE_DIR, manifest_reproduces, read_model_manifest, verify_model_artifact,
)
from ai.evaluation.xling.model_pins import MANIFEST_SHA256, PILOT_PINS, TOKENIZER_IDENTITY  # noqa: E402
from ai.evaluation.xling.network import network_disabled  # noqa: E402

CACHE = Path(os.environ.get("IMEDORA_XLING_MODEL_CACHE", str(DEFAULT_MODEL_CACHE_DIR)))


@pytest.fixture(params=sorted(PILOT_PINS))
def key(request):
    return request.param


def test_every_file_verifies_offline_and_manifest_matches_the_pin(key):
    with network_disabled():
        artifact = verify_model_artifact(CACHE, key, PILOT_PINS[key])
    assert artifact.manifest_sha256 == MANIFEST_SHA256[key]


def test_manifest_reproduces_exactly(key):
    assert manifest_reproduces(CACHE, key, PILOT_PINS[key])


def test_tokenizer_identity(key):
    manifest = read_model_manifest(CACHE, key, PILOT_PINS[key])
    hashes = {f.path: f.sha256 for f in manifest.files}
    expected = TOKENIZER_IDENTITY[key]
    for path, digest in expected["files"].items():
        assert hashes[path] == digest, path
    artifact = verify_model_artifact(CACHE, key, PILOT_PINS[key])
    tokenizer_config = json.loads((artifact.directory / "tokenizer_config.json").read_text(encoding="utf-8"))
    config = json.loads((artifact.directory / "config.json").read_text(encoding="utf-8"))
    assert tokenizer_config["tokenizer_class"] == expected["tokenizer_class"]
    assert tokenizer_config["model_max_length"] == expected["model_max_length"]
    assert config["vocab_size"] == expected["vocab_size"]
