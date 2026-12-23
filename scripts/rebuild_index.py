"""Build a new index version next to the live one, smoke-check it and switch the alias.

    python -m scripts.rebuild_index --version v2            # e.g. after changing EMBEDDING_PROVIDER or CHUNKER
    python -m scripts.rebuild_index --version v2 --no-activate
    python -m scripts.rebuild_index --rollback chunks__v1

    python -m scripts.rebuild_index --rechunk               # after a chunker change (CHUNKER or code)
    python -m scripts.rebuild_index --reparse               # after a parser change (PIPELINE_VERSION) or
                                                            # to read charts with FIGURE_READER=ollama
    python -m scripts.rebuild_index --reparse --only <version id> ...   # only the documents it changes

Chunks are re-embedded from the database (embedding cache reused per model); no parsing or OCR.
`--rechunk` first re-chunks every document from its stored normalized model (still no parsing or
OCR); for a single document use POST /v1/documents/{id}/reindex. `--reparse` re-processes every
document from its original file (parsing and OCR included); both resume after an interruption.
"""

from __future__ import annotations

import argparse

from packages.core.config import get_settings
from packages.indexing.reindex import activate_collection, rebuild_index
from packages.runtime.container import Container


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="new index version label, e.g. v2")
    ap.add_argument("--no-activate", action="store_true")
    ap.add_argument("--rollback", help="physical collection to point the alias back to")
    ap.add_argument("--rechunk", action="store_true", help="re-chunk all documents in the live index")
    ap.add_argument("--reparse", action="store_true", help="re-parse all documents from their original files")
    ap.add_argument(
        "--only", nargs="+", metavar="VERSION_ID", help="with --reparse: only these document versions"
    )
    args = ap.parse_args()
    c = Container(get_settings())
    if args.rechunk:
        from packages.indexing.reindex import rechunk_all_versions

        jobs = rechunk_all_versions(c)
        queued = "" if c.settings.queue_backend == "inline" else " (queued for the workers)"
        print(f"re-chunked {len(jobs)} document versions with chunker {c.settings.chunker}{queued}")
        return
    if args.reparse:
        from packages.indexing.reindex import reparse_all_versions

        jobs = reparse_all_versions(c, version_ids=args.only)
        queued = "" if c.settings.queue_backend == "inline" else " (queued for the workers)"
        reader = c.settings.figure_reader
        print(
            f"re-parsed {len(jobs)} document versions (pipeline {c.settings.pipeline_version}, figure reader {reader}){queued}"
        )
        return
    if args.rollback:
        previous = activate_collection(c, args.rollback)
        print(f"alias {c.settings.index_alias}: {previous} -> {args.rollback}")
        return
    if not args.version:
        ap.error("--version is required")
    report = rebuild_index(c, args.version, activate=not args.no_activate)
    print(f"collection {report.collection}: {report.points}/{report.expected} points, checks {report.checks}")
    print(f"activated: {report.activated} (previous: {report.previous})")


if __name__ == "__main__":
    main()
