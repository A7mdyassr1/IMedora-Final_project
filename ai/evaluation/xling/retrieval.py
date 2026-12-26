"""Deterministic cosine retrieval over an EvalIndex (Stage 3).

score(q, d) = dot(q, d) / (|q| |d|), computed in double precision over the float32 values stored in the index, in a
fixed order (pure Python, no BLAS, so results do not depend on the machine or thread count).
Ranking: score descending, ties broken by chunk_id ascending (stable and platform independent).
`min_score` may filter everything out: an empty result is a valid retrieval outcome and is returned as such.
`candidates` restricts the search to a set of chunk ids BEFORE ranking (production metadata filters).
"""
import math
from dataclasses import dataclass
from operator import mul
from typing import AbstractSet, Iterable, List, Optional, Sequence, Tuple

from ai.evaluation.xling.index import EvalIndex


@dataclass(frozen=True)
class Hit:
    rank: int
    chunk_id: str
    score: float


def rank_scores(scores: Iterable[Tuple[str, float]], top_k: int, min_score: Optional[float] = None) -> List[Hit]:
    if top_k < 1:
        raise ValueError("top_k must be >= 1")
    pairs = list(scores)
    if any(not math.isfinite(s) for _, s in pairs):
        raise ValueError("non-finite similarity score")
    if len({c for c, _ in pairs}) != len(pairs):
        raise ValueError("duplicate chunk_id in scores")
    if min_score is not None:
        pairs = [(c, s) for c, s in pairs if s >= min_score]
    pairs.sort(key=lambda p: (-p[1], p[0]))
    return [Hit(rank=i + 1, chunk_id=c, score=s) for i, (c, s) in enumerate(pairs[:top_k])]


def cosine_search(index: EvalIndex, query_vector: Sequence[float], top_k: int,
                  min_score: Optional[float] = None, candidates: Optional[AbstractSet[str]] = None) -> List[Hit]:
    if len(query_vector) != index.identity.embedding_dim:
        raise ValueError(f"query dimension {len(query_vector)} != index dimension {index.identity.embedding_dim}")
    q = tuple(float(x) for x in query_vector)
    q_norm = math.sqrt(sum(x * x for x in q))
    if q_norm == 0.0 or not math.isfinite(q_norm):
        raise ValueError("query vector has zero or non-finite norm")
    scores = ((cid, sum(map(mul, q, vec)) / (q_norm * norm))
              for cid, vec, norm in zip(index.chunk_ids, index.vectors, index.norms)
              if candidates is None or cid in candidates)
    return rank_scores(scores, top_k, min_score)
