"""Text utilities shared by chunking, sparse retrieval, reranking and verification.

Kept dependency-free and deterministic so unit tests and benchmarks are reproducible.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*")
_WORD_RE = re.compile(r"\S+")
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
ID_RE = re.compile(r"\b(?:CVE-\d{4}-\d{4,}|[A-Z]{2,}(?:-[A-Z0-9]+)*-\d+[A-Z0-9-]*)\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)*%?")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "might",
        "must",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "shall",
        "should",
        "so",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "too",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "about",
        "above",
        "after",
        "again",
        "all",
        "also",
        "any",
        "because",
        "before",
        "being",
        "below",
        "between",
        "both",
        "during",
        "each",
        "few",
        "further",
        "here",
        "just",
        "more",
        "most",
        "other",
        "over",
        "same",
        "some",
        "only",
        "own",
        "very",
        "s",
        "t",
        "ve",
        "re",
        "ll",
        "d",
        "m",
        "tell",
        "show",
        "give",
        "me",
        "us",
        "please",
        "list",
        "describe",
        "explain",
        "does",
        "did",
        "vs",
        "versus",
        "according",
        "document",
        "documents",
        "policy",
        "policies",
        "page",
        "under",
        "regarding",
        "regard",
        "currently",
    ]
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("­", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    """Lowercased word tokens. Identifiers like `SEC-POL-014` stay whole *and* are split."""
    out: list[str] = []
    for m in _TOKEN_RE.finditer(text):
        tok = m.group(0).lower()
        out.append(tok)
        if any(c in tok for c in "-_."):
            out.extend(p for p in re.split(r"[-_.]", tok) if p)
    return out


def stem(tok: str) -> str:
    """Tiny suffix stripper; good enough to match plural / -ing / -ed variants."""
    if len(tok) <= 4 or tok.isdigit():
        return tok
    base = tok
    if tok.endswith(("ication", "ications")):
        return tok[: tok.rfind("ication")] + "y"  # notification -> notify, classification -> classify
    for suf in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ers", "ed", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            base = tok[: -len(suf)]
            if suf in ("ies", "ied"):
                base += "y"
            break
    # require / required / requirement -> requir ; retain / retained -> retain
    if base.endswith("e") and len(base) > 4:
        base = base[:-1]
    return base


def content_terms(text: str) -> list[str]:
    return [stem(t) for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def count_tokens(text: str) -> int:
    """Whitespace-word token estimate (x1.3 approximates sub-word tokenizers)."""
    return max(1, int(len(_WORD_RE.findall(text)) * 1.3)) if text.strip() else 0


def split_sentences(text: str) -> list[str]:
    parts: list[str] = []
    for block in re.split(r"\n+", text):
        block = block.strip()
        if not block:
            continue
        parts.extend(s.strip() for s in _SENT_RE.split(block) if s.strip())
    return parts


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text)}


def coverage(query_terms: Iterable[str], text: str) -> float:
    q = set(query_terms)
    if not q:
        return 0.0
    t = set(content_terms(text))
    return len(q & t) / len(q)


def words(text: str) -> list[str]:
    return _WORD_RE.findall(text)
