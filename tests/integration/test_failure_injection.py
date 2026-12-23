"""Failure injection: retries, DLQ, idempotency, resume,
index rollback."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from packages.core.errors import MalformedOutputError
from packages.db.models import IngestionJob, JobEvent, StageRun
from packages.evaluation.corpus import dc_access_scan
from packages.ingestion.pipeline import run_job
from packages.ingestion.queue import MemoryQueue
from packages.ocr.providers import FlakyOCRProvider, RapidOCRProvider
from tests.conftest import make_container, simple_pdf, upload

pytestmark = [pytest.mark.failure, pytest.mark.integration]


def _job(c, job_id):
    with c.db.session_scope() as s:
        j = s.get(IngestionJob, job_id)
        events = [
            (e.from_state, e.to_state)
            for e in s.scalars(select(JobEvent).where(JobEvent.job_id == j.id).order_by(JobEvent.created_at))
        ]
        s.expunge(j)
        return j, events


@pytest.fixture
def scan_pdf():
    return dc_access_scan()


def test_ocr_timeout_3x_then_success(tmp_path, scan_pdf):
    from packages.evaluation.seed import seed_users
    from tests.conftest import USERS

    flaky = FlakyOCRProvider(RapidOCRProvider(), failures=3)
    q = MemoryQueue()
    c = make_container(tmp_path, ocr=flaky, queue=q, queue_backend="memory", max_job_retries=3)
    admin = seed_users(c, USERS)["admin@acme.test"]
    res = upload(c, admin, scan_pdf, "scan.pdf")
    processed = q.drain(lambda jid: run_job(c, jid))
    job, events = _job(c, res.job_id)
    assert job.state == "READY" and job.retry_count == 3 and processed == 4 and flaky.calls == 4
    assert events.count(("PARSING", "FAILED")) == 3 and events.count(("FAILED", "QUEUED")) == 3
    assert job.error is None and q.dlq == []


def test_persistent_timeouts_go_to_dead_letter(tmp_path, scan_pdf):
    from packages.evaluation.seed import seed_users
    from tests.conftest import USERS

    flaky = FlakyOCRProvider(RapidOCRProvider(), failures=99)
    q = MemoryQueue()
    c = make_container(tmp_path, ocr=flaky, queue=q, queue_backend="memory", max_job_retries=2)
    admin = seed_users(c, USERS)["admin@acme.test"]
    res = upload(c, admin, scan_pdf, "scan.pdf")
    q.drain(lambda jid: run_job(c, jid))
    job, events = _job(c, res.job_id)
    assert (
        job.state == "DEAD_LETTER"
        and job.retry_count == 2
        and job.failed_stage == "PARSING"
        and job.error_code == "timeout"
    )
    assert events[-1] == ("FAILED", "DEAD_LETTER") and len(q.dlq) == 1 and flaky.calls == 3


def test_invalid_document_fails_without_retry(tmp_path, container, users):
    import pymupdf

    doc = pymupdf.open()
    doc.new_page()
    empty = doc.tobytes()  # valid PDF, no text, no image -> nothing extractable
    res = upload(container, users["admin@acme.test"], empty, "empty.pdf")
    job, _ = _job(container, res.job_id)
    assert job.state == "DEAD_LETTER" and job.retry_count == 0 and job.error_code == "invalid_document"
    assert "no extractable text" in job.error


def test_malformed_parser_output_retried_once_then_manual_review(tmp_path, monkeypatch, container, users):
    from packages.ingestion import pipeline

    calls = {"n": 0}

    def broken(c, ctx):
        calls["n"] += 1
        raise MalformedOutputError("bbox out of range", stage="NORMALIZING")

    monkeypatch.setattr(pipeline, "_normalize", broken)
    res = upload(
        container,
        users["admin@acme.test"],
        simple_pdf([[("p", "Some text about MFA requirements here.")]]),
        "m.pdf",
    )
    job, _ = _job(container, res.job_id)
    assert calls["n"] == 2 and job.state == "DEAD_LETTER" and job.error_code == "malformed_output"


def test_redelivery_is_idempotent_and_crash_resumes_from_last_safe_stage(tmp_path, scan_pdf):
    from packages.evaluation.seed import seed_users
    from packages.ingestion import pipeline
    from tests.conftest import USERS

    ocr = FlakyOCRProvider(RapidOCRProvider(), failures=0)
    q = MemoryQueue()
    c = make_container(tmp_path, ocr=ocr, queue=q, queue_backend="memory")
    admin = seed_users(c, USERS)["admin@acme.test"]
    res = upload(c, admin, scan_pdf, "scan.pdf")
    original = pipeline._embed

    def crash(cx, ctx):  # worker dies during EMBEDDING
        raise KeyboardInterrupt

    pipeline._embed = crash
    try:
        with pytest.raises(KeyboardInterrupt):
            run_job(c, q.dequeue())
    finally:
        pipeline._embed = original
    job, _ = _job(c, res.job_id)
    assert job.state == "EMBEDDING" and job.last_completed_stage == "CHUNKING"
    assert run_job(c, str(res.job_id)) == "READY"  # message re-delivered after the crash
    job, events = _job(c, res.job_id)
    assert ocr.calls == 1, "OCR must not run again: resumed after the last persisted stage"
    assert ("EMBEDDING", "FAILED") in events and events[-1] == ("INDEXING", "READY")
    assert run_job(c, str(res.job_id)) == "READY"  # duplicate delivery of a finished job is a no-op
    with c.db.session_scope() as s:
        assert len(list(s.scalars(select(StageRun).where(StageRun.job_id == res.job_id)))) == 5
    points = c.index.count(c.settings.index_alias)
    run_job(c, str(res.job_id))
    assert c.index.count(c.settings.index_alias) == points  # deterministic point ids: no duplicates


def test_index_rebuild_alias_swap_and_rollback(container, users):
    from packages.answering.schemas import QueryRequest
    from packages.indexing.reindex import rebuild_index, rollback_index

    admin = users["admin@acme.test"]
    upload(
        container,
        admin,
        simple_pdf([[("h2", "1. MFA"), ("p", "FIDO2 security keys are required for all accounts.")]]),
        "a.pdf",
    )
    before = container.index_manager.active_collection()
    report = rebuild_index(container, "v2")
    assert report.activated and all(report.checks.values()) and report.points == report.expected > 0
    assert container.index_manager.active_collection() == "chunks__v2" and report.previous == before
    r = container.query_service.query(
        admin, QueryRequest(question="Which security keys are required?", persist=False)
    )
    assert "FIDO2" in r.answer
    rollback_index(container, report.previous)
    assert container.index_manager.active_collection() == before
    failed = rebuild_index(
        container, "v3", gate=lambda name: False
    )  # failing benchmark gate -> never activated
    assert not failed.activated and container.index_manager.active_collection() == before
