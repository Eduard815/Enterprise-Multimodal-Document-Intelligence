"""Documents named in the question.

Most real questions say which document they are about: "What drove revenue change for AMD?",
"...the NETGEAR distributor agreement", "...under NIST SP 800-63B". Plain similarity search ignores
that: on the real corpus, an AMD question was answered from a Pfizer table that shared more words.

A title word counts as a *name* when it is distinctive among the titles the user can read
(it appears in at most `max_df` of them) and is not a document-type word such as "agreement" or
"report". Only titles inside the caller's access scope are used, so matching cannot reveal
documents the user cannot read. The result is a soft preference for those documents, never a filter.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from packages.core.text import STOPWORDS, tokenize
from packages.security.authz import AccessScope

# words that describe the kind of document, not which one it is
DOC_TYPE_WORDS = frozenset(
    {
        *("form", "report", "reports", "annual", "quarterly", "earnings", "release", "filing", "filings"),
        *("10-k", "10-q", "8-k", "20-f", "6-k", "s-1"),  # SEC form types
        *("agreement", "agreements", "contract", "contracts", "amendment", "proposal", "application"),
        *("policy", "policies", "guidelines", "guideline", "guide", "manual", "plan", "notice"),
        *("fax", "cover", "sheet", "transmittal", "statement", "statements", "document", "documents"),
        *("slide", "slides", "deck", "presentation", "course", "outline"),
        *("inc", "corp", "company", "ltd", "limited", "llc"),
    }
)


def _name_tokens(title: str) -> set[str]:
    out = set()
    for t in tokenize(title):
        if t in STOPWORDS or t in DOC_TYPE_WORDS or len(t) < 2:
            continue
        if t.isdigit() or t.startswith("fy") or (t[:1] == "q" and t[1:].isdigit()):
            continue  # years and fiscal periods are not names
        out.add(t)
    return out


def named_versions(
    question: str,
    scope: AccessScope,
    *,
    max_df: int = 2,
    spread: Callable[[str], int] | None = None,
    max_spread: int = 2,
) -> set[str]:
    """Version ids (within `scope`) whose title shares a distinctive name with the question.

    `spread(word)` returns how many accessible documents mention the word in their *text*. A
    title word is only a name when few documents use it: "AMD" is, "health" or "business"
    (also in titles) are not. Empty when nothing is named or the match is too broad."""
    titles = {vid: _name_tokens(info.title) for vid, info in scope.versions.items()}
    df = Counter(t for toks in titles.values() for t in toks)
    q = set(tokenize(question))
    candidates = {t for toks in titles.values() for t in toks if t in q and df[t] <= max_df}
    if spread is not None:
        candidates = {t for t in candidates if spread(t) <= max_spread}
    hits = {vid for vid, toks in titles.items() if toks & candidates}
    if len(hits) > max(2, len(titles) // 3):
        return set()  # too broad to be a name
    return hits
