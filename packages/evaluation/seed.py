"""Seeds tenants/users/roles/groups and ingests the demo corpus through the real upload
service (validation -> storage -> job -> pipeline), so the benchmark measures the real system."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from packages.core.types import UserContext
from packages.db.models import Group, IngestionJob, Role, Tenant, User, UserGroup, UserRole
from packages.security.acl_admin import change_acl
from packages.security.auth import load_user_context


def seed_users(c, users: dict[str, list]) -> dict[str, UserContext]:
    out: dict[str, UserContext] = {}
    with c.db.session_scope() as s:
        for tenant_name, members in users.items():
            t = s.scalars(select(Tenant).where(Tenant.name == tenant_name)).first()
            if t is None:
                t = Tenant(name=tenant_name)
                s.add(t)
                s.flush()
            for email, display, roles, groups in members:
                u = s.scalars(select(User).where(User.tenant_id == t.id, User.email == email)).first()
                if u is None:
                    u = User(tenant_id=t.id, email=email, display_name=display)
                    s.add(u)
                    s.flush()
                for rn in roles:
                    r = s.scalars(select(Role).where(Role.tenant_id == t.id, Role.name == rn)).first()
                    if r is None:
                        r = Role(tenant_id=t.id, name=rn)
                        s.add(r)
                        s.flush()
                    if s.get(UserRole, (u.id, r.id)) is None:
                        s.add(UserRole(user_id=u.id, role_id=r.id))
                for gn in groups:
                    g = s.scalars(select(Group).where(Group.tenant_id == t.id, Group.name == gn)).first()
                    if g is None:
                        g = Group(tenant_id=t.id, name=gn)
                        s.add(g)
                        s.flush()
                    if s.get(UserGroup, (u.id, g.id)) is None:
                        s.add(UserGroup(user_id=u.id, group_id=g.id))
        s.flush()
        for u in s.scalars(select(User)):
            out[u.email] = load_user_context(s, u.id, u.tenant_id)
    return out


def ingest_corpus(
    c, corpus_dir: Path, users: dict[str, UserContext], only: set[str] | None = None
) -> dict[str, dict]:
    from packages.ingestion.service import upload_document

    manifest = json.loads((corpus_dir / "manifest.json").read_text())
    families: dict[str, str] = {}
    result: dict[str, dict] = {}
    for meta in manifest["documents"]:
        if only and meta["key"] not in only:
            continue
        uploader = users[meta["uploader"]]
        data = (corpus_dir / meta["file"]).read_bytes()
        fam = families.get(meta["family"])
        res = upload_document(
            c,
            uploader,
            io.BytesIO(data),
            filename=meta["file"],
            content_type=None,
            title=meta["title"],
            family_id=fam,
            effective_from=date.fromisoformat(meta["effective_from"]),
            acl=meta["acl"] or None if fam is None else None,
            doc_type=meta.get("doc_type"),
        )
        with c.db.session_scope() as s:
            job = s.get(IngestionJob, res.job_id) if res.job_id else None
            interrupted = bool(res.duplicate and job and job.state not in ("READY", "DEAD_LETTER"))
        if interrupted and c.settings.queue_backend == "inline":
            # re-running the seed after it was stopped: finish the interrupted job from its last
            # completed stage (workers do the same for queued jobs through requeue_stuck)
            from packages.ingestion.pipeline import run_job

            run_job(c, str(res.job_id))
        with c.db.session_scope() as s:
            job = s.get(IngestionJob, res.job_id) if res.job_id else None
            from packages.db.models import Document

            family_id = str(s.get(Document, res.document_id).family_id)
            state = job.state if job else res.status
        families.setdefault(meta["family"], family_id)
        result[meta["key"]] = {
            "document_id": str(res.document_id),
            "version_id": str(res.version_id),
            "family_id": family_id,
            "job_id": str(res.job_id) if res.job_id else None,
            "state": state,
            "tenant": meta["tenant"],
            "version_no": res.version_no,
            "file": meta["file"],
            "title": meta["title"],
        }
    admin_by_tenant = {u.tenant_id: u for u in users.values() if "admin" in u.roles}
    for key, subjects in manifest.get("version_restrictions", {}).items():
        if key not in result:
            continue
        info = result[key]
        owner = users[next(m["uploader"] for m in manifest["documents"] if m["key"] == key)]
        admin = admin_by_tenant[owner.tenant_id]
        for subj in subjects:
            change_acl(c, admin, document_id=info["document_id"], version_id=info["version_id"], subject=subj)
    return result


def seed_all(c, corpus_dir: Path, map_path: Path | None = None) -> dict:
    manifest = json.loads((corpus_dir / "manifest.json").read_text())
    users = seed_users(c, manifest["users"])
    docs = ingest_corpus(c, corpus_dir, users)
    seed_map = {
        "users": {e: {"user_id": str(u.user_id), "tenant_id": str(u.tenant_id)} for e, u in users.items()},
        "documents": docs,
    }
    if map_path:
        map_path.parent.mkdir(parents=True, exist_ok=True)
        map_path.write_text(json.dumps(seed_map, indent=2))
    return seed_map
