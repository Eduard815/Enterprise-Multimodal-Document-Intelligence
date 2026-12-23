"""ACL changes: DB first (source of truth), then index payload sync, cache flush, audit."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from packages.core.errors import NotFoundError
from packages.core.types import UserContext
from packages.db.models import Document, DocumentAcl, DocumentVersion
from packages.security import audit
from packages.security.authz import index_acl_subjects, require


def change_acl(
    c,
    actor: UserContext,
    *,
    document_id: str,
    subject: str,
    version_id: str | None = None,
    permission: str = "read",
    action: str = "grant",
) -> dict[str, list[str]]:
    require(actor, "acl:manage")
    st, sid = subject.split(":", 1)
    with c.db.session_scope() as s:
        d = s.get(Document, uuid.UUID(document_id))
        if d is None or d.tenant_id != actor.tenant_id:
            raise NotFoundError("document not found")
        vid = uuid.UUID(version_id) if version_id else None
        if vid is not None:
            v = s.get(DocumentVersion, vid)
            if v is None or v.document_id != d.id:
                raise NotFoundError("version not found")
        existing = list(
            s.scalars(
                select(DocumentAcl).where(
                    DocumentAcl.document_id == d.id,
                    DocumentAcl.version_id.is_(None) if vid is None else DocumentAcl.version_id == vid,
                    DocumentAcl.subject_type == st,
                    DocumentAcl.subject_id == sid,
                    DocumentAcl.permission == permission,
                )
            )
        )
        if action == "grant" and not existing:
            s.add(
                DocumentAcl(
                    tenant_id=actor.tenant_id,
                    document_id=d.id,
                    version_id=vid,
                    subject_type=st,
                    subject_id=sid,
                    permission=permission,
                )
            )
        elif action == "revoke":
            for row in existing:
                s.delete(row)
        s.flush()
        audit.record(
            s,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="acl_change",
            resource=f"document:{d.id}",
            subject=subject,
            version_id=version_id,
            permission=permission,
            change=action,
        )
        versions = list(s.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id)))
        payloads = {str(v.id): index_acl_subjects(s, v) for v in versions if v.status == "READY"}
    for vid_s, subjects in payloads.items():
        c.index.set_version_payload(c.settings.index_alias, vid_s, {"acl_subjects": subjects})
    c.query_service.cache.clear()
    return payloads
