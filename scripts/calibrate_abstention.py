"""Calibrate abstention thresholds on the validation split.

    python -m scripts.calibrate_abstention [--embedder hash|fastembed] [--corpus demo|real] [--reuse]

Prints the recommended ABSTAIN_MIN_RERANK / ABSTAIN_MIN_COVERAGE (put them in .env).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from packages.core.config import REPO_ROOT
from packages.evaluation.calibration import calibrate
from packages.evaluation.dataset import load
from packages.evaluation.runner import DATASETS, prepare_env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", default="hash", choices=["hash", "fastembed"])
    ap.add_argument("--corpus", default="demo", choices=["demo", "real"])
    ap.add_argument("--workdir", default=str(REPO_ROOT / ".bench"))
    ap.add_argument("--reuse", action="store_true")
    args = ap.parse_args()
    env = prepare_env(Path(args.workdir), embedder=args.embedder, reuse=args.reuse, corpus_name=args.corpus)
    best, points = calibrate(env, load(DATASETS[args.corpus]))
    print("min_rerank  min_coverage  min_dense  false_answers  false_abstentions  answer_acc  cost")
    for p in sorted(points, key=lambda p: p.cost)[:10]:
        print(
            f"{p.min_rerank:>10.2f}  {p.min_coverage:>12.2f}  {p.min_dense!s:>9}  {p.false_answers:>13}  "
            f"{p.false_abstentions:>17}  {p.answer_accuracy:>10.2f}  {p.cost:.1f}"
        )
    dense = f" ABSTAIN_MIN_DENSE={best.min_dense}" if best.min_dense is not None else ""
    print(
        f"\nrecommended: ABSTAIN_MIN_RERANK={best.min_rerank} ABSTAIN_MIN_COVERAGE={best.min_coverage}{dense}"
    )


if __name__ == "__main__":
    main()
