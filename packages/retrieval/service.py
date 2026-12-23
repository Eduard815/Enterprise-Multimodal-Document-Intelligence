"""Hybrid retrieval pipeline.

server-side filters (tenant + ACL + version/date + user filters)
  -> dense_search(k=60) + sparse_search(k=60) on the SAME restrictions
  -> RRF fusion -> DB re-check (defense in depth) -> dedupe
  -> reranker on top 40 -> type preference -> parent expansion -> diversity -> top k
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from sqlalchemy import String, cast, select

from packages.db.models import Chunk as ChunkRow
from packages.indexing.base import ScoredPoint
from packages.observability.metrics import ACL_POSTFILTER_DROPS, SEARCH_LATENCY
from packages.observability.tracing import span
from packages.retrieval.fusion import dedupe, diversify, rrf
from packages.retrieval.models import EvidenceCandidate
from packages.security.authz import AccessScope

# a whole table replaces its retrieved row group only up to this size (about 1,500 tokens)
MAX_TABLE_CHARS = 6000
# preference for a page the question names ("on the cover page"), on the rerank scale like
# NAMED_DOC_BOOST
PAGE_BOOST = 0.2


def merge_table_parts(parts: list[str]) -> str:
    """Row groups of one table (as written by table_to_markdown, in row order) -> one table: the
    caption, header and separator of the first group, then every group's rows, then every group's
    row-wise "label: header value" lines."""
    caption: list[str] = []
    header: list[str] = []
    rows: list[str] = []
    lines: list[str] = []
    for i, text in enumerate(parts):
        in_table = False
        table_lines = 0
        for ln in text.splitlines():
            if ln.lstrip().startswith("|"):
                in_table = True
                table_lines += 1
                if table_lines <= 2:  # header and separator of this group
                    if i == 0:
                        header.append(ln)
                    continue
                rows.append(ln)
            elif not in_table:
                if i == 0:
                    caption.append(ln)
            else:
                lines.append(ln)
    return "\n".join([*caption, *header, *rows, *lines])


PROFILE_WEIGHTS = {
    "balanced": (1.0, 1.0),
    "lexical_heavy": (0.6, 1.4),  # exact identifiers, codes, names
    "semantic_heavy": (1.3, 0.8),  # paraphrases
}


@dataclass
class RetrievalResult:
    candidates: list[EvidenceCandidate]
    debug: dict = field(default_factory=dict)


class RetrievalService:
    def __init__(self, container):
        self.c = container

    def retrieve(
        self,
        *,
        query: str,
        scope: AccessScope,
        k: int | None = None,
        mode: str | None = None,
        rerank: bool | None = None,
        profile: str = "balanced",
        prefer_types: list[str] | None = None,
        element_types: list[str] | None = None,
        scope_label: str | None = None,
        boost_versions: set[str] | None = None,
        boost_pages: set[int] | None = None,
    ) -> RetrievalResult:
        """`boost_versions`: documents named in the question (see targeting.py). Their passages are
        searched separately so they reach the candidate pool even in a long corpus, then preferred
        by `named_doc_boost` in the final order. Never a filter: other documents still compete.
        `boost_pages`: pages the question points at ("on the cover page"), preferred the same way:
        a cover page of names and titles shares no words with "the governor on the first page"."""
        s = self.c.settings
        k = k or s.top_k
        mode = mode or s.retrieval_mode
        rerank = (s.reranker_provider != "none") if rerank is None else rerank
        debug: dict = {
            "mode": mode,
            "rerank": rerank,
            "profile": profile,
            "versions_in_scope": len(scope.versions),
        }
        if not scope.versions:
            return RetrievalResult([], {**debug, "reason": "no_accessible_versions"})

        with span("authz_filter_build", versions=len(scope.versions)):
            flt = scope.search_filter(element_types)
        alias = s.index_alias
        dense: list[ScoredPoint] = []
        sparse: list[ScoredPoint] = []
        if mode in ("dense", "hybrid"):
            with span("dense_search") as sp:
                t0 = time.perf_counter()
                vec = self.c.embedder.embed_query(query)
                dense = self.c.index.search_dense(alias, vec, flt, s.dense_k)
                SEARCH_LATENCY.labels(kind="dense").observe(time.perf_counter() - t0)
                sp["hits"] = len(dense)
        if mode in ("sparse", "hybrid"):
            with span("sparse_search") as sp:
                t0 = time.perf_counter()
                sparse = self.c.index.search_sparse(alias, query, flt, s.sparse_k)
                SEARCH_LATENCY.labels(kind="sparse").observe(time.perf_counter() - t0)
                sp["hits"] = len(sparse)
        with span("fusion"):
            fused = rrf(dense, sparse, k=s.rrf_k, weights=PROFILE_WEIGHTS.get(profile, (1.0, 1.0)))
            fused = self._hydrate(fused[: max(s.fusion_candidates * 2, k)], scope)
            fused = dedupe(fused)[: s.fusion_candidates]
        boost = {v for v in (boost_versions or set()) if v in scope.versions}
        if boost and s.named_doc_boost > 0:
            with span("named_document_search", documents=len(boost)):
                named_flt = scope.search_filter(element_types)
                named_flt.version_ids = sorted(boost)
                nd = (
                    self.c.index.search_dense(alias, vec, named_flt, s.dense_k // 2)
                    if mode in ("dense", "hybrid")
                    else []
                )
                ns = (
                    self.c.index.search_sparse(alias, query, named_flt, s.sparse_k // 2)
                    if mode in ("sparse", "hybrid")
                    else []
                )
                extra = self._hydrate(rrf(nd, ns, k=s.rrf_k)[: s.fusion_candidates], scope)
                seen = {c.chunk_id for c in fused}
                fused += dedupe([c for c in extra if c.chunk_id not in seen])[: s.fusion_candidates // 2]
            debug["named_documents"] = len(boost)
        debug.update(dense_hits=len(dense), sparse_hits=len(sparse), fused=len(fused))

        if rerank and fused:
            with span("reranking", candidates=len(fused)):
                texts = [self._rerank_text(c) for c in fused]
                scores = self.c.reranker.rerank(query, texts)
                for c, sc in zip(fused, scores, strict=True):
                    c.rerank_score = sc
        if prefer_types:
            for c in fused:
                if c.locator.get("element_type") in prefer_types:
                    if c.rerank_score is not None:
                        c.rerank_score = min(1.0, c.rerank_score + 0.08)
                    c.fusion_score += 0.004
        bonus = s.named_doc_boost if boost else 0.0
        pages = boost_pages or set()
        fused.sort(
            key=lambda c: (
                -(
                    (c.rerank_score if rerank and c.rerank_score is not None else c.fusion_score)
                    + (bonus if c.version_id in boost else 0.0) * (1.0 if rerank else 0.02)
                    + (PAGE_BOOST if c.locator.get("page") in pages else 0.0) * (1.0 if rerank else 0.02)
                ),
                c.rank,
            )
        )
        fused = diversify(fused)
        out = self._complete_tables(fused, k)
        self._expand_parents(out)
        for i, c in enumerate(out, start=1):
            c.rank = i
            c.scope = scope_label
        return RetrievalResult(out, debug)

    def document_spread(self, word: str, scope: AccessScope, k: int = 60) -> int:
        """In how many accessible documents does `word` occur (lexical index, same ACL filter)."""
        hits = self.c.index.search_sparse(self.c.settings.index_alias, word, scope.search_filter(), k)
        return len({p.payload.get("document_id") or p.payload.get("version_id") for p in hits})

    @staticmethod
    def _rerank_text(c: EvidenceCandidate) -> str:
        header = c.locator.get("context_header") or ""
        return f"{header}\n{c.text}" if header else c.text

    def _hydrate(self, cands: list[EvidenceCandidate], scope: AccessScope) -> list[EvidenceCandidate]:
        if not cands:
            return []
        ids = [c.chunk_id for c in cands]
        with self.c.db.session_scope() as sess:
            rows = {r.id: r for r in sess.scalars(select(ChunkRow).where(ChunkRow.id.in_(ids)))}
        out = []
        for c in cands:
            r = rows.get(c.chunk_id)
            if r is None:
                continue  # stale index point (version re-chunked); never trust the index alone
            info = scope.versions.get(str(r.version_id))
            if info is None or str(r.tenant_id) != scope.tenant_id:
                ACL_POSTFILTER_DROPS.inc()  # index payload out of sync with DB: dropped, counted
                continue
            c.text = r.text
            c.locator = dict(r.locator_json)
            c.document_id, c.version_id, c.family_id = info.document_id, info.version_id, info.family_id
            c.document_title, c.version_no, c.filename = info.title, info.version_no, info.filename
            c.effective_from = info.effective_from.isoformat()
            c.effective_to = info.effective_to.isoformat() if info.effective_to else None
            if r.parent_id:
                c.locator["parent_id"] = r.parent_id
            out.append(c)
        return out

    def _complete_tables(self, cands: list[EvidenceCandidate], k: int) -> list[EvidenceCandidate]:
        """A large table is indexed as several row groups (structure chunker). When one group is
        among the top k, the evidence gets the whole table (up to MAX_TABLE_CHARS): a question
        that compares rows ("which region dropped the most?") must see every row, not the group
        that happened to match. The table's other groups are then redundant and leave the list."""
        head: list[EvidenceCandidate] = []
        seen: set[tuple[str, str]] = set()
        for c in cands:
            tid = c.locator.get("table_id")
            if tid and c.locator.get("row_range"):
                if (c.version_id, tid) in seen:
                    continue
                seen.add((c.version_id, tid))
            head.append(c)
            if len(head) == k:
                break
        groups = [c for c in head if c.locator.get("table_id") and c.locator.get("row_range")]
        if not groups:
            return head
        with self.c.db.session_scope() as sess:
            for c in groups:
                tid, page = c.locator["table_id"], c.locator.get("page")
                rows = sess.scalars(
                    select(ChunkRow).where(
                        ChunkRow.version_id == uuid.UUID(c.version_id),
                        ChunkRow.kind != "parent",
                        cast(ChunkRow.element_ids, String).like(f'%"{tid}"%'),
                    )
                )
                parts = sorted(
                    (r.locator_json["row_range"][0], r.locator_json["row_range"][1], r.text)
                    for r in rows
                    if r.locator_json.get("table_id") == tid
                    and r.locator_json.get("page") == page
                    and r.locator_json.get("row_range")
                )
                if len(parts) < 2:
                    continue
                merged = merge_table_parts([t for _, _, t in parts])
                if len(merged) <= MAX_TABLE_CHARS:
                    c.text = merged
                    c.locator = {
                        **c.locator,
                        "row_range": [parts[0][0], parts[-1][1]],
                        "table_complete": True,
                    }
        return head

    def _expand_parents(self, cands: list[EvidenceCandidate]) -> None:
        parent_ids = {c.locator.get("parent_id") for c in cands if c.locator.get("parent_id")}
        if not parent_ids:
            return
        with self.c.db.session_scope() as sess:
            parents = {
                r.id: r.text for r in sess.scalars(select(ChunkRow).where(ChunkRow.id.in_(parent_ids)))
            }
        for c in cands:
            pid = c.locator.get("parent_id")
            if pid and pid in parents and parents[pid] != c.text:
                c.parent_text = parents[pid]
