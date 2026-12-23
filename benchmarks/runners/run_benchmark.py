"""Run the golden-dataset benchmark.

python -m benchmarks.runners.run_benchmark                      # all default configs, hash embeddings
python -m benchmarks.runners.run_benchmark --embedder fastembed # semantic embeddings (downloads ONNX model once)
python -m benchmarks.runners.run_benchmark --configs hybrid+rerank --save-baseline
python -m benchmarks.runners.run_benchmark --cross-encoder      # adds a cross-encoder reranker config
python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --configs hybrid+rerank
                                                                # real public documents + golden_real_v1
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from packages.core.config import REPO_ROOT
from packages.evaluation.runner import (
    DEFAULT_CONFIG_NAME,
    DEFAULT_CONFIGS,
    REPORTS,
    BenchConfig,
    report_suffix,
    run_benchmark,
    to_markdown,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", default="hash", choices=["hash", "fastembed"])
    ap.add_argument(
        "--llm",
        default="extractive",
        choices=["extractive", "ollama"],
        help="answer generator (ollama = self-hosted Qwen 3.5, model from OLLAMA_MODEL)",
    )
    ap.add_argument(
        "--corpus",
        default="demo",
        choices=["demo", "real"],
        help="demo = generated corpus + golden_v1; real = public documents (FinanceBench, MMLongBench-Doc, "
        "CUAD, FUNSD, NIST) + golden_real_v1, downloaded on first use",
    )
    ap.add_argument("--configs", default="", help="comma separated config names (default: all)")
    ap.add_argument("--tag", default="", help="suffix for report/baseline names, e.g. runpod")
    ap.add_argument(
        "--cross-encoder", action="store_true", help="add a hybrid + cross-encoder reranker configuration"
    )
    ap.add_argument("--split", default=None, choices=[None, "test", "validation"])
    ap.add_argument("--workdir", default=str(REPO_ROOT / ".bench"))
    ap.add_argument("--reuse", action="store_true", help="reuse an already ingested benchmark environment")
    ap.add_argument("--save-baseline", action="store_true")
    args = ap.parse_args(argv)

    configs = list(DEFAULT_CONFIGS)
    if args.cross_encoder:
        configs.append(BenchConfig("hybrid+cross-encoder", "hybrid", True, reranker="cross-encoder"))
    if args.configs:
        wanted = {c.strip() for c in args.configs.split(",")}
        configs = [c for c in configs if c.name in wanted]
    report = run_benchmark(
        Path(args.workdir),
        configs,
        embedder=args.embedder,
        llm=args.llm,
        split=args.split,
        reuse=args.reuse,
        corpus_name=args.corpus,
        tag=args.tag,
    )
    print(to_markdown(report))
    print(f"report: {report.get('report_path')}")
    if args.save_baseline:
        default = report["summary"].get(DEFAULT_CONFIG_NAME)
        if default is None:
            print("baseline not saved: default config not in this run", file=sys.stderr)
            return 1
        res = next(r for r in report["results"] if r["config"]["name"] == DEFAULT_CONFIG_NAME)
        baseline = {
            "created_at": report["created_at"],
            "git_sha": report["git_sha"],
            "dataset_version": report["dataset_version"],
            "embedder": report["environment"]["embedder"],
            "config": res["config"],
            "overall": default,
            "slices": res["metrics"]["slices"],
            "source_report": Path(report["report_path"]).name if report.get("report_path") else None,
        }
        name = f"baseline_{report_suffix(args.corpus, args.embedder, args.llm, args.tag)}"
        (REPORTS / f"{name}.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")
        if report.get("report_path"):
            shutil.copy(report["report_path"].replace(".json", ".md"), REPORTS / f"{name}.md")
        print(f"baseline saved: {REPORTS / f'{name}.json'}")
    leaks = sum(m.get("acl_leaks", 0) for m in report["summary"].values())
    if leaks:
        print(f"ACL LEAKAGE DETECTED: {leaks}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
