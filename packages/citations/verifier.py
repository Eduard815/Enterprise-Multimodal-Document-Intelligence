"""Citation verifier.

For every claim: cited ids must exist; the claim must be supported by the cited text
(lexical entailment: content-term support + every number in the claim must appear in
the evidence). Unsupported claims are removed; if the unsupported rate is above the
threshold the caller regenerates once in strict mode, then abstains.

Numbers are compared as values, not strings: "21.6%" matches "21.6", "$66,608" matches "66,608",
a rounded "38.8" matches "38.83", and "FY2021" is the year 2021. A number the claim repeats from
the question is not a new assertion. A number missing from the evidence is still accepted when it
is a difference, share or percentage change of two other numbers the answer states and the
evidence confirms (e.g. "25,867 of 66,608, i.e. 38.8%"); such claims are marked
`verification="computed"` so the UI can say the value was derived, not quoted.

Lexical support ignores words the claim merely restates from the question when the claim has
enough words of its own, so "The title given under Unit 8 is 'X'" is judged on 'X'.

Chart readings: a figure whose text was produced by a vision model at ingestion (`read_by` in its
locator, see packages/figures/reader.py) is checked like any passage, but a claim supported only
by such figures is marked `verification="chart_reading"`: it agrees with the model's reading of the
chart, which is not the same as text printed in the document.

Visual evidence: when a figure crop was sent to a vision model, claims that cite *only* such
figures describe pixels, not text, so lexical support cannot be checked. They are accepted but
marked `verification="visual"`, and the UI/API show them as "read from figure" instead of
pretending they were verified against text.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from packages.core.text import content_terms, stem
from packages.evidence.engine import EvidencePack
from packages.generation.base import Claim, GeneratedAnswer


class ClaimCheck(BaseModel):
    text: str
    evidence_ids: list[str]
    supported: bool
    support_score: float
    reason: str | None = None
    verification: str = "lexical"  # lexical | computed | chart_reading | visual


class CitationReport(BaseModel):
    claims: list[ClaimCheck] = Field(default_factory=list)
    invalid_ids: list[str] = Field(default_factory=list)
    unsupported_rate: float = 0.0
    action: str = "accepted"  # accepted | pruned | regenerated | rejected

    @property
    def supported_claims(self) -> list[ClaimCheck]:
        return [c for c in self.claims if c.supported]


def verify(
    answer: GeneratedAnswer,
    pack: EvidencePack,
    min_support: float = 0.6,
    visual_ids: set[str] | None = None,
    page_texts: dict[str, str] | None = None,
) -> CitationReport:
    """`page_texts`: for evidence whose whole scanned page was shown to the model as an image,
    the OCR text of that page; a claim citing it is checked against the page it was read from,
    not only against the passage that brought the page in."""
    report = CitationReport()
    # numbers the answer states AND its cited evidence contains: the only operands from which a
    # computed value ("38.8% of total revenues", "down 3.0 points") may be derived
    # (and the numbers the user gave in the question)
    stated: set[float] = {v for v, _ in _values(pack.question)}
    for claim in answer.claims:
        cited = _values(" ".join(_cited_texts(claim, pack, page_texts=page_texts)))
        stated |= {v for v, d in _values(claim.text) if _found(v, d, cited)}
    for claim in answer.claims:
        if visual_ids and claim.evidence_ids and set(claim.evidence_ids) <= visual_ids:
            report.claims.append(
                ClaimCheck(
                    text=claim.text,
                    evidence_ids=claim.evidence_ids,
                    supported=True,
                    support_score=1.0,
                    reason="read_from_figure_image",
                    verification="visual",
                )
            )
            continue
        report.claims.append(_check(claim, pack, min_support, report, stated, page_texts))
    if report.claims:
        report.unsupported_rate = round(
            sum(1 for c in report.claims if not c.supported) / len(report.claims), 3
        )
    return report


def _cited_texts(
    claim: Claim,
    pack: EvidencePack,
    report: CitationReport | None = None,
    page_texts: dict[str, str] | None = None,
) -> list[str]:
    texts = []
    for eid in claim.evidence_ids:
        ev = pack.get(eid)
        if ev is None:
            if report is not None:
                report.invalid_ids.append(eid)
            continue
        cells = " ".join(
            f"{c['row_label']} {c['header']} {c['value']}" for c in ev.locator.get("cells") or []
        )
        meta = (
            f"{ev.document} version {ev.version_no} v{ev.version_no} effective {ev.effective_from} "
            f"page {ev.page} {ev.scope or ''} {ev.locator.get('context_header') or ''}"
        )
        page = (page_texts or {}).get(eid, "")
        texts.append(f"{meta} {ev.section} {ev.text} {cells} {page}")
    return texts


def _check(
    claim: Claim,
    pack: EvidencePack,
    min_support: float,
    report: CitationReport,
    stated: set[float] | None = None,
    page_texts: dict[str, str] | None = None,
) -> ClaimCheck:
    if not claim.evidence_ids:
        return ClaimCheck(
            text=claim.text, evidence_ids=[], supported=False, support_score=0.0, reason="no_citation"
        )
    texts = _cited_texts(claim, pack, report, page_texts)
    if not texts:
        return ClaimCheck(
            text=claim.text,
            evidence_ids=claim.evidence_ids,
            supported=False,
            support_score=0.0,
            reason="unknown_evidence_id",
        )
    body = claim.text
    evidence = " ".join(texts)
    # numbers are checked by value below; the lexical score is about the words. Words that rank
    # what the evidence shows ("highest") or point at the document ("on the cover page") assert
    # nothing a passage could contain, and word forms are compared by root ("increase" /
    # "increased", "proportional" / "proportionally")
    c_terms = {_root(t) for t in content_terms(body) if not _NUMERIC.match(t)} - _NOT_ASSERTED
    e_terms = {_root(t) for t in content_terms(_spelled(evidence))}
    claim_vals = _values(body)
    if c_terms:
        score = len(c_terms & e_terms) / len(c_terms)
    else:  # a bare figure ("21.6%."): it stands or falls with the number check
        score = 1.0 if claim_vals else 0.0
    # words that only restate the question carry no claim of their own ("The case study title
    # given under Unit 8 is '...'"): with enough new words, support is measured on those. A number
    # the claim adds is new content too ("... is 14 characters"), but a number can be anywhere in a
    # passage, so a claim whose new content needs it is supported only by one evidence sentence that
    # holds its new words and its new numbers together ("Gaming ... 64%" is not, when 64% belongs
    # to Data Center)
    ev_vals, q_vals = _values(evidence), _values(pack.question)
    new_terms = c_terms - {_root(t) for t in content_terms(pack.question)}
    new_vals = [(v, d) for v, d in claim_vals if not _found(v, d, q_vals)]
    if len(new_terms) >= 2:
        score = max(score, len(new_terms & e_terms) / len(new_terms))
    elif new_vals and len(new_terms) + len(new_vals) >= 2 and _together(new_terms, new_vals, texts):
        score = 1.0
    missing, derived = [], []
    for v, d in claim_vals:
        if _found(v, d, ev_vals) or _found(v, d, q_vals):
            continue  # in the evidence, or restated from the question ("more than 20%")
        if _derivable(v, d, stated or set()):
            derived.append(_fmt(v, d))
        else:
            missing.append(_fmt(v, d))
    if missing:
        return ClaimCheck(
            text=claim.text,
            evidence_ids=claim.evidence_ids,
            supported=False,
            support_score=round(score, 3),
            reason=f"numbers_not_in_evidence:{sorted(missing)}",
        )
    ok = score >= min_support
    # evidence that is a vision model's reading of a chart, not text printed in the document
    cited = [e for e in (pack.get(eid) for eid in claim.evidence_ids) if e is not None]
    read = bool(cited) and all(e.locator.get("read_by") for e in cited)
    return ClaimCheck(
        text=claim.text,
        evidence_ids=claim.evidence_ids,
        supported=ok,
        support_score=round(score, 3),
        reason=(f"computed_from_stated_numbers:{sorted(derived)}" if derived else None)
        if ok
        else "low_lexical_support",
        verification=("chart_reading" if read else "computed" if derived else "lexical") if ok else "lexical",
    )


_SENTENCE_SPLIT = re.compile(r"(?<=[.;!?])\s+|\n+")


def _together(terms: set[str], vals: list[tuple[float, int]], texts: list[str]) -> bool:
    """One sentence (or table line) of the cited evidence holds every given word and number."""
    for text in texts:
        for sentence in _SENTENCE_SPLIT.split(text):
            roots = {_root(t) for t in content_terms(_spelled(sentence))}
            found = _values(sentence)
            if terms <= roots and all(_found(v, d, found) for v, d in vals):
                return True
    return False


def _root(term: str) -> str:
    """A stemmed term without the endings `stem` keeps: "proportionally" -> "proportional",
    "increase" -> "increas" (as "increased" and "increases" already stem)."""
    if len(term) > 6 and term.endswith("ly"):
        term = term[:-2]
    if len(term) > 4 and term.endswith("e"):
        term = term[:-1]
    return term


# Comparison words (the model's ranking of values it cites; the values are checked as numbers)
# and words that point at the document instead of stating a fact.
_NOT_ASSERTED = {
    _root(stem(w))
    for w in [
        "highest",
        "lowest",
        "largest",
        "biggest",
        "greatest",
        "smallest",
        "most",
        "least",
        "best",
        "worst",
        "higher",
        "lower",
        "larger",
        "bigger",
        "greater",
        "smaller",
        "fewer",
        "cover",
        "noted",
        "mentioned",
        "specified",
        "stated",
        "according",
        "document",
        "shown",
        "listed",
        "page",
        "pages",
        "titled",
    ]
}


# Charts and tables write comparisons and units as symbols; claims spell them out
# ("> $75K: 44%" -> "44% have an income greater than $75K").
_SYMBOL_WORDS = {
    ">": " greater ",
    "<": " less lower fewer ",
    "≥": " greater least ",
    "≤": " less lower most ",
    "%": "% percent percentage ",
}


def _spelled(text: str) -> str:
    for symbol, words in _SYMBOL_WORDS.items():
        text = text.replace(symbol, words)
    return text


# A number as written in text: thousands groups of exactly three digits ("66,608"), an optional
# decimal part, never the tail of a word or code ("FY2021" is a year, not "021").
_VALUE_RE = re.compile(r"(?<![A-Za-z0-9.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?(?![0-9])")
_FISCAL_RE = re.compile(r"\bFY\s?(\d{4}|\d{2})\b", re.IGNORECASE)
_NUMERIC = re.compile(r"^[\d.,%$]+$")
# "1981-82", "2001-02" (not an ISO date such as 2023-08-30)
_YEAR_RANGE_RE = re.compile(r"(?<![\d.,-])((?:19|20)\d{2})\s?[-–/]\s?(\d{2})(?![\d.,]?\d)(?![-–/]\d)")


def _range_end(m: re.Match) -> str:
    first, short = m.group(1), m.group(2)
    century = int(first[:2]) + (1 if int(short) < int(first[2:]) else 0)
    return f"{m.group(0)} {century}{short}"


def _values(text: str) -> set[tuple[float, int]]:
    """(value, decimals) for every number; %, $, signs and parentheses are formatting, so
    "21.6%", "21.6" and "(21.6)" are the same value. Dates glued by OCR ("27,1986") split.
    A year range written short ("1981-82", "1999-00") also names its second year (1982, 2000)."""
    text = _FISCAL_RE.sub(lambda m: " " + (m.group(1) if len(m.group(1)) == 4 else "20" + m.group(1)), text)
    text = _YEAR_RANGE_RE.sub(_range_end, text)
    out = set()
    for m in _VALUE_RE.finditer(text):
        whole, frac = m.group(1).replace(",", ""), m.group(2) or ""
        out.add((float(f"{whole}.{frac}" if frac else whole), len(frac)))
    return out


def _found(v: float, d: int, pool: set[tuple[float, int]]) -> bool:
    tol = 0.5 * 10**-d + 1e-9  # a claim may round: 38.83 written as 38.8
    return any(abs(v - e) <= tol for e, _ in pool)


def _derivable(v: float, d: int, stated: set[float]) -> bool:
    """A value computed from two numbers the answer states (and the evidence contains):
    difference, share (a / b * 100) or change (|a - b| / b * 100). Only precise values qualify
    (a decimal part, or >= 1000): small round numbers would match some pair by chance."""
    if not (d > 0 or v >= 1000) or len(stated) < 2:
        return False
    tol = 0.5 * 10**-d + 1e-9
    nums = sorted(stated)[:60]
    for a in nums:
        for b in nums:
            if a == b:
                continue
            candidates = [abs(a - b)]
            if b:
                candidates += [a / b * 100, abs(a - b) / b * 100]
            if any(abs(v - c) <= tol for c in candidates):
                return True
    return False


def _fmt(v: float, d: int) -> str:
    return f"{v:.{d}f}"


def prune(answer: GeneratedAnswer, report: CitationReport) -> GeneratedAnswer:
    keep = [orig for orig, chk in zip(answer.claims, report.claims, strict=True) if chk.supported]
    return answer.model_copy(update={"claims": keep, "abstained": answer.abstained or not keep})


def format_citation(ev) -> str:
    """[S1] Security_Policy_2026.pdf  page 14  section: A > B  bbox: [...]"""
    parts = [f"[{ev.evidence_id}] {ev.filename}"]
    if ev.page:
        parts.append(f"page {ev.page}")
    if ev.section:
        parts.append(f"section: {ev.section}")
    if ev.locator.get("bbox"):
        parts.append(f"bbox: {ev.locator['bbox']}")
    return "  ".join(parts)
