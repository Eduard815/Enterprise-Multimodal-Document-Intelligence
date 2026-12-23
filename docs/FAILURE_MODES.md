# Failure modes and reliability

## Job lifecycle

```
UPLOADED → QUEUED → PARSING → NORMALIZING → CHUNKING → EMBEDDING → INDEXING → READY
                 └──────────┴─────────────┴──────────┴───────────┴──────────┴──> FAILED
FAILED --retry policy--> QUEUED (resumes after last_completed_stage)
FAILED --max retries / permanent--> DEAD_LETTER (manual review, re-drive = QUEUED)
READY --reindex--> QUEUED (kind=reindex, resumes at CHUNKING: no parsing/OCR)
```

Every transition is a `job_events` row written before the stage starts and after it finishes. A
resumed job may only continue at `next_stage(last_completed_stage)`; the worker re-reads the job from
PostgreSQL and never trusts the queue message beyond the job id.

## Retry taxonomy (`packages/core/errors.py`)

| error | class | retry | policy |
|---|---|---|---|
| HTTP 429 / transient provider | `TransientError` | yes | exponential backoff + full jitter, `MAX_JOB_RETRIES` |
| network timeout | `ProviderTimeout` | yes | bounded retries |
| invalid document (bad bytes, encrypted, nothing extractable) | `InvalidDocumentError` | no | DEAD_LETTER with an actionable message |
| permission denied | `SecurityError` | no | security error, audited |
| malformed normalized output | `MalformedOutputError` | once | then DEAD_LETTER for manual review |
| Qdrant unavailable | `IndexUnavailable` | yes | idempotent upsert retried |
| unexpected exception | `PlatformError` | no | DEAD_LETTER with type + message |

## Idempotency keys

```
ingestion_key   = tenant_id : version_id : stage : pipeline_version[:chunker][:reindex job]
chunk id        = sha(version_id : content_hash : chunker:version : ord : kind)
embedding_key   = sha(chunk_id : embedding_model_version)        (embedding_cache table)
index_point_id  = uuid5(chunk_id, index_version)                 (upsert, never insert)
```

`stage_runs` is the ledger: a re-delivered message for a finished stage is a no-op; pages/elements/
chunks for a version are replaced, not appended; index points of a version are deleted then upserted.

## Failure injection (`tests/integration/test_failure_injection.py`, all passing)

| scenario | observed |
|---|---|
| OCR provider times out 3× | 3 × (PARSING → FAILED → QUEUED), 4th attempt READY, `retry_count=3` |
| OCR always times out | DEAD_LETTER after `MAX_JOB_RETRIES`, message in DLQ, `failed_stage=PARSING` |
| empty PDF | DEAD_LETTER immediately, `retry_count=0`, "no extractable text" |
| malformed normalized output | retried exactly once, then DEAD_LETTER (`malformed_output`) |
| worker killed during EMBEDDING | re-delivery resumes at EMBEDDING; OCR not called again; no duplicate points |
| duplicate delivery of a READY job | no-op |
| index rebuild + failing benchmark gate | new collection built but alias not switched |
| index rebuild + rollback | alias switched atomically, then restored to the previous collection |

## Reindexing safely

`packages/indexing/reindex.py::rebuild_index`: create `chunks__vN`, index all READY versions (embedding
cache reused), check point counts == indexable chunks, run a cross-tenant probe (must return nothing),
optionally a benchmark gate, then switch the alias in one request and keep the old collection for
rollback (`rollback_index`).

## Poison documents and providers

* Parsers run in workers, never in the API process (except the inline demo mode).
* Upload validation rejects mismatched extension / declared type / magic bytes and enforces the size
  limit while streaming.
* Crashed workers: Redis `processing` list is re-queued on worker start (`requeue_stuck`).
* Failed reindex: new chunks are staged in object storage and replace the stored ones only after the
  index accepted their points; the job goes to `DEAD_LETTER`, the version stays `READY` with its previous
  chunks (`tests/integration/test_reindex_safety.py`).
* LLM failures: if Ollama times out, is unreachable or returns an error, the extractive generator answers
  from the same evidence and the response says so; unparseable model output becomes an abstention.
