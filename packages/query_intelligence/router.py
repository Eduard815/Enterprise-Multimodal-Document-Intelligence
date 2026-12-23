"""Rule-based query router. Obvious cases (identifiers, version syntax,
tables, figures, comparisons) are routed by rules before any LLM; the LLM is consulted
only for ambiguous questions when QUERY_ROUTER=rules+llm."""

from __future__ import annotations

import re
from datetime import date

from packages.core.text import ID_RE
from packages.query_intelligence.plan import ComparisonScope, QueryPlan, QueryType

YEAR_RE = re.compile(r"\b(20\d{2})\b")
ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}
MONTH_DATE_RE = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?\s+(20\d{2})\b", re.IGNORECASE)

CURRENT_RE = re.compile(r"\b(current(ly)?|now|today|in effect|in force|latest)\b", re.IGNORECASE)
HISTORICAL_RE = re.compile(
    r"\b(in|during|valid in|as of|was|were|back in|effective in)\s+(20\d{2})\b", re.IGNORECASE
)
COMPARE_RE = re.compile(
    r"\b(compare|comparison|differen(ce|t)|differ|changed?|changes|vs\.?|versus|between)\b", re.IGNORECASE
)
# words that name versions of one document ("revision 3 and revision 4", "v1 vs v2", "2nd edition")
VERSION_RE = re.compile(r"\b(versions?|v\d+|revisions?|rev\.?\s*\d+|editions?)\b", re.IGNORECASE)
CONFLICT_RE = re.compile(
    r"\b(contradict\w*|conflict\w*|inconsisten\w*|consistent|align\w*|match(es)?)\b", re.IGNORECASE
)
TABLE_RE = re.compile(
    r"\b(how (much|many)|revenue|total|amount|sum|average|q[1-4]|quarter\w*|percent\w*|rate|table|cost|price|credit|"
    r"number of|figures for|value of|budget|headcount|sales)\b",
    re.IGNORECASE,
)
# "trend" or "shown" alone do not mean a chart ("a stable trend of dividends"); a question about a
# figure names it, and requiring figure evidence for a text answer would force a refusal
VISUAL_RE = re.compile(
    r"\b(figure|fig\.|chart|graph|diagram|plot|image|picture|illustrat\w*|visual\w*|depict\w*)\b",
    re.IGNORECASE,
)
MULTI_DOC_RE = re.compile(
    r"\b(contract|sla|agreement|policy|handbook|report|memo|procedure)\b.*\b(and|vs|versus|with)\b.*\b(contract|sla|agreement|policy|handbook|report|memo|procedure)\b",
    re.IGNORECASE,
)
_BOILER = re.compile(
    r"^(please\s+)?(tell me|can you tell me|what (is|are|was|were|does|do|did)|according to [^,]+,|explain|describe|list|show|give me|which|who|when|where|how)\b\s*",
    re.IGNORECASE,
)


_NUMBER_WORDS = {
    w: i
    for i, w in enumerate(
        [
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ],
        start=1,
    )
}
_FIRST_PAGE_RE = re.compile(r"\b(first|cover|title|front)\s+page\b", re.IGNORECASE)
_PAGE_NO_RE = re.compile(r"\bpage\s+(\d{1,4}|" + "|".join(_NUMBER_WORDS) + r")\b", re.IGNORECASE)


def target_pages(q: str) -> list[int]:
    """Pages the question points at: "the cover page" -> [1], "on page fourteen" -> [14]."""
    pages = [1] if _FIRST_PAGE_RE.search(q) else []
    for m in _PAGE_NO_RE.finditer(q):
        word = m.group(1).lower()
        pages.append(int(word) if word.isdigit() else _NUMBER_WORDS[word])
    return list(dict.fromkeys(pages))


def parse_temporal(q: str, today: date | None = None) -> tuple[date | None, str, list[int]]:
    today = today or date.today()
    m = ISO_DATE_RE.search(q)
    if m:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return d, f"as of {d.isoformat()}", []
    m = MONTH_DATE_RE.search(q)
    if m:
        d = date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
        return d, f"as of {d.isoformat()}", []
    years = sorted({int(y) for y in YEAR_RE.findall(q)})
    if CURRENT_RE.search(q) and not years:
        return today, "current", []
    if len(years) == 1 and HISTORICAL_RE.search(q):
        return year_end(years[0], today), f"in {years[0]}", years
    return None, "current", years


def year_end(year: int, today: date) -> date:
    return today if year == today.year else date(year, 12, 31)


def rewrite(q: str) -> str:
    q = q.strip().rstrip("?").strip()
    q = _BOILER.sub("", q)
    # only years that act as temporal filters are removed; "Q2 2026" stays (it is content)
    q = re.sub(
        r"\b(in|during|valid in|as of|for|back in|effective in)\s+20\d{2}\b(?!\s*[-/])",
        " ",
        q,
        flags=re.IGNORECASE,
    )
    q = re.sub(r"\b(between\s+)?20\d{2}\s*(vs\.?|versus|and|to)\s*20\d{2}\b", " ", q, flags=re.IGNORECASE)
    # "revision 3 and revision 4", "v1 vs v2": the versions are selected by scope, not by text match
    _ver = r"(?:revision|version|edition|rev\.?|v)\s*\d+"
    q = re.sub(
        rf"\b(?:between\s+|in\s+|are\s+)?{_ver}\s*(?:vs\.?|versus|and|to)\s*{_ver}\b(?:\s+of\b)?",
        " ",
        q,
        flags=re.IGNORECASE,
    )
    q = re.sub(
        r"\b(the\s+)?(current(ly)?|now|today|in effect|in force|latest)\b", " ", q, flags=re.IGNORECASE
    )
    q = re.sub(
        r"\b(compare|what changed( in| about)?|what has changed( in| about)?)\b", " ", q, flags=re.IGNORECASE
    )
    q = re.sub(r"\s+", " ", q).strip(" ,.")
    return q or "document"


def route(question: str, today: date | None = None) -> QueryPlan:
    today = today or date.today()
    rules: list[str] = []
    as_of, label, years = parse_temporal(question, today)
    ids = ID_RE.findall(question)
    rewritten = rewrite(question)
    qtype: QueryType = "semantic_fact"
    expected = ["text"]
    profile = "balanced"
    scopes: list[ComparisonScope] = []
    requires_visual = False

    if len(years) >= 2 and COMPARE_RE.search(question):
        qtype, rules = "comparison", [*rules, "two_years+compare"]
        scopes = [ComparisonScope(label=str(y), as_of=year_end(y, today)) for y in years[:2]]
    elif CONFLICT_RE.search(question) and VERSION_RE.search(question):
        # "Are revision 3 and revision 4 consistent about ...": two versions of one document
        qtype, rules = "comparison", [*rules, "version_compare", "consistency_check"]
    elif CONFLICT_RE.search(question) or MULTI_DOC_RE.search(question):
        qtype, rules = "multi_document", [*rules, "conflict_or_multi_doc"]
    elif COMPARE_RE.search(question) and (
        VERSION_RE.search(question) or re.search(r"\b(previous|prior|old|new)\b", question, re.IGNORECASE)
    ):
        qtype, rules = "comparison", [*rules, "version_compare"]
    elif ids:
        qtype, profile, rules = "exact_lookup", "lexical_heavy", [*rules, "identifier"]
    elif VISUAL_RE.search(question):
        qtype, requires_visual, expected, rules = "visual", True, ["figure"], [*rules, "visual_cue"]
    elif TABLE_RE.search(question):
        qtype, expected, rules = "table", ["table"], [*rules, "table_cue"]
    elif as_of is not None and label != "current":
        qtype, rules = "version", [*rules, "temporal"]
    elif label == "current" and CURRENT_RE.search(question):
        qtype, rules = "version", [*rules, "current"]

    if qtype not in ("exact_lookup",) and ids:
        profile = "lexical_heavy"
    filters: dict = {}
    if as_of:
        filters["as_of"] = as_of.isoformat()
    return QueryPlan(
        query_type=qtype,
        rewritten_query=rewritten,
        filters=filters,
        requires_visual=requires_visual,
        target_pages=target_pages(question),
        expected_evidence_types=expected,
        retrieval_profile=profile,
        as_of=as_of,
        temporal_label=label,
        comparison_scopes=scopes,
        identifiers=ids,
        matched_rules=rules or ["default"],
        router="rules",
    )


def is_ambiguous(plan: QueryPlan) -> bool:
    return plan.matched_rules == ["default"]
