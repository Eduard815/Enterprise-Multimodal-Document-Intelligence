"""Queue abstraction.

* InlineQueue  - runs the job synchronously in-process (tests, single-process demo).
* MemoryQueue  - in-process FIFO + delayed retries (unit tests of the worker loop).
* RedisQueue   - reliable queue: LMOVE to a processing list (crash-safe), sorted set for
                 delayed retries (backoff), dead-letter list. One list per worker pool.

The message is only a job id: the worker always re-reads the job from PostgreSQL.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Protocol

QUEUE_INGEST = "edi:queue:ingest"


class JobQueue(Protocol):
    def enqueue(self, job_id: str, delay_seconds: float = 0.0) -> None: ...

    def dequeue(self, timeout: float = 1.0) -> str | None: ...

    def ack(self, job_id: str) -> None: ...

    def dead_letter(self, job_id: str, reason: str) -> None: ...

    def depth(self) -> dict[str, int]: ...


class MemoryQueue:
    def __init__(self):
        self.ready: deque[str] = deque()
        self.delayed: list[tuple[float, str]] = []
        self.dlq: list[tuple[str, str]] = []
        self.processing: set[str] = set()

    def enqueue(self, job_id: str, delay_seconds: float = 0.0) -> None:
        if delay_seconds > 0:
            self.delayed.append((time.time() + delay_seconds, job_id))
        else:
            self.ready.append(job_id)

    def _promote(self, now: float | None = None) -> None:
        now = now or time.time()
        due = [d for d in self.delayed if d[0] <= now]
        self.delayed = [d for d in self.delayed if d[0] > now]
        self.ready.extend(j for _, j in sorted(due))

    def dequeue(self, timeout: float = 0.0) -> str | None:
        self._promote()
        if not self.ready:
            return None
        job = self.ready.popleft()
        self.processing.add(job)
        return job

    def ack(self, job_id: str) -> None:
        self.processing.discard(job_id)

    def dead_letter(self, job_id: str, reason: str) -> None:
        self.processing.discard(job_id)
        self.dlq.append((job_id, reason))

    def depth(self) -> dict[str, int]:
        return {
            "ready": len(self.ready),
            "delayed": len(self.delayed),
            "processing": len(self.processing),
            "dead_letter": len(self.dlq),
        }

    def drain(self, handler, max_jobs: int = 1000, honor_delay: bool = False) -> int:
        """Test helper: process until empty (delayed jobs promoted immediately unless honor_delay)."""
        n = 0
        while n < max_jobs:
            if not honor_delay:
                self._promote(now=float("inf"))
            job = self.dequeue()
            if job is None:
                break
            handler(job)
            n += 1
        return n


class InlineQueue:
    """Executes immediately; retries are executed inline too (bounded by the pipeline)."""

    def __init__(self, container):
        self.c = container
        self.dlq: list[tuple[str, str]] = []
        self._depth = 0

    def enqueue(self, job_id: str, delay_seconds: float = 0.0) -> None:
        from packages.ingestion.pipeline import run_job

        self._depth += 1
        try:
            run_job(self.c, job_id)
        finally:
            self._depth -= 1

    def dequeue(self, timeout: float = 0.0) -> str | None:
        return None

    def ack(self, job_id: str) -> None:
        pass

    def dead_letter(self, job_id: str, reason: str) -> None:
        self.dlq.append((job_id, reason))

    def depth(self) -> dict[str, int]:
        return {"ready": 0, "processing": self._depth, "dead_letter": len(self.dlq)}


class RedisQueue:
    def __init__(self, url: str, name: str = QUEUE_INGEST):
        import redis

        self.r = redis.Redis.from_url(url, decode_responses=True)
        self.name = name
        self.processing = f"{name}:processing"
        self.delayed = f"{name}:delayed"
        self.dlq = f"{name}:dlq"

    def enqueue(self, job_id: str, delay_seconds: float = 0.0) -> None:
        if delay_seconds > 0:
            self.r.zadd(self.delayed, {job_id: time.time() + delay_seconds})
        else:
            self.r.lpush(self.name, job_id)

    def _promote(self) -> None:
        now = time.time()
        for job_id in self.r.zrangebyscore(self.delayed, 0, now, start=0, num=100):  # type: ignore[union-attr]
            if self.r.zrem(self.delayed, job_id):  # type: ignore[arg-type]  # only one worker wins the promotion
                self.r.lpush(self.name, job_id)  # type: ignore[arg-type]

    def dequeue(self, timeout: float = 1.0) -> str | None:
        self._promote()
        return self.r.blmove(self.name, self.processing, int(max(1, timeout)), "RIGHT", "LEFT")  # type: ignore[return-value]

    def ack(self, job_id: str) -> None:
        self.r.lrem(self.processing, 1, job_id)

    def dead_letter(self, job_id: str, reason: str) -> None:
        pipe = self.r.pipeline()
        pipe.lrem(self.processing, 1, job_id)
        pipe.lpush(self.dlq, f"{job_id}|{reason[:500]}")
        pipe.execute()

    def requeue_stuck(self) -> int:
        """On worker start: jobs left in `processing` by a crashed worker go back to the queue."""
        n = 0
        while self.r.lmove(self.processing, self.name, "RIGHT", "LEFT"):
            n += 1
        return n

    def depth(self) -> dict[str, int]:
        return {
            "ready": self.r.llen(self.name),
            "delayed": self.r.zcard(self.delayed),
            "processing": self.r.llen(self.processing),
            "dead_letter": self.r.llen(self.dlq),
        }

    def ping(self) -> bool:
        return bool(self.r.ping())


def build_queue(container):
    s = container.settings
    if s.queue_backend == "redis":
        return RedisQueue(s.redis_url)
    if s.queue_backend == "memory":
        return MemoryQueue()
    return InlineQueue(container)
