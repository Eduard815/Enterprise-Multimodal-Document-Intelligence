"""Regression gate: the default configuration on the golden dataset must not
fall below the saved baseline minus tolerance, and ACL leakage must stay exactly 0."""

from __future__ import annotations

import json

import pytest

from packages.evaluation.dataset import load
from packages.evaluation.runner import (
    DATASET,
    DEFAULT_CONFIG_NAME,
    DEFAULT_CONFIGS,
    REPORTS,
    aggregate,
    evaluate_question,
)

pytestmark = [pytest.mark.regression, pytest.mark.slow]

BASELINE = REPORTS / "baseline_hash.json"
TOLERANCE = {
    "recall@5": 0.03,
    "mrr": 0.03,
    "ndcg@10": 0.03,
    "answer_correct": 0.05,
    "page_accuracy": 0.05,
    "citation_precision": 0.05,
    "abstention_recall": 0.0,
}


@pytest.mark.skipif(
    not BASELINE.exists(), reason="no saved baseline (run the benchmark with --save-baseline)"
)
def test_default_config_does_not_regress(demo_env):
    baseline = json.loads(BASELINE.read_text())
    cfg = next(c for c in DEFAULT_CONFIGS if c.name == DEFAULT_CONFIG_NAME)
    demo_env.c.query_service.cache.clear()
    records = [evaluate_question(demo_env, q, cfg) for q in load(DATASET)]
    current = aggregate(records)["overall"]
    assert current["acl_leaks"] == 0
    failures = []
    for metric, tol in TOLERANCE.items():
        if (
            metric in baseline["overall"]
            and metric in current
            and current[metric] < baseline["overall"][metric] - tol
        ):
            failures.append(
                f"{metric}: {current[metric]:.3f} < baseline {baseline['overall'][metric]:.3f} - {tol}"
            )
    assert not failures, "retrieval/answer regression:\n" + "\n".join(failures)
