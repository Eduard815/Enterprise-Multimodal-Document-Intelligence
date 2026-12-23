"""Prometheus metrics. Scraped from GET /metrics."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

_LAT = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)

QUERY_LATENCY = Histogram(
    "edi_query_latency_seconds", "End-to-end /v1/query latency", ["query_type"], buckets=_LAT
)
STAGE_LATENCY = Histogram(
    "edi_stage_latency_seconds", "Latency per pipeline/query stage", ["stage"], buckets=_LAT
)
SEARCH_LATENCY = Histogram("edi_search_latency_seconds", "Index search latency", ["kind"], buckets=_LAT)
QUERIES = Counter("edi_queries_total", "Queries served", ["query_type", "abstained"])
QUERY_CACHE_HITS = Counter("edi_query_cache_hits_total", "Queries answered from the per-user response cache")
ABSTENTIONS = Counter("edi_abstentions_total", "Abstentions by reason", ["reason"])
CITATION_FAILURES = Counter(
    "edi_citation_verification_failures_total", "Unsupported claims removed or answers rejected"
)
LLM_TOKENS = Counter("edi_llm_tokens_total", "LLM tokens", ["direction", "model"])
LLM_COST = Counter("edi_llm_cost_usd_total", "Estimated LLM cost (USD)", ["model"])
QUERY_COST = Histogram(
    "edi_query_cost_usd",
    "Estimated cost per query (USD)",
    buckets=(0, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5),
)

INGEST_JOBS = Counter("edi_ingestion_jobs_total", "Ingestion jobs by terminal state", ["state"])
INGEST_PAGES = Counter("edi_ingested_pages_total", "Pages ingested", ["route"])
INGEST_DURATION = Histogram(
    "edi_ingestion_duration_seconds",
    "Ingestion job duration",
    buckets=(0.5, 1, 2, 5, 10, 30, 60, 120, 300, 900),
)
OCR_FAILURES = Counter("edi_ocr_failures_total", "OCR provider failures", ["kind"])
EMBED_BATCH_LATENCY = Histogram("edi_embedding_batch_seconds", "Embedding batch latency", buckets=_LAT)
JOB_RETRIES = Counter("edi_job_retries_total", "Job retries scheduled", ["stage", "code"])
DLQ = Counter("edi_dead_letter_total", "Jobs moved to the dead-letter queue", ["stage"])
QUEUE_DEPTH = Gauge("edi_queue_depth", "Queue depth", ["queue"])
ACL_POSTFILTER_DROPS = Counter(
    "edi_acl_postfilter_drops_total", "Index hits rejected by the DB-side ACL re-check (should stay 0)"
)
