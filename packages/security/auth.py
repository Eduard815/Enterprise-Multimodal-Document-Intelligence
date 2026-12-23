"""Authentication: HS256 bearer tokens carrying only identity (sub, tid).

Roles and groups are NOT trusted from the token: they are loaded from the database on
every request, so revoking a role takes effect immediately.
"""

from __future__ import annotations

import time
import uuid

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from packages.core.errors import SecurityError
from packages.core.types import UserContext
from packages.db.models import Group, Role, Tenant, User, UserGroup, UserRole


def issue_token(secret: str, user_id: uuid.UUID, tenant_id: uuid.UUID, ttl_seconds: int) -> str:
    now = int(time.time())
    return jwt.encode(
        {"sub": str(user_id), "tid": str(tenant_id), "iat": now, "exp": now + ttl_seconds},
        secret,
        algorithm="HS256",
    )


def decode_token(secret: str, token: str) -> tuple[uuid.UUID, uuid.UUID]:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "tid", "exp"]})
        return uuid.UUID(claims["sub"]), uuid.UUID(claims["tid"])
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise SecurityError("invalid or expired token") from exc


def load_user_context(session: Session, user_id: uuid.UUID, tenant_id: uuid.UUID) -> UserContext:
    user = session.get(User, user_id)
    tenant = session.get(Tenant, tenant_id)
    if (
        user is None
        or tenant is None
        or user.tenant_id != tenant_id
        or user.status != "active"
        or tenant.status != "active"
    ):
        raise SecurityError("unknown or inactive principal")
    roles = list(
        session.scalars(
            select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)
        )
    )
    groups = list(
        session.scalars(
            select(Group.name)
            .join(UserGroup, UserGroup.group_id == Group.id)
            .where(UserGroup.user_id == user_id)
        )
    )
    return UserContext(
        tenant_id=tenant_id, user_id=user_id, email=user.email, roles=sorted(roles), groups=sorted(groups)
    )
