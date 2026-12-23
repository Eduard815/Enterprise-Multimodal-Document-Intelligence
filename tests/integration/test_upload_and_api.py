"""Upload -> job row -> storage object -> READY; API contracts; duplicate policy; versions."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.main import create_app
from packages.db.models import AuditEvent, Chunk, DocumentVersion, IngestionJob, JobEvent
from packages.security.auth import issue_token
from tests.conftest import simple_pdf, upload

pytestmark = pytest.mark.integration

POLICY = [
    [
        ("h1", "Access Policy (AP-77)"),
        ("h2", "1. MFA"),
        ("p", "Multi-factor authentication is required for all staff accounts."),
    ],
    [("h2", "2. Incidents"), ("p", "Security incidents must be reported within 4 hours of discovery.")],
]


@pytest.fixture
def client(container, users):
    app = create_app(container.settings, container=container, migrate=False)
    with TestClient(app) as c:
        yield c


def auth(container, users, email):
    u = users[email]
    return {
        "Authorization": f"Bearer {issue_token(container.settings.jwt_secret, u.user_id, u.tenant_id, 600)}"
    }


def test_health_and_metrics(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["checks"] == {
        "database": "ok",
        "index": "ok",
        "object_storage": "ok",
        "queue": "ok",
    }
    assert "edi_query_latency_seconds" in client.get("/metrics").text


def test_benchmarks_endpoint_separates_reports_baselines_and_load_tests(client, container, users):
    body = client.get("/v1/benchmarks", headers=auth(container, users, "viewer@acme.test")).json()
    assert set(body) == {"reports", "baselines", "load_tests", "experiments"}
    assert all(not r["file"].startswith(("baseline_", "load_")) for r in body["reports"])
    assert all(b["file"].startswith("baseline_") for b in body["baselines"])


def test_upload_returns_202_and_job_reaches_ready(client, container, users):
    h = auth(container, users, "admin@acme.test")
    pdf = simple_pdf(POLICY)
    r = client.post(
        "/v1/documents",
        headers=h,
        files={"file": ("policy.pdf", pdf, "application/pdf")},
        data={"title": "Access Policy", "effective_from": "2026-01-01"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert set(body) >= {"document_id", "version_id", "job_id", "status"}
    job = client.get(f"/v1/jobs/{body['job_id']}", headers=h).json()
    assert job["state"] == "READY" and job["progress"] == 1.0 and job["retry_count"] == 0
    states = [e["to"] for e in job["events"]]
    assert states == ["QUEUED", "PARSING", "NORMALIZING", "CHUNKING", "EMBEDDING", "INDEXING", "READY"]
    with container.db.session_scope() as s:
        v = s.get(DocumentVersion, __import__("uuid").UUID(body["version_id"]))
        assert v.status == "READY" and v.page_count == 2 and v.parser_route == "LOCAL_PARSE"
        assert container.storage.exists(v.storage_key)  # immutable original stored
        assert v.storage_key.startswith(
            f"tenants/{v.tenant_id}/documents/{v.document_id}/versions/{v.id}/original/"
        )
        assert s.scalars(select(Chunk).where(Chunk.version_id == v.id)).first() is not None
        assert s.scalars(select(AuditEvent).where(AuditEvent.action == "upload")).first() is not None
    # duplicate policy: same bytes, same tenant -> 200 + existing ids
    r2 = client.post("/v1/documents", headers=h, files={"file": ("copy.pdf", pdf, "application/pdf")})
    assert r2.status_code == 200 and r2.json()["duplicate"] and r2.json()["version_id"] == body["version_id"]


def test_query_returns_page_citation_and_evidence_endpoint(client, container, users):
    h = auth(container, users, "admin@acme.test")
    client.post(
        "/v1/documents", headers=h, files={"file": ("policy.pdf", simple_pdf(POLICY), "application/pdf")}
    )
    r = client.post(
        "/v1/query",
        headers=h,
        json={"question": "Within how many hours must security incidents be reported?"},
    )
    assert r.status_code == 200
    out = r.json()
    assert not out["abstained"], out
    assert "4 hours" in out["answer"] and "[S1]" in out["answer"]
    ev = out["evidence"][0]
    assert ev["page"] == 2 and ev["locator"]["bbox"] and ev["section"].endswith("2. Incidents")
    assert (
        out["trace_id"]
        and "dense_search" in out["latency_breakdown"]
        and "generation" in out["latency_breakdown"]
    )
    e = client.get(f"/v1/evidence/{ev['chunk_id']}", headers=h).json()
    assert e["page"]["page_no"] == 2 and e["page_image_url"] and e["original_url"]
    assert e["page_image_url"].startswith("/v1/files/")  # relative: works on any host and port
    img = client.get(e["page_image_url"])  # exactly what the browser requests
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert client.get("/v1/files/garbage.token").status_code == 403
    fb = client.post("/v1/feedback", headers=h, json={"query_id": out["query_id"], "rating": 1})
    assert fb.status_code == 201


def test_invalid_upload_and_auth_errors(client, container, users):
    h = auth(container, users, "admin@acme.test")
    bad = client.post(
        "/v1/documents", headers=h, files={"file": ("x.pdf", b"MZ not a pdf", "application/pdf")}
    )
    assert bad.status_code == 422 and bad.json()["error"] == "invalid_document"
    assert client.post("/v1/query", json={"question": "hi there"}).status_code == 401
    assert (
        client.post(
            "/v1/query", headers={"Authorization": "Bearer abc.def.ghi"}, json={"question": "hi there"}
        ).status_code
        == 401
    )
    viewer = auth(container, users, "viewer@acme.test")
    denied = client.post(
        "/v1/documents", headers=viewer, files={"file": ("p.pdf", simple_pdf(POLICY), "application/pdf")}
    )
    assert denied.status_code == 403
    assert client.get("/v1/audit", headers=viewer).status_code == 403
    assert client.get("/v1/audit", headers=auth(container, users, "auditor@acme.test")).status_code == 200


def test_versions_temporal_chain_and_reindex(client, container, users):
    h = auth(container, users, "admin@acme.test")
    v1 = client.post(
        "/v1/documents",
        headers=h,
        files={"file": ("p1.pdf", simple_pdf(POLICY, "v1"), "application/pdf")},
        data={"effective_from": "2025-01-01"},
    ).json()
    doc = client.get(f"/v1/documents/{v1['document_id']}", headers=h).json()
    v2_pages = [
        [
            ("h1", "Access Policy (AP-77)"),
            ("h2", "1. MFA"),
            ("p", "Multi-factor authentication with FIDO2 keys is required."),
        ],
        POLICY[1],
    ]
    v2 = client.post(
        "/v1/documents",
        headers=h,
        files={"file": ("p2.pdf", simple_pdf(v2_pages, "v2"), "application/pdf")},
        data={"effective_from": "2026-01-01", "document_family_id": doc["family_id"]},
    ).json()
    assert v2["document_id"] == v1["document_id"] and v2["version_no"] == 2
    vs = client.get(f"/v1/documents/{v1['document_id']}/versions", headers=h).json()["versions"]
    assert vs[0]["effective_to"] == "2026-01-01" and vs[1]["supersedes_id"] == vs[0]["version_id"]
    cur = client.post(
        "/v1/query", headers=h, json={"question": "What is required for multi-factor authentication?"}
    ).json()
    assert cur["evidence"][0]["version_id"] == v2["version_id"]
    old = client.post(
        "/v1/query",
        headers=h,
        json={"question": "What is required for multi-factor authentication?", "as_of": "2025-06-01"},
    ).json()
    assert old["evidence"][0]["version_id"] == v1["version_id"]
    cmp = client.post(
        "/v1/compare",
        headers=h,
        json={
            "topic": "multi-factor authentication",
            "family_id": doc["family_id"],
            "as_of_a": "2025-06-01",
            "as_of_b": "2026-06-01",
        },
    ).json()
    assert cmp["comparison"]["counts"]["modified"] >= 1
    assert any("FIDO2" in (c.get("after") or "") for c in cmp["changes"])
    r = client.post(f"/v1/documents/{v1['document_id']}/reindex", headers=h)
    assert r.status_code == 202 and len(r.json()["jobs"]) == 2
    with container.db.session_scope() as s:
        job = s.get(IngestionJob, __import__("uuid").UUID(r.json()["jobs"][0]))
        assert job.state == "READY" and job.kind == "reindex"
        stages = [
            e.to_state
            for e in s.scalars(
                select(JobEvent).where(JobEvent.job_id == job.id).order_by(JobEvent.created_at)
            )
        ]
        assert (
            "PARSING" not in stages and "CHUNKING" in stages
        )  # re-chunked from the normalized model, no OCR/parsing


def test_docx_pptx_and_image_uploads(container, users):
    from packages.evaluation.corpus import parking_png, remote_work_docx, roadmap_pptx
    from packages.ocr.providers import RapidOCRProvider

    container.__dict__["ocr"] = RapidOCRProvider()
    admin = users["admin@acme.test"]
    for data, name in (
        (remote_work_docx(1), "rw.docx"),
        (roadmap_pptx(), "roadmap.pptx"),
        (parking_png(), "parking.png"),
    ):
        res = upload(container, admin, data, name)
        with container.db.session_scope() as s:
            v = s.get(DocumentVersion, res.version_id)
            assert v.status == "READY", name
            assert v.parser_route == ("OCR_LAYOUT" if name.endswith(".png") else "FORMAT_PARSER")
    from packages.answering.schemas import QueryRequest

    r = container.query_service.query(
        admin, QueryRequest(question="How many active users does the chart show for Q3 2026?")
    )
    assert not r.abstained and "72" in r.answer and r.evidence[0].support_type == "figure"
    r = container.query_service.query(admin, QueryRequest(question="Where is visitor parking located?"))
    assert not r.abstained and "B2" in r.answer
