"""Model revision pinning, prompt-variant policy (P0 production / P1 experimental) and result schemas."""
import hashlib

import pytest
from pydantic import ValidationError

from ai.evaluation.xling.constants import CORPUS_SHA256
from ai.evaluation.xling.model_specs import BGE_SMALL_EN, E5_SMALL, MODEL_REGISTRY, ModelSpec, UnpinnedRevisionError
from ai.evaluation.xling.prompt_variants import P0, P1, PromptVariant, PromptVariantId, is_final_gate_prompt
from ai.evaluation.xling.results import PlannerOutput, RetrievalResult, RunManifest

SHA40 = "a" * 40


# ---- models ---------------------------------------------------------------------------------------------------
def test_registry_models_are_unpinned_and_unapproved():
    assert set(MODEL_REGISTRY) == {"e5-small", "bge-small-en"}
    for spec in MODEL_REGISTRY.values():
        assert spec.revision is None and spec.production_approved is False
        with pytest.raises(UnpinnedRevisionError):
            spec.require_pinned_revision()


def test_prefixes_match_spec():
    assert (E5_SMALL.document_prefix, E5_SMALL.query_prefix, E5_SMALL.query_instruction) == ("passage: ", "query: ", None)
    assert BGE_SMALL_EN.document_prefix == "" and BGE_SMALL_EN.query_prefix == ""
    assert BGE_SMALL_EN.query_instruction == "Represent this sentence for searching relevant passages: "


@pytest.mark.parametrize("revision", ["main", "v1.0", "A" * 40, "a" * 39, "a" * 41, "g" * 40, ""])
def test_mutable_or_malformed_revisions_rejected(revision):
    with pytest.raises((ValueError, ValidationError)):
        E5_SMALL.with_revision(revision)


def test_commit_sha_accepted():
    assert E5_SMALL.with_revision(SHA40).require_pinned_revision() == SHA40


def test_model_cannot_be_marked_production_approved():
    with pytest.raises(ValidationError):
        ModelSpec(**{**E5_SMALL.model_dump(), "production_approved": True})


# ---- prompt variants ------------------------------------------------------------------------------------------
def test_p0_is_unchanged_production_and_p1_experimental_only():
    assert P0.production and P0.eligible_for_final_gates
    assert P0.prompt_files == ("ai/prompts/chatbot/system.md", "ai/prompts/chatbot/plan.md")
    assert not P1.production and not P1.eligible_for_final_gates and P1.prompt_files == ()
    assert is_final_gate_prompt(PromptVariantId.P0) and not is_final_gate_prompt(PromptVariantId.P1)


@pytest.mark.parametrize("kwargs", [
    dict(id=PromptVariantId.P1, description="x", production=False, eligible_for_final_gates=True),
    dict(id=PromptVariantId.P1, description="x", production=True, eligible_for_final_gates=False),
    dict(id=PromptVariantId.P1, description="x", production=False, eligible_for_final_gates=False,
         prompt_files=("ai/prompts/chatbot/plan.md",)),
    dict(id=PromptVariantId.P0, description="x", production=True, eligible_for_final_gates=True,
         modifies_production_prompts=True),
])
def test_prompt_policy_cannot_be_bent(kwargs):
    with pytest.raises(ValidationError):
        PromptVariant(**kwargs)


# ---- run manifest ---------------------------------------------------------------------------------------------
def _manifest(**overrides) -> dict:
    base = {
        "schema_version": "imedora.xling.run/1", "run_id": "RUN-1", "layer": "B",
        "created_at": "2026-11-19T00:00:00Z",
        "harness": {"git_commit": SHA40, "dirty": False, "stage": 1},
        "corpus": {"sha256": CORPUS_SHA256, "chunk_count": 4372, "document_count": 8},
        "dataset": {"dataset_id": "pilot-v1", "sha256": "b" * 64, "topic_count": 18,
                    "scored_topic_ids": ["T01"], "synthetic": False},
        "planner": {"provider": "x", "model": "y", "temperature": 0.0, "prompt_variant": "P0",
                    "prompt_sha256": {"ai/prompts/chatbot/plan.md": "c" * 64}, "repeats": 3},
        "environment": {"python": "3.13", "os": "x", "cpu": "x", "ram_gb": 16, "packages": {}},
        "seed": 1, "eligible_for_final_gates": True,
    }
    base.update(overrides)
    return base


def test_valid_layer_b_manifest():
    assert RunManifest.model_validate(_manifest()).planner.repeats == 3


def test_p1_run_never_final_gate_eligible():
    m = _manifest()
    m["planner"]["prompt_variant"] = "P1"
    with pytest.raises(ValidationError, match="P1"):
        RunManifest.model_validate(m)
    m["eligible_for_final_gates"] = False
    assert RunManifest.model_validate(m).planner.prompt_variant is PromptVariantId.P1


def test_synthetic_or_dirty_run_never_final_gate_eligible():
    m = _manifest()
    m["dataset"]["synthetic"] = True
    with pytest.raises(ValidationError, match="synthetic"):
        RunManifest.model_validate(m)
    m = _manifest()
    m["harness"]["dirty"] = True
    with pytest.raises(ValidationError, match="dirty"):
        RunManifest.model_validate(m)


def test_manifest_must_describe_frozen_corpus():
    m = _manifest()
    m["corpus"]["sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="frozen evaluation corpus"):
        RunManifest.model_validate(m)


def test_layer_a_needs_pinned_model_and_index():
    m = _manifest(layer="A", planner=None)
    with pytest.raises(ValidationError, match="needs model"):
        RunManifest.model_validate(m)
    m.update(
        model={"name": "intfloat/multilingual-e5-small", "revision": "main", "embedding_dim": 384,
               "max_seq_length": 512, "pooling": "mean", "normalize": True},
        encoding={"document_prefix": "passage: ", "query_prefix": "query: ", "query_instruction": None,
                  "batch_size": 32, "dtype": "float32", "device": "cpu", "threads": 4},
        query_config={"config_id": "A7", "input_variant": "AR"},
        index={"sha256": "d" * 64, "built_from_corpus_sha256": CORPUS_SHA256, "truncated_documents": 0,
               "build_seconds": 1.0},
    )
    with pytest.raises(ValidationError, match="40-character"):
        RunManifest.model_validate(m)
    m["model"]["revision"] = SHA40
    assert RunManifest.model_validate(m).model.revision == SHA40


# ---- per-query records ----------------------------------------------------------------------------------------
def _planner_output(**overrides) -> dict:
    q = "MAGNETOM MRI room safety checks"
    base = {"schema_version": "imedora.xling.planner_output/1", "run_id": "RUN-1", "topic_id": "T01",
            "query_id": "T01-AR", "source_variant": "AR", "planner_repeat_id": 2, "prompt_variant": "P0",
            "tool_called": True, "emitted_query": q, "emitted_query_sha256": hashlib.sha256(q.encode()).hexdigest(),
            "latency_ms": 10.0}
    base.update(overrides)
    return base


def test_planner_output_keeps_repeat_id():
    assert PlannerOutput.model_validate(_planner_output()).planner_repeat_id == 2
    with pytest.raises(ValidationError):
        PlannerOutput.model_validate(_planner_output(planner_repeat_id=0))
    with pytest.raises(ValidationError, match="emitted_query"):
        PlannerOutput.model_validate(_planner_output(tool_called=False))


def test_retrieval_result_rank_rules():
    base = {"schema_version": "imedora.xling.retrieval_result/1", "run_id": "RUN-1", "config_id": "A9",
            "topic_id": "T01", "query_id": "T01-AR", "variant": "AR_mt_en", "derivation_id": "T01-AR-MT-R1-P0",
            "query_text_sha256": "e" * 64, "embedded_text_sha256": "f" * 64, "query_tokens": 9,
            "query_truncated": False,
            "results": [{"rank": 1, "chunk_id": "c1", "document_id": "d", "page": 1, "score": 0.9},
                        {"rank": 2, "chunk_id": "c2", "document_id": "d", "page": 2, "score": 0.8}],
            "latency_ms": {"embed": 1, "search": 1, "total": 2}}
    RetrievalResult.model_validate(base)
    with pytest.raises(ValidationError, match="derivation_id"):
        RetrievalResult.model_validate({**base, "derivation_id": None})
    bad = {**base, "results": [base["results"][1], base["results"][0]]}
    with pytest.raises(ValidationError, match="ranks"):
        RetrievalResult.model_validate(bad)
