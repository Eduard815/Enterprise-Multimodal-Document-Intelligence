# Architecture

## Components and data flow

```
 Browser (apps/web, no-build SPA)          Workers (apps/worker)            
        │  JWT                               ▲ job ids (Redis lists)          
        ▼                                    │                                
 FastAPI gateway (apps/api) ──── jobs ───────┘   parse → normalize → chunk → embed → index
   │  validate, authorize, store metadata,          │          │          │        │
   │  create jobs, answer queries                   ▼          ▼          ▼        ▼
   ├── PostgreSQL  (source of truth: tenants, users, ACL, documents, versions, pages,
   │               elements, chunks, jobs, job events, queries, evidence, experiments, audit)
   ├── Object storage (MinIO / S3 / local FS): originals, page renders, figure crops,
   │               table JSON, normalized/document.json
   ├── Qdrant (or local index): dense + BM25 sparse vectors + payload filters, behind an alias
   └── Query pipeline: plan → authorize → dense ∥ sparse → RRF → DB re-check → rerank
                       → evidence pack → abstain? → generate → verify citations → persist + audit
```

| Package | Responsibility |
|---|---|
| `packages/core` | settings, error taxonomy, ids / idempotency keys, text utils, shared contracts |
| `packages/db` | SQLAlchemy models (23 tables), Alembic migrations |
| `packages/storage` | `ObjectStorage` protocol; local and S3/MinIO adapters; key layout; signed tokens |
| `packages/ingestion` | upload validation (MIME, magic bytes, size, streaming SHA-256), upload service, state machine, queues, pipeline |
| `packages/parsing`, `packages/ocr` | routing (LOCAL_PARSE / FORMAT_PARSER / OCR_LAYOUT / HYBRID_PARSE), PyMuPDF / python-docx / python-pptx parsers, OCR provider + layout reconstruction |
| `packages/figures` | chart reading at indexing time (FIGURE_READER=ollama): a local vision model reads figure crops, charts drawn as vector graphics and OCR pages; the reading becomes the figure's text, marked `read_by` |
| `packages/normalization` | Normalized Document Model + normalizer (headers/footers, sections, captions, ids, validation) |
| `packages/chunking` | fixed / recursive / structure-aware / parent-child behind one `Chunker` protocol |
| `packages/embeddings`, `packages/indexing` | providers; index protocol; Qdrant + local implementations; index versions and aliases |
| `packages/retrieval`, `packages/reranking` | hybrid retrieval, RRF, dedupe, diversity, parent expansion; rerankers |
| `packages/query_intelligence` | `QueryPlan`, rule router, optional LLM router, temporal parsing |
| `packages/evidence`, `packages/generation`, `packages/citations` | evidence pack, abstention, table cells, comparison matrix, diff; generators; citation verifier |
| `packages/security` | JWT auth, RBAC, pre-retrieval ACL scope, ACL admin, audit |
| `packages/evaluation` | demo corpus, seeding, golden dataset, metrics, benchmark runner, calibration |
| `packages/observability` | OpenTelemetry tracing with per-request breakdown, Prometheus metrics |
| `packages/answering` | orchestration of query / compare (the only place that composes the stages) |
| `packages/runtime` | composition root: picks concrete adapters from settings |

Modularity rules (enforced by review): `packages/*` never import `apps/*`; business logic is testable
without HTTP; every provider is behind a protocol; no retrieval function accepts a call without a
tenant and ACL subjects (`SearchFilter.__post_init__` raises `SecurityError`).

## Trust boundaries

1. **Client → API**: everything from the client is untrusted. Identity comes only from a signed JWT
   (`sub`, `tid`); roles and groups are re-loaded from PostgreSQL on every request.
2. **API → index**: the index is *not* a source of truth for permissions. PostgreSQL computes the
   exact list of readable, temporally valid version ids; the index filter repeats tenant + ACL subjects
   (defense in depth) and every hit is re-checked against the DB before it is used.
3. **API → LLM**: the generator only receives the evidence pack (ids, locators, text), never raw search
   results, never documents the user cannot read. Tenant/ACL constraints are injected after planning,
   so neither the user nor the LLM router can remove them.
4. **API → client (files)**: storage keys are never chosen by the client; downloads use short-lived
   signed URLs (MinIO/S3 presign, or an HMAC token for local storage) issued only after the
   same ACL check as retrieval.

## Scaling decisions

* API and workers are separate processes and scale independently (`docker compose --scale worker=N`). Heavy work never runs in the request path (except `QUEUE_BACKEND=inline`
  for the single-process demo).
* Index versions live behind an alias, so a full re-embedding is built next to the live collection
  and switched atomically.
* Embeddings are cached by `chunk_id + embedding model version`: re-chunking or re-indexing does not
  pay twice for unchanged chunks.
* Kubernetes is intentionally not used (ADR-005): Docker Compose.

## Offline vs semantic vs LLM modes

| mode | embeddings | answer layer | when |
|---|---|---|---|
| offline (default) | `hash` (lexical-ish, no download) | extractive generator, lexical abstention | tests, laptops without network |
| semantic | `fastembed` BGE-small (ONNX, CPU) | extractive generator scores sentences by meaning too (cached sentence embeddings); a dense-similarity threshold (`ABSTAIN_MIN_DENSE`, calibrated on validation) can override the lexical abstention checks | recommended local demo |
| LLM (project default) | any | **Qwen 3.5 4B local via Ollama** (`LLM_PROVIDER=ollama`, ADR-006): schema-constrained claims, figure crops for visual questions and the scanned pages behind the top passages, the same citation verifier, extractive fallback if Ollama is down | demo and production answers, raster charts - no paid API |

The semantic and LLM paths only change *how evidence is scored and phrased*; authorization,
temporal scope, retrieval filters and citation verification are identical in every mode.

## Workers

`apps/worker/main.py` consumes job ids from a Redis list and dispatches them through
`apps/worker/tasks/` (one handler per pool). Pools scale by running more worker processes on the
same queue (`docker compose up --scale worker=4`); a crashed worker's in-flight messages are moved
back to the queue on the next worker start.

## Sync vs async

Provider protocols are synchronous and run in FastAPI's threadpool: the DB layer is synchronous
SQLAlchemy, providers are I/O-bound HTTP
or local CPU work, and one execution model keeps workers, benchmarks and tests identical. Switching an
adapter to async later does not change the contracts' inputs/outputs.
