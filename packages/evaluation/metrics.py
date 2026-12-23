"""Retrieval and answer metrics. Pure functions, unit tested."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence


def keyword_hit(text: str, keyword: str) -> bool:
    """Case-insensitive check of one answer keyword. `keyword` may list alternatives separated
    by '|' ("90|ninety"). Short or numeric alternatives must match as whole tokens, so 'SC' does
    not match 'screen' and '15' does not match '2015'; longer words match as substrings."""
    t = text.lower()
    for alt in (a.strip() for a in keyword.lower().split("|")):
        if not alt:
            continue
        if len(alt) <= 3 or any(ch.isdigit() for ch in alt):
            if re.search(r"(?<![a-z0-9])" + re.escape(alt) + r"(?![a-z0-9])", t):
                return True
        elif alt in t:
            return True
    return False


def dedupe_units(units: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(units))


def recall_at_k(ranked: Sequence[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def mrr(ranked: Sequence[str], relevant: set[str]) -> float:
    for i, u in enumerate(ranked, start=1):
        if u in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: set[str], k: int = 10) -> float:
    dcg = sum(1.0 / math.log2(i + 1) for i, u in enumerate(ranked[:k], start=1) if u in relevant)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def precision_recall_f1(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(q / 100 * len(s)) - 1))
    return s[idx]


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0
