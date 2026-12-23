"""Controlled reindexing.

* Per version: re-chunk + re-embed + re-index from the persisted normalized model (no OCR).
* Whole index: build `alias__vN` next to the live collection, smoke-check it (point counts,
  cross-tenant ACL probe, optional benchmark gate), then switch the alias atomically.
  The previous collection is kept for rollback.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select

from packages.core.types import UserContext
from packages.db.models import Chunk as ChunkRow
from packages.db.models import Document, DocumentVersion, IndexVersion, IngestionJob, JobEvent, utcnow
from packages.indexing.base import SearchFilter
from packages.security import audit


def request_version_reindex(c, user: UserContext, version_id: uuid.UUID) -> uuid.UUID:
    with c.db.session_scope() as s:
        v = s.get(DocumentVersion, version_id)
        if v is None or v.tenant_id != user.tenant_id:
            from packages.core.errors import NotFoundError

            raise NotFoundError("version not found")
        job = IngestionJob(
            tenant_id=v.tenant_id,
            version_id=v.id,
            kind="reindex",
            state="QUEUED",
            last_completed_stage="NORMALIZING",
        )
        s.add(job)
        s.flush()
        s.add(
            JobEvent(
                job_id=job.id,
                from_state=None,
                to_state="QUEUED",
                message="reindex requested (re-chunk from normalized model)",
            )
        )
        audit.record(
            s, tenant_id=user.tenant_id, actor_id=user.user_id, action="reindex", resource=f"version:{v.id}"
        )
        jid = job.id
    c.queue.enqueue(str(jid))
    return jid


def rechunk_all_versions(c, reason: str = "re-chunk after a chunker change") -> list[str]:
    """Re-chunk every READY version from its persisted normalized model (no parsing, no OCR),
    e.g. after the chunker changed. With the inline queue the jobs run now; otherwise the workers
    pick them up. Embeddings of unchanged chunks come from the cache.

    Safe to run again after an interruption: versions already chunked with the current chunker
    are skipped, and an unfinished reindex job is resumed instead of starting a second one."""
    from packages.chunking.strategies import get_chunker
    from packages.ingestion.state_machine import TERMINAL

    impl = get_chunker(c.settings.chunker)
    current = f"{impl.name}:{impl.version}"
    with c.db.session_scope() as s:
        ids = []
        for v in s.scalars(select(DocumentVersion).where(DocumentVersion.status == "READY")):
            pending = s.scalars(
                select(IngestionJob)
                .where(
                    IngestionJob.version_id == v.id,
                    IngestionJob.kind == "reindex",
                    IngestionJob.state.not_in(TERMINAL),
                )
                .order_by(IngestionJob.created_at.desc())
            ).first()
            if pending is not None:
                ids.append(str(pending.id))
                continue
            versions_used = set(
                s.scalars(select(ChunkRow.chunker_version).where(ChunkRow.version_id == v.id).distinct())
            )
            if versions_used == {current}:
                continue
            job = IngestionJob(
                tenant_id=v.tenant_id,
                version_id=v.id,
                kind="reindex",
                state="QUEUED",
                last_completed_stage="NORMALIZING",
            )
            s.add(job)
            s.flush()
            s.add(JobEvent(job_id=job.id, from_state=None, to_state="QUEUED", message=reason))
            audit.record(
                s, tenant_id=v.tenant_id, actor_id=None, action="reindex", resource=f"version:{v.id}"
            )
            ids.append(str(job.id))
    _run_jobs(c, ids)
    return ids


def reparse_all_versions(
    c,
    reason: str = "re-parse after a parser or normalization change",
    version_ids: list[str] | None = None,
) -> list[str]:
    """Re-process every READY version (or only `version_ids`) from its original file: parsing (OCR
    included), normalization (chart reading if FIGURE_READER is set), chunking, embedding, indexing.
    Needed when the parser output changes (PIPELINE_VERSION), e.g. charts drawn as vector graphics
    becoming figures.

    Safe to run again after an interruption: a version whose last re-parse with the current
    pipeline version finished is skipped, and an unfinished reindex job is resumed."""
    from packages.db.models import StageRun
    from packages.ingestion.state_machine import TERMINAL

    pv = c.settings.pipeline_version
    only = {uuid.UUID(v) for v in version_ids} if version_ids else None
    with c.db.session_scope() as s:
        ids = []
        for v in s.scalars(select(DocumentVersion).where(DocumentVersion.status == "READY")):
            if only is not None and v.id not in only:
                continue
            jobs = s.scalars(
                select(IngestionJob)
                .where(IngestionJob.version_id == v.id, IngestionJob.kind == "reindex")
                .order_by(IngestionJob.created_at.desc())
            ).all()
            pending = next((j for j in jobs if j.state not in TERMINAL), None)
            if pending is not None:
                ids.append(str(pending.id))
                continue
            done = any(
                j.state == "READY"
                and s.scalars(
                    select(StageRun.idempotency_key).where(
                        StageRun.job_id == j.id,
                        StageRun.stage == "PARSING",
                        StageRun.idempotency_key.like(f"%:PARSING:{pv}:%"),
                    )
                ).first()
                for j in jobs
            )
            if done:
                continue
            job = IngestionJob(
                tenant_id=v.tenant_id,
                version_id=v.id,
                kind="reindex",
                state="QUEUED",
                last_completed_stage=None,
            )
            s.add(job)
            s.flush()
            s.add(JobEvent(job_id=job.id, from_state=None, to_state="QUEUED", message=reason))
            audit.record(
                s, tenant_id=v.tenant_id, actor_id=None, action="reindex", resource=f"version:{v.id}"
            )
            ids.append(str(job.id))
    _run_jobs(c, ids)
    return ids


def _run_jobs(c, ids: list[str]) -> None:
    for jid in ids:
        if c.settings.queue_backend == "inline":
            from packages.ingestion.pipeline import run_job

            run_job(c, jid)
        else:
            c.queue.enqueue(jid)


@dataclass
class RebuildReport:
    collection: str
    points: int = 0
    expected: int = 0
    checks: dict = field(default_factory=dict)
    activated: bool = False
    previous: str | None = None


def rebuild_index(c, index_version: str, gate=None, activate: bool = True) -> RebuildReport:
    from packages.ingestion.pipeline import index_version as index_one

    name = c.index_manager.create_version(index_version)
    report = RebuildReport(collection=name)
    with c.db.session_scope() as s:
        pairs = [
            (v, s.get(Document, v.document_id))
            for v in s.scalars(select(DocumentVersion).where(DocumentVersion.status == "READY"))
        ]
        report.expected = sum(
            1
            for _ in s.scalars(
                select(ChunkRow.id)
                .join(DocumentVersion, DocumentVersion.id == ChunkRow.version_id)
                .where(DocumentVersion.status == "READY", ChunkRow.kind != "parent")
            )
        )
        s.expunge_all()
    for v, d in pairs:
        report.points += index_one(c, v, d, collection=name)
    report.checks["point_count"] = report.points == report.expected == c.index.count(name)
    # cross-tenant probe: a random tenant must see nothing
    probe = SearchFilter(tenant_id=str(uuid.uuid4()), acl_subjects=["tenant:*"])
    report.checks["acl_probe_empty"] = not c.index.search_sparse(name, "policy security report", probe, 5)
    if gate is not None:
        report.checks["benchmark_gate"] = bool(gate(name))
    with c.db.session_scope() as s:
        iv = s.scalars(select(IndexVersion).where(IndexVersion.name == name)).first() or IndexVersion(
            name=name,
            alias=c.settings.index_alias,
            embedding_model=c.embedder.model_version,
            chunker=c.settings.chunker,
        )
        iv.metrics_json = {"points": report.points, "checks": report.checks}
        iv.status = "building"
        s.add(iv)
    if activate and all(report.checks.values()):
        report.previous = activate_collection(c, name)
        report.activated = True
    return report


def activate_collection(c, name: str) -> str | None:
    previous = c.index_manager.activate(name)
    with c.db.session_scope() as s:
        for iv in s.scalars(select(IndexVersion).where(IndexVersion.alias == c.settings.index_alias)):
            if iv.name == name:
                iv.status, iv.activated_at = "active", utcnow()
            elif iv.status == "active":
                iv.status = "retired"
    c.query_service.cache.clear()
    return previous


def rollback_index(c, previous: str) -> None:
    activate_collection(c, previous)
