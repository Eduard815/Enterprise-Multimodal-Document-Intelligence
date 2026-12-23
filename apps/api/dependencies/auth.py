from __future__ import annotations

from fastapi import Depends, Header, Request

from packages.core.errors import SecurityError
from packages.core.types import UserContext
from packages.runtime.container import Container
from packages.security.auth import decode_token, load_user_context


def get_container(request: Request) -> Container:
    return request.app.state.container


def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    c: Container = Depends(get_container),
) -> UserContext:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise SecurityError("missing bearer token")
    user_id, tenant_id = decode_token(c.settings.jwt_secret, token)
    with c.db.session_scope() as s:
        user = load_user_context(s, user_id, tenant_id)
    request.state.user = user
    return user
