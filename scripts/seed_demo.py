"""Seed the configured environment with the demo tenants, users and corpus.

    python -m scripts.seed_demo            # generated demo corpus (synthetic, exact ground truth)
    python -m scripts.seed_demo --real     # real public documents (downloaded and verified on first use)

Both corpora use the same users (alice@acme.test, fiona@acme.test, lena@acme.test, gary@globex.test, ...).
Seeding adds documents to what is already in the database; to show only the real documents, start
from an empty data directory (DATA_DIR / DATABASE_URL in .env).
With QUEUE_BACKEND=redis the documents are queued and processed by the worker(s);
otherwise they are ingested inline.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from packages.core.config import REPO_ROOT, get_settings
from packages.db.migrate import upgrade_head
from packages.evaluation.seed import seed_all
from packages.runtime.container import Container


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="seed the real public-document corpus")
    ap.add_argument("--corpus", default=None, help="corpus directory (default depends on --real)")
    args = ap.parse_args()
    settings = get_settings()
    upgrade_head(settings.resolved_database_url)
    c = Container(settings)
    c.init_infra()
    if args.real:
        from packages.evaluation.real_corpus import DEFAULT_OUT, build

        corpus = Path(args.corpus) if args.corpus else DEFAULT_OUT
        build(corpus, log=print)
    else:
        from packages.evaluation.corpus import generate

        corpus = Path(args.corpus) if args.corpus else REPO_ROOT / ".data" / "demo_corpus"
        if not (corpus / "manifest.json").exists():
            generate(corpus)
    seed = seed_all(c, corpus, settings.data_dir / ("seed_map_real.json" if args.real else "seed_map.json"))
    for key, doc in seed["documents"].items():
        print(f"{key:26} {doc['state']:12} {doc['file']}")
    print("\nusers:", ", ".join(seed["users"]))


if __name__ == "__main__":
    main()
