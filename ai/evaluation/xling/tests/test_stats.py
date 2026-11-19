"""Statistics: deterministic RNG, type-7 quantiles, paired bootstrap, Wilcoxon signed-rank (hand-computed)."""
import os
import subprocess
import sys

import pytest

from ai.evaluation.xling.constants import AI_PACKAGE_DIR, BOOTSTRAP_RESAMPLES, DEFAULT_SEED
from ai.evaluation.xling.determinism import SplitMix64, canonical_bytes, canonical_sha256, derive_seed
from ai.evaluation.xling.stats import mean_defined, paired_bootstrap, quantile_type7, wilcoxon_signed_rank


# ---- determinism ----------------------------------------------------------------------------------------------
def test_splitmix64_reference_vectors():
    rng = SplitMix64(0)
    assert [rng.next_u64() for _ in range(3)] == [0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F]


def test_below_and_shuffle_are_deterministic():
    a, b = SplitMix64(42), SplitMix64(42)
    assert [a.below(7) for _ in range(50)] == [b.below(7) for _ in range(50)]
    assert all(0 <= SplitMix64(i).below(3) < 3 for i in range(100))
    assert SplitMix64(1).shuffled(range(20)) == SplitMix64(1).shuffled(range(20))
    assert sorted(SplitMix64(1).shuffled(range(20))) == list(range(20))
    with pytest.raises(ValueError):
        SplitMix64(1).below(0)


def test_canonical_json():
    assert canonical_bytes({"b": 1, "a": "é"}) == '{"a":"é","b":1}'.encode("utf-8")
    assert canonical_sha256({"a": 1, "b": 2}) == canonical_sha256({"b": 2, "a": 1})
    with pytest.raises(ValueError):
        canonical_bytes({"x": float("nan")})
    assert derive_seed(1, "J1") != derive_seed(1, "J2") and derive_seed(1, "J1") == derive_seed(1, "J1")


# ---- quantiles ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("q,expected", [(0.0, 1.0), (0.25, 1.75), (0.5, 2.5), (0.75, 3.25), (1.0, 4.0)])
def test_quantile_type7_hand_computed(q, expected):
    assert quantile_type7([1.0, 2.0, 3.0, 4.0], q) == pytest.approx(expected)


# ---- bootstrap ------------------------------------------------------------------------------------------------
A = {"T1": 0.9, "T2": 0.4, "T3": 0.7, "T4": 0.2, "T5": 0.6}
B = {"T1": 0.5, "T2": 0.5, "T3": 0.3, "T4": 0.2, "T5": 0.1}


def test_bootstrap_observed_difference_and_metadata():
    r = paired_bootstrap(A, B, seed=11)
    assert r.observed_mean_diff == pytest.approx((0.4 - 0.1 + 0.4 + 0.0 + 0.5) / 5)
    assert r.n_topics == 5 and r.n_resamples == BOOTSTRAP_RESAMPLES == 10_000
    assert r.seed == 11 and r.confidence == 0.95
    assert r.ci_low <= r.observed_mean_diff <= r.ci_high


def test_bootstrap_is_reproducible_and_seed_sensitive():
    assert paired_bootstrap(A, B, seed=11) == paired_bootstrap(A, B, seed=11)
    assert paired_bootstrap(A, B, seed=11) != paired_bootstrap(A, B, seed=12)
    assert paired_bootstrap(A, B).seed == DEFAULT_SEED


def test_bootstrap_independent_of_input_order_and_process():
    reordered_a = dict(reversed(list(A.items())))
    assert paired_bootstrap(reordered_a, B, seed=3) == paired_bootstrap(A, B, seed=3)
    code = ("from ai.evaluation.xling.stats import paired_bootstrap as p;"
            f"r=p({A!r},{B!r},seed=3);print(repr((r.ci_low,r.ci_high)))")
    env = {**os.environ, "PYTHONHASHSEED": "12345"}
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True,
                         cwd=AI_PACKAGE_DIR.parent, env=env).stdout.strip()
    r = paired_bootstrap(A, B, seed=3)
    assert out == repr((r.ci_low, r.ci_high))


def test_bootstrap_constant_difference_has_degenerate_interval():
    r = paired_bootstrap({"a": 0.5, "b": 0.7, "c": 0.9}, {"a": 0.25, "b": 0.45, "c": 0.65}, seed=1)
    assert (r.ci_low, r.observed_mean_diff, r.ci_high) == pytest.approx((0.25, 0.25, 0.25))


def test_bootstrap_two_topic_hand_reasoned_interval():
    # differences {0, 1}: resample means are 0, 0.5, 1 with probability 1/4, 1/2, 1/4.
    # Both tails hold ~25% of mass, so the 2.5% / 97.5% quantiles are exactly 0 and 1.
    r = paired_bootstrap({"x": 1.0, "y": 1.0}, {"x": 1.0, "y": 0.0}, seed=5)
    assert (r.ci_low, r.ci_high) == (0.0, 1.0)


@pytest.mark.parametrize("a,b", [({"x": 1.0, "y": 1.0}, {"x": 1.0}), ({"x": 1.0, "y": None}, {"x": 1.0, "y": 1.0}),
                                 ({"x": 1.0}, {"x": 0.0})])
def test_bootstrap_rejects_unpaired_undefined_or_tiny_input(a, b):
    with pytest.raises(ValueError):
        paired_bootstrap(a, b)


def test_mean_defined_reports_exclusions():
    assert mean_defined({"a": 1.0, "b": None, "c": 0.0}) == (0.5, 1)


# ---- Wilcoxon -------------------------------------------------------------------------------------------------
def _w(diffs):
    return wilcoxon_signed_rank({f"t{i}": d for i, d in enumerate(diffs)}, {f"t{i}": 0.0 for i in range(len(diffs))})


def test_wilcoxon_all_positive_hand_computed():
    r = _w([1, 2, 3, 4, 5])          # W+ = 15, only 1 of 32 sign patterns is as extreme on each side
    assert (r.w_plus, r.w_minus, r.statistic, r.method) == (15, 0, 0, "exact")
    assert r.p_value == pytest.approx(2 / 32)


def test_wilcoxon_mixed_signs_hand_computed():
    r = _w([1, -2, 3, 4, -5, 6])     # W- = 2+5 = 7, W+ = 14; #subsets of {1..6} with sum <= 7 = 18
    assert (r.w_plus, r.w_minus) == (14, 7)
    assert r.p_value == pytest.approx(2 * 18 / 64)


def test_wilcoxon_ties_use_midranks_and_exact_conditional_distribution():
    r = _w([1, 1, -1])               # mid-ranks 2,2,2; W+ = 4; P(W+ >= 4) = 4/8 -> p = 1
    assert (r.w_plus, r.w_minus) == (4, 2)
    assert r.p_value == pytest.approx(1.0)


def test_wilcoxon_drops_zero_differences():
    r = _w([0, 1, 2, 3, 4, 5])
    assert r.n_topics == 6 and r.n_nonzero == 5 and r.p_value == pytest.approx(2 / 32)


def test_wilcoxon_all_zero_is_degenerate():
    r = _w([0, 0, 0])
    assert r.method == "degenerate" and r.p_value == 1.0


def test_wilcoxon_normal_approximation_for_large_n():
    balanced = [(-1) ** ((i % 4) in (1, 2)) * (i + 1) for i in range(60)]  # blocks (+,-,-,+): W+ = W-
    r = _w(balanced)
    assert r.method == "normal" and r.w_plus == r.w_minus and r.p_value == 1.0
    assert _w(list(range(1, 61))).p_value < 1e-6


def test_wilcoxon_matches_scipy_when_available():
    scipy_stats = pytest.importorskip("scipy.stats")
    for diffs in ([1, 2, 3, 4, 5], [1, -2, 3, 4, -5, 6], [0.3, -0.1, 0.25, 0.4, -0.05, 0.12, 0.33]):
        ours = _w(diffs).p_value
        theirs = scipy_stats.wilcoxon(diffs, method="exact").pvalue
        assert ours == pytest.approx(theirs, abs=1e-12)
