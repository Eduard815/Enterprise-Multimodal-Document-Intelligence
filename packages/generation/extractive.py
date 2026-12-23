"""Offline, deterministic generator.

Builds the answer only from evidence sentences (or table cells / chart data), each claim
citing exactly the evidence it was copied from. It cannot hallucinate by construction,
which makes it the reference generator for tests and the offline benchmark.

Sentence selection: query terms are weighted by rarity inside the evidence pack (an
IDF over pack sentences), so a sentence matching the rare focus term ("MFA") beats one
matching only generic words ("policy", "require"). Low-relevance evidence is skipped.
"""

from __future__ import annotations

import math
import re
from collections import OrderedDict

from packages.core.text import content_terms, numbers_in, split_sentences
from packages.evidence.engine import EvidenceItem, EvidencePack
from packages.generation.base import Claim, GeneratedAnswer
from packages.query_intelligence.plan import QueryPlan

_HEADING_LINE = re.compile(r"^(\d+(\.\d+)*\.?\s+)?[A-Z][^.!?]{0,70}$")


# cosine -> [0, 1] for bge-small-like models: < 0.55 unrelated, > 0.85 near-identical meaning
SEM_FLOOR, SEM_CEIL = 0.55, 0.85


def _is_heading(line: str) -> bool:
    line = line.strip()
    return bool(_HEADING_LINE.match(line)) and len(line.split()) <= 7


class ExtractiveGenerator:
    name = "extractive"

    def __init__(self, max_claims: int = 4, min_score: float = 0.34, rel_floor: float = 0.55, embedder=None):
        self.max_claims = max_claims
        self.min_score = min_score
        self.rel_floor = rel_floor
        # optional semantic embedder: sentences are also scored by meaning (paraphrases)
        self.embedder = embedder
        self._vec_cache: OrderedDict[str, list[float]] = OrderedDict()  # sentence -> embedding (LRU)

    def generate(
        self, pack: EvidencePack, plan: QueryPlan, *, strict: bool = False, images=None
    ) -> GeneratedAnswer:
        multi = plan.query_type in ("comparison", "multi_document")
        q_terms = self._focus_terms(plan, pack, multi)
        weights = self._term_weights(q_terms, pack)
        sem = self._semantic_scores(pack) if self.embedder is not None and not multi else None
        # the lexical reranker undervalues paraphrases, so with semantic scores keep every passage
        items = pack.evidence if (multi or sem is not None) else self._relevant(pack.evidence)
        if multi:
            items = _round_robin(items)
        scored: list[tuple[float, Claim, str]] = []
        seen: set[str] = set()
        per_scope: dict[str, int] = {}
        for ev in items:
            scope_key = ev.scope or ev.document_id
            if multi and per_scope.get(scope_key, 0) >= 1:
                continue
            taken = 0
            for text, score in self._claims_for(ev, q_terms, weights, plan, strict, multi, sem):
                key = re.sub(r"\W+", " ", text.lower()).strip()
                if key in seen:
                    continue
                seen.add(key)
                scope = (ev.scope or f"{ev.document} v{ev.version_no}") if multi else None
                scored.append(
                    (score, Claim(text=text, evidence_ids=[ev.evidence_id], scope=scope), scope_key)
                )
                per_scope[scope_key] = per_scope.get(scope_key, 0) + 1
                taken += 1
                if multi or taken >= 2:
                    break
            if len(scored) >= self.max_claims:
                break
        if not scored:
            return GeneratedAnswer(abstained=True, abstain_reason="no_supporting_sentence", model=self.name)
        if not multi:  # drop padding: claims much weaker than the best one add noise, not support
            best = max(s for s, _, _ in scored)
            keep = 0.6  # same padding rule in both modes (chosen before the semantic path existed)
            scored = [x for x in scored if x[0] >= keep * best]
            cell_claims = [x for x in scored if x[1].text.startswith("According to ")]
            if plan.query_type == "table" and cell_claims:
                scored = cell_claims  # table QA: the cells are the answer
        return GeneratedAnswer(claims=[c for _, c, _ in scored], model=self.name)

    @staticmethod
    def _focus_terms(plan: QueryPlan, pack: EvidencePack, multi: bool) -> list[str]:
        """Query terms that can discriminate between evidence sentences: terms absent from
        every passage carry no signal; for comparisons the words naming the compared
        documents ("SLA", "contract") and the comparison verbs are removed."""
        q_terms = list(dict.fromkeys(content_terms(plan.rewritten_query)))
        if plan.identifiers:  # the id locates the document; the rest of the question selects the sentence
            id_terms = set(content_terms(" ".join(plan.identifiers)))
            q_terms = [t for t in q_terms if t not in id_terms] or q_terms
        present = set()
        for e in pack.evidence:
            present |= set(content_terms(f"{e.document} {e.section} {e.text}"))
        terms = [t for t in q_terms if t in present] or q_terms
        if multi:
            names = set()
            for e in pack.evidence:
                names |= set(content_terms(e.document))
            names |= {
                "contradict",
                "conflict",
                "compar",
                "differ",
                "differenc",
                "chang",
                "consistent",
                "period",
                "verify",
            }
            topic = [t for t in terms if t not in names]
            terms = topic or terms
        return terms

    def _relevant(self, evidence: list[EvidenceItem]) -> list[EvidenceItem]:
        scores = [e.scores.get("rerank") for e in evidence]
        if not evidence or scores[0] is None:
            return evidence
        top = max(s for s in scores if s is not None)
        return [e for e in evidence if (e.scores.get("rerank") or 0) >= self.rel_floor * top]

    @staticmethod
    def _term_weights(q_terms: list[str], pack: EvidencePack) -> dict[str, float]:
        sents = [set(content_terms(s)) for e in pack.evidence for s in split_sentences(e.text)] or [set()]
        n = len(sents)
        return {t: math.log(1 + n / (1 + sum(1 for s in sents if t in s))) for t in q_terms}

    def _semantic_scores(self, pack: EvidencePack) -> dict[str, float]:
        sents = list(dict.fromkeys(s for e in pack.evidence for s in split_sentences(e.text) if len(s) >= 25))
        if not sents:
            return {}
        q = self.embedder.embed_query(pack.question)
        missing = [s for s in sents if s not in self._vec_cache]
        if missing:
            for s, v in zip(missing, self.embedder.embed_texts(missing), strict=True):
                self._vec_cache[s] = v
            while len(self._vec_cache) > 20000:
                self._vec_cache.popitem(last=False)
        vecs = [self._vec_cache[s] for s in sents]
        qn = math.sqrt(sum(x * x for x in q)) or 1.0
        out = {}
        for s, v in zip(sents, vecs, strict=True):
            cos = sum(a * b for a, b in zip(q, v, strict=True)) / (
                qn * (math.sqrt(sum(x * x for x in v)) or 1.0)
            )
            out[s] = min(1.0, max(0.0, (cos - SEM_FLOOR) / (SEM_CEIL - SEM_FLOOR)))
        return out

    def _claims_for(
        self,
        ev: EvidenceItem,
        q_terms,
        weights,
        plan: QueryPlan,
        strict: bool,
        multi: bool = False,
        sem: dict[str, float] | None = None,
    ) -> list[tuple[str, float]]:
        if ev.support_type == "table" and ev.locator.get("cells"):
            cells = ev.locator["cells"]
            parts = [f"{c['row_label']} {c['header']} is {c['value']}" for c in cells[:4]]
            first = ev.text.splitlines()[0] if ev.text else ""
            caption = first.rstrip(".") if first and not first.startswith("|") else ev.document
            return [(f"According to {caption}, " + "; ".join(parts) + ".", 1.0)]
        total = sum(weights.values()) or 1.0
        if ev.support_type == "figure":
            lines = [ln for ln in ev.text.splitlines() if ln.strip()]
            data = next((ln for ln in lines if ln.lower().startswith("chart data")), None)
            caption = lines[0].rstrip(".") if lines else "The figure"
            # relevance of the figure (caption + nearby text) to the question: a chart about
            # active users must not answer a question about phishing just because it has data
            rel = max(
                [sum(w for t, w in weights.items() if t in set(content_terms(ln))) / total for ln in lines]
                + [0.0]
            )
            if sem:
                rel = max([rel] + [sem.get(x, 0.0) for x in split_sentences(ev.text)])
            if rel < (0.3 if multi else self.min_score):
                return []
            if data:
                return [(f"{caption} - {data.rstrip('.')}.", 0.5 + 0.5 * rel)]
            return [(f"{caption}.", 0.25 + 0.5 * rel)]
        scored = []
        for s in split_sentences(ev.text):
            if len(s) < 25 or s.startswith("|") or _is_heading(s):
                continue
            terms = set(content_terms(s))
            if not terms:
                continue
            score = sum(w for t, w in weights.items() if t in terms) / total
            if sem:
                score = max(score, sem.get(s, 0.0))
            if numbers_in(s) and plan.query_type in ("table", "multi_document", "comparison", "version"):
                score += 0.05
            scored.append((score, s))
        scored.sort(key=lambda x: -x[0])
        threshold = (0.3 if multi else self.min_score) + (0.1 if strict else 0.0)
        return [(s, sc) for sc, s in scored[:2] if sc >= threshold]


def _round_robin(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Alternate scopes so every compared source contributes evidence."""
    groups: dict[str, list[EvidenceItem]] = {}
    for it in items:
        groups.setdefault(it.scope or it.document_id, []).append(it)
    out: list[EvidenceItem] = []
    while any(groups.values()):
        for g in list(groups.values()):
            if g:
                out.append(g.pop(0))
    return out
