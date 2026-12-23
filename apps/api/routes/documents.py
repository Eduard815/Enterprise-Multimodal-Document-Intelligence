from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import select

from apps.api.dependencies.auth import current_user, get_container
from packages.core.errors import NotFoundError
from packages.core.types import UserContext
from packages.db.models import Document, DocumentAcl, DocumentVersion, IngestionJob, JobEvent
from packages.indexing.reindex import request_version_reindex
from packages.ingestion.service import upload_document
from packages.runtime.container import Container
from packages.security.authz import readable_document_ids, require

router = APIRouter(prefix="/v1", tags=["documents"])


@router.post("/documents", status_code=202)
def upload(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    document_family_id: str | None = Form(default=None),
    effective_from: date | None = Form(default=None),
    acl: str | None = Form(
        default=None, description="comma separated subjects, e.g. role:finance,group:legal"
    ),
    doc_type: str | None = Form(default=None),
    user: UserContext = Depends(current_user),
    c: Container = Depends(get_container),
):
    subjects = [a.strip() for a in acl.split(",") if a.strip()] if acl else None
    res = upload_document(
        c,
        user,
        file.file,
        filename=file.filename or "upload",
        content_type=file.content_type,
        title=title,
        family_id=document_family_id,
        effective_from=effective_from,
        acl=subjects,
        doc_type=doc_type,
    )
    status_code = 200 if res.duplicate else 202
    state = res.status
    if res.job_id:
        with c.db.session_scope() as s:
            job = s.get(IngestionJob, res.job_id)
            state = job.state if job else state
    return JSONResponse(
        status_code=status_code,
        content={
            "document_id": str(res.document_id),
            "version_id": str(res.version_id),
            "job_id": str(res.job_id) if res.job_id else None,
            "status": state,
            "version_no": res.version_no,
            "duplicate": res.duplicate,
        },
    )


def _doc_out(d: Document, versions: list[DocumentVersion], acl: list[DocumentAcl], show_acl: bool) -> dict:
    vs = sorted(versions, key=lambda v: v.version_no)
    today = date.today()
    current = next(
        (
            v
            for v in reversed(vs)
            if v.effective_from <= today and (v.effective_to is None or v.effective_to > today)
        ),
        None,
    )
    subjects = sorted(
        {
            f"{a.subject_type}:{a.subject_id}"
            for a in acl
            if a.permission == "read" and a.subject_type != "user"
        }
    )
    return {
        "document_id": str(d.id),
        "family_id": str(d.family_id),
        "title": d.title,
        "mime_type": d.mime_type,
        "status": d.status,
        "doc_type": d.doc_type,
        "created_at": d.created_at.isoformat(),
        "acl_badge": "tenant-wide" if "tenant:*" in subjects else "restricted",
        "acl_subjects": subjects if show_acl else None,
        "current_version_id": str(current.id) if current else None,
        "versions": [_version_out(v) for v in vs],
    }


def _version_out(v: DocumentVersion) -> dict:
    return {
        "version_id": str(v.id),
        "version_no": v.version_no,
        "filename": v.filename,
        "status": v.status,
        "effective_from": v.effective_from.isoformat(),
        "effective_to": v.effective_to.isoformat() if v.effective_to else None,
        "supersedes_id": str(v.supersedes_id) if v.supersedes_id else None,
        "page_count": v.page_count,
        "parser_route": v.parser_route,
        "size_bytes": v.size_bytes,
        "sha256": v.sha256,
        "created_at": v.created_at.isoformat(),
    }


@router.get("/documents")
def list_documents(
    status: str | None = None,
    q: str | None = None,
    doc_type: str | None = None,
    user: UserContext = Depends(current_user),
    c: Container = Depends(get_container),
):
    with c.db.session_scope() as s:
        readable = readable_document_ids(s, user)
        docs = [
            d
            for d in s.scalars(
                select(Document)
                .where(Document.tenant_id == user.tenant_id, Document.deleted_at.is_(None))
                .order_by(Document.created_at.desc())
            )
            if d.id in readable
        ]
        if status:
            docs = [d for d in docs if d.status == status]
        if q:
            docs = [d for d in docs if q.lower() in d.title.lower()]
        if doc_type:
            docs = [d for d in docs if d.doc_type == doc_type]
        ids = [d.id for d in docs]
        versions = (
            list(s.scalars(select(DocumentVersion).where(DocumentVersion.document_id.in_(ids))))
            if ids
            else []
        )
        acl = list(s.scalars(select(DocumentAcl).where(DocumentAcl.document_id.in_(ids)))) if ids else []
        show = user.has_role("admin")
        return {
            "documents": [
                _doc_out(
                    d,
                    [v for v in versions if v.document_id == d.id],
                    [a for a in acl if a.document_id == d.id],
                    show,
                )
                for d in docs
            ]
        }


def _get_readable_doc(s, user: UserContext, document_id: str) -> Document:
    try:
        did = uuid.UUID(document_id)
    except ValueError as exc:
        raise NotFoundError("document not found") from exc
    d = s.get(Document, did)
    if (
        d is None
        or d.tenant_id != user.tenant_id
        or d.deleted_at is not None
        or d.id not in readable_document_ids(s, user)
    ):
        raise NotFoundError("document not found")
    return d


@router.get("/documents/{document_id}")
def get_document(
    document_id: str, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    with c.db.session_scope() as s:
        d = _get_readable_doc(s, user, document_id)
        versions = list(s.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id)))
        acl = list(s.scalars(select(DocumentAcl).where(DocumentAcl.document_id == d.id)))
        jobs = list(
            s.scalars(
                select(IngestionJob)
                .where(IngestionJob.version_id.in_([v.id for v in versions]))
                .order_by(IngestionJob.created_at.desc())
            )
        )
        out = _doc_out(d, versions, acl, user.has_role("admin"))
        out["jobs"] = [
            {"job_id": str(j.id), "version_id": str(j.version_id), "kind": j.kind, "state": j.state}
            for j in jobs
        ]
        return out


@router.get("/documents/{document_id}/versions")
def versions(
    document_id: str, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    with c.db.session_scope() as s:
        d = _get_readable_doc(s, user, document_id)
        vs = sorted(
            s.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id)),
            key=lambda v: v.version_no,
        )
        return {
            "document_id": str(d.id),
            "family_id": str(d.family_id),
            "versions": [_version_out(v) for v in vs],
        }


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex(
    document_id: str,
    version_id: str | None = None,
    user: UserContext = Depends(current_user),
    c: Container = Depends(get_container),
):
    require(user, "document:reindex")
    with c.db.session_scope() as s:
        d = _get_readable_doc(s, user, document_id)
        vs = list(
            s.scalars(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == d.id, DocumentVersion.status == "READY"
                )
            )
        )
        targets = [v.id for v in vs if version_id is None or str(v.id) == version_id]
    jobs = [str(request_version_reindex(c, user, vid)) for vid in targets]
    return {"document_id": document_id, "jobs": jobs}


@router.get("/jobs/{job_id}")
def job_status(job_id: str, user: UserContext = Depends(current_user), c: Container = Depends(get_container)):
    with c.db.session_scope() as s:
        try:
            job = s.get(IngestionJob, uuid.UUID(job_id))
        except ValueError:
            job = None
        if job is None or job.tenant_id != user.tenant_id:
            raise NotFoundError("job not found")
        events = list(
            s.scalars(select(JobEvent).where(JobEvent.job_id == job.id).order_by(JobEvent.created_at))
        )
        return {
            "job_id": str(job.id),
            "version_id": str(job.version_id),
            "kind": job.kind,
            "state": job.state,
            "progress": job.progress,
            "retry_count": job.retry_count,
            "failed_stage": job.failed_stage,
            "last_completed_stage": job.last_completed_stage,
            "error": job.error,
            "error_code": job.error_code,
            "stats": job.stats_json,
            "next_attempt_at": job.next_attempt_at.isoformat() if job.next_attempt_at else None,
            "events": [
                {"from": e.from_state, "to": e.to_state, "message": e.message, "at": e.created_at.isoformat()}
                for e in events
            ],
        }
