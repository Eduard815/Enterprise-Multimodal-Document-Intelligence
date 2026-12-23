"""Job state machine. Every transition is persisted with a
JobEvent; the worker never assumes a previous stage succeeded just because it received
the task - it re-reads the job state from the database."""

from __future__ import annotations

from sqlalchemy.orm import Session

from packages.core.errors import InvalidStateTransition
from packages.db.models import IngestionJob, JobEvent, utcnow

STAGES = ["PARSING", "NORMALIZING", "CHUNKING", "EMBEDDING", "INDEXING"]
PROGRESS = {
    "QUEUED": 0.0,
    "PARSING": 0.1,
    "NORMALIZING": 0.35,
    "CHUNKING": 0.5,
    "EMBEDDING": 0.65,
    "INDEXING": 0.85,
    "READY": 1.0,
}

ALLOWED: dict[str, set[str]] = {
    "UPLOADED": {"QUEUED"},
    "QUEUED": {"PARSING", "FAILED"},
    "PARSING": {"NORMALIZING", "FAILED"},
    "NORMALIZING": {"CHUNKING", "FAILED"},
    "CHUNKING": {"EMBEDDING", "FAILED"},
    "EMBEDDING": {"INDEXING", "FAILED"},
    "INDEXING": {"READY", "FAILED"},
    # retry policy: back to QUEUED, resumed from the last safe stage; or dead-letter.
    "FAILED": {"QUEUED", "DEAD_LETTER"},
    "DEAD_LETTER": {"QUEUED"},  # manual re-drive after review
    "READY": {"QUEUED"},  # reindex / re-chunk
}
TERMINAL = {"READY", "DEAD_LETTER"}


def transition(session: Session, job: IngestionJob, new_state: str, message: str | None = None) -> None:
    allowed = ALLOWED.get(job.state, set())
    if job.state == "QUEUED" and job.last_completed_stage:
        # resumed job: may only continue at the stage after the last persisted one
        allowed = {next_stage(job.last_completed_stage), "FAILED"}
    if new_state not in allowed:
        raise InvalidStateTransition(job.state, new_state)
    session.add(JobEvent(job_id=job.id, from_state=job.state, to_state=new_state, message=message))
    job.state = new_state
    job.updated_at = utcnow()
    if new_state in PROGRESS:
        job.progress = PROGRESS[new_state]
    if new_state == "READY":
        job.completed_at = utcnow()


def next_stage(last_completed: str | None) -> str:
    if last_completed is None:
        return STAGES[0]
    i = STAGES.index(last_completed)
    return STAGES[i + 1] if i + 1 < len(STAGES) else "READY"
