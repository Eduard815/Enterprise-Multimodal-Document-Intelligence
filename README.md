# Enterprise Multimodal Document Intelligence & Evidence Platform

Evidence-first RAG over heterogeneous enterprise documents (native PDFs, scans, DOCX, PPTX, images):
layout-aware ingestion with OCR, tables and figures as first-class evidence, hybrid dense + BM25
retrieval with reranking, version-aware and cross-document answers, page/region-level citations that
are verified, abstention when evidence is insufficient, multi-tenant ACL enforced **before**
retrieval, and an automated evaluation suite that gates regressions.

> North-star question: *"Compare the 2025 and 2026 policy, say what changed for MFA, check whether the
> vendor SLA contradicts the incident-reporting deadline in the contract, and cite the exact pages."*
> The system retrieves the right versions, balances evidence across documents, flags the
> **24 h (MSA) vs 72 h (SLA) potential conflict** with citations on both sides, highlights the
> passages in the viewer, and returns nothing from documents the user cannot read.

## Results (measured, not estimated)

**Main result: 0.907 answer accuracy on 31 real documents** (88 of the 97 scored questions of a 125-question set):
0.923 on the test split (72/78) and 0.842 on the validation split (16/19), with 1 false answer on
unanswerable questions and 0 access leaks. This is a development-set result, not a held-out one: the
same 125 questions were used to find and fix defects (round 6 started from the 23 questions the 0.763
run got wrong), so it shows the system on these documents, not on unseen questions. Measured with
Qwen 3.5 27B and the bge-reranker-v2-m3 reranker on a rented NVIDIA A40 (RunPod) on 22 December
(report `benchmarks/reports/20261222-160200_nogit_real_fastembed_ollama_runpod.json`; settings:
`scripts/runpod/env.runpod.example`). Three runs on 2 December gave the same score, with the same
questions right and wrong, but their prompts quoted an evaluation answer; the 22 December run uses
neutral prompts ([details](docs/EVALUATION.md#neutral-prompts-measured-again-22-december-2026-pod)). On a 6 GB laptop
GPU, with Qwen 3.5 4B, the system scored 0.567 before rounds 5 and 6 (not re-measured since).

**On real documents** (31 public documents, 1,892 pages: SEC filings from FinanceBench, MMLongBench-Doc
PDFs including scanned slide decks, CUAD contracts, FUNSD scanned forms, NIST SP 800-63B rev 3 and rev 4;
125 questions, mostly written by those datasets' annotators; see [DATASETS.md](docs/DATASETS.md)):

| config (BGE-small) | Recall@1 | Recall@5 | MRR | answer acc. | citation precision | page acc. | abstention F1 | ACL leaks | p95 |
|---|---|---|---|---|---|---|---|---|---|
| **GPU pod: bge-reranker-v2-m3 + Qwen 3.5 27B, round 6, neutral prompts** (main result, [RUNPOD.md](docs/RUNPOD.md)) | **0.665** | **0.873** | **0.776** | **0.907** | **0.849** | **0.946** | **0.800** | **0** | 18.9 s |
| GPU pod, round 5 (charts read) | 0.616 | 0.828 | 0.725 | 0.763 | 0.812 | 0.927 | 0.677 | 0 | 29.9 s |
| laptop: hybrid (RRF), extractive | 0.479 | 0.732 | 0.601 | 0.258 | 0.344 | 0.538 | 0.259 | 0 | 275 ms |
| laptop: hybrid + rerank, extractive | 0.508 | 0.649 | 0.580 | 0.278 | 0.345 | 0.506 | 0.353 | 0 | 390 ms |
| laptop: **hybrid + rerank + Qwen 3.5 4B** (default `.env`) | 0.518 | 0.658 | 0.599 | **0.567** | **0.779** | **0.847** | 0.507 | **0** | 5.7 s* |
| laptop: hybrid + rerank + Qwen 3.5 9B (optional) | 0.508 | 0.649 | 0.580 | 0.536 | 0.865 | 0.902 | 0.494 | 0 | 35.2 s |

The first row runs on a rented NVIDIA A40, 48 GB, configured by `scripts/runpod/env.runpod.example`;
the other rows run on the laptop (RTX 4050, 6 GB) with the same code. Real documents are much harder than
the generated demo corpus below. The Qwen 4B row is after round 4 (citation verifier and question
reading, [EVALUATION.md](docs/EVALUATION.md#round-4-fixing-what-was-still-wrong-25-november-2026)), the
pod rows after rounds 5 (charts) and 6; the extractive and 9B rows are from before them. \* p95 from the
previous clean run: during the round 4 laptop run a game was using the GPU.

* **On the GPU pod** the neural reranker raises Recall@5 to 0.87, and the larger model reads the
  evidence better. Answer accuracy is 0.907 (0.842 validation / 0.923 test). Of 93 answers, 88 are
  correct, 2 wrong, 2 are unscored calculations and 1 should have been a refusal.
* **On the laptop (Qwen 4B)** the limit is finding the right page: it is in the top 5 for 66% of
  questions. Qwen answers 77 questions: 55 correct, 15 wrong, and 5 that should have been refusals.
* **On validation, most of the gain comes from the reranker:** Qwen 27B with the lexical reranker
  scores 0.474, with the neural reranker 0.684.
* **Round 4 fixed the citation verifier.** It had been rejecting correct answers: "21.6%" vs "21.6",
  "FY2021" read as "021", correct calculations such as "38.8% of revenues". The pod went from 0.649 to
  0.742 with no lost question. On the laptop, 4B gains 6 correct answers but also 6 wrong ones.
* **Round 5 reads charts.** Charts drawn as vector graphics become figures. On the pod, the same Qwen
  27B (it has vision) reads every figure and OCR page once, at indexing time. The reading ("> $75K:
  44%") becomes searchable, citable text, labelled "chart read by qwen3.5:27b". Chart questions went from 1 to 2 of 4, overall from 72 to 74 of 97 (within run-to-run variance), with none lost
  ([EVALUATION.md](docs/EVALUATION.md#round-5-charts-25-november-2026-pod)).
* **Round 6 went through the 23 questions round 5 got wrong** and fixed their causes with general
  rules: the whole table instead of the row group that matched, cover pages and pages of outlined text
  indexed, scanned page images given to the vision model, a verifier that no longer rejects ranking
  words or answers read from the page image, page references in questions, and a reranker pool of 80.
  14 questions gained and none lost; the median latency rose from 4.8 s to 6.9 s
  ([EVALUATION.md](docs/EVALUATION.md#round-6-the-23-remaining-errors-2-december-2026-pod)).
* No access leak on real data in any configuration.

The first run on real documents scored 0.464. It exposed defects that the generated corpus could not
show:
- "FY22" required literally in 10-K text;
- a year in the question excluding a report published the following year;
- spacer columns read as table values;
- table chunks without the statement name or years.

A second round added a preference for documents named in the question ("... for AMD"). It also tested,
and rejected, the small MiniLM cross-encoder and a stricter abstention threshold.

A third round ran on the GPU pod:
- larger embedding models (bge-large, Qwen3-Embedding): no gain;
- the neural reranker `bge-reranker-v2-m3`: large gain;
- 8 vs 12 passages: no change in accuracy, so 8 were kept.

In rounds 2 and 3 each change was chosen on the validation split. Rounds 4 to 6 started from the
failures of both splits, which is why the main result is a development-set score. The measured
effects are in [EVALUATION.md](docs/EVALUATION.md#real-corpus).

Qwen 9B fits only half in this laptop's 6 GB of VRAM, which is why it is slow. Answers vary by one
question between identical runs. On the demo corpus below, Qwen 4B scored 0.875–0.900 in five runs on
24 November, and 0.875 with the round 6 prompt on 2 December (`20261202-171809`) and, with neutral
examples, on 21 December (`20261221-200936`).

**On the generated demo corpus** (what the regression gate checks), golden dataset v1: 51 questions across 10 slices (semantic paraphrase, exact id, metadata, OCR, table,
visual, version, comparison, unanswerable, ACL), 13 documents, 2 tenants, every question asked as a
specific user. Local index, lexical reranker, one Windows laptop (RTX 4050); latencies were measured
on 17 November with the Docker stack and Ollama running on the same machine. The quality metrics of
the rows without an LLM are from the 2 December runs (identical to 24 November). Rows without an LLM
use the offline extractive generator; the project default answers with **local Qwen 3.5 4B** (no paid
API).

**Semantic mode** (`EMBEDDING_PROVIDER=fastembed`, BGE-small ONNX on CPU):

| config | Recall@1 | Recall@5 | MRR | nDCG@10 | answer acc. | citation precision | page acc. | abstention F1 | ACL leaks | p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.875 | 1.000 | 0.958 | 0.969 | 0.875 | 0.904 | 1.000 | 0.800 | 0 | 101 ms |
| sparse (BM25) | 0.875 | 0.975 | 0.950 | 0.957 | 0.850 | 0.884 | 1.000 | 0.727 | 0 | 35 ms |
| hybrid (RRF) | 0.925 | 1.000 | 0.988 | 0.991 | 0.875 | 0.842 | 1.000 | 0.800 | 0 | 52 ms |
| hybrid + rerank | 0.950 | 1.000 | 1.000 | 1.000 | 0.875 | 0.842 | 1.000 | 0.857 | 0 | 62 ms |
| **hybrid + rerank + Qwen 3.5 4B** (project default) | **0.950** | **1.000** | **1.000** | **1.000** | **0.875** | **0.974** | **0.974** | **0.909** | **0** | 7.0 s |
| hybrid + cross-encoder | 0.950 | 1.000 | 1.000 | 1.000 | 0.900 | 0.851 | 1.000 | 0.857 | 0 | 1685 ms |
| fixed-token chunks | 0.375 | 0.637 | 0.497 | 0.542 | 0.850 | 0.356 | 0.417 | 0.727 | 0 | 134 ms |

**Offline mode** (default, `hash` embeddings, no model download; what the tests use):

| config | Recall@1 | Recall@5 | MRR | nDCG@10 | answer acc. | citation precision | page acc. | abstention F1 | ACL leaks | p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.738 | 0.938 | 0.843 | 0.865 | 0.800 | 0.890 | 0.971 | 0.696 | 0 | 29 ms |
| sparse (BM25) | 0.875 | 0.975 | 0.950 | 0.957 | 0.825 | 0.921 | 0.972 | 0.727 | 0 | 22 ms |
| hybrid (RRF) | 0.850 | 0.975 | 0.933 | 0.944 | 0.850 | 0.880 | 0.972 | 0.727 | 0 | 33 ms |
| **hybrid + rerank** | **0.900** | **0.975** | **0.963** | **0.966** | **0.825** | **0.948** | **0.971** | **0.750** | **0** | 36 ms |
| fixed-token chunks | 0.350 | 0.650 | 0.481 | 0.524 | 0.825 | 0.370 | 0.389 | 0.727 | 0 | 25 ms |

Per slice (semantic mode, hybrid + rerank): table, version, comparison (conflict detected), metadata
and OCR answer accuracy 1.00; exact id 0.80; visual 0.75; paraphrase 0.57 (0.29 offline). Abstention
recall: ACL 1.00, unanswerable 0.80. Load (in-process, offline mode, concurrency 8): 68 queries/s,
p95 130 ms; with ingestion running in the same process: 24 queries/s, p95 389 ms, 1.5 s per document.
This corpus is generated and small: it gives exact ground truth for tests, not a realistic score.
Details and the failure list: [EVALUATION.md](docs/EVALUATION.md).

## Quickstart (offline, no services, ~1 min)

```bash
uv sync --extra ocr
```

```bash
uv run python -m scripts.seed_demo
```

```bash
uv run uvicorn apps.api.main:create_app --factory --port 8000
```

Open http://localhost:8000 and pick a demo user (Alice = admin/security, Bob = engineering,
Fiona = finance, Hana = HR, Gary = other tenant). The `uv run` commands work the same in PowerShell. If
port 8000 is taken, use `--port 8001`.

Real public documents instead of the generated ones run in their own data directory, so the demo
database stays untouched. The first `seed-real` downloads and verifies 31 files, then indexes them in
about 30 minutes:

```bash
make seed-real
```

```bash
make run-real
```

Then open http://localhost:8003. Windows has no `make`; `scripts/dev.ps1` has the same targets. Windows
blocks local scripts by default, so run it with a bypass that applies to that one command only:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 seed-real
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\dev.ps1 run-real
```

Full stack (PostgreSQL, Redis, Qdrant, MinIO, API, worker; `--profile observability` adds Prometheus,
Grafana on :3300, Jaeger on :16686). Host ports are configurable (`API_HOST_PORT`, `GRAFANA_HOST_PORT`);
problems on Windows are covered in [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md):

```bash
docker compose up -d --build
```

```bash
docker compose run --rm api python -m scripts.seed_demo
```

```bash
uv run python -m scripts.smoke_stack --url http://localhost:8000
```

The smoke test waits for the workers to finish ingestion, then checks health, cited answers, ACL and
cross-tenant refusals, signed evidence downloads and metrics over HTTP (also usable against staging).
For traces in Jaeger, set `OTEL_ENDPOINT_FROM_DOCKER=http://jaeger:4318` in `.env` and start with
`--profile observability`; export stays off otherwise, so the containers do not log errors when Jaeger
is not running.

Benchmarks and tests:

```bash
uv run python -m benchmarks.runners.run_benchmark
```

```bash
uv run pytest
```

Optional providers: `EMBEDDING_PROVIDER=fastembed` (semantic ONNX embeddings, recommended for the
demo; downloads ~130 MB once), `--cross-encoder` benchmark config, `QUERY_ROUTER=rules+llm`.

**LLM: Qwen 3.5 4B, local** (ADR-006) - no paid model API anywhere in the pipeline. With Ollama
installed: `ollama pull qwen3.5:4b`, keep `ollama serve` (or the Ollama app) running and set
`LLM_PROVIDER=ollama` (already the default in `docker-compose.yml`; containers use
`host.docker.internal:11434`). Without Ollama the system answers with the offline extractive generator.

## How it works

```
upload ─► validate (ext + declared type + magic bytes, size, streaming SHA-256, tenant dedup)
       ─► documents/versions/ACL in one transaction ─► immutable original in object storage ─► job QUEUED ─► 202
worker ─► PARSING (route: native / DOCX-PPTX / OCR / hybrid per page) ─► NORMALIZING (Normalized Document Model,
          sections, captions, header/footer, ids, page renders, figure crops, table JSON)
       ─► CHUNKING (structure-aware) ─► EMBEDDING (cached) ─► INDEXING (dense + BM25, payload, alias) ─► READY
query  ─► QueryPlan (rules, optional LLM) ─► PostgreSQL resolves readable + temporally valid versions
       ─► dense ∥ BM25 on the same filter ─► RRF ─► DB re-check ─► rerank ─► evidence pack (cells, crops)
       ─► abstain? ─► generate claims bound to S-ids ─► citation verifier ─► answer + locators + trace
```

| Area | Implementation |
|---|---|
| Document understanding | PyMuPDF text/fonts/tables/figures, python-docx, python-pptx (incl. native chart data), RapidOCR + layout reconstruction + spacing repair, bboxes everywhere |
| Retrieval | dense + BM25 sparse, metadata/ACL/version filters inside the engine, RRF, dedupe, diversity, lexical or cross-encoder reranker, parent expansion |
| Charts | vector-drawn charts detected as figures; optional chart reading at indexing time by the local vision model (`FIGURE_READER=ollama`), stored as searchable text and labelled `read_by` |
| Evidence | evidence ids, per-claim support, number checks by value (computed differences/percentages only from confirmed numbers, marked `computed`), table cells, figure crops, abstention (relevance, coverage, required terms, a year missing from the evidence, missing table/figure) |
| Versions | document families, effective dates, current / as-of / explicit versions, section-aligned diff (added/removed/modified with locators on both sides) |
| Cross-document | per-scope balanced retrieval, comparison matrix, "potential conflict" detection |
| Enterprise | tenants, RBAC, role/group/user/tenant grants, version-level restrictions, deny, audit trail, signed URLs |
| Reliability | persisted state machine, retry taxonomy, backoff + jitter, DLQ, idempotency ledger, deterministic point ids, alias-based reindex with smoke checks and rollback |
| Observability | OpenTelemetry spans per stage (returned as a latency breakdown with the trace id), Prometheus metrics, Grafana dashboard |
| Delivery | Docker Compose (verified from scratch) |

## Repository

```
apps/api        FastAPI gateway (routes, auth dependency, error middleware)
apps/worker     queue consumer
apps/web        demo UI (library, ask, evidence viewer, compare, benchmarks, admin)
packages/*      core, db, storage, ingestion, parsing, ocr, normalization, chunking, embeddings, indexing,
                retrieval, reranking, query_intelligence, evidence, generation, citations, security,
                evaluation, observability, answering, runtime
tests/          unit, integration (+ failure injection), e2e, security, regression
benchmarks/     golden dataset, runner, reports (+ baseline)
infra/          Dockerfile, Prometheus/Grafana
docs/           ARCHITECTURE, RETRIEVAL_DESIGN, SECURITY, EVALUATION, FAILURE_MODES, RUNPOD, adr/
```

## API

| Method | Endpoint | Role |
|---|---|---|
| POST | /v1/documents | upload document / new version (multipart) → 202 + job |
| GET | /v1/documents, /v1/documents/{id}, /v1/documents/{id}/versions | listing (ACL-filtered), status, history |
| POST | /v1/documents/{id}/reindex | re-chunk + re-embed + re-index from the normalized model |
| GET | /v1/jobs/{id} | state, progress, retries, failed stage, events |
| POST | /v1/query | RAG query → answer, claims, evidence, plan, trace id, latency breakdown |
| POST | /v1/compare | versions (diff + evidence) or documents (conflict matrix) |
| GET | /v1/evidence/{chunk_id} | locator + signed page/figure/original URLs (same ACL as retrieval) |
| POST | /v1/feedback | thumbs up/down on a query |
| GET | /v1/benchmarks | benchmark reports and experiments |
| POST | /v1/admin/acl · GET /v1/admin/users · PUT /v1/admin/users/{id}/roles | grants and roles |
| GET | /v1/audit | audit events |
| GET | /health · /metrics | health checks, Prometheus |

OpenAPI at `/docs`.

## Honest limits

* On real documents answer accuracy is 0.51 with Qwen 4B (0.54 with 9B), not 0.90.
  * The limit is finding the right page inside long filings. The right document is always found, but
    the gold page is in the top 5 for 65% of questions, and for 43% of table questions.
  * Recalibrating the abstention threshold on the real validation split did not change the full-set
    score and hurt the offline demo, so it was kept.
* A year in a question ("... in 2025") no longer hides single-version documents dated later, because a
  report often describes the year before it. The cost: on the demo corpus in offline (`hash`) mode,
  one version question (`q_032`) now has more competing documents in the dense-only and hybrid-only
  configurations. The default configuration and every semantic-mode result are unchanged.
* The real corpus has no DOCX/PPTX files, because no stable public source was found. Those parsers are
  covered by the demo corpus and the tests only.
* With local Qwen 3.5 4B, paraphrases reach 0.86 and visual questions 0.50: chart trends are read from
  the image, but the exact values are not stated. Answers take ~9 s (p95) on the laptop GPU; without
  Ollama the extractive fallback answers in milliseconds but misses 3 of 7 paraphrases.
* The dense-similarity abstention threshold (0.64) was calibrated on a 12-question validation split that
  cannot distinguish 0.64-0.75; a larger validation set is needed before trusting the exact value.
* Chart values are only read by a vision model: at indexing time with `FIGURE_READER=ollama` (done on
  the GPU pod, whose index was copied to the laptop) or at answer time for visual questions with a
  vision-capable LLM. Offline, the system retrieves and cites the right figure but answers only from
  its caption and nearby text.
* OCR tables are read as text (no cell structure); native PDF/DOCX/PPTX tables keep cells.
* The real-service tests (PostgreSQL, Redis, MinIO, Qdrant server) skip in the offline run; they pass
  against the Compose stack with `TEST_*_URL` set.
* There is no cloud deployment and no CI: the project runs locally and in Docker Compose.
