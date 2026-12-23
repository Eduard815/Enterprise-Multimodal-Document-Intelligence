"""E2E: scanned PDF upload -> OCR -> READY -> query -> citation with page + bbox -> viewer data."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from apps.api.main import create_app
from packages.evaluation.corpus import dc_access_scan
from packages.evaluation.seed import seed_users
from packages.ocr.providers import RapidOCRProvider
from packages.security.auth import issue_token
from tests.conftest import USERS, make_container

pytestmark = pytest.mark.e2e


def test_scanned_pdf_full_flow(tmp_path):
    c = make_container(tmp_path, ocr=RapidOCRProvider(), ocr_provider="rapidocr")
    users = seed_users(c, USERS)
    u = users["viewer@acme.test"]
    admin = users["admin@acme.test"]
    h_admin = {
        "Authorization": f"Bearer {issue_token(c.settings.jwt_secret, admin.user_id, admin.tenant_id, 600)}"
    }
    h = {"Authorization": f"Bearer {issue_token(c.settings.jwt_secret, u.user_id, u.tenant_id, 600)}"}
    with TestClient(create_app(c.settings, container=c, migrate=False)) as client:
        up = client.post(
            "/v1/documents",
            headers=h_admin,
            files={"file": ("dc_scan.pdf", dc_access_scan(), "application/pdf")},
        )
        assert up.status_code == 202
        job = client.get(f"/v1/jobs/{up.json()['job_id']}", headers=h_admin).json()
        assert job["state"] == "READY" and job["stats"]["parsing"]["route"] == "OCR_LAYOUT"
        r = client.post(
            "/v1/query", headers=h, json={"question": "How long must visitor logs be retained?"}
        ).json()
        assert not r["abstained"] and "18 months" in r["answer"]
        ev = r["evidence"][0]
        assert ev["page"] == 1 and len(ev["locator"]["bbox"]) == 4 and ev["section"].endswith("Visitor Logs")
        assert ev["citation"].startswith("[S1] dc_scan.pdf  page 1")
        viewer = client.get(f"/v1/evidence/{ev['chunk_id']}", headers=h).json()
        assert (
            viewer["page"]["ocr_used"] and viewer["page_image_url"]
        )  # OCR page render stored during ingestion
        assert client.get(viewer["page_image_url"]).status_code == 200
        unanswerable = client.post(
            "/v1/query", headers=h, json={"question": "What is the capital of Australia?"}
        ).json()
        assert unanswerable["abstained"] and unanswerable["evidence"] == []
