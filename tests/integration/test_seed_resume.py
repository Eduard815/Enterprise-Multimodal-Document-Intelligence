"""Re-running the seed after it was stopped mid-ingestion finishes the interrupted job from its last
completed stage instead of leaving it stuck (the real corpus takes ~30 minutes to ingest)."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from packages.db.models import IngestionJob, JobEvent
from packages.evaluation.seed import ingest_corpus, seed_users
from tests.conftest import USERS, make_container, simple_pdf

pytestmark = pytest.mark.integration


def test_reseeding_resumes_an_interrupted_ingestion(tmp_path):
    c = make_container(tmp_path / "env")
    users = seed_users(c, USERS)
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "badge.pdf").write_bytes(
        simple_pdf([[("h2", "1 Scope"), ("p", "Visitor badges must be worn at all times.")]])
    )
    doc = {
        "key": "badge",
        "file": "badge.pdf",
        "title": "Badge policy",
        "tenant": "acme",
        "uploader": "admin@acme.test",
        "acl": ["tenant:*"],
        "effective_from": "2026-01-01",
        "family": "badge",
        "doc_type": "policy",
    }
    (corpus / "manifest.json").write_text(json.dumps({"documents": [doc], "users": USERS}))

    first = ingest_corpus(c, corpus, users)["badge"]
    assert first["state"] == "READY"
    jid = uuid.UUID(first["job_id"])
    with c.db.session_scope() as s:  # the process was killed while embedding
        job = s.get(IngestionJob, jid)
        job.state, job.last_completed_stage = "EMBEDDING", "CHUNKING"

    again = ingest_corpus(c, corpus, users)["badge"]
    assert again["state"] == "READY"
    assert again["version_id"] == first["version_id"]  # same version, not a second upload
    with c.db.session_scope() as s:
        messages = [e.message for e in s.scalars(select(JobEvent).where(JobEvent.job_id == jid))]
    assert "resumed after interruption" in messages


def test_rechunk_skips_current_versions_and_resumes_interrupted_jobs(tmp_path):
    from sqlalchemy import update

    from packages.db.models import Chunk
    from packages.indexing.reindex import rechunk_all_versions
    from tests.conftest import upload

    c = make_container(tmp_path)
    admin = seed_users(c, USERS)["admin@acme.test"]
    res = upload(c, admin, simple_pdf([[("h2", "1 Scope"), ("p", "Badges are mandatory.")]]), "b.pdf")
    assert rechunk_all_versions(c) == []  # already chunked with the current chunker

    with c.db.session_scope() as s:  # chunks from an older chunker version
        s.execute(
            update(Chunk).where(Chunk.version_id == res.version_id).values(chunker_version="structure:0")
        )
        stuck = IngestionJob(  # a previous --rechunk was killed while chunking
            tenant_id=admin.tenant_id,
            version_id=res.version_id,
            kind="reindex",
            state="CHUNKING",
            last_completed_stage="NORMALIZING",
        )
        s.add(stuck)
        s.flush()
        stuck_id = str(stuck.id)

    assert rechunk_all_versions(c) == [stuck_id]  # resumed, not duplicated
    with c.db.session_scope() as s:
        assert s.get(IngestionJob, uuid.UUID(stuck_id)).state == "READY"
        used = set(s.scalars(select(Chunk.chunker_version).where(Chunk.version_id == res.version_id)))
    from packages.chunking.strategies import StructureAwareChunker

    assert used == {f"structure:{StructureAwareChunker.version}"}  # the current chunker
