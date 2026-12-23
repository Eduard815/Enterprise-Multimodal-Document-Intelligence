"""Ingestion pipeline: QUEUED -> PARSING -> NORMALIZING -> CHUNKING -> EMBEDDING -> INDEXING -> READY.

* Every transition is persisted before work starts and after it completes.
* Each stage's output is persisted (object storage / tables) so a retry resumes from the
  last safe stage instead of redoing OCR.
* Idempotency ledger: tenant + version + stage + pipeline_version; re-delivered messages
  for finished stages are no-ops. Index point ids are deterministic (upsert, not insert).
* A reindex never takes a working version away: new chunks are staged in object storage and
  replace the old rows only after the index accepted their points; stale points go last.
* Retry taxonomy: transient -> exponential backoff + jitter; malformed parser output ->
  one retry; permanent / security -> FAILED + actionable error -> DEAD_LETTER.
"""

from __future__ import annotations

import contextlib
import json
import logging
import random
import time
import uuid
from datetime import timedelta

from sqlalchemy import delete, select

from packages.chunking.strategies import get_chunker
from packages.core.errors import MalformedOutputError, PlatformError
from packages.core.ids import embedding_key, index_point_id, ingestion_key
from packages.db.models import (
    Chunk as ChunkRow,
)
from packages.db.models import (
    Document,
    DocumentVersion,
    Element,
    EmbeddingCache,
    IngestionJob,
    Page,
    StageRun,
    utcnow,
)
from packages.indexing.service import build_points, date_int
from packages.ingestion.state_machine import STAGES, TERMINAL, next_stage, transition
from packages.normalization.model import NormalizedDocument
from packages.normalization.normalizer import normalize_document
from packages.observability.metrics import (
    DLQ,
    EMBED_BATCH_LATENCY,
    INGEST_DURATION,
    INGEST_JOBS,
    INGEST_PAGES,
    JOB_RETRIES,
    OCR_FAILURES,
)
from packages.observability.tracing import span, start_trace
from packages.parsing import router as parse_router
from packages.security.authz import index_acl_subjects
from packages.storage.base import figure_key, normalized_key, page_image_key, prefix_of, table_key

log = logging.getLogger("edi.pipeline")


def backoff_delay(retry: int, base: float, cap: float) -> float:
    """Exponential backoff with full jitter."""
    return random.uniform(0, min(cap, base * (2**retry)))


def run_job(c, job_id: str) -> str:
    """Runs (or resumes) one job. Returns the final state. Safe to call repeatedly."""
    jid = uuid.UUID(job_id)
    started = time.perf_counter()
    with c.db.session_scope() as s:
        job = s.get(IngestionJob, jid)
        if job is None:
            log.warning("job %s not found; dropping message", job_id)
            return "MISSING"
        if job.state in TERMINAL:
            return job.state  # duplicate delivery
        if job.state in STAGES:  # a worker crashed mid-stage: record and resume safely
            transition(s, job, "FAILED", "worker interrupted mid-stage")
            transition(s, job, "QUEUED", "resumed after interruption")
        if job.state == "FAILED":
            transition(s, job, "QUEUED", "re-driven")
        version_id = job.version_id
    current = None
    with start_trace("ingestion_job", job_id=job_id, version_id=str(version_id)):
        try:
            while True:
                with c.db.session_scope() as s:
                    job = s.get(IngestionJob, jid)
                    stage = next_stage(job.last_completed_stage)
                    if stage == "READY":
                        _finish(c, s, job)
                        break
                    transition(s, job, stage)
                    current = stage
                with span(f"stage_{stage.lower()}"):
                    out = _run_stage(c, jid, stage)
                with c.db.session_scope() as s:
                    job = s.get(IngestionJob, jid)
                    job.last_completed_stage = stage
                    job.stats_json = {**(job.stats_json or {}), stage.lower(): out}
        except PlatformError as exc:
            return _handle_failure(c, jid, current, exc)
        except Exception as exc:  # unknown bug: treat as permanent, keep the message actionable
            log.exception("unexpected failure in job %s", job_id)
            err = PlatformError(f"unexpected error: {type(exc).__name__}: {exc}")
            return _handle_failure(c, jid, current, err)
    INGEST_DURATION.observe(time.perf_counter() - started)
    INGEST_JOBS.labels(state="READY").inc()
    c.queue.ack(job_id)
    return "READY"


def _finish(c, s, job: IngestionJob) -> None:
    transition(s, job, "READY")
    v = s.get(DocumentVersion, job.version_id)
    v.status = "READY"
    d = s.get(Document, v.document_id)
    d.status = "READY"
    job.error = job.error_code = job.failed_stage = None


def _handle_failure(c, jid: uuid.UUID, stage: str | None, exc: PlatformError) -> str:
    s_ = c.settings
    with c.db.session_scope() as s:
        job = s.get(IngestionJob, jid)
        job.failed_stage = stage or job.state
        job.error = exc.message[:2000]
        job.error_code = exc.code
        if job.state != "FAILED":
            transition(s, job, "FAILED", exc.message[:500])
        if stage == "PARSING":
            OCR_FAILURES.labels(kind=exc.code).inc()
        limit = getattr(exc, "max_attempts", s_.max_job_retries)
        attempts_for_kind = (
            job.retry_count
            if not isinstance(exc, MalformedOutputError)
            else (job.stats_json or {}).get("malformed_retries", 0)
        )
        if exc.retryable and attempts_for_kind < limit:
            job.retry_count += 1
            if isinstance(exc, MalformedOutputError):
                job.stats_json = {**(job.stats_json or {}), "malformed_retries": attempts_for_kind + 1}
            delay = backoff_delay(job.retry_count, s_.retry_base_delay_seconds, s_.retry_max_delay_seconds)
            job.next_attempt_at = utcnow() + timedelta(seconds=delay)
            transition(s, job, "QUEUED", f"retry {job.retry_count} in {delay:.1f}s ({exc.code})")
            JOB_RETRIES.labels(stage=job.failed_stage or "?", code=exc.code).inc()
            retry, final = True, "QUEUED"
        else:
            transition(s, job, "DEAD_LETTER", f"{exc.code}: {exc.message[:300]}")
            v = s.get(DocumentVersion, job.version_id)
            if v.status != "READY":  # a failed reindex leaves the version as searchable as before
                v.status = "FAILED"
            DLQ.labels(stage=job.failed_stage or "?").inc()
            INGEST_JOBS.labels(state="DEAD_LETTER").inc()
            retry, final, delay = False, "DEAD_LETTER", 0.0
    if retry:
        c.queue.ack(str(jid))
        c.queue.enqueue(str(jid), delay_seconds=delay)
    else:
        if stage == "INDEXING":
            _drop_orphan_points(c, jid)
        c.queue.dead_letter(str(jid), f"{exc.code}: {exc.message}")
    return final


def _drop_orphan_points(c, jid: uuid.UUID) -> None:
    """Best effort: points of chunks that never replaced the stored ones. Retrieval ignores them
    (no database row), but they would take places among the candidates."""
    with contextlib.suppress(Exception):
        with c.db.session_scope() as s:
            version_id = s.get(IngestionJob, jid).version_id
        target = c.index_manager.active_collection()
        if target:
            keep = [index_point_id(ch.id, target) for ch in _load_chunks(c, version_id)]
            c.index.delete_version(target, str(version_id), keep=keep)


# --------------------------------------------------------------------------- stages
def _ledger(c, s, job: IngestionJob, stage: str) -> tuple[str, StageRun | None]:
    v = s.get(DocumentVersion, job.version_id)
    key = ingestion_key(
        v.tenant_id,
        v.id,
        stage,
        f"{c.settings.pipeline_version}:{c.settings.chunker}:{job.id if job.kind == 'reindex' else ''}",
    )
    return key, s.get(StageRun, key)


def _run_stage(c, jid: uuid.UUID, stage: str) -> dict:
    with c.db.session_scope() as s:
        job = s.get(IngestionJob, jid)
        key, done = _ledger(c, s, job, stage)
        if done is not None:
            return {**done.output_json, "idempotent_skip": True}
        v = s.get(DocumentVersion, job.version_id)
        d = s.get(Document, v.document_id)
        ctx = {"version": v, "document": d, "job": job}
        s.expunge_all()
    fn = {
        "PARSING": _parse,
        "NORMALIZING": _normalize,
        "CHUNKING": _chunk,
        "EMBEDDING": _embed,
        "INDEXING": _index,
    }[stage]
    out = fn(c, ctx)
    with c.db.session_scope() as s:
        s.merge(StageRun(idempotency_key=key, job_id=jid, stage=stage, output_json=out))
    return out


def _prefix(v: DocumentVersion) -> str:
    return prefix_of(v.storage_key)


def _parse(c, ctx) -> dict:
    v: DocumentVersion = ctx["version"]
    d: Document = ctx["document"]
    data = c.storage.get_bytes(v.storage_key)
    out = parse_router.parse(
        data,
        v.mime_type,
        document_id=d.id,
        version_id=v.id,
        title=d.title,
        ocr=c.ocr,
        min_chars_per_page=c.settings.ocr_min_chars_per_page,
    )
    prefix = _prefix(v)
    for ref, art in out.artifacts.items():
        c.storage.put_bytes(f"{prefix}/artifacts/{ref}.png", art.data, art.content_type)
    c.storage.put_bytes(
        f"{prefix}/normalized/parsed.json", out.doc.model_dump_json().encode(), "application/json"
    )
    INGEST_PAGES.labels(route=out.route.value).inc(len(out.doc.pages))
    return {"route": out.route.value, **out.stats}


def _normalize(c, ctx) -> dict:
    v: DocumentVersion = ctx["version"]
    prefix = _prefix(v)
    raw = NormalizedDocument.model_validate_json(c.storage.get_bytes(f"{prefix}/normalized/parsed.json"))
    doc = normalize_document(raw)
    # move parser artifacts to their canonical keys (figure-0001.png, page-0001.png)
    fig_n = tbl_n = 0
    for page in doc.pages:
        if page.image_key and page.image_key.startswith("ref:"):
            src = f"{prefix}/artifacts/{page.image_key[4:]}.png"
            dst = page_image_key(prefix, page.page_no)
            c.storage.put_bytes(dst, c.storage.get_bytes(src), "image/png")
            page.image_key = dst
        for el in page.elements:
            if el.type == "figure":
                fig_n += 1
                ref = el.payload.pop("crop_ref", None)
                if ref:
                    dst = figure_key(prefix, fig_n)
                    c.storage.put_bytes(
                        dst, c.storage.get_bytes(f"{prefix}/artifacts/{ref}.png"), "image/png"
                    )
                    el.payload["image_key"] = dst
            elif el.type == "table":
                tbl_n += 1
                c.storage.put_bytes(
                    table_key(prefix, tbl_n),
                    json.dumps(
                        {
                            "table_id": el.element_id,
                            "page": page.page_no,
                            "headers": el.payload.get("headers"),
                            "rows": el.payload.get("rows"),
                            "bbox": el.bbox,
                            "caption": el.payload.get("caption"),
                        }
                    ).encode(),
                    "application/json",
                )
    # charts: a vision model reads figure crops and OCR pages (FIGURE_READER, off by default)
    from packages.figures.reader import read_figures

    reading = read_figures(doc, c.figure_reader, c.storage, prefix)
    c.storage.put_bytes(normalized_key(prefix), doc.model_dump_json().encode(), "application/json")
    with c.db.session_scope() as s:
        # idempotent: replace geometry rows for this version
        s.execute(delete(Element).where(Element.version_id == v.id))
        s.execute(delete(Page).where(Page.version_id == v.id))
        for page in doc.pages:
            p = Page(
                version_id=v.id,
                page_no=page.page_no,
                width=page.width,
                height=page.height,
                image_key=page.image_key,
                text_chars=sum(len(e.text or "") for e in page.elements),
                ocr_used=page.ocr_used,
            )
            s.add(p)
            s.flush()
            for el in page.elements:
                s.add(
                    Element(
                        version_id=v.id,
                        page_id=p.id,
                        element_key=el.element_id,
                        page_no=page.page_no,
                        type=el.type,
                        text=el.text,
                        bbox=el.bbox,
                        section_path=el.section_path,
                        metadata_json=el.payload,
                    )
                )
        dv = s.get(DocumentVersion, v.id)
        dv.page_count = len(doc.pages)
        dv.parser_route = doc.metadata.get("route")
    return {
        "pages": len(doc.pages),
        "elements": sum(len(p.elements) for p in doc.pages),
        "tables": tbl_n,
        "figures": fig_n,
        "figure_reading": reading,
    }


def _chunk(c, ctx) -> dict:
    v: DocumentVersion = ctx["version"]
    doc = NormalizedDocument.model_validate_json(c.storage.get_bytes(normalized_key(_prefix(v))))
    s_ = c.settings
    chunker = get_chunker(s_.chunker, s_.chunk_max_tokens, s_.chunk_overlap_tokens)
    chunks = chunker.chunk(doc)
    if not chunks:
        from packages.core.errors import InvalidDocumentError

        raise InvalidDocumentError("no extractable text (empty or unreadable document)", stage="CHUNKING")
    staged = [
        {
            "id": ch.id,
            "parent_id": ch.parent_id,
            "kind": ch.kind,
            "ord": ch.ord,
            "text": ch.text,
            "token_count": ch.token_count,
            "content_hash": ch.content_hash,
            "element_ids": ch.element_ids,
            "section_path": ch.section_path,
            "locator_json": ch.locator,
            "chunker_version": f"{chunker.name}:{chunker.version}",
        }
        for ch in chunks
    ]
    c.storage.put_bytes(_staged_key(v, ctx["job"].id), json.dumps(staged).encode(), "application/json")
    return {
        "chunks": len(chunks),
        "chunker": chunker.name,
        "indexable": sum(1 for ch in chunks if ch.indexable),
    }


def _staged_key(v: DocumentVersion, job_id: uuid.UUID) -> str:
    return f"{_prefix(v)}/normalized/chunks-{job_id}.json"


def _staged_rows(c, ctx) -> list[dict] | None:
    """Chunks prepared by this job and not yet stored; None once they replaced the previous ones."""
    key = _staged_key(ctx["version"], ctx["job"].id)
    return json.loads(c.storage.get_bytes(key)) if c.storage.exists(key) else None


def _to_chunks(version_id: uuid.UUID, rows: list[dict]):
    from packages.chunking.base import Chunk

    return [
        Chunk(
            id=r["id"],
            version_id=version_id,
            parent_id=r["parent_id"],
            kind=r["kind"],
            ord=r["ord"],
            text=r["text"],
            element_ids=r["element_ids"],
            section_path=r["section_path"],
            locator=r["locator_json"],
            token_count=r["token_count"],
            content_hash=r["content_hash"],
        )
        for r in sorted(rows, key=lambda r: r["ord"])
        if r["kind"] != "parent"
    ]


_CHUNK_FIELDS = (
    "id",
    "parent_id",
    "kind",
    "ord",
    "text",
    "token_count",
    "content_hash",
    "element_ids",
    "section_path",
    "locator_json",
)


def _load_chunks(c, version_id: uuid.UUID):
    with c.db.session_scope() as s:
        rows = [
            {f: getattr(r, f) for f in _CHUNK_FIELDS}
            for r in s.scalars(select(ChunkRow).where(ChunkRow.version_id == version_id))
        ]
    return _to_chunks(version_id, rows)


def _replace_chunk_rows(c, v: DocumentVersion, staged: list[dict]) -> None:
    with c.db.session_scope() as s:  # one transaction: queries see the old chunks or the new ones
        s.execute(delete(ChunkRow).where(ChunkRow.version_id == v.id))
        for r in staged:
            s.add(ChunkRow(tenant_id=v.tenant_id, document_id=v.document_id, version_id=v.id, **r))


def embed_chunks(c, chunks, title: str) -> list[list[float]]:
    """Embedding with a persistent cache keyed by chunk_id + embedding model version."""
    emb = c.embedder
    keys = [embedding_key(ch.id, emb.model_version) for ch in chunks]
    with c.db.session_scope() as s:
        cached = (
            {r.key: r.vector for r in s.scalars(select(EmbeddingCache).where(EmbeddingCache.key.in_(keys)))}
            if keys
            else {}
        )
    missing = [i for i, k in enumerate(keys) if k not in cached]
    bs = c.settings.embedding_batch_size
    for start in range(0, len(missing), bs):
        idx = missing[start : start + bs]
        t0 = time.perf_counter()
        vecs = emb.embed_texts([chunks[i].index_text(title) for i in idx])
        EMBED_BATCH_LATENCY.observe(time.perf_counter() - t0)
        with c.db.session_scope() as s:
            for i, vec in zip(idx, vecs, strict=True):
                cached[keys[i]] = vec
                s.merge(EmbeddingCache(key=keys[i], model=emb.model_version, dim=len(vec), vector=vec))
    return [cached[k] for k in keys]


def _embed(c, ctx) -> dict:
    v: DocumentVersion = ctx["version"]
    staged = _staged_rows(c, ctx)
    chunks = _to_chunks(v.id, staged) if staged is not None else _load_chunks(c, v.id)
    embed_chunks(c, chunks, ctx["document"].title)
    return {"embedded": len(chunks), "model": c.embedder.model_version}


def version_payload(c, v: DocumentVersion, d: Document) -> dict:
    with c.db.session_scope() as s:
        acl = index_acl_subjects(s, s.get(DocumentVersion, v.id))
    return {
        "tenant_id": str(v.tenant_id),
        "document_id": str(d.id),
        "family_id": str(d.family_id),
        "version_id": str(v.id),
        "title": d.title,
        "effective_from": date_int(v.effective_from, 0),
        "effective_to": date_int(v.effective_to, 99991231),
        "acl_subjects": acl,
    }


def index_version(
    c, v: DocumentVersion, d: Document, collection: str | None = None, staged: list[dict] | None = None
) -> int:
    chunks = _to_chunks(v.id, staged) if staged is not None else _load_chunks(c, v.id)
    vectors = embed_chunks(c, chunks, d.title)
    target = collection or c.index_manager.ensure_active(c.settings.index_version)
    points = build_points(
        chunks, vectors, index_version=target, title=d.title, base_payload=version_payload(c, v, d)
    )
    # order matters: add the new points, switch the rows, then drop the stale points. A failure at
    # any step leaves either the previous chunks or the new ones complete and searchable.
    c.index.upsert(target, points)
    if staged is not None:
        _replace_chunk_rows(c, v, staged)
    c.index.delete_version(target, str(v.id), keep=[p.id for p in points])
    return len(points)


def _index(c, ctx) -> dict:
    n = index_version(c, ctx["version"], ctx["document"], staged=_staged_rows(c, ctx))
    c.storage.delete(_staged_key(ctx["version"], ctx["job"].id))
    return {"points": n, "collection": c.index_manager.active_collection()}
