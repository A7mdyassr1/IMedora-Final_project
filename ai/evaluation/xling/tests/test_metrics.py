"""Metrics against hand-computed examples, and the documented handling of unjudged / undefined cases."""
import math

import pytest

from ai.evaluation.xling.metrics import (
    UnjudgedItemError, dcg, hit_at_k, mrr_at_k, ndcg_at_k, query_metrics, recall_at_k,
)

# Topic labels: a=3, b=2, c=0, d=1, e=2 -> relevant (grade >= 2) = {a, b, e}
LABELS = {"a": 3, "b": 2, "c": 0, "d": 1, "e": 2}
RANKED = ["c", "a", "d", "b"]


def test_ndcg_hand_computed():
    # gains 2^g - 1: c=0, a=7, d=1, b=3; discounts 1/log2(rank+1)
    dcg_hand = 0 / math.log2(2) + 7 / math.log2(3) + 1 / math.log2(4) + 3 / math.log2(5)
    # ideal from ALL labels, sorted 3,2,2,1,0 -> gains 7,3,3,1,0
    idcg_hand = 7 / math.log2(2) + 3 / math.log2(3) + 3 / math.log2(4) + 1 / math.log2(5) + 0 / math.log2(6)
    assert ndcg_at_k(RANKED, LABELS, 10) == pytest.approx(dcg_hand / idcg_hand, abs=1e-12)
    assert ndcg_at_k(RANKED, LABELS, 10) == pytest.approx(0.57362, abs=1e-5)  # 6.20853 / 10.82347
    assert dcg([3, 2]) == pytest.approx(7 + 3 / math.log2(3))


def test_ndcg_cutoff_uses_ideal_at_same_depth():
    # @2: DCG = 0 + 7/log2(3); IDCG@2 = 7 + 3/log2(3)
    assert ndcg_at_k(RANKED, LABELS, 2) == pytest.approx((7 / math.log2(3)) / (7 + 3 / math.log2(3)))


def test_perfect_ranking_is_one():
    assert ndcg_at_k(["a", "b", "e", "d", "c"], LABELS, 10) == pytest.approx(1.0)


def test_recall_hand_computed():
    assert recall_at_k(RANKED, LABELS, 10) == pytest.approx(2 / 3)   # a, b of {a, b, e}
    assert recall_at_k(RANKED, LABELS, 5) == pytest.approx(2 / 3)
    assert recall_at_k(RANKED, LABELS, 2) == pytest.approx(1 / 3)    # only a
    assert recall_at_k(RANKED, LABELS, 1) == 0.0


def test_mrr_and_hit_hand_computed():
    assert mrr_at_k(RANKED, LABELS, 10) == 0.5                        # first relevant (a) at rank 2
    assert mrr_at_k(["c", "d"], LABELS, 10) == 0.0
    assert hit_at_k(RANKED, LABELS, 5) == 1.0
    assert hit_at_k(RANKED, LABELS, 1) == 0.0


def test_grade_one_counts_for_ndcg_but_not_for_relevance():
    labels = {"x": 1, "y": 0}
    assert ndcg_at_k(["x", "y"], labels, 10) == pytest.approx(1.0)
    assert recall_at_k(["x", "y"], labels, 10) is None
    assert mrr_at_k(["x"], labels) is None and hit_at_k(["x"], labels, 5) is None


def test_unjudged_items_raise_never_count_as_irrelevant():
    with pytest.raises(UnjudgedItemError):
        ndcg_at_k(["c", "zz"], LABELS, 10)
    with pytest.raises(UnjudgedItemError):
        recall_at_k(["zz"], LABELS, 5)


def test_unjudged_item_below_cutoff_is_allowed():
    assert hit_at_k(["a", "zz"], LABELS, 1) == 1.0  # zz is rank 2, outside @1


def test_undefined_for_topics_without_relevant_or_positive_grades():
    zeros = {"c": 0, "d": 0}
    assert ndcg_at_k(["c", "d"], zeros, 10) is None
    assert recall_at_k(["c"], zeros, 10) is None


@pytest.mark.parametrize("ranked,labels,k", [(["a", "a"], LABELS, 10), (["a"], {"a": 4}, 10), (["a"], LABELS, 0)])
def test_invalid_inputs(ranked, labels, k):
    with pytest.raises(ValueError):
        ndcg_at_k(ranked, labels, k)


def test_query_metrics_bundle():
    values = query_metrics(RANKED, LABELS)
    assert set(values) == {"ndcg@10", "recall@10", "recall@5", "mrr@10", "hit@5"}
    assert values["mrr@10"] == 0.5 and values["hit@5"] == 1.0
