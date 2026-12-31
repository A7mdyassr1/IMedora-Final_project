"""Paired statistics over topics (spec section 1.4). Pure Python, deterministic.

Paired bootstrap (primary):
  statistic  mean over topics of (a - b)
  resampling topics drawn with replacement, BOOTSTRAP_RESAMPLES (10,000) times, SplitMix64(seed)
  interval   percentile method; quantiles by linear interpolation between order statistics (Hyndman & Fan type 7)
  Topics are processed in sorted topic_id order, so the result depends only on the data and the seed.

Wilcoxon signed-rank (secondary):
  zero differences dropped (Wilcoxon's method); tied |d| receive mid-ranks
  two-sided p = min(1, 2 * min(P(W+ <= w+), P(W+ >= w+)))
  exact null distribution (conditional on the tie pattern, enumerated on doubled ranks) for n <= EXACT_MAX_N,
  otherwise the normal approximation with tie correction and continuity correction.
"""
import math
from dataclasses import dataclass
from statistics import fmean
from typing import List, Mapping, Optional, Sequence, Tuple

from ai.evaluation.xling.constants import BOOTSTRAP_CONFIDENCE, BOOTSTRAP_RESAMPLES, DEFAULT_SEED
from ai.evaluation.xling.determinism import SplitMix64

EXACT_MAX_N = 50


def _paired(a: Mapping[str, float], b: Mapping[str, float]) -> Tuple[List[str], List[float]]:
    if set(a) != set(b):
        raise ValueError(f"paired analysis needs the same topics on both sides; differing: {sorted(set(a) ^ set(b))[:5]}")
    topics = sorted(a)
    diffs = []
    for t in topics:
        if a[t] is None or b[t] is None:
            raise ValueError(f"topic {t} has an undefined value; exclude it explicitly before pairing")
        if not (math.isfinite(a[t]) and math.isfinite(b[t])):
            raise ValueError(f"topic {t} has a non-finite value")
        diffs.append(float(a[t]) - float(b[t]))
    return topics, diffs


def quantile_type7(sorted_values: Sequence[float], q: float) -> float:
    if not sorted_values:
        raise ValueError("no values")
    if not 0.0 <= q <= 1.0:
        raise ValueError("q must be in [0, 1]")
    h = (len(sorted_values) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (h - lo) * (sorted_values[hi] - sorted_values[lo])


@dataclass(frozen=True)
class BootstrapResult:
    n_topics: int
    observed_mean_diff: float
    ci_low: float
    ci_high: float
    confidence: float
    n_resamples: int
    seed: int
    method: str = "paired percentile bootstrap over topics, type-7 quantiles, SplitMix64"


def paired_bootstrap(a: Mapping[str, float], b: Mapping[str, float], *, seed: int = DEFAULT_SEED,
                     n_resamples: int = BOOTSTRAP_RESAMPLES, confidence: float = BOOTSTRAP_CONFIDENCE) -> BootstrapResult:
    _, diffs = _paired(a, b)
    n = len(diffs)
    if n < 2:
        raise ValueError("the bootstrap needs at least 2 paired topics")
    if n_resamples < 1 or not 0.0 < confidence < 1.0:
        raise ValueError("invalid n_resamples or confidence")
    rng = SplitMix64(seed)
    means = sorted(sum(diffs[rng.below(n)] for _ in range(n)) / n for _ in range(n_resamples))
    alpha = (1.0 - confidence) / 2.0
    return BootstrapResult(
        n_topics=n, observed_mean_diff=fmean(diffs),
        ci_low=quantile_type7(means, alpha), ci_high=quantile_type7(means, 1.0 - alpha),
        confidence=confidence, n_resamples=n_resamples, seed=int(seed),
    )


@dataclass(frozen=True)
class WilcoxonResult:
    n_topics: int
    n_nonzero: int
    w_plus: float
    w_minus: float
    statistic: float  # min(W+, W-)
    p_value: float
    method: str       # "exact" | "normal" | "degenerate"


def _midranks(values: Sequence[float]) -> List[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        mid = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = mid
        i = j + 1
    return ranks


def wilcoxon_signed_rank(a: Mapping[str, float], b: Mapping[str, float]) -> WilcoxonResult:
    _, diffs = _paired(a, b)
    nonzero = [d for d in diffs if d != 0.0]
    n = len(nonzero)
    if n == 0:
        return WilcoxonResult(len(diffs), 0, 0.0, 0.0, 0.0, 1.0, "degenerate")
    ranks = _midranks([abs(d) for d in nonzero])
    w_plus = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    w_minus = sum(r for r, d in zip(ranks, nonzero) if d < 0)

    if n <= EXACT_MAX_N:
        doubled = [int(round(2 * r)) for r in ranks]  # mid-ranks are multiples of 0.5
        total = sum(doubled)
        counts = [0] * (total + 1)
        counts[0] = 1
        for r in doubled:
            for s in range(total, r - 1, -1):
                counts[s] += counts[s - r]
        observed = int(round(2 * w_plus))
        all_cases = 2 ** n
        lower = sum(counts[: observed + 1]) / all_cases
        upper = sum(counts[observed:]) / all_cases
        p = min(1.0, 2.0 * min(lower, upper))
        method = "exact"
    else:
        mean = n * (n + 1) / 4.0
        tie_sizes = {}
        for r in ranks:
            tie_sizes[r] = tie_sizes.get(r, 0) + 1
        variance = n * (n + 1) * (2 * n + 1) / 24.0 - sum(t ** 3 - t for t in tie_sizes.values()) / 48.0
        z = (abs(w_plus - mean) - 0.5) / math.sqrt(variance) if variance > 0 else 0.0
        p = min(1.0, math.erfc(max(z, 0.0) / math.sqrt(2.0)))
        method = "normal"
    return WilcoxonResult(len(diffs), n, w_plus, w_minus, min(w_plus, w_minus), p, method)


def mean_defined(values: Mapping[str, Optional[float]]) -> Tuple[Optional[float], int]:
    """Mean over topics whose value is defined, and how many were excluded as undefined (reported, never hidden)."""
    defined = [v for v in values.values() if v is not None]
    return (fmean(defined) if defined else None), len(values) - len(defined)
