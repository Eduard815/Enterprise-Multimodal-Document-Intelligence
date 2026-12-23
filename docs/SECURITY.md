# Security

## Authorization model

```
tenant boundary (mandatory)
  + role grants        role:finance
  + group grants       group:legal
  + user grants        user:<uuid>
  + tenant-wide grant  tenant:*
  + document / version restrictions:
      - a version-level grant REPLACES document-level grants for that version (restricted draft / HR-only version)
      - an explicit deny (document or version level) always wins
      - no matching grant = no access (default deny)
```

RBAC covers actions (`document:upload`, `document:reindex`, `acl:manage`, `audit:read`, `admin:users`);
document ACLs cover reading content. The uploader is always granted `user:<id>` on what they upload.

## Rule #1: filter before retrieval

1. `resolve_scope()` (PostgreSQL) returns the version ids that are READY, in the tenant, not deleted,
   temporally selected (current / as-of / explicit) **and** readable by the caller.
2. The index search filter = `tenant_id == T AND version_id ∈ scope AND acl_subjects ∩ user_subjects ≠ ∅`.
   `SearchFilter` refuses to exist without a tenant and subjects.
3. Every hit is re-checked against the DB scope; mismatches are dropped and counted
   (`edi_acl_postfilter_drops_total`, alert if > 0).
4. Only then do texts reach the reranker, the evidence pack and the LLM.

"Current" is computed over **all** versions and then intersected with ACL: if the current version is
restricted the user gets an abstention, never a silent fallback to an older version presented as current.
Historical questions ("in 2025") still reach the versions the user may read.

## Mandatory tests (`tests/security`, all passing)

| test | asserts |
|---|---|
| `test_tenant_a_never_retrieves_tenant_b` | no Globex chunk in Acme candidate lists (and vice versa), even with the exact wording |
| `test_user_without_finance_acl_cannot_retrieve_finance_chunks` | dense-only and sparse-only runs with verbatim finance text never surface the finance report |
| `test_restricted_current_version_is_not_used_and_no_silent_fallback` | HR-only v2 unused for others; v1 not passed off as current |
| `test_cache_keys_include_security_context` | same question, different user → different cache key, no cross-user hit |
| `test_acl_revoke_takes_effect_immediately` | revoke → next query cannot retrieve; re-grant restores |
| `test_download_and_evidence_use_same_acl_as_retrieval` | `/v1/evidence`, document listing and detail return 404 for unauthorized users and other tenants |
| `test_audit_trail_for_sensitive_operations` | upload / query / acl_change audit events exist |
| `test_acl_slice_has_zero_leakage` | dense, sparse, hybrid on the ACL + unanswerable slices: leakage = 0 |

The benchmark also measures leakage on the **full candidate list** (not only on citations) for every
configuration; any leak makes `run_benchmark` exit with code 2.

## Threat model (summary)

| threat | mitigation |
|---|---|
| cross-tenant data access | tenant in JWT + DB re-load, tenant filter in DB scope, index filter and post-check |
| ACL bypass via semantic similarity | pre-retrieval filtering; tested with verbatim restricted text |
| prompt injection inside documents asking to reveal other data | the LLM only receives already-authorized evidence; it cannot widen scope; answers must cite evidence ids that are verified |
| LLM/planner removing constraints | plan filter keys whitelisted; security scope injected server-side after planning |
| path traversal / key guessing | server-generated keys, sanitized file names, local storage refuses keys outside its root |
| leaked download links | short TTL (300 s) signed URLs, issued after the ACL check, audited |
| malicious uploads | extension + declared type + magic bytes must agree, size limit enforced while streaming, parsers run in workers |
| cache poisoning across users | cache key contains tenant, user and all subjects; cache flushed on ACL/role changes |
| secrets in Git/images | `.env` ignored, `.env.example` only; API refuses to start outside local/test with a weak `JWT_SECRET` |
| dev login | `/v1/auth/dev-*` only when `APP_ENV` is local/test |

## Audit

`audit_events` rows for: upload (incl. duplicates), query, compare, evidence view/download, ACL change,
role change, reindex, denied access (with reason). Written in the same transaction as the operation.
