import math

import pytest

from packages.evaluation import metrics as M
from packages.evaluation.dataset import SLICES, load
from packages.evaluation.runner import DATASET


def test_recall_mrr_ndcg_known_values():
    ranked = ["x", "a", "y", "b"]
    rel = {"a", "b"}
    assert M.recall_at_k(ranked, rel, 1) == 0.0
    assert M.recall_at_k(ranked, rel, 2) == 0.5
    assert M.recall_at_k(ranked, rel, 4) == 1.0
    assert M.mrr(ranked, rel) == 0.5
    dcg = 1 / math.log2(3) + 1 / math.log2(5)
    idcg = 1 / math.log2(2) + 1 / math.log2(3)
    assert M.ndcg_at_k(ranked, rel, 10) == pytest.approx(dcg / idcg)
    assert M.ndcg_at_k(["a", "b"], rel) == pytest.approx(1.0)


def test_prf_and_percentiles():
    assert M.precision_recall_f1(3, 1, 1) == pytest.approx((0.75, 0.75, 0.75))
    assert M.precision_recall_f1(0, 0, 0) == (0.0, 0.0, 0.0)
    assert M.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert M.percentile([5, 1, 3], 50) == 3


def test_golden_dataset_is_valid_and_covers_every_slice():
    qs = load(DATASET)
    assert len(qs) >= 50
    assert {q.slice for q in qs} == set(SLICES)
    for q in qs:
        if q.must_abstain is False:
            assert q.relevant, f"{q.id} answerable but has no ground truth"
        if q.slice == "acl":
            assert q.forbidden_docs
    assert {q.split for q in qs} == {"test", "validation"}
