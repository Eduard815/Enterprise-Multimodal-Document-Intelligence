from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from apps.api.dependencies.auth import current_user, get_container
from packages.core.config import REPO_ROOT
from packages.core.errors import NotFoundError
from packages.core.types import UserContext
from packages.db.models import (
    AuditEvent,
    Experiment,
    ExperimentResult,
    Group,
    Role,
    User,
    UserGroup,
    UserRole,
)
from packages.ingestion.service import VALID_SUBJECT_TYPES
from packages.runtime.container import Container
from packages.security import acl_admin, audit
from packages.security.authz import require

router = APIRouter(prefix="/v1", tags=["admin"])


class AclChange(BaseModel):
    document_id: str
    version_id: str | None = None
    subject: str = Field(pattern=r"^(tenant|role|group|user):.+$")
    permission: str = Field(default="read", pattern="^(read|deny)$")
    action: str = Field(default="grant", pattern="^(grant|revoke)$")


@router.post("/admin/acl")
def change_acl(
    body: AclChange, user: UserContext = Depends(current_user), c: Container = Depends(get_container)
):
    if body.subject.split(":", 1)[0] not in VALID_SUBJECT_TYPES:
        raise NotFoundError("unknown subject type")
    try:
        uuid.UUID(body.document_id)
    except ValueError as exc:
        raise NotFoundError("document not found") from exc
    payloads = acl_admin.change_acl(
        c,
        user,
        document_id=body.document_id,
        version_id=body.version_id,
        subject=body.subject,
        permission=body.permission,
        action=body.action,
    )
    return {"document_id": body.document_id, "acl_subjects_by_version": payloads}


@router.get("/admin/users")
def list_users(user: UserContext = Depends(current_user), c: Container = Depends(get_container)):
    require(user, "admin:users")
    with c.db.session_scope() as s:
        users = list(s.scalars(select(User).where(User.tenant_id == user.tenant_id)))
        roles = {r.id: r.name for r in s.scalars(select(Role).where(Role.tenant_id == user.tenant_id))}
        groups = {g.id: g.name for g in s.scalars(select(Group).where(Group.tenant_id == user.tenant_id))}
        ur = list(s.scalars(select(UserRole)))
        ug = list(s.scalars(select(UserGroup)))
        return {
            "roles": sorted(roles.values()),
            "groups": sorted(groups.values()),
            "users": [
                {
                    "user_id": str(u.id),
                    "email": u.email,
                    "display_name": u.display_name,
                    "status": u.status,
                    "roles": sorted(roles[x.role_id] for x in ur if x.user_id == u.id and x.role_id in roles),
                    "groups": sorted(
                        groups[x.group_id] for x in ug if x.user_id == u.id and x.group_id in groups
                    ),
                }
                for u in users
            ],
        }


class RolesIn(BaseModel):
    roles: list[str]


@router.put("/admin/users/{user_id}/roles")
def set_roles(
    user_id: str,
    body: RolesIn,
    user: UserContext = Depends(current_user),
    c: Container = Depends(get_container),
):
    require(user, "admin:users")
    with c.db.session_scope() as s:
        target = s.get(User, uuid.UUID(user_id))
        if target is None or target.tenant_id != user.tenant_id:
            raise NotFoundError("user not found")
        roles = {r.name: r for r in s.scalars(select(Role).where(Role.tenant_id == user.tenant_id))}
        for name in body.roles:
            if name not in roles:
                roles[name] = Role(tenant_id=user.tenant_id, name=name)
                s.add(roles[name])
        s.flush()
        for link in s.scalars(select(UserRole).where(UserRole.user_id == target.id)):
            s.delete(link)
        s.flush()
        for name in set(body.roles):
            s.add(UserRole(user_id=target.id, role_id=roles[name].id))
        audit.record(
            s,
            tenant_id=user.tenant_id,
            actor_id=user.user_id,
            action="role_change",
            resource=f"user:{target.id}",
            roles=sorted(set(body.roles)),
        )
    c.query_service.cache.clear()
    return {"user_id": user_id, "roles": sorted(set(body.roles))}


@router.get("/audit")
def audit_events(
    limit: int = 100,
    action: str | None = None,
    user: UserContext = Depends(current_user),
    c: Container = Depends(get_container),
):
    require(user, "audit:read")
    with c.db.session_scope() as s:
        q = select(AuditEvent).where(AuditEvent.tenant_id == user.tenant_id)
        if action:
            q = q.where(AuditEvent.action == action)
        rows = list(s.scalars(q.order_by(AuditEvent.created_at.desc()).limit(min(limit, 1000))))
        return {
            "events": [
                {
                    "id": str(e.id),
                    "actor_id": str(e.actor_id) if e.actor_id else None,
                    "action": e.action,
                    "resource": e.resource,
                    "outcome": e.outcome,
                    "metadata": e.metadata_json,
                    "created_at": e.created_at.isoformat(),
                }
                for e in rows
            ]
        }


@router.get("/benchmarks")
def benchmarks(user: UserContext = Depends(current_user), c: Container = Depends(get_container)):
    require(user, "benchmark:read")
    reports_dir = REPO_ROOT / "benchmarks" / "reports"
    reports, baselines, load_tests = [], [], []
    for p in sorted(reports_dir.glob("*.json"), reverse=True)[:40]:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if p.name.startswith("baseline_"):
            baselines.append(
                {
                    "file": p.name,
                    "embedder": data.get("embedder"),
                    "config": data.get("config"),
                    "overall": data.get("overall", {}),
                }
            )
        elif p.name.startswith("load_"):
            load_tests.append(
                {
                    "file": p.name,
                    **{
                        k: data.get(k)
                        for k in (
                            "mode",
                            "concurrency",
                            "queries",
                            "errors",
                            "throughput_qps",
                            "latency_ms",
                            "concurrent_ingestion",
                            "machine",
                        )
                    },
                }
            )
        else:
            reports.append(
                {
                    "file": p.name,
                    "created_at": data.get("created_at"),
                    "git_sha": data.get("git_sha"),
                    "dataset": data.get("dataset_version"),
                    "embedder": (data.get("environment") or {}).get("embedder"),
                    "configs": data.get("summary", {}),
                }
            )
    with c.db.session_scope() as s:
        exps = list(s.scalars(select(Experiment).order_by(Experiment.created_at.desc()).limit(20)))
        results = (
            list(
                s.scalars(
                    select(ExperimentResult).where(ExperimentResult.experiment_id.in_([e.id for e in exps]))
                )
            )
            if exps
            else []
        )
        experiments = [
            {
                "id": str(e.id),
                "name": e.name,
                "git_sha": e.git_sha,
                "dataset": e.dataset_version,
                "config": e.config_json,
                "created_at": e.created_at.isoformat(),
                "metrics": {
                    f"{r.slice_name}/{r.metric_name}": r.metric_value
                    for r in results
                    if r.experiment_id == e.id
                },
            }
            for e in exps
        ]
    return {"reports": reports, "baselines": baselines, "load_tests": load_tests, "experiments": experiments}
