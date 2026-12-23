"""Query orchestration: plan -> authorize -> retrieve -> evidence -> abstain? -> generate
-> verify citations -> persist + audit. Also version / cross-document comparison."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from collections import OrderedDict
from datetime import date

from sqlalchemy import select

from packages.answering.schemas import CompareRequest, EvidenceOut, QueryRequest, QueryResponse
from packages.citations.verifier import CitationReport, format_citation, prune, verify
from packages.core.errors import NotFoundError, PermanentError, TransientError
from packages.core.text import content_terms
from packages.core.types import UserContext
from packages.db.models import DocumentVersion, Element, Page, Query, QueryEvidence
from packages.evidence.comparison import build_matrix
from packages.evidence.diff import diff_documents
from packages.evidence.engine import EvidencePack, build_pack, decide_abstention
from packages.generation.base import GeneratedAnswer
from packages.normalization.model import NormalizedDocument
from packages.observability.metrics import (
    ABSTENTIONS,
    CITATION_FAILURES,
    QUERIES,
    QUERY_CACHE_HITS,
    QUERY_COST,
    QUERY_LATENCY,
)
from packages.observability.tracing import span, start_trace
from packages.query_intelligence.plan import ComparisonScope, QueryPlan
from packages.query_intelligence.router import is_ambiguous, route
from packages.retrieval.models import EvidenceCandidate
from packages.retrieval.targeting import named_versions
from packages.security import audit
from packages.security.authz import AccessScope, resolve_scope
from packages.storage.base import normalized_key, prefix_of

log = logging.getLogger("edi.answering")

ABSTAIN_TEXT = "Insufficient evidence: the documents you can access do not contain enough information to answer this reliably."


class _TTLCache:
    """Response cache. Keys always include the caller's security context (tenant, user,
    roles, groups) so one user's answer can never be served to another."""

    def __init__(self, maxsize: int = 256, ttl: float = 120.0):
        self.maxsize, self.ttl = maxsize, ttl
        self._d: OrderedDict[str, tuple[float, QueryResponse]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> QueryResponse | None:
        with self._lock:
            hit = self._d.get(key)
            if not hit or time.time() - hit[0] > self.ttl:
                self._d.pop(key, None)
                return None
            self._d.move_to_end(key)
            return hit[1]

    def put(self, key: str, value: QueryResponse) -> None:
        with self._lock:
            self._d[key] = (time.time(), value)
            while len(self._d) > self.maxsize:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class QueryService:
    def __init__(self, container):
        self.c = container
        self.cache = _TTLCache(ttl=container.settings.query_cache_ttl_seconds)

    # ------------------------------------------------------------------ public
    def cache_key(self, user: UserContext, req: QueryRequest) -> str:
        payload = req.model_dump(mode="json", exclude={"persist"})
        return hashlib.sha256(
            f"{user.cache_key()}|{json.dumps(payload, sort_keys=True)}".encode()
        ).hexdigest()

    def query(self, user: UserContext, req: QueryRequest) -> QueryResponse:
        key = self.cache_key(user, req)
        cached = self.cache.get(key)
        if cached is not None:
            QUERY_CACHE_HITS.inc()
            return cached.model_copy(update={"retrieval_debug": {**cached.retrieval_debug, "cache": "hit"}})
        t0 = time.perf_counter()
        with start_trace("query_request", tenant=str(user.tenant_id)) as tr:
            with span("query_planning") as sp:
                plan = self._plan(req)
                sp["query_type"] = plan.query_type
            if (
                plan.query_type == "comparison"
                and not plan.comparison_scopes
                and "version_compare" in plan.matched_rules
            ):
                with span("version_selection"):
                    plan.comparison_scopes = self._latest_versions(user, req, plan)
            if plan.query_type == "comparison" and plan.comparison_scopes:
                resp = self._answer_comparison(user, req, plan)
            else:
                resp = self._answer(user, req, plan)
            resp.trace_id = tr.trace_id
            resp.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            resp.latency_breakdown = tr.breakdown()
        QUERY_LATENCY.labels(query_type=plan.query_type).observe(resp.latency_ms / 1000)
        QUERIES.labels(query_type=plan.query_type, abstained=str(resp.abstained).lower()).inc()
        QUERY_COST.observe(resp.cost_usd)
        if req.persist:
            resp.query_id = self._persist(user, req, plan, resp)
        self.cache.put(key, resp)
        return resp

    # ------------------------------------------------------------------ planning
    def _plan(self, req: QueryRequest) -> QueryPlan:
        plan = route(req.question)
        if (
            self.c.settings.query_router == "rules+llm"
            and is_ambiguous(plan)
            and hasattr(self.c.generator, "structured")
        ):
            from packages.query_intelligence.llm_router import llm_route

            plan = llm_route(
                self.c.settings, req.question, fallback=plan, structured=self.c.generator.structured
            )
        if req.as_of:
            plan.as_of, plan.temporal_label = req.as_of, f"as of {req.as_of.isoformat()}"
            plan.filters["as_of"] = req.as_of.isoformat()
        return plan

    # ------------------------------------------------------------------ single scope
    def _answer(self, user: UserContext, req: QueryRequest, plan: QueryPlan) -> QueryResponse:
        with span("authz_scope_resolve"), self.c.db.session_scope() as s:
            scope = resolve_scope(
                s,
                user,
                as_of=plan.as_of,
                family_ids=req.scope.document_family_ids,
                document_ids=req.scope.document_ids,
                label=plan.temporal_label,
                strict_dates=req.as_of is not None,  # a year in the question only picks versions
            )
        mode, rerank = req.options.retrieval_mode, req.options.rerank
        prefer = [t for t in plan.expected_evidence_types if t in ("table", "figure")] or None
        debug: dict = {}
        if plan.query_type == "multi_document":
            cands, debug = self._balanced_multi_scope(plan, scope, req, mode, rerank)
        else:
            named: set[str] = set()
            if self.c.settings.named_doc_boost > 0 and len(scope.versions) > 1:
                with span("named_document_detection"):
                    named = named_versions(
                        req.question,
                        scope,
                        spread=lambda w: self.c.retrieval.document_spread(w, scope),
                    )
            res = self.c.retrieval.retrieve(
                query=plan.rewritten_query,
                scope=scope,
                k=req.top_k,
                mode=mode,
                rerank=rerank,
                profile=plan.retrieval_profile,
                prefer_types=prefer,
                boost_versions=named or None,
                boost_pages=set(plan.target_pages) or None,
            )
            cands, debug = res.candidates, res.debug
        reranked = rerank if rerank is not None else self.c.settings.reranker_provider != "none"
        resp = self._evidence_to_answer(req.question, plan, cands, reranked=reranked)
        if plan.query_type == "multi_document" and not resp.abstained:
            with span("contradiction_detection"):
                resp.comparison = build_matrix(plan.rewritten_query, self._pack_from(resp)).model_dump()
        resp.retrieval_debug = {**debug, **resp.retrieval_debug}
        return resp

    def _balanced_multi_scope(
        self, plan, scope: AccessScope, req, mode, rerank
    ) -> tuple[list[EvidenceCandidate], dict]:
        """Separate retrieval per document so no single source dominates the context."""
        broad = self.c.retrieval.retrieve(
            query=plan.rewritten_query,
            scope=scope,
            k=20,
            mode=mode,
            rerank=rerank,
            profile=plan.retrieval_profile,
        )
        doc_order: list[str] = []
        for c in broad.candidates:
            if c.version_id not in doc_order:
                doc_order.append(c.version_id)
        per_scope: list[list[EvidenceCandidate]] = []
        for vid in doc_order[:3]:
            sub = AccessScope(
                tenant_id=scope.tenant_id,
                subjects=scope.subjects,
                versions={vid: scope.versions[vid]},
                label=scope.label,
            )
            label = f"{scope.versions[vid].title}"
            per_scope.append(
                self.c.retrieval.retrieve(
                    query=plan.rewritten_query,
                    scope=sub,
                    k=3,
                    mode=mode,
                    rerank=rerank,
                    profile=plan.retrieval_profile,
                    scope_label=label,
                ).candidates
            )
        merged: list[EvidenceCandidate] = []
        for i in range(3):
            for group in per_scope:
                if i < len(group):
                    merged.append(group[i])
        for r, c in enumerate(merged, start=1):
            c.rank = r
        return merged[: max(req.top_k, 6)], {**broad.debug, "scopes": len(per_scope), "balanced": True}

    # ------------------------------------------------------------------ comparison (versions)
    def _latest_versions(
        self, user: UserContext, req: QueryRequest, plan: QueryPlan
    ) -> list[ComparisonScope]:
        """ "Compare revision 3 and revision 4", "what changed from the previous version": without
        dates in the question, compare the two most recent *readable* versions of the document the
        question is about (the family of the best passage among multi-version documents)."""
        with self.c.db.session_scope() as s:
            every = resolve_scope(
                s,
                user,
                all_versions=True,
                family_ids=req.scope.document_family_ids,
                document_ids=req.scope.document_ids,
                label="all versions",
            )
        per_family: dict[str, list] = {}
        for v in every.versions.values():
            per_family.setdefault(v.family_id, []).append(v)
        versioned = {vid: v for vid, v in every.versions.items() if len(per_family[v.family_id]) >= 2}
        if not versioned:
            return []
        probe = self.c.retrieval.retrieve(
            query=plan.rewritten_query,
            scope=AccessScope(tenant_id=every.tenant_id, subjects=every.subjects, versions=versioned),
            k=5,
            mode=req.options.retrieval_mode,
            rerank=req.options.rerank,
            profile=plan.retrieval_profile,
        )
        if not probe.candidates:
            return []
        family = per_family[versioned[probe.candidates[0].version_id].family_id]
        latest = sorted(family, key=lambda v: (v.effective_from, v.version_no))[-2:]
        return [
            ComparisonScope(
                label=f"v{v.version_no} (from {v.effective_from.isoformat()})",
                as_of=v.effective_from,
                version_ids=[v.version_id],
            )
            for v in latest
        ]

    def _answer_comparison(self, user: UserContext, req: QueryRequest, plan: QueryPlan) -> QueryResponse:
        scopes = []
        with self.c.db.session_scope() as s:
            for cs in plan.comparison_scopes:
                scopes.append(
                    (
                        cs,
                        resolve_scope(
                            s,
                            user,
                            as_of=cs.as_of,
                            family_ids=req.scope.document_family_ids,
                            document_ids=req.scope.document_ids,
                            version_ids=cs.version_ids,
                            label=cs.label,
                        ),
                    )
                )
        cands: list[EvidenceCandidate] = []
        per_scope: list[list[EvidenceCandidate]] = []
        for cs, sc in scopes:
            res = self.c.retrieval.retrieve(
                query=plan.rewritten_query,
                scope=sc,
                k=4,
                mode=req.options.retrieval_mode,
                rerank=req.options.rerank,
                profile=plan.retrieval_profile,
            )
            for c in res.candidates:
                c.scope = f"{cs.label}: {c.document_title} v{c.version_no}"
            per_scope.append(res.candidates)
        # keep the same document family across scopes so versions are compared, not unrelated documents
        if per_scope and all(per_scope) and per_scope[0]:
            fam = per_scope[0][0].family_id
            per_scope = [[c for c in grp if c.family_id == fam] or grp for grp in per_scope]
        for i in range(4):
            for grp in per_scope:
                if i < len(grp):
                    cands.append(grp[i])
        reranked = (
            req.options.rerank
            if req.options.rerank is not None
            else self.c.settings.reranker_provider != "none"
        )
        resp = self._evidence_to_answer(req.question, plan, cands, reranked=reranked)
        changes = None
        if (
            len(per_scope) == 2
            and per_scope[0]
            and per_scope[1]
            and per_scope[0][0].version_id != per_scope[1][0].version_id
        ):
            with span("document_diff"):
                changes = self._topic_diff(
                    per_scope[0][0].version_id, per_scope[1][0].version_id, plan.rewritten_query
                )
        resp.changes = changes
        resp.comparison = {"scopes": [cs.model_dump(mode="json") for cs, _ in scopes]}
        if "consistency_check" in plan.matched_rules and not resp.abstained:
            # "are v3 and v4 consistent about X?": value matrix per version, like across documents
            with span("contradiction_detection"):
                matrix = build_matrix(plan.rewritten_query, self._pack_from(resp)).model_dump()
            resp.comparison = {**matrix, **resp.comparison}
        return resp

    def _topic_diff(self, version_a: str, version_b: str, topic: str, limit: int = 12) -> list[dict]:
        a = self.load_normalized(version_a)
        diff = diff_documents(a, self.load_normalized(version_b))
        # the document's own title words ("security policy") say nothing about the topic
        t_terms = set(content_terms(topic)) - set(content_terms(a.title))
        hits = {}
        for i, ch in enumerate(diff.changes):
            overlap = len(t_terms & set(content_terms(f"{ch.section} {ch.before or ''} {ch.after or ''}")))
            if overlap:
                hits[i] = overlap
        # a matching change pulls in the rest of its section (e.g. the SMS sentence next to the MFA one)
        sections = {diff.changes[i].section for i in hits}
        picked = [
            (hits.get(i, 0), i, ch)
            for i, ch in enumerate(diff.changes)
            if i in hits or ch.section in sections
        ]
        picked.sort(key=lambda x: (-x[0], x[1]))
        return [ch.model_dump() for _, _, ch in sorted(picked[:limit], key=lambda x: x[1])]

    def load_normalized(self, version_id: str) -> NormalizedDocument:
        with self.c.db.session_scope() as s:
            v = s.get(DocumentVersion, uuid.UUID(version_id))
            if v is None:
                raise NotFoundError("version not found")
            key = normalized_key(prefix_of(v.storage_key))
        return NormalizedDocument.model_validate_json(self.c.storage.get_bytes(key))

    def diff(self, version_a: str, version_b: str):
        return diff_documents(self.load_normalized(version_a), self.load_normalized(version_b))

    # ------------------------------------------------------------------ /v1/compare
    def compare(self, user: UserContext, req: CompareRequest) -> QueryResponse:
        t0 = time.perf_counter()
        plan = route(req.topic)
        with start_trace("compare_request") as tr, self.c.db.session_scope() as s:
            if req.document_ids and len(req.document_ids) >= 2:
                plan.query_type = "multi_document"
                scope = resolve_scope(s, user, document_ids=req.document_ids)
                groups = []
                for vid, info in scope.versions.items():
                    sub = AccessScope(
                        tenant_id=scope.tenant_id, subjects=scope.subjects, versions={vid: info}
                    )
                    groups.append(
                        self.c.retrieval.retrieve(
                            query=plan.rewritten_query,
                            scope=sub,
                            k=req.top_k_per_scope,
                            scope_label=info.title,
                        ).candidates
                    )
                cands = [g[i] for i in range(req.top_k_per_scope) for g in groups if i < len(g)]
                resp = self._evidence_to_answer(req.topic, plan, cands, reranked=True)
                resp.comparison = build_matrix(plan.rewritten_query, self._pack_from(resp)).model_dump()
            else:
                plan.query_type = "comparison"
                if req.version_a and req.version_b:
                    sa = resolve_scope(s, user, version_ids=[req.version_a], label="A")
                    sb = resolve_scope(s, user, version_ids=[req.version_b], label="B")
                else:
                    fam = [req.family_id] if req.family_id else None
                    sa = resolve_scope(
                        s, user, as_of=req.as_of_a, family_ids=fam, label=str(req.as_of_a or "A")
                    )
                    sb = resolve_scope(
                        s,
                        user,
                        as_of=req.as_of_b or date.today(),
                        family_ids=fam,
                        label=str(req.as_of_b or "current"),
                    )
                plan.comparison_scopes = [
                    ComparisonScope(label=sa.label, as_of=req.as_of_a),
                    ComparisonScope(label=sb.label, as_of=req.as_of_b),
                ]
                ga = self.c.retrieval.retrieve(
                    query=plan.rewritten_query, scope=sa, k=req.top_k_per_scope
                ).candidates
                gb = self.c.retrieval.retrieve(
                    query=plan.rewritten_query, scope=sb, k=req.top_k_per_scope
                ).candidates
                for label, g in ((sa.label, ga), (sb.label, gb)):
                    for c in g:
                        c.scope = f"{label}: {c.document_title} v{c.version_no}"
                cands = [g[i] for i in range(req.top_k_per_scope) for g in (ga, gb) if i < len(g)]
                resp = self._evidence_to_answer(req.topic, plan, cands, reranked=True)
                if len(sa.versions) == 1 and len(sb.versions) == 1 and sa.version_ids != sb.version_ids:
                    d = self.diff(sa.version_ids[0], sb.version_ids[0])
                    resp.changes = [c.model_dump() for c in d.changes]
                    resp.comparison = {
                        "counts": d.counts(),
                        "sections_aligned": d.sections_aligned,
                        "version_a": sa.version_ids[0],
                        "version_b": sb.version_ids[0],
                    }
                elif not sa.versions or not sb.versions:
                    resp.comparison = {"error": "one of the compared versions is not accessible or not ready"}
            resp.trace_id = tr.trace_id
            resp.latency_breakdown = tr.breakdown()
            audit.record(
                s,
                tenant_id=user.tenant_id,
                actor_id=user.user_id,
                action="compare",
                resource="compare",
                topic=req.topic[:200],
            )
        resp.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return resp

    # ------------------------------------------------------------------ shared
    def _evidence_to_answer(
        self, question: str, plan: QueryPlan, cands: list[EvidenceCandidate], *, reranked: bool
    ) -> QueryResponse:
        s = self.c.settings
        with span("evidence_pack"):
            decision = decide_abstention(
                plan,
                cands,
                min_rerank=s.abstain_min_rerank,
                min_coverage=s.abstain_min_coverage,
                reranked=reranked,
                min_dense=s.abstain_min_dense if self.c.semantic_embedder else None,
                semantic_rerank=reranked and self.c.reranker.name == "cross-encoder",
            )
            pack = build_pack(question, plan, cands, max_items=s.evidence_max_items)
        report = CitationReport()
        answer = GeneratedAnswer(abstained=True, abstain_reason=decision.reason)
        fallback_reason = None
        if not decision.abstain:
            vision = getattr(self.c.generator, "supports_images", False)
            figures = self._figure_images(pack) if plan.requires_visual and vision else {}
            # a passage read by OCR loses the page layout (columns, form fields next to their
            # labels, tweets on a slide); the model also gets the scanned page itself
            scans = self._scanned_pages(pack) if vision else {}
            images = {**figures, **{k: png for k, (png, _) in scans.items() if k not in figures}} or None
            page_texts = {k: text for k, (_, text) in scans.items() if k not in figures}
            with span("generation", generator=self.c.generator.name) as sp:
                answer, fallback_reason = self._generate(pack, plan, images=images)
                sp["claims"] = len(answer.claims)
            # a figure with a chart reading has text to check claims against; only an image
            # without one is taken on the model's word (marked "read from figure"). A scanned
            # page always has its OCR text: claims citing it are checked against the whole page.
            unread = {eid for eid in figures if not _chart_read(pack, eid)}
            if not answer.abstained:
                with span("citation_verification") as sp:
                    report = verify(answer, pack, visual_ids=unread, page_texts=page_texts)
                    if report.unsupported_rate > s.citation_max_unsupported_rate:
                        CITATION_FAILURES.inc()
                        retry, _ = self._generate(pack, plan, strict=True, images=images)
                        retry_report = verify(retry, pack, visual_ids=unread, page_texts=page_texts)
                        answer, report = retry, retry_report
                        report.action = "regenerated"
                        if report.unsupported_rate > s.citation_max_unsupported_rate:
                            report.action = "rejected"
                            answer = GeneratedAnswer(
                                abstained=True,
                                abstain_reason="citations_unsupported",
                                model=answer.model,
                                input_tokens=answer.input_tokens,
                                output_tokens=answer.output_tokens,
                            )
                    if not answer.abstained and any(not c.supported for c in report.claims):
                        if report.action == "accepted":
                            report.action = "pruned"
                        CITATION_FAILURES.inc()
                        answer = prune(answer, report)
                        if answer.abstained:
                            answer.abstain_reason = "citations_unsupported"
                    sp["unsupported_rate"] = report.unsupported_rate
        if answer.abstained:
            ABSTENTIONS.labels(reason=answer.abstain_reason or decision.reason or "unknown").inc()
        cost = 0.0
        if (answer.input_tokens or answer.output_tokens) and hasattr(self.c.generator, "cost"):
            cost = self.c.generator.cost(answer.input_tokens, answer.output_tokens)  # 0 for local models
        cited = {e for c in answer.claims for e in c.evidence_ids}
        evidence = [
            EvidenceOut(**e.model_dump(exclude={"context"}), citation=format_citation(e))
            for e in pack.evidence
            if answer.abstained or e.evidence_id in cited or len(cited) == 0
        ]
        return QueryResponse(
            answer=ABSTAIN_TEXT if answer.abstained else answer.render(),
            claims=[c.model_dump() for c in answer.claims],
            evidence=evidence if not answer.abstained else [],
            abstained=answer.abstained,
            abstain_reason=answer.abstain_reason or decision.reason if answer.abstained else None,
            query_plan=plan.model_dump(mode="json"),
            trace_id="",
            latency_ms=0.0,
            citation_report={
                **report.model_dump(),
                "abstention": decision.model_dump(),
                "retrieved": len(cands),
                "generator_fallback": fallback_reason,
            },
            retrieval_debug={
                "ranking": [
                    {
                        "chunk_id": c.chunk_id,
                        "version_id": c.version_id,
                        "page": c.locator.get("page"),
                        "element_ids": c.locator.get("element_ids", []),
                        "element_type": c.locator.get("element_type"),
                        "dense": c.dense_score,
                        "sparse": c.sparse_score,
                        "fusion": round(c.fusion_score, 5),
                        "rerank": c.rerank_score,
                        "scope": c.scope,
                    }
                    for c in cands
                ]
            },
            cost_usd=round(cost, 6),
            model=answer.model,
        )

    def _generate(self, pack: EvidencePack, plan: QueryPlan, *, strict: bool = False, images=None):
        """Calls the configured LLM; if it is unreachable or times out (transient errors), answers
        with the offline extractive generator instead and says so - availability over silence."""
        try:
            return self.c.generator.generate(pack, plan, strict=strict, images=images), None
        except (TransientError, PermanentError) as exc:
            # LLM down, too slow, model missing or misconfigured: the evidence is still valid, so answer
            # from it without the LLM and say so, instead of failing the question
            if self.c.generator.name == "extractive":
                raise
            log.warning("LLM %s unavailable (%s); extractive fallback", self.c.generator.name, exc.message)
            from packages.generation.extractive import ExtractiveGenerator

            fb = ExtractiveGenerator(embedder=self.c.embedder if self.c.semantic_embedder else None)
            ans = fb.generate(pack, plan, strict=strict)
            ans.model = f"extractive (fallback: {self.c.generator.name} unavailable)"
            return ans, exc.message

    def _pack_from(self, resp: QueryResponse) -> list:
        from packages.evidence.engine import EvidenceItem

        return [EvidenceItem(**e.model_dump(exclude={"citation"})) for e in resp.evidence]

    def _figure_images(self, pack: EvidencePack) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        for e in pack.evidence:
            key = e.locator.get("image_key")
            if e.support_type == "figure" and key and len(out) < 3:
                try:
                    out[e.evidence_id] = self.c.storage.get_bytes(key)
                except Exception:
                    continue
        return out

    def _scanned_pages(
        self, pack: EvidencePack, top: int = 3, limit: int = 2
    ) -> dict[str, tuple[bytes, str]]:
        """Image and OCR text of the scanned pages behind the top passages (one per page, at most
        `limit`), keyed by the evidence id that brought the page in."""
        wanted: dict[tuple[str, int], str] = {}
        for e in pack.evidence[:top]:
            if e.page is not None and e.support_type != "figure":
                wanted.setdefault((e.version_id, e.page), e.evidence_id)
        if not wanted:
            return {}
        out: dict[str, tuple[bytes, str]] = {}
        with self.c.db.session_scope() as s:
            for (vid, page_no), eid in wanted.items():
                page = s.scalars(
                    select(Page).where(Page.version_id == uuid.UUID(vid), Page.page_no == page_no)
                ).first()
                if page is None or not page.ocr_used or not page.image_key:
                    continue
                try:
                    png = self.c.storage.get_bytes(page.image_key)
                except Exception:
                    continue
                texts = s.scalars(
                    select(Element.text).where(Element.page_id == page.id).order_by(Element.element_key)
                )
                out[eid] = (png, "\n".join(t for t in texts if t))
                if len(out) == limit:
                    break
        return out

    def _persist(self, user: UserContext, req: QueryRequest, plan: QueryPlan, resp: QueryResponse) -> str:
        with self.c.db.session_scope() as s:
            q = Query(
                tenant_id=user.tenant_id,
                user_id=user.user_id,
                query_text=req.question,
                query_type=plan.query_type,
                plan_json=plan.model_dump(mode="json"),
                abstained=resp.abstained,
                latency_ms=resp.latency_ms,
                trace_id=resp.trace_id,
                cost_usd=resp.cost_usd,
                citation_report_json=resp.citation_report,
            )
            s.add(q)
            s.flush()
            for e in resp.evidence:
                s.add(
                    QueryEvidence(
                        query_id=q.id,
                        evidence_id=e.evidence_id,
                        chunk_id=e.chunk_id,
                        rank=int(e.scores.get("rank") or 0),
                        scores_json=e.scores,
                        locator_json=e.locator,
                    )
                )
            audit.record(
                s,
                tenant_id=user.tenant_id,
                actor_id=user.user_id,
                action="query",
                resource=f"query:{q.id}",
                query_type=plan.query_type,
                abstained=resp.abstained,
                evidence=len(resp.evidence),
            )
            return str(q.id)

    def evidence_record(self, user: UserContext, query_id: str, evidence_id: str):
        with self.c.db.session_scope() as s:
            q = s.get(Query, uuid.UUID(query_id))
            if q is None or q.tenant_id != user.tenant_id:
                raise NotFoundError("query not found")
            ev = s.scalars(
                select(QueryEvidence).where(
                    QueryEvidence.query_id == q.id, QueryEvidence.evidence_id == evidence_id
                )
            ).first()
            if ev is None:
                raise NotFoundError("evidence not found")
            return ev.chunk_id, dict(ev.locator_json)


def _chart_read(pack: EvidencePack, eid: str) -> bool:
    ev = pack.get(eid)
    return bool(ev and ev.locator.get("read_by"))
