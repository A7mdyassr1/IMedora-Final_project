"""Versioned result schemas (data shapes only; Stage 1 has no runner that produces them).

- RunManifest        imedora.xling.run/1               one per run (Layer A, B or C)
- RetrievalResult    imedora.xling.retrieval_result/1  one per (run, query) for Layers A and C
- PlannerOutput      imedora.xling.planner_output/1    one per (run, query, planner_repeat_id) for Layers B and C

Rules encoded here so later stages cannot drift:
  - the corpus block must carry the frozen corpus hash;
  - a model revision must be a 40-character commit SHA (no branch names, no "latest");
  - planner outputs keep their planner_repeat_id and prompt variant, so each repeat is evaluated independently;
  - a P1 (experimental) prompt run is never marked eligible for final gates.
"""
from datetime import datetime
from enum import Enum
from typing import Annotated, Dict, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from ai.evaluation.xling.constants import (
    CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_RELATIVE_PATH, CORPUS_SHA256, ID_PATTERN,
    PLANNER_OUTPUT_SCHEMA_VERSION, RETRIEVAL_RESULT_SCHEMA_VERSION, RUN_MANIFEST_SCHEMA_VERSION, SHA256_PATTERN,
)
from ai.evaluation.xling.model_specs import validate_commit_sha
from ai.evaluation.xling.prompt_variants import PromptVariantId, is_final_gate_prompt

Identifier = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
Sha256 = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Layer(str, Enum):
    A = "A"  # embedding-only
    B = "B"  # planner translation
    C = "C"  # end-to-end retrieval


class InputVariant(str, Enum):
    EN = "EN"
    AR = "AR"
    MIX = "MIX"
    AR_MT_EN = "AR_mt_en"
    MIX_MT_EN = "MIX_mt_en"
    AR_REF_EN = "AR_ref_en"


# ---------------------------------------------------------------------------------------------------------------
# Run manifest
# ---------------------------------------------------------------------------------------------------------------
class HarnessInfo(_Strict):
    git_commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
    dirty: bool
    stage: int = Field(ge=1)


class CorpusBlock(_Strict):
    path: Literal["ai/data/processed/chunks.json"] = CORPUS_RELATIVE_PATH  # type: ignore[assignment]
    sha256: Sha256
    chunk_count: int
    document_count: int

    @model_validator(mode="after")
    def _frozen(self) -> "CorpusBlock":
        if (self.sha256, self.chunk_count, self.document_count) != (CORPUS_SHA256, CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT):
            raise ValueError("run manifest corpus block does not describe the frozen evaluation corpus")
        return self


class DatasetBlock(_Strict):
    dataset_id: Identifier
    sha256: Sha256
    topic_count: int = Field(ge=1)
    scored_topic_ids: Tuple[Identifier, ...]
    synthetic: bool


class ModelBlock(_Strict):
    name: str
    revision: str
    embedding_dim: int = Field(gt=0)
    max_seq_length: int = Field(gt=0)
    pooling: Literal["mean", "cls"]
    normalize: bool

    @field_validator("revision")
    @classmethod
    def _pinned(cls, value: str) -> str:
        return validate_commit_sha(value)


class EncodingBlock(_Strict):
    document_prefix: str
    query_prefix: str
    query_instruction: Optional[str]
    batch_size: int = Field(ge=1)
    dtype: Literal["float32"]
    device: Literal["cpu", "cuda"]
    threads: int = Field(ge=1)


class QueryConfigBlock(_Strict):
    config_id: Identifier
    input_variant: InputVariant
    derived_from_run_id: Optional[Identifier] = None


class IndexBlock(_Strict):
    sha256: Sha256
    built_from_corpus_sha256: Sha256
    truncated_documents: int = Field(ge=0)
    truncated_chunk_ids: Tuple[str, ...] = ()
    build_seconds: float = Field(ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> "IndexBlock":
        if self.built_from_corpus_sha256 != CORPUS_SHA256:
            raise ValueError("index was not built from the frozen corpus")
        if self.truncated_documents != len(self.truncated_chunk_ids):
            raise ValueError("truncated_documents must equal the number of truncated_chunk_ids")
        return self


class LatencyBlock(_Strict):
    cold_first: float = Field(ge=0)
    p50: float = Field(ge=0)
    p95: float = Field(ge=0)
    p99: float = Field(ge=0)
    warmup_n: int = Field(ge=0)


class ResourceBlock(_Strict):
    model_load_s: float = Field(ge=0)
    peak_rss_mb: float = Field(ge=0)
    doc_encode_chunks_per_s: Optional[float] = Field(default=None, ge=0)
    query_latency_ms: LatencyBlock


class EnvironmentBlock(_Strict):
    python: str
    os: str
    cpu: str
    ram_gb: float = Field(ge=0)
    packages: Dict[str, str]


class PlannerBlock(_Strict):
    provider: str
    model: str
    model_version: Optional[str] = None
    temperature: float = Field(ge=0)
    prompt_variant: PromptVariantId
    prompt_sha256: Dict[str, Sha256]  # prompt file path -> sha256 at run time
    repeats: int = Field(ge=1)


class RunManifest(_Strict):
    schema_version: Literal["imedora.xling.run/1"]
    run_id: Identifier
    layer: Layer
    created_at: datetime
    harness: HarnessInfo
    corpus: CorpusBlock
    dataset: DatasetBlock
    model: Optional[ModelBlock] = None        # Layers A, C
    encoding: Optional[EncodingBlock] = None  # Layers A, C
    query_config: Optional[QueryConfigBlock] = None
    index: Optional[IndexBlock] = None
    planner: Optional[PlannerBlock] = None    # Layers B, C
    resources: Optional[ResourceBlock] = None
    environment: EnvironmentBlock
    top_k: int = Field(default=10, ge=1)
    seed: int
    eligible_for_final_gates: bool

    @model_validator(mode="after")
    def _layer_shape(self) -> "RunManifest":
        embeds = self.layer in (Layer.A, Layer.C)
        plans = self.layer in (Layer.B, Layer.C)
        if embeds and not (self.model and self.encoding and self.index and self.query_config):
            raise ValueError(f"layer {self.layer.value} needs model, encoding, index and query_config")
        if not embeds and (self.model or self.encoding or self.index):
            raise ValueError("layer B does not embed or search")
        if plans != (self.planner is not None):
            raise ValueError(f"layer {self.layer.value}: planner block {'required' if plans else 'not allowed'}")
        if self.eligible_for_final_gates:
            if self.dataset.synthetic:
                raise ValueError("a run on a synthetic dataset can never be eligible for final gates")
            if self.harness.dirty:
                raise ValueError("a run from a dirty working tree can never be eligible for final gates")
            if self.planner is not None and not is_final_gate_prompt(self.planner.prompt_variant):
                raise ValueError("a P1 (experimental prompt) run can never be eligible for final gates")
        return self


# ---------------------------------------------------------------------------------------------------------------
# Per-query records
# ---------------------------------------------------------------------------------------------------------------
class RankedChunk(_Strict):
    rank: int = Field(ge=1)
    chunk_id: str
    document_id: str
    page: Optional[int] = None
    score: float


class LatencyMs(_Strict):
    embed: float = Field(ge=0)
    search: float = Field(ge=0)
    total: float = Field(ge=0)


class RetrievalResult(_Strict):
    schema_version: Literal["imedora.xling.retrieval_result/1"]
    run_id: Identifier
    config_id: Identifier
    topic_id: Identifier
    query_id: Identifier
    variant: InputVariant
    derivation_id: Optional[Identifier] = None       # set for *_mt_en / AR_ref_en inputs
    planner_repeat_id: Optional[int] = Field(default=None, ge=1)  # Layer C
    search_call_index: Optional[int] = Field(default=None, ge=0)  # Layer C: position of the call in tool_calls
    query_text_sha256: Sha256
    embedded_text_sha256: Sha256                     # prefix/instruction + query text
    query_tokens: int = Field(ge=0)
    query_truncated: bool
    results: Tuple[RankedChunk, ...]
    latency_ms: LatencyMs

    @model_validator(mode="after")
    def _ranks(self) -> "RetrievalResult":
        if [r.rank for r in self.results] != list(range(1, len(self.results) + 1)):
            raise ValueError("ranks must be 1..n in order")
        if len({r.chunk_id for r in self.results}) != len(self.results):
            raise ValueError("duplicate chunk in a ranking")
        derived = self.variant in (InputVariant.AR_MT_EN, InputVariant.MIX_MT_EN, InputVariant.AR_REF_EN)
        if derived != (self.derivation_id is not None):
            raise ValueError("derivation_id is required exactly for derived input variants")
        return self


class PlannerOutput(_Strict):
    schema_version: Literal["imedora.xling.planner_output/1"]
    run_id: Identifier
    topic_id: Identifier
    query_id: Identifier
    source_variant: Literal["EN", "AR", "MIX"]
    planner_repeat_id: int = Field(ge=1)
    prompt_variant: PromptVariantId
    tool_called: bool
    search_arguments: Optional[Dict[str, object]] = None
    emitted_query: Optional[str] = None
    emitted_query_sha256: Optional[Sha256] = None
    output_contains_arabic: Optional[bool] = None
    concepts_preserved: Tuple[str, ...] = ()
    concepts_missing: Tuple[str, ...] = ()
    entities_preserved: Tuple[str, ...] = ()
    entities_missing: Tuple[str, ...] = ()
    latency_ms: float = Field(ge=0)
    input_tokens: Optional[int] = Field(default=None, ge=0)
    output_tokens: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> "PlannerOutput":
        if self.tool_called != (self.emitted_query is not None):
            raise ValueError("emitted_query is present exactly when the search tool was called")
        if (self.emitted_query is None) != (self.emitted_query_sha256 is None):
            raise ValueError("emitted_query and emitted_query_sha256 go together")
        if set(self.concepts_preserved) & set(self.concepts_missing):
            raise ValueError("a concept cannot be both preserved and missing")
        if set(self.entities_preserved) & set(self.entities_missing):
            raise ValueError("an entity cannot be both preserved and missing")
        return self


SCHEMA_VERSIONS = {
    "run_manifest": RUN_MANIFEST_SCHEMA_VERSION,
    "retrieval_result": RETRIEVAL_RESULT_SCHEMA_VERSION,
    "planner_output": PLANNER_OUTPUT_SCHEMA_VERSION,
}
