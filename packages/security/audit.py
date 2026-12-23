"""Audit trail for sensitive operations: upload, query, download, ACL change, delete,
reindex, denied access. Written in the same transaction as the operation itself."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from packages.db.models import AuditEvent


def record(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    action: str,
    resource: str,
    outcome: str = "success",
    **metadata,
) -> AuditEvent:
    ev = AuditEvent(
        tenant_id=tenant_id,
        actor_id=actor_id,
        action=action,
        resource=resource,
        outcome=outcome,
        metadata_json={k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in metadata.items()},
    )
    session.add(ev)
    return ev
