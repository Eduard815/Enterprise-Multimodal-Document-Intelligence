import hashlib
import io
import os
import uuid

import pytest

from packages.core.errors import InvalidDocumentError, InvalidStateTransition
from packages.db.models import IngestionJob
from packages.ingestion.state_machine import ALLOWED, next_stage, transition
from packages.ingestion.validation import sniff_mime, spool_and_hash, validate_upload


class _Sess:
    def __init__(self):
        self.added = []

    def add(self, x):
        self.added.append(x)


def _job(state="QUEUED", last=None):
    return IngestionJob(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        state=state,
        last_completed_stage=last,
    )


def test_happy_path_transitions_are_persisted():
    s, job = _Sess(), _job()
    for st in ["PARSING", "NORMALIZING", "CHUNKING", "EMBEDDING", "INDEXING", "READY"]:
        transition(s, job, st)
    assert job.state == "READY" and job.progress == 1.0
    assert [e.to_state for e in s.added] == [
        "PARSING",
        "NORMALIZING",
        "CHUNKING",
        "EMBEDDING",
        "INDEXING",
        "READY",
    ]


@pytest.mark.parametrize(
    "current,new",
    [("QUEUED", "INDEXING"), ("PARSING", "READY"), ("READY", "PARSING"), ("DEAD_LETTER", "READY")],
)
def test_illegal_transitions_raise(current, new):
    with pytest.raises(InvalidStateTransition):
        transition(_Sess(), _job(current), new)


def test_resumed_job_only_continues_after_last_safe_stage():
    job = _job("QUEUED", last="CHUNKING")
    with pytest.raises(InvalidStateTransition):
        transition(_Sess(), job, "PARSING")
    transition(_Sess(), job, "EMBEDDING")
    assert job.state == "EMBEDDING"


def test_next_stage_and_allowed_transitions():
    assert next_stage(None) == "PARSING" and next_stage("INDEXING") == "READY"
    assert ALLOWED["QUEUED"] == {"PARSING", "FAILED"}
    assert ALLOWED["INDEXING"] == {"READY", "FAILED"}


def test_streaming_hash_matches_and_enforces_size():
    data = os.urandom(3 * 1024 * 1024 + 17)
    path, sha, size = spool_and_hash(io.BytesIO(data), max_bytes=10 * 1024 * 1024, chunk_size=64 * 1024)
    try:
        assert sha == hashlib.sha256(data).hexdigest() and size == len(data)
    finally:
        os.unlink(path)
    with pytest.raises(InvalidDocumentError, match="maximum size"):
        spool_and_hash(io.BytesIO(data), max_bytes=1024 * 1024)
    with pytest.raises(InvalidDocumentError, match="empty"):
        spool_and_hash(io.BytesIO(b""), max_bytes=10)


def test_magic_bytes_must_match_extension(tmp_path):
    with pytest.raises(InvalidDocumentError, match="magic bytes"):
        validate_upload(io.BytesIO(b"MZ\x90\x00 not a pdf"), "evil.pdf", None, 1024)
    with pytest.raises(InvalidDocumentError, match="extension"):
        validate_upload(io.BytesIO(b"%PDF-1.7"), "script.exe", None, 1024)
    ok = validate_upload(io.BytesIO(b"%PDF-1.7\n%%EOF"), "a.pdf", "application/pdf", 1024)
    assert ok.mime == "application/pdf"
    ok.cleanup()
    with pytest.raises(InvalidDocumentError, match="declared content type"):
        validate_upload(io.BytesIO(b"%PDF-1.7"), "a.pdf", "image/png", 1024)


def test_sniff_office_formats(tmp_path):
    from packages.evaluation.corpus import remote_work_docx, roadmap_pptx

    d, p = tmp_path / "a.docx", tmp_path / "b.pptx"
    d.write_bytes(remote_work_docx(1))
    p.write_bytes(roadmap_pptx())
    assert sniff_mime(str(d)).endswith("wordprocessingml.document")
    assert sniff_mime(str(p)).endswith("presentationml.presentation")
