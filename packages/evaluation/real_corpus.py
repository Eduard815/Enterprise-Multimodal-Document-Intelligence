"""Real corpus: public documents from FinanceBench, MMLongBench-Doc, CUAD,
FUNSD and NIST, downloaded from their original sources and verified by SHA-256.

The files are never committed (licenses differ per source, see
`benchmarks/datasets/real_corpus_sources.json`). `build()` downloads them into a cache, takes the
selected members out of the CUAD/FUNSD archives, and writes `manifest.json` in the same format as
the generated demo corpus, so seeding, the benchmark runner and the UI use either corpus the same way.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

import httpx

from packages.core.config import REPO_ROOT
from packages.evaluation.corpus import USERS

SOURCES = REPO_ROOT / "benchmarks" / "datasets" / "real_corpus_sources.json"
DEFAULT_CACHE = REPO_ROOT / ".data" / "real_corpus" / "cache"
DEFAULT_OUT = REPO_ROOT / ".data" / "real_corpus" / "corpus"
MANIFEST_FIELDS = (
    "key",
    "file",
    "title",
    "tenant",
    "uploader",
    "acl",
    "effective_from",
    "family",
    "doc_type",
)


class CorpusIntegrityError(RuntimeError):
    """A file is missing (offline) or does not match its recorded SHA-256."""


def load_sources(path: Path = SOURCES) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _fetch(client: httpx.Client | None, url: str, dest: Path, sha: str) -> Path:
    """Return `dest` once it holds the expected bytes; download it only when needed."""
    if dest.exists() and sha256_file(dest) == sha:
        return dest
    if client is None:
        raise CorpusIntegrityError(f"{dest} is missing or changed and downloads are disabled (--offline)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    with client.stream("GET", url) as r:
        r.raise_for_status()
        with part.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    got = sha256_file(part)
    if got != sha:
        part.unlink(missing_ok=True)
        raise CorpusIntegrityError(
            f"{url}: SHA-256 {got} does not match the recorded {sha} (file changed upstream?)"
        )
    part.replace(dest)
    return dest


def build(
    out_dir: Path = DEFAULT_OUT,
    *,
    cache_dir: Path = DEFAULT_CACHE,
    offline: bool = False,
    log: Callable[[str], None] = lambda _msg: None,
) -> Path:
    """Materialize the corpus in `out_dir` and return the path of its manifest. Idempotent:
    files already present with the right hash are neither downloaded nor rewritten."""
    src = load_sources()
    out_dir.mkdir(parents=True, exist_ok=True)
    archives: dict[str, Path] = {}
    client = (
        None
        if offline
        else httpx.Client(follow_redirects=True, timeout=180, headers={"User-Agent": "edi-corpus-fetch/1.0"})
    )
    docs = []
    try:
        for d in src["documents"]:
            target = out_dir / d["file"]
            if target.exists() and sha256_file(target) == d["sha256"]:
                log(f"ok      {d['file']}")
            elif "archive" in d:
                name = d["archive"]
                if name not in archives:
                    a = src["archives"][name]
                    cached_zip = cache_dir / name / a["file"]
                    if not (cached_zip.exists() and sha256_file(cached_zip) == a["sha256"]):
                        log(f"fetch   {a['url']}")
                    archives[name] = _fetch(client, a["url"], cached_zip, a["sha256"])
                with zipfile.ZipFile(archives[name]) as z:
                    data = z.read(d["member"])  # only the listed member: no extractall, no path traversal
                if hashlib.sha256(data).hexdigest() != d["sha256"]:
                    raise CorpusIntegrityError(f"{name}:{d['member']} does not match its recorded SHA-256")
                target.write_bytes(data)
                log(f"extract {d['file']}")
            else:
                cached = cache_dir / d["dataset"] / Path(urlparse(d["url"]).path).name
                if not (cached.exists() and sha256_file(cached) == d["sha256"]):
                    log(f"fetch   {d['url']}")
                shutil.copyfile(_fetch(client, d["url"], cached, d["sha256"]), target)
                log(f"copy    {d['file']}")
            docs.append(
                {k: d[k] for k in MANIFEST_FIELDS} | {"dataset": d["dataset"], "notes": d.get("notes", "")}
            )
    finally:
        if client is not None:
            client.close()
    manifest = {
        "documents": docs,
        "users": USERS,
        "version_restrictions": {},
        "datasets": src["datasets"],
    }
    path = out_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path
