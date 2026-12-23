"""Evidence Engine: turns retrieval output into a controlled evidence pack
for the generator, and decides abstention before any generation happens."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from packages.core.text import content_terms, coverage
from packages.query_intelligence.plan import QueryPlan
from packages.retrieval.models import EvidenceCandidate

INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
# a cross-encoder (bge-reranker-v2-m3) score this high means "relevant" whatever words the passage
# uses; unanswerable questions in the real set score this high too and are left to the model
SEMANTIC_RERANK_RELEVANT = 0.3


class EvidenceItem(BaseModel):
    evidence_id: str
    chunk_id: str
    document: str
    document_id: str
    version_id: str
    version_no: int
    filename: str
    effective_from: str | None = None
    effective_to: str | None = None
    page: int | None = None
    section: str = ""
    text: str
    context: str | None = None  # parent chunk text (generation context only)
    support_type: str = "text"  # text | table | figure
    locator: dict = Field(default_factory=dict)
    scores: dict = Field(default_factory=dict)
    scope: str | None = None


class EvidencePack(BaseModel):
    question: str
    query_type: str
    evidence: list[EvidenceItem] = Field(default_factory=list)

    def get(self, eid: str) -> EvidenceItem | None:
        return next((e for e in self.evidence if e.evidence_id == eid), None)


class AbstentionDecision(BaseModel):
    abstain: bool
    reason: str | None = None
    top1: float | None = None
    coverage: float = 0.0


def support_type(c: EvidenceCandidate) -> str:
    t = c.locator.get("element_type")
    return t if t in ("table", "figure") else "text"


def build_pack(
    question: str, plan: QueryPlan, candidates: list[EvidenceCandidate], max_items: int = 8
) -> EvidencePack:
    items: list[EvidenceItem] = []
    q_terms = content_terms(plan.rewritten_query)
    for i, c in enumerate(candidates[:max_items], start=1):
        loc = dict(c.locator)
        st = support_type(c)
        if st == "table":
            from packages.evidence.tables import select_cells

            cells = select_cells(c, q_terms)
            if cells:
                loc["cells"] = cells
        items.append(
            EvidenceItem(
                evidence_id=f"S{i}",
                chunk_id=c.chunk_id,
                document=c.document_title,
                document_id=c.document_id,
                version_id=c.version_id,
                version_no=c.version_no,
                filename=c.filename,
                effective_from=c.effective_from,
                effective_to=c.effective_to,
                page=loc.get("page"),
                section=" > ".join(loc.get("section_path") or []),
                text=c.text,
                context=c.parent_text,
                support_type=st,
                locator=loc,
                scope=c.scope,
                scores={
                    "dense": c.dense_score,
                    "sparse": c.sparse_score,
                    "fusion": round(c.fusion_score, 5),
                    "rerank": c.rerank_score,
                    "rank": c.rank,
                },
            )
        )
    return EvidencePack(question=question, query_type=plan.query_type, evidence=items)


_REQUIRED_RE = re.compile(r"\b(q[1-4]|h[12]|fy\d{2,4})\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"(?<![\w.,-])(?:19|20)\d{2}(?![\w.,]?\d)")
_ORDINALS = {"1": ("first", "1st"), "2": ("second", "2nd"), "3": ("third", "3rd"), "4": ("fourth", "4th")}


def required_terms(plan: QueryPlan) -> list[str]:
    """Tokens that must appear in the evidence: fiscal periods (Q3, H1, FY26) and identifiers.
    Answering a Q3 question with Q2 numbers is a false answer, not a near miss."""
    q = plan.rewritten_query
    terms = [m.lower() for m in _REQUIRED_RE.findall(q)]
    terms += [i.lower() for i in plan.identifiers]
    return list(dict.fromkeys(terms))


def term_variants(term: str) -> list[str]:
    """How documents write a fiscal period. Annual reports almost never say "FY22": their
    columns read "2022" or "fiscal 2022"; quarterly reports say "second quarter". Quarters and
    halves never accept a bare year, so a Q2 passage still cannot answer a Q3 question.
    Identifiers stay literal."""
    t = term.lower()
    if m := re.fullmatch(r"fy(\d{2}|\d{4})", t):
        year = m.group(1) if len(m.group(1)) == 4 else f"20{m.group(1)}"
        return [t, f"fy{year}", f"fy{year[2:]}", f"fiscal {year}", year]
    if m := re.fullmatch(r"q([1-4])", t):
        first, short = _ORDINALS[m.group(1)]
        return [t, f"{first} quarter", f"{short} quarter"]
    if m := re.fullmatch(r"h([12])", t):
        first, short = _ORDINALS[m.group(1)]
        return [t, f"{first} half", f"{short} half"]
    return [t]


def term_present(term: str, text_lower: str) -> bool:
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(v) + r"(?![a-z0-9])", text_lower) for v in term_variants(term)
    )


_INSTRUCTION = re.compile(
    r"^\s*(if\b|please\b|give\b|answer\b|respond\b|define\b|calculate\b|assume\b|format\b|save\b|use\b)",
    re.IGNORECASE,
)


def main_question(text: str) -> str:
    """The question without the instructions users append to it: "What is X for FY2022? If X is
    not reported, state 0. Answer in USD millions." -> "What is X for FY2022"."""
    parts = [p for p in re.split(r"(?<=[?.!])\s+", text.strip()) if p.strip()]
    kept = [p for p in parts[1:] if not _INSTRUCTION.match(p)]
    return " ".join(parts[:1] + kept) if parts else text


def q_terms_wo(q_terms: list[str], req: list[str]) -> list[str]:
    drop = set()
    for r in req:
        drop |= set(content_terms(r))
    return [t for t in q_terms if t not in drop and not t.isdigit()] or q_terms


def decide_abstention(
    plan: QueryPlan,
    candidates: list[EvidenceCandidate],
    *,
    min_rerank: float,
    min_coverage: float,
    reranked: bool,
    min_dense: float | None = None,
    semantic_rerank: bool = False,
) -> AbstentionDecision:
    """if rerank_top1 < threshold -> abstain; if coverage < min -> abstain;
    if the question needs a table/figure and none was retrieved -> abstain.

    With a *semantic* embedder (`min_dense` set), a strong dense similarity of a top passage
    overrides the two lexical checks: a paraphrase ("second factors" vs "FIDO2 keys") shares no
    words with its answer but is still answerable. So does a neural reranker that judged the top
    passage relevant (`semantic_rerank`, top1 >= SEMANTIC_RERANK_RELEVANT), and a top passage on
    a page the question points at ("on the cover page"). Required terms, table and figure rules
    stay."""
    if not candidates:
        return AbstentionDecision(abstain=True, reason="no_candidates")
    top1 = candidates[0].rerank_score if reranked else None
    q_terms = content_terms(plan.rewritten_query)
    top_text = "\n".join(f"{c.locator.get('context_header') or ''} {c.text}" for c in candidates[:3])
    # instructions appended to the question ("Format the years in a list like ['2006', ...]")
    # are not words the evidence should contain: either reading of the question may cover it
    cov = max(
        coverage(q_terms, top_text), coverage(content_terms(main_question(plan.rewritten_query)), top_text)
    )
    dense_top = max((c.dense_score or 0.0 for c in candidates[:3]), default=0.0)
    semantic_ok = (
        (min_dense is not None and dense_top >= min_dense)
        or (semantic_rerank and top1 is not None and top1 >= SEMANTIC_RERANK_RELEVANT)
        or any(c.locator.get("page") in plan.target_pages for c in candidates[:3])
    )
    if reranked and top1 is not None and top1 < min_rerank and not semantic_ok:
        return AbstentionDecision(abstain=True, reason="low_relevance", top1=top1, coverage=cov)
    req = required_terms(plan)
    if req:
        # the period / identifier the question is about must co-occur with the topic in ONE
        # passage: "Q3" in a roadmap slide does not answer "group revenue in Q3". The document's
        # title belongs to every passage in it: a page of "3M Form 10-Q Q2 2023" is about Q2 2023
        # even when the page itself only says "three months ended June 30".
        # topic words: instructions appended to a question ("... for FY2022? If restructuring
        # costs are not explicitly outlined then state 0.") dilute it, but a definition ("Define
        # EBITDA as operating income + depreciation") names exactly the line items on the page.
        # Either reading of the topic may ground the passage.
        topics = [
            q_terms_wo(content_terms(main_question(plan.rewritten_query)), req),
            q_terms_wo(q_terms, req),
        ]

        def grounded(c: EvidenceCandidate) -> bool:
            # a document whose title names the period ("Boeing Form 10-K FY2022", "3M Form 10-Q
            # Q2 2023") is about that period on every page: its top passages need no topic words
            # of their own ("worst topline performance" vs "MGM China revenue decreased 44%")
            if all(term_present(t, (c.document_title or "").lower()) for t in req):
                return True
            text = f"{c.document_title or ''} {c.locator.get('context_header') or ''} {c.text}"
            low = text.lower()
            return all(term_present(t, low) for t in req) and any(coverage(t, text) >= 0.5 for t in topics)

        if not any(grounded(c) for c in candidates[:3]):
            return AbstentionDecision(
                abstain=True, reason=f"required_term_not_grounded:{','.join(req)}", top1=top1, coverage=cov
            )
    # a year the question still names (version questions have it turned into a date filter by
    # the router) must appear somewhere in what was retrieved: text, title or effective dates.
    # "...the July-September 2022 tracking survey" cannot be answered from the 2013 survey.
    # (instructions do not count: "Format the years like ['2006', '2007']" names no period)
    years = {m.group(0) for m in _YEAR_RE.finditer(main_question(plan.rewritten_query))}
    if years:
        pool = " ".join(
            f"{c.document_title or ''} {c.effective_from or ''} {c.effective_to or ''} "
            f"{c.locator.get('context_header') or ''} {c.text}"
            for c in candidates
        )
        absent = sorted(y for y in years if not re.search(rf"(?<!\d){y}(?!\d)", pool))
        if absent:
            return AbstentionDecision(
                abstain=True, reason=f"year_not_in_evidence:{','.join(absent)}", top1=top1, coverage=cov
            )
    if cov < min_coverage and not semantic_ok:
        return AbstentionDecision(abstain=True, reason="low_coverage", top1=top1, coverage=cov)
    top_types = {support_type(c) for c in candidates[:5]}
    if "table" in plan.expected_evidence_types and plan.query_type == "table" and "table" not in top_types:
        # Tables are preferred, but numeric answers stated in prose are acceptable evidence.
        if not any(any(ch.isdigit() for ch in c.text) for c in candidates[:3]):
            return AbstentionDecision(abstain=True, reason="no_table_evidence", top1=top1, coverage=cov)
    if plan.requires_visual and "figure" not in top_types:
        return AbstentionDecision(abstain=True, reason="no_figure_evidence", top1=top1, coverage=cov)
    return AbstentionDecision(abstain=False, top1=top1, coverage=cov)
