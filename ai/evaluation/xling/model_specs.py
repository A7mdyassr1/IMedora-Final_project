"""Embedding models under evaluation. Data only: nothing here loads, imports or downloads a model.

No production model is approved (`production_approved` is the constant False). Revisions are not chosen yet,
so they are None and `require_pinned_revision()` refuses to return one; any later stage that executes a model
must call it, and the run-manifest schema (results.py) accepts only a 40-character commit SHA.
"""
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai.evaluation.xling.constants import COMMIT_SHA_RE


class UnpinnedRevisionError(RuntimeError):
    """A model was about to be used without an immutable 40-character commit SHA."""


def validate_commit_sha(value: str) -> str:
    if not isinstance(value, str) or not COMMIT_SHA_RE.match(value):
        raise ValueError("model revision must be an immutable 40-character lowercase hex commit SHA "
                         "(branch names such as 'main' and tags are not accepted)")
    return value


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    name: str
    role: Literal["primary_candidate", "baseline"]
    revision: Optional[str] = None
    document_prefix: str
    query_prefix: str
    query_instruction: Optional[str] = None
    embedding_dim: int = Field(gt=0)
    max_seq_length: int = Field(gt=0)
    pooling: Literal["mean", "cls"]
    production_approved: Literal[False] = False

    @field_validator("revision")
    @classmethod
    def _revision_is_commit(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else validate_commit_sha(value)

    def require_pinned_revision(self) -> str:
        if self.revision is None:
            raise UnpinnedRevisionError(f"{self.name}: no pinned revision. Record a 40-character commit SHA "
                                        "(a human decision) before this model can be used.")
        return self.revision

    def with_revision(self, revision: str) -> "ModelSpec":
        return self.model_copy(update={"revision": validate_commit_sha(revision)})


E5_SMALL = ModelSpec(
    key="e5-small", name="intfloat/multilingual-e5-small", role="primary_candidate",
    document_prefix="passage: ", query_prefix="query: ", query_instruction=None,
    embedding_dim=384, max_seq_length=512, pooling="mean",
)
BGE_SMALL_EN = ModelSpec(
    key="bge-small-en", name="BAAI/bge-small-en-v1.5", role="baseline",
    document_prefix="", query_prefix="",
    query_instruction="Represent this sentence for searching relevant passages: ",
    embedding_dim=384, max_seq_length=512, pooling="cls",
)
MODEL_REGISTRY = {spec.key: spec for spec in (E5_SMALL, BGE_SMALL_EN)}
