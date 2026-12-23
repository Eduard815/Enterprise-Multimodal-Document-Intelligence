"""Authorization.

Security rule #1: permissions are resolved BEFORE retrieval. PostgreSQL (source of truth)
resolves the exact set of version ids the caller may read *and* that are temporally in
scope; that list plus tenant_id plus the caller's ACL subjects become the index filter,
so an unauthorized chunk can never enter the candidate set or the prompt.

Model: tenant boundary (mandatory) + role grants + group grants + user grants
       + document/version restrictions (explicit `deny` wins; no grant = no access).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.core.errors import SecurityError
from packages.core.types import UserContext
from packages.db.models import Document, DocumentAcl, DocumentVersion
from packages.indexing.base import SearchFilter

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {"*"},
    "editor": {"document:upload", "document:reindex", "document:read"},
    "auditor": {"audit:read"},
    "viewer": set(),
}
BASE_PERMISSIONS = {"query", "compare", "feedback", "document:list", "document:read", "benchmark:read"}


def has_permission(user: UserContext, perm: str) -> bool:
    if perm in BASE_PERMISSIONS:
        return True
    for r in user.roles:
        perms = ROLE_PERMISSIONS.get(r, set())
        if "*" in perms or perm in perms:
            return True
    return False


def require(user: UserContext, perm: str) -> None:
    if not has_permission(user, perm):
        raise SecurityError(f"missing permission {perm}")


@dataclass
class VersionInfo:
    version_id: str
    document_id: str
    family_id: str
    title: str
    version_no: int
    filename: str
    mime_type: str
    effective_from: date
    effective_to: date | None
    storage_key: str


@dataclass
class AccessScope:
    tenant_id: str
    subjects: list[str]
    versions: dict[str, VersionInfo] = field(default_factory=dict)
    label: str = "current"
    as_of: date | None = None
    denied_count: int = 0  # versions in scope the user may not read (never exposed to the client)

    @property
    def version_ids(self) -> list[str]:
        return list(self.versions)

    def search_filter(self, element_types: list[str] | None = None) -> SearchFilter:
        return SearchFilter(
            tenant_id=self.tenant_id,
            acl_subjects=self.subjects,
            version_ids=self.version_ids,
            element_types=element_types,
        )


def subject_string(subject_type: str, subject_id: str) -> str:
    return f"{subject_type}:{subject_id}"


def acl_rows(session: Session, tenant_id: uuid.UUID, document_ids: list[uuid.UUID]) -> list[DocumentAcl]:
    if not document_ids:
        return []
    return list(
        session.scalars(
            select(DocumentAcl).where(
                DocumentAcl.tenant_id == tenant_id, DocumentAcl.document_id.in_(document_ids)
            )
        )
    )


def readable_subjects(
    rows: list[DocumentAcl], document_id: uuid.UUID, version_id: uuid.UUID
) -> tuple[set[str], set[str]]:
    """Version-level grants *replace* document-level grants for that version (a restricted
    draft/version); denies at either level always win."""
    doc_rows = [r for r in rows if r.document_id == document_id]
    ver_grants = [r for r in doc_rows if r.version_id == version_id and r.permission != "deny"]
    base = ver_grants or [r for r in doc_rows if r.version_id is None and r.permission != "deny"]
    grants = {subject_string(r.subject_type, r.subject_id) for r in base}
    denies = {
        subject_string(r.subject_type, r.subject_id)
        for r in doc_rows
        if r.permission == "deny" and (r.version_id is None or r.version_id == version_id)
    }
    return grants, denies


def can_read(user_subjects: list[str], grants: set[str], denies: set[str]) -> bool:
    subs = set(user_subjects)
    return bool(subs & grants) and not (subs & denies)


def index_acl_subjects(session: Session, version: DocumentVersion) -> list[str]:
    rows = acl_rows(session, version.tenant_id, [version.document_id])
    grants, _ = readable_subjects(rows, version.document_id, version.id)
    return sorted(grants)


def effective_version(versions: list[DocumentVersion], as_of: date) -> DocumentVersion | None:
    live = [
        v
        for v in versions
        if v.effective_from <= as_of and (v.effective_to is None or v.effective_to > as_of)
    ]
    if not live:
        return None
    return max(live, key=lambda v: (v.effective_from, v.version_no))


def resolve_scope(
    session: Session,
    user: UserContext,
    *,
    as_of: date | None = None,
    family_ids: list[str] | None = None,
    document_ids: list[str] | None = None,
    version_ids: list[str] | None = None,
    all_versions: bool = False,
    label: str = "current",
    strict_dates: bool = True,
) -> AccessScope:
    """strict_dates=False is for a date *inferred from the question text* ("revenue in 2021"):
    it chooses between the versions of a document, but a document with a single version stays
    in scope even if it took effect later; a 2022 annual report describes 2021 too. An explicit
    `as_of` from the caller stays strict."""
    q = (
        select(DocumentVersion, Document)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.tenant_id == user.tenant_id,
            Document.tenant_id == user.tenant_id,
            Document.deleted_at.is_(None),
            DocumentVersion.status == "READY",
        )
    )
    if family_ids:
        q = q.where(Document.family_id.in_([uuid.UUID(str(f)) for f in family_ids]))
    if document_ids:
        q = q.where(Document.id.in_([uuid.UUID(str(d)) for d in document_ids]))
    rows = list(session.execute(q).all())
    by_doc: dict[uuid.UUID, list[DocumentVersion]] = {}
    docs: dict[uuid.UUID, Document] = {}
    for v, d in rows:
        by_doc.setdefault(d.id, []).append(v)
        docs[d.id] = d

    selected: list[DocumentVersion] = []
    if version_ids:
        wanted = {str(v) for v in version_ids}
        selected = [v for vs in by_doc.values() for v in vs if str(v.id) in wanted]
    elif all_versions:
        selected = [v for vs in by_doc.values() for v in vs]
    else:
        day = as_of or date.today()
        for vs in by_doc.values():
            ev = effective_version(vs, day)
            if ev is None and not strict_dates and len(vs) == 1:
                ev = vs[0]
            if ev is not None:
                selected.append(ev)

    acl = acl_rows(session, user.tenant_id, list(docs))
    scope = AccessScope(tenant_id=str(user.tenant_id), subjects=user.subjects, label=label, as_of=as_of)
    for v in selected:
        grants, denies = readable_subjects(acl, v.document_id, v.id)
        if not can_read(user.subjects, grants, denies):
            scope.denied_count += 1
            continue  # strict: no silent fallback to an older readable version
        d = docs[v.document_id]
        scope.versions[str(v.id)] = VersionInfo(
            version_id=str(v.id),
            document_id=str(d.id),
            family_id=str(d.family_id),
            title=d.title,
            version_no=v.version_no,
            filename=v.filename,
            mime_type=v.mime_type,
            effective_from=v.effective_from,
            effective_to=v.effective_to,
            storage_key=v.storage_key,
        )
    return scope


def assert_can_read_version(
    session: Session, user: UserContext, version_id: uuid.UUID
) -> tuple[DocumentVersion, Document]:
    """Same check as retrieval, used by evidence/download/export endpoints."""
    row = session.execute(
        select(DocumentVersion, Document)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.id == version_id,
            DocumentVersion.tenant_id == user.tenant_id,
            Document.deleted_at.is_(None),
        )
    ).first()
    if row is None:
        raise SecurityError("not found or not permitted")
    v, d = row
    grants, denies = readable_subjects(acl_rows(session, user.tenant_id, [d.id]), d.id, v.id)
    if not can_read(user.subjects, grants, denies):
        raise SecurityError("not found or not permitted")
    return v, d


def readable_document_ids(session: Session, user: UserContext) -> set[uuid.UUID]:
    """Documents with at least one version the user may read (used for listings)."""
    docs = list(
        session.scalars(
            select(Document).where(Document.tenant_id == user.tenant_id, Document.deleted_at.is_(None))
        )
    )
    acl = acl_rows(session, user.tenant_id, [d.id for d in docs])
    versions = list(
        session.scalars(select(DocumentVersion).where(DocumentVersion.tenant_id == user.tenant_id))
    )
    out = set()
    for v in versions:
        if v.document_id in out:
            continue
        grants, denies = readable_subjects(acl, v.document_id, v.id)
        if can_read(user.subjects, grants, denies):
            out.add(v.document_id)
    return {d.id for d in docs if d.id in out}
