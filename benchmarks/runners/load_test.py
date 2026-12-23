"""Load test: concurrent queries, optionally with concurrent
ingestion, reporting throughput and latency percentiles. The response cache is disabled.

    python -m benchmarks.runners.load_test                          # in-process, benchmark environment
    python -m benchmarks.runners.load_test --concurrency 16 --seconds 30 --ingest
    python -m benchmarks.runners.load_test --url http://localhost:8000   # against a running API (HTTP)

Report: benchmarks/reports/load_<timestamp>.json (+ printed summary). Numbers are only valid for
the machine, providers and backends they were measured on - the report records all three.
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from packages.answering.schemas import QueryRequest
from packages.core.config import REPO_ROOT
from packages.evaluation import metrics as M
from packages.evaluation.dataset import load
from packages.evaluation.runner import DATASET, REPORTS, git_sha


def _questions() -> list[tuple[str, str]]:
    return [(q.user, q.question) for q in load(DATASET)]


def run_inprocess(concurrency: int, seconds: float, ingest: bool) -> dict:
    import uuid

    from packages.evaluation.runner import prepare_env
    from packages.security.auth import load_user_context

    # own environment: the --ingest mode adds documents, which must never leak into benchmark runs
    env = prepare_env(REPO_ROOT / ".bench-load", embedder="hash", reuse=True)

    def ctx(_env, email):
        u = _env.seed_map["users"][email]
        with _env.c.db.session_scope() as s:
            return load_user_context(s, uuid.UUID(u["user_id"]), uuid.UUID(u["tenant_id"]))

    env.c.settings.query_cache_ttl_seconds = 0
    env.c.query_service.cache.ttl = 0
    users = {u for u, _ in _questions()}
    contexts = {u: ctx(env, u) for u in users}
    qs = _questions()

    def one(_):
        user, q = random.choice(qs)
        t0 = time.perf_counter()
        env.c.query_service.query(contexts[user], QueryRequest(question=q, persist=False))
        return (time.perf_counter() - t0) * 1000

    ingested = {"docs": 0, "seconds": 0.0}

    def ingest_loop(stop: threading.Event):
        from packages.evaluation.corpus import security_policy
        from packages.ingestion.service import upload_document

        admin = contexts["alice@acme.test"]
        i = 0
        while not stop.is_set():
            i += 1
            data = security_policy(3).replace(b"%%EOF", f"%% load {i} {time.time()}\n%%EOF".encode())
            t0 = time.perf_counter()
            upload_document(env.c, admin, io.BytesIO(data), filename=f"load_{i}.pdf", content_type=None)
            ingested["docs"] += 1
            ingested["seconds"] += time.perf_counter() - t0

    return _drive(one, concurrency, seconds, ingest_loop if ingest else None, ingested, mode="in-process")


def run_http(url: str, concurrency: int, seconds: float, ingest: bool = False) -> dict:
    import httpx

    client = httpx.Client(base_url=url, timeout=60)
    tokens = {}
    for user, _ in _questions():
        if user not in tokens:
            r = client.post("/v1/auth/dev-login", json={"email": user})
            r.raise_for_status()
            tokens[user] = r.json()["access_token"]
    qs = _questions()

    def one(_):
        user, q = random.choice(qs)
        t0 = time.perf_counter()
        r = client.post(
            "/v1/query",
            json={"question": q, "persist": False},
            headers={"Authorization": f"Bearer {tokens[user]}"},
        )
        r.raise_for_status()
        return (time.perf_counter() - t0) * 1000

    ingested = {"docs": 0, "seconds": 0.0}

    def ingest_loop(stop: threading.Event):
        """Uploads through the API; parsing/OCR/embedding happen in the worker containers."""
        from packages.evaluation.corpus import security_policy

        headers = {"Authorization": f"Bearer {tokens['alice@acme.test']}"}
        uploader = httpx.Client(base_url=url, timeout=120)
        i = 0
        while not stop.is_set():
            i += 1
            data = security_policy(3).replace(b"%%EOF", f"%% load {i} {time.time()}\n%%EOF".encode())
            t0 = time.perf_counter()
            r = uploader.post(
                "/v1/documents", headers=headers, files={"file": (f"load_{i}.pdf", data, "application/pdf")}
            )
            r.raise_for_status()
            job = r.json()["job_id"]
            while not stop.is_set():  # wait for the worker so the measured time covers full ingestion
                st = uploader.get(f"/v1/jobs/{job}", headers=headers).json()["state"]
                if st in ("READY", "DEAD_LETTER"):
                    break
                time.sleep(0.2)
            ingested["docs"] += 1
            ingested["seconds"] += time.perf_counter() - t0

    return _drive(one, concurrency, seconds, ingest_loop if ingest else None, ingested, mode=f"http {url}")


def _drive(fn, concurrency: int, seconds: float, background, ingested: dict, mode: str) -> dict:
    lat: list[float] = []
    errors = 0
    stop = threading.Event()
    bg = threading.Thread(target=background, args=(stop,), daemon=True) if background else None
    if bg:
        bg.start()
    deadline = time.perf_counter() + seconds
    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        while time.perf_counter() < deadline:
            futures = [pool.submit(fn, i) for i in range(concurrency)]
            for f in futures:
                try:
                    lat.append(f.result())
                except Exception:
                    errors += 1
    elapsed = time.perf_counter() - t_start
    stop.set()
    if bg:
        bg.join(timeout=60)
    return {
        "mode": mode,
        "concurrency": concurrency,
        "seconds": round(elapsed, 1),
        "queries": len(lat),
        "errors": errors,
        "throughput_qps": round(len(lat) / elapsed, 2),
        "latency_ms": {
            "p50": round(M.percentile(lat, 50), 1),
            "p95": round(M.percentile(lat, 95), 1),
            "p99": round(M.percentile(lat, 99), 1),
            "max": round(max(lat), 1) if lat else 0,
        },
        "concurrent_ingestion": {
            "documents": ingested.get("docs", 0),
            "avg_seconds_per_doc": round(ingested["seconds"] / ingested["docs"], 2)
            if ingested.get("docs")
            else None,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--ingest", action="store_true", help="upload documents continuously during the test")
    ap.add_argument("--url", default=None)
    args = ap.parse_args()
    res = (
        run_http(args.url, args.concurrency, args.seconds, args.ingest)
        if args.url
        else run_inprocess(args.concurrency, args.seconds, args.ingest)
    )
    res.update(
        {
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_sha": git_sha(),
            "machine": f"{platform.system()} {platform.machine()} / Python {platform.python_version()}",
        }
    )
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = Path(REPORTS / f"load_{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.json")
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))
    print(f"report: {out}")


if __name__ == "__main__":
    main()
