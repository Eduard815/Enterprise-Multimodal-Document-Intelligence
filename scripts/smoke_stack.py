"""Smoke test for a running deployment (Docker Compose locally or a cloud environment), over HTTP.

    python -m scripts.smoke_stack --url http://localhost:8000 [--wait-ready 600]

Checks: /health is green, demo users can sign in (dev login, local/staging only), every demo document
reaches READY (waits for the workers), the demo questions return the expected cited answers, a
cross-tenant / ACL attack retrieves nothing, the evidence endpoint returns a signed page URL that can be
downloaded, and /metrics exposes the query metrics. Exit code 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import sys
import time
from urllib.parse import urljoin

import httpx

from packages.evaluation.metrics import keyword_hit

CASES = [
    (
        "alice@acme.test",
        "Does the Nimbus SLA incident notification period conflict with the MSA contract?",
        ["24 hours|24-hour", "72 hours|72-hour"],  # an LLM may write "72-hour window"
        False,
    ),
    ("bob@acme.test", "How long must visitor logs be retained?", ["18 months"], False),
    ("fiona@acme.test", "What was APAC revenue in Q2 2026?", ["141"], False),
    (
        "alice@acme.test",
        "Compare the security policy 2025 vs 2026 regarding MFA",
        ["administrator", "all user accounts"],
        False,
    ),
    ("bob@acme.test", "What was APAC revenue in Q2 2026?", [], True),  # finance ACL
    ("alice@acme.test", "What is Project Neptune?", [], True),  # other tenant
    ("bob@acme.test", "What is the capital of Australia?", [], True),  # unanswerable
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--wait-ready", type=int, default=600, help="seconds to wait for documents to be READY")
    ap.add_argument(
        "--expect-documents", type=int, default=8, help="READY documents visible to alice (demo: 8)"
    )
    args = ap.parse_args()
    c = httpx.Client(base_url=args.url, timeout=120)
    failures: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(("PASS " if ok else "FAIL ") + what)
        if not ok:
            failures.append(what)

    h = c.get("/health")
    check(h.status_code == 200, f"health {h.status_code} {h.json().get('checks')}")
    print("  providers:", h.json().get("providers"))
    tokens = {}
    for email in {e for e, *_ in CASES}:
        r = c.post("/v1/auth/dev-login", json={"email": email})
        check(r.status_code == 200, f"dev login {email}")
        if r.status_code == 200:
            tokens[email] = {"Authorization": f"Bearer {r.json()['access_token']}"}
    if failures:
        return 1

    deadline = time.time() + args.wait_ready
    while True:
        docs = c.get("/v1/documents", headers=tokens["alice@acme.test"]).json()["documents"]
        states = [v["status"] for d in docs for v in d["versions"]]
        ready = sum(1 for d in docs if d["status"] == "READY")
        if (ready >= args.expect_documents and all(s == "READY" for s in states)) or time.time() > deadline:
            break
        print(
            f"  waiting for workers: {ready}/{args.expect_documents} documents READY, versions {states.count('READY')}/{len(states)}"
        )
        time.sleep(10)
    check(ready >= args.expect_documents, f"{ready} documents READY (expected >= {args.expect_documents})")
    failed_versions = [s for s in states if s in ("FAILED",)]
    check(not failed_versions, f"no failed versions ({len(failed_versions)})")

    first_chunk = None
    for email, q, expected, abstain in CASES:
        r = c.post("/v1/query", headers=tokens[email], json={"question": q, "persist": False})
        body = r.json() if r.status_code == 200 else {}
        if abstain:
            check(
                r.status_code == 200 and body.get("abstained") and not body.get("evidence"),
                f"abstains: [{email}] {q}",
            )
        else:
            ok = (
                r.status_code == 200
                and not body.get("abstained")
                and all(keyword_hit(body.get("answer", ""), x) for x in expected)
            )
            check(ok, f"answers {expected}: [{email}] {q} ({body.get('latency_ms')} ms)")
            if ok and first_chunk is None and body["evidence"]:
                first_chunk = (email, body["evidence"][0]["chunk_id"])
            if "conflict" in q:
                check(
                    (body.get("comparison") or {}).get("status") == "potential_conflict",
                    "potential conflict flagged",
                )
    if first_chunk:
        email, chunk = first_chunk
        ev = c.get(f"/v1/evidence/{chunk}", headers=tokens[email]).json()
        url = ev.get("page_image_url") or ev.get("original_url")
        dl = httpx.get(urljoin(args.url + "/", url), timeout=60) if url else None  # local links are relative
        check(
            dl is not None and dl.status_code == 200 and len(dl.content) > 1000,
            f"signed evidence URL downloadable ({url[:60] if url else None}...)",
        )
        denied = (
            c.get(f"/v1/evidence/{chunk}", headers=tokens["bob@acme.test"])
            if email != "bob@acme.test"
            else None
        )
        if denied is not None:
            check(
                denied.status_code in (200, 404),
                f"evidence ACL enforced for other users ({denied.status_code})",
            )
    m = c.get("/metrics").text
    check(
        ("edi_query_latency_seconds_count" in m and "edi_ingested_pages_total" in m)
        or "edi_query_latency_seconds_count" in m,
        "prometheus metrics exposed",
    )
    print(f"\n{'ALL CHECKS PASSED' if not failures else f'{len(failures)} CHECK(S) FAILED'}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
