"""Worker process: pulls job ids from the queue and runs the ingestion pipeline.

Run: python -m apps.worker.main   (QUEUE_BACKEND=redis)
Pools can be scaled independently by running several workers (docker compose --scale worker=N).
"""

from __future__ import annotations

import logging
import signal
import time

from apps.worker.tasks.ingest import handle_ingest
from packages.core.config import get_settings
from packages.observability.metrics import QUEUE_DEPTH
from packages.observability.tracing import setup_tracing
from packages.runtime.container import Container

log = logging.getLogger("edi.worker")
_stop = False


def _handle(sig, _frame):
    global _stop
    log.info("signal %s received, finishing current job", sig)
    _stop = True


def main() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    setup_tracing("edi-worker", settings.otel_exporter_otlp_endpoint)
    c = Container(settings)
    c.db.ping()
    c.init_infra()
    q = c.queue
    if hasattr(q, "requeue_stuck"):
        n = q.requeue_stuck()
        if n:
            log.warning("re-queued %d jobs left in processing by a previous worker", n)
    try:
        from prometheus_client import start_http_server

        start_http_server(9101)
    except OSError:
        log.warning("metrics port 9101 busy; worker metrics not exposed")
    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)
    log.info("worker started (queue=%s)", settings.queue_backend)
    while not _stop:
        job_id = q.dequeue(timeout=2.0)
        for name, val in q.depth().items():
            QUEUE_DEPTH.labels(queue=name).set(val)
        if job_id is None:
            if settings.queue_backend != "redis":
                time.sleep(0.5)
            continue
        handle_ingest(c, job_id)


if __name__ == "__main__":
    main()
