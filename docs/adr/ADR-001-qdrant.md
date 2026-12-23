# ADR-001: Qdrant as the search engine (with an in-process twin)

**Status:** accepted

## Context
Retrieval needs dense vectors, exact-term (BM25-like) matching for ids/codes/names, payload filters
for tenant/ACL/version that run *inside* the engine (not after), and a way to swap a whole index
version atomically.

## Decision
Qdrant: one collection per index version with a named dense vector and a sparse vector using the
`IDF` modifier (BM25: TF part computed client-side, IDF by the engine), keyword payload indexes with
`tenant_id` marked `is_tenant`, and collection aliases for zero-downtime reindexing.
A `LocalIndex` implements the same `VectorIndex` protocol (numpy cosine + exact BM25, persisted to
disk) so the tests and the laptop demo need no services; the Qdrant adapter itself is tested in
qdrant-client local mode and against the real server of the Docker stack.

## Alternatives
* **pgvector + PostgreSQL FTS**: one store to operate, but hybrid scoring and payload-filtered ANN at
  scale need more custom work; keeping the security source of truth (PostgreSQL) separate from the
  retrieval representation is also a deliberate boundary.
* **OpenSearch/Elasticsearch**: excellent BM25 and filters, heavier to run, vector features less
  central.
* **Pure FAISS**: no payload filtering → ACL would be post-retrieval (rejected, see ADR-003).

## Consequences
Two stores must stay consistent: the DB is authoritative, index payload is synced on ACL/effective-date
changes, and every hit is re-checked against the DB scope.
