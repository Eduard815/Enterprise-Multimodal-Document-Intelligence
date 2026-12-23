"""Abstention threshold calibration.

Sweeps (min_rerank, min_coverage[, min_dense]) on the *validation* split and picks the
combination that minimizes  false_answers * w_false + false_abstentions  (a false answer is
costlier than an unnecessary "insufficient evidence"). `min_dense` is only swept when the
environment uses a semantic embedder. The test split is never used for tuning.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from packages.evaluation.dataset import GoldenQuestion
from packages.evaluation.runner import BenchConfig, Env, evaluate_question


@dataclass
class CalibrationPoint:
    min_rerank: float
    min_coverage: float
    min_dense: float | None
    false_answers: int
    false_abstentions: int
    answer_accuracy: float
    cost: float


def calibrate(
    env: Env,
    questions: list[GoldenQuestion],
    *,
    w_false: float = 2.0,
    reranks=(0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4),
    coverages=(0.2, 0.25, 0.34, 0.4, 0.5, 0.6),
    denses=(0.6, 0.62, 0.64, 0.66, 0.68, 0.7, 0.75),
) -> tuple[CalibrationPoint, list[CalibrationPoint]]:
    s = env.c.settings
    orig = (s.abstain_min_rerank, s.abstain_min_coverage, s.abstain_min_dense)
    semantic = env.c.semantic_embedder
    if semantic:  # keep the grid small: the lexical thresholds around their calibrated values
        reranks, coverages = (0.15, 0.2, 0.25), (0.25, 0.34, 0.4)
    dense_grid: tuple = denses if semantic else (None,)
    cfg = BenchConfig("calibration", "hybrid", True)
    val = [q for q in questions if q.split == "validation" and q.must_abstain is not None]
    points: list[CalibrationPoint] = []
    try:
        for r, cov, dn in itertools.product(reranks, coverages, dense_grid):
            s.abstain_min_rerank, s.abstain_min_coverage = r, cov
            if dn is not None:
                s.abstain_min_dense = dn
            env.c.query_service.cache.clear()
            recs = [evaluate_question(env, q, cfg) for q in val]
            fa = sum(1 for x in recs if x.get("should_abstain") and not x["abstained"])
            fab = sum(1 for x in recs if x.get("should_abstain") is False and x["abstained"])
            acc = [1.0 if x["answer_correct"] else 0.0 for x in recs if "answer_correct" in x]
            points.append(
                CalibrationPoint(r, cov, dn, fa, fab, sum(acc) / len(acc) if acc else 0.0, fa * w_false + fab)
            )
    finally:
        s.abstain_min_rerank, s.abstain_min_coverage, s.abstain_min_dense = orig
        env.c.query_service.cache.clear()
    # tie-break: best answer accuracy, then the thresholds closest to the current defaults
    best = min(
        points,
        key=lambda p: (
            p.cost,
            -p.answer_accuracy,
            abs(p.min_rerank - orig[0])
            + abs(p.min_coverage - orig[1])
            + (abs(p.min_dense - orig[2]) if p.min_dense is not None else 0.0),
        ),
    )
    return best, points
