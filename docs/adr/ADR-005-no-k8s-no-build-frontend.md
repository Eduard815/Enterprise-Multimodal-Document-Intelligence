# ADR-005: Docker Compose, no Kubernetes; a no-build web UI

**Status:** accepted

## Context
Project rule: no technology only because it sounds good. Kubernetes and a Next.js build pipeline
both add operational surface without a measured need at this stage.

## Decision
* **Deployment:** Docker Compose (API, worker, PostgreSQL, Redis, Qdrant, MinIO). Kubernetes only after a
  measured need for worker autoscaling or high availability.
* **Frontend:** a static SPA (`apps/web`, plain HTML/CSS/JS) served by the API. It covers the seven
  required screens (library, ask, evidence viewer with bbox highlight over stored page renders,
  comparison, benchmarks, admin security, latency/trace breakdown). No PDF.js: page images are rendered
  server-side once (OCR pages during ingestion, native pages lazily on first view) and bboxes are
  normalized, so highlighting is a positioned div.

## Consequences
Zero JS toolchain to maintain; the UI is a thin client of the public API. Moving to Next.js later is a
UI-only change if product requirements (SSR, design system, i18n) justify it.
