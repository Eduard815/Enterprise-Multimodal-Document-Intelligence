# ADR-003: Authorization before retrieval

**Status:** accepted

## Context
Filtering results after retrieval leaks information through ranking, caches, logs and the prompt,
and makes "top-k" silently shrink for restricted users.

## Decision
PostgreSQL resolves, per request, the set of version ids that are in the tenant, READY, temporally
selected and readable by the caller (role, group, user, tenant-wide grants; version-level grants
replace document-level ones; deny wins; default deny). That set plus the tenant and the caller's ACL
subjects is the filter of *both* the dense and the sparse search. Hits are re-checked against the
DB scope before use. The index payload (`acl_subjects`) is a defense-in-depth copy, synced on every
ACL change.

## Alternatives
* Post-filter in the API: rejected (leakage, wrong k).
* Only payload filters in the index: rejected as the sole control; the index is not the source of
  truth and can lag (now covered by the DB-resolved version list).

## Consequences
* An ACL revoke is effective on the next query, even before the index payload update completes.
* Large tenants send a long version-id list to the engine; acceptable for the target scale, revisit
  with per-family "current" payload flags if needed.
* "Current" is computed before ACL: a restricted current version yields an abstention, never an older
  version presented as current.
