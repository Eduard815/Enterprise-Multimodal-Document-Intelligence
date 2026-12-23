"""Upload flow, in this exact order:

1. authenticate + resolve tenant (API dependency)
2. validate MIME / extension / size / magic bytes
3. SHA-256 in streaming (never the whole file in RAM)
4. dedup policy: identical bytes in the same tenant -> existing version (idempotent)
5. documents / document_versions in ONE transaction (+ ACL + audit)
6. upload the original (immutable) to object storage
7. create ingestion_job state=QUEUED
8. publish to the queue
9. respond 202
"""

from __future__ import annotations

import contextlib
import uuid
from dataclasses import dataclass
from datetime import date
from typing import BinaryIO

from sqlalchemy import func, select

from packages.core.errors import ConflictError, InvalidDocumentError, NotFoundError
from packages.core.types import UserContext
from packages.db.models import Document, DocumentAcl, DocumentVersion, IngestionJob, JobEvent
from packages.ingestion.validation import validate_upload
from packages.security import audit
from packages.security.authz import require
from packages.storage.base import original_key

VALID_SUBJECT_TYPES = {"tenant", "role", "group", "user"}


@dataclass
class UploadResult:
    document_id: uuid.UUID
    version_id: uuid.UUID
    job_id: uuid.UUID | None
    status: str
    version_no: int
    duplicate: bool = False


def parse_acl(acl: list[str] | None, uploader: UserContext) -> list[tuple[str, str]]:
    """'role:finance', 'group:legal', 'user:<uuid>', 'tenant:*' -> (type, id). Default: whole tenant."""
    items = acl or ["tenant:*"]
    out = []
    for raw in items:
        if ":" not in raw:
            raise InvalidDocumentError(f"invalid ACL subject '{raw}' (expected type:id)")
        t, sid = raw.split(":", 1)
        if t not in VALID_SUBJECT_TYPES or not sid:
            raise InvalidDocumentError(f"invalid ACL subject '{raw}'")
        out.append((t, sid))
    out.append(("user", str(uploader.user_id)))  # uploader keeps access to what they uploaded
    return list(dict.fromkeys(out))


def upload_document(
    container,
    user: UserContext,
    stream: BinaryIO,
    *,
    filename: str,
    content_type: str | None,
    title: str | None = None,
    family_id: str | None = None,
    effective_from: date | None = None,
    acl: list[str] | None = None,
    doc_type: str | None = None,
) -> UploadResult:
    require(user, "document:upload")
    s = container.settings
    spooled = validate_upload(stream, filename, content_type, s.max_upload_bytes)
    try:
        with container.db.session_scope() as sess:
            dup = sess.scalars(
                select(DocumentVersion).where(
                    DocumentVersion.tenant_id == user.tenant_id, DocumentVersion.sha256 == spooled.sha256
                )
            ).first()
            if dup is not None:
                job = sess.scalars(
                    select(IngestionJob)
                    .where(IngestionJob.version_id == dup.id)
                    .order_by(IngestionJob.created_at.desc())
                ).first()
                audit.record(
                    sess,
                    tenant_id=user.tenant_id,
                    actor_id=user.user_id,
                    action="upload",
                    resource=f"version:{dup.id}",
                    outcome="duplicate",
                    sha256=spooled.sha256,
                )
                return UploadResult(
                    dup.document_id,
                    dup.id,
                    job.id if job else None,
                    dup.status,
                    dup.version_no,
                    duplicate=True,
                )

            eff = effective_from or date.today()
            doc: Document | None = None
            if family_id:
                doc = sess.scalars(
                    select(Document).where(
                        Document.tenant_id == user.tenant_id, Document.family_id == uuid.UUID(family_id)
                    )
                ).first()
                if doc is None:
                    raise NotFoundError("document family not found")
            if doc is None:
                doc = Document(
                    tenant_id=user.tenant_id,
                    title=title or filename,
                    mime_type=spooled.mime,
                    created_by=user.user_id,
                    doc_type=doc_type,
                )
                sess.add(doc)
                sess.flush()
                for t, sid in parse_acl(acl, user):
                    sess.add(
                        DocumentAcl(
                            tenant_id=user.tenant_id,
                            document_id=doc.id,
                            subject_type=t,
                            subject_id=sid,
                            permission="read",
                        )
                    )
            elif acl:
                raise ConflictError("ACL of an existing document family is managed through /v1/admin/acl")

            prev_versions = list(
                sess.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id))
            )
            if any(v.effective_from == eff for v in prev_versions):
                raise ConflictError(f"a version effective from {eff} already exists in this family")
            version_no = (
                sess.scalar(
                    select(func.max(DocumentVersion.version_no)).where(DocumentVersion.document_id == doc.id)
                )
                or 0
            ) + 1
            version_id = uuid.uuid4()
            key = original_key(user.tenant_id, doc.id, version_id, filename)
            # temporal chain: the version effective just before `eff` is superseded at `eff`
            earlier = sorted(
                (v for v in prev_versions if v.effective_from < eff), key=lambda v: v.effective_from
            )
            later = sorted(
                (v for v in prev_versions if v.effective_from > eff), key=lambda v: v.effective_from
            )
            supersedes = earlier[-1] if earlier else None
            version = DocumentVersion(
                id=version_id,
                tenant_id=user.tenant_id,
                document_id=doc.id,
                version_no=version_no,
                filename=filename,
                mime_type=spooled.mime,
                sha256=spooled.sha256,
                size_bytes=spooled.size,
                storage_key=key,
                effective_from=eff,
                effective_to=later[0].effective_from if later else None,
                supersedes_id=supersedes.id if supersedes else None,
                status="QUEUED",
                created_by=user.user_id,
            )
            if supersedes is not None:
                supersedes.effective_to = eff
            if title and family_id:
                doc.title = title
            sess.add(version)
            sess.flush()
            # original is immutable: written once under a server-generated key
            with spooled.open() as f:
                container.storage.put(key, f, spooled.mime, spooled.size)
            job = IngestionJob(tenant_id=user.tenant_id, version_id=version.id, state="QUEUED")
            sess.add(job)
            sess.flush()
            sess.add(
                JobEvent(job_id=job.id, from_state="UPLOADED", to_state="QUEUED", message="upload accepted")
            )
            audit.record(
                sess,
                tenant_id=user.tenant_id,
                actor_id=user.user_id,
                action="upload",
                resource=f"version:{version.id}",
                filename=filename,
                sha256=spooled.sha256,
                size=spooled.size,
                document_id=doc.id,
            )
            result = UploadResult(doc.id, version.id, job.id, "QUEUED", version_no)
            superseded_id = supersedes.id if supersedes else None
    finally:
        spooled.cleanup()
    if superseded_id is not None:
        _sync_effective_dates(container, superseded_id)
    container.queue.enqueue(str(result.job_id))
    return result


def _sync_effective_dates(container, version_id: uuid.UUID) -> None:
    """Keep effective_to in the index payload in sync after a new version supersedes one."""
    with container.db.session_scope() as sess:
        v = sess.get(DocumentVersion, version_id)
        if v is None or v.status != "READY":
            return
        payload = {"effective_to": int(v.effective_to.strftime("%Y%m%d")) if v.effective_to else 99991231}
    with contextlib.suppress(Exception):
        container.index.set_version_payload(container.settings.index_alias, str(version_id), payload)
