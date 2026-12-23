"""A reindex must never take a working document away: whatever stage fails, the version that was
searchable before stays searchable with its previous chunks. Also covers `reparse_all_versions`."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from packages.answering.schemas import QueryRequest
from packages.core.errors import IndexUnavailable, InvalidDocumentError, TransientError
from packages.db.models import Chunk, DocumentVersion, IngestionJob, StageRun
from packages.evaluation.seed import seed_users
from packages.indexing.reindex import reparse_all_versions, request_version_reindex
from tests.conftest import USERS, make_container, simple_pdf, upload

pytestmark = [pytest.mark.failure, pytest.mark.integration]

QUESTION = "How long must visitor logs be retained?"


@pytest.fixture
def env(tmp_path):
    c = make_container(tmp_path, max_job_retries=1)
    admin = seed_users(c, USERS)["admin@acme.test"]
    pdf = simple_pdf(
        [
            [
                ("h1", "Visitor Policy"),
                ("p", "Visitor logs must be retained for 18 months."),
                ("h2", "Badges"),
                ("p", "Every visitor wears a badge and is escorted by an employee at all times."),
            ]
        ],
        "Visitor Policy",
    )
    res = upload(c, admin, pdf, "visitor_policy.pdf")
    assert _answer(c, admin) is not None
    return c, admin, res


def _answer(c, user) -> str | None:
    c.query_service.cache.clear()
    resp = c.query_service.query(user, QueryRequest(question=QUESTION, persist=False))
    return None if resp.abstained or "18 months" not in resp.answer else resp.answer


def _state(c, version_id):
    with c.db.session_scope() as s:
        status = s.get(DocumentVersion, version_id).status
        chunks = sorted(s.scalars(select(Chunk.id).where(Chunk.version_id == version_id)))
        job = s.scalars(
            select(IngestionJob)
            .where(IngestionJob.version_id == version_id, IngestionJob.kind == "reindex")
            .order_by(IngestionJob.created_at.desc())
        ).first()
        return status, chunks, (job.state, job.failed_stage) if job else None


def _assert_untouched(c, admin, version_id, chunks_before, failed_stage):
    status, chunks, job = _state(c, version_id)
    assert job == ("DEAD_LETTER", failed_stage)  # the failure itself stays visible
    assert status == "READY" and chunks == chunks_before
    assert _answer(c, admin) is not None


def test_failed_reparse_keeps_the_document_searchable(env, monkeypatch):
    c, admin, res = env
    _, before, _ = _state(c, res.version_id)

    def broken(*a, **kw):
        raise InvalidDocumentError("parser regression")

    monkeypatch.setattr("packages.ingestion.pipeline.parse_router.parse", broken)
    reparse_all_versions(c)
    _assert_untouched(c, admin, res.version_id, before, "PARSING")


def test_embedding_failure_after_rechunking_keeps_the_previous_chunks(env, monkeypatch):
    c, admin, res = env
    _, before, _ = _state(c, res.version_id)
    c.settings.chunker = "fixed"  # other chunks, so they have to be embedded

    def down(texts):
        raise TransientError("embedding service down")

    monkeypatch.setattr(c.embedder, "embed_texts", down)
    request_version_reindex(c, admin, res.version_id)
    _assert_untouched(c, admin, res.version_id, before, "EMBEDDING")


def test_index_failure_keeps_the_previous_points(env, monkeypatch):
    c, admin, res = env
    _, before, _ = _state(c, res.version_id)
    c.settings.chunker = "fixed"

    def down(*a, **kw):
        raise IndexUnavailable("index down")

    with monkeypatch.context() as m:
        m.setattr(c.index, "upsert", down)
        request_version_reindex(c, admin, res.version_id)
    _assert_untouched(c, admin, res.version_id, before, "INDEXING")


def test_successful_reindex_replaces_chunks_and_removes_stale_points(env):
    c, admin, res = env
    _, before, _ = _state(c, res.version_id)
    c.settings.chunker = "fixed"
    request_version_reindex(c, admin, res.version_id)
    status, after, job = _state(c, res.version_id)
    assert job == ("READY", None) and status == "READY" and after and after != before
    with c.db.session_scope() as s:
        indexable = len(
            list(
                s.scalars(select(Chunk.id).where(Chunk.version_id == res.version_id, Chunk.kind != "parent"))
            )
        )
    assert c.index.count(c.index_manager.active_collection(), str(res.version_id)) == indexable
    assert _answer(c, admin) is not None


def test_first_ingestion_that_fails_is_still_marked_failed(env, monkeypatch):
    c, admin, _ = env

    def broken(*a, **kw):
        raise InvalidDocumentError("unreadable")

    monkeypatch.setattr("packages.ingestion.pipeline.parse_router.parse", broken)
    res = upload(c, admin, simple_pdf([[("p", "Another document entirely.")]], "Other"), "other.pdf")
    with c.db.session_scope() as s:
        assert s.get(DocumentVersion, res.version_id).status == "FAILED"


def test_reparse_runs_every_stage_once_and_skips_versions_already_done(env):
    c, admin, _res = env
    first = reparse_all_versions(c)
    assert len(first) == 1
    with c.db.session_scope() as s:
        stages = set(
            s.scalars(
                select(StageRun.stage)
                .join(IngestionJob, IngestionJob.id == StageRun.job_id)
                .where(IngestionJob.kind == "reindex")
            )
        )
    assert stages == {"PARSING", "NORMALIZING", "CHUNKING", "EMBEDDING", "INDEXING"}
    assert _answer(c, admin) is not None
    assert reparse_all_versions(c) == []  # same pipeline version: nothing left to do
    c.settings.pipeline_version = "next"
    assert len(reparse_all_versions(c)) == 1  # a new pipeline version re-processes it


def test_reparse_resumes_an_unfinished_job_instead_of_starting_another(env):
    c, _admin, res = env
    with c.db.session_scope() as s:
        v = s.get(DocumentVersion, res.version_id)
        job = IngestionJob(tenant_id=v.tenant_id, version_id=v.id, kind="reindex", state="QUEUED")
        s.add(job)
        s.flush()
        pending = str(job.id)
    assert reparse_all_versions(c) == [pending]
    assert _state(c, res.version_id)[2] == ("READY", None)
