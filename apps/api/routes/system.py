from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel
from sqlalchemy import select

from apps.api.dependencies.auth import current_user, get_container
from packages.core.errors import SecurityError
from packages.core.types import UserContext
from packages.db.models import Tenant, User
from packages.runtime.container import Container
from packages.security.auth import issue_token, load_user_context

router = APIRouter(tags=["system"])


@router.get("/health")
def health(c: Container = Depends(get_container)):
    checks: dict[str, str] = {}
    for name, fn in (
        ("database", c.db.ping),
        ("index", c.index.ping),
        ("object_storage", c.storage.ping),
        ("queue", getattr(c.queue, "ping", lambda: True)),
    ):
        try:
            checks[name] = "ok" if fn() else "fail"
        except Exception as exc:
            checks[name] = f"fail: {type(exc).__name__}"
    ok = all(v == "ok" for v in checks.values())
    llm = "not used (extractive)"
    if hasattr(c.generator, "ping"):
        try:
            llm = "ok" if c.generator.ping() else "fail"
        except Exception as exc:
            llm = f"unavailable: {type(exc).__name__} - answers fall back to extractive"
    body = {
        "status": "ok" if ok else "degraded",
        "env": c.settings.app_env,
        "checks": checks,
        "llm": llm,
        "providers": {
            "index": c.settings.index_backend,
            "storage": c.settings.storage_backend,
            "queue": c.settings.queue_backend,
            "embeddings": c.embedder.model_version,
            "reranker": c.reranker.name,
            "ocr": c.settings.ocr_provider,
            "llm": c.generator.name,
        },
    }
    return JSONResponse(status_code=200 if ok else 503, content=body)


@router.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


class DevLogin(BaseModel):
    email: str


@router.get("/v1/auth/dev-users")
def dev_users(c: Container = Depends(get_container)):
    if not c.settings.dev_login_allowed:
        raise SecurityError("dev login disabled")
    with c.db.session_scope() as s:
        rows = s.execute(
            select(User, Tenant).join(Tenant, Tenant.id == User.tenant_id).order_by(Tenant.name, User.email)
        ).all()
        out = []
        for u, t in rows:
            ctx = load_user_context(s, u.id, t.id)
            out.append(
                {
                    "email": u.email,
                    "display_name": u.display_name,
                    "tenant": t.name,
                    "roles": ctx.roles,
                    "groups": ctx.groups,
                }
            )
        return {"users": out}


@router.post("/v1/auth/dev-login")
def dev_login(body: DevLogin, c: Container = Depends(get_container)):
    """Local/demo only: issue a token for a seeded user. Disabled outside APP_ENV=local/test."""
    if not c.settings.dev_login_allowed:
        raise SecurityError("dev login disabled")
    with c.db.session_scope() as s:
        u = s.scalars(select(User).where(User.email == body.email)).first()
        if u is None:
            raise SecurityError("unknown principal")
        token = issue_token(c.settings.jwt_secret, u.id, u.tenant_id, c.settings.jwt_ttl_seconds)
        ctx = load_user_context(s, u.id, u.tenant_id)
        return {"access_token": token, "token_type": "bearer", "user": ctx.model_dump(mode="json")}


@router.get("/v1/auth/me")
def me(user: UserContext = Depends(current_user)):
    return {**user.model_dump(mode="json"), "subjects": user.subjects}
