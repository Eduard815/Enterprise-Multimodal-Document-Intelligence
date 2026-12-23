"""Task handlers per worker pool.

A single pipeline handles every stage; pools are separated by *which queue* a worker
consumes, so parser/OCR-heavy and embedding/index work can be scaled independently:

    WORKER_QUEUE=edi:queue:ingest   python -m apps.worker.main     # default pool
"""

from __future__ import annotations

import logging
import time

from packages.ingestion.pipeline import run_job

log = logging.getLogger("edi.worker.tasks")


def handle_ingest(container, job_id: str) -> str:
    t0 = time.perf_counter()
    state = run_job(container, job_id)
    log.info("job %s -> %s in %.1fs", job_id, state, time.perf_counter() - t0)
    return state


HANDLERS = {"ingest": handle_ingest}
