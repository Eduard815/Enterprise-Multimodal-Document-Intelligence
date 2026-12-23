"""Download the real document corpus (FinanceBench, MMLongBench-Doc, CUAD, FUNSD, NIST) and
verify every file against its recorded SHA-256.

    python -m scripts.fetch_real_corpus                 # -> .data/real_corpus/corpus (+ manifest.json)
    python -m scripts.fetch_real_corpus --offline       # only verify / rebuild from the local cache

Sources, licenses and the per-document tenant/ACL are in benchmarks/datasets/real_corpus_sources.json.
Nothing is downloaded into the repository itself (.data/ is git-ignored).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from packages.evaluation.real_corpus import DEFAULT_CACHE, DEFAULT_OUT, CorpusIntegrityError, build


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--cache", default=str(DEFAULT_CACHE))
    ap.add_argument("--offline", action="store_true", help="do not download; use the local cache only")
    args = ap.parse_args(argv)
    try:
        path = build(Path(args.out), cache_dir=Path(args.cache), offline=args.offline, log=print)
    except (CorpusIntegrityError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    manifest = json.loads(path.read_text(encoding="utf-8"))
    per = Counter(d["dataset"] for d in manifest["documents"])
    print(f"\n{len(manifest['documents'])} documents verified in {path.parent}")
    for name, n in per.items():
        info = manifest["datasets"][name]
        print(f"  {n:>2} x {info['name']}\n       license: {info['license']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
