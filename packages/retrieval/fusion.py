"""Rank fusion and post-processing."""

from __future__ import annotations

from packages.core.text import content_terms
from packages.indexing.base import ScoredPoint
from packages.retrieval.models import EvidenceCandidate


def rrf(
    dense: list[ScoredPoint],
    sparse: list[ScoredPoint],
    k: int = 60,
    weights: tuple[float, float] = (1.0, 1.0),
) -> list[EvidenceCandidate]:
    """Reciprocal Rank Fusion: score = sum_i w_i / (k + rank_i). Scale-free, robust baseline."""
    by_id: dict[str, EvidenceCandidate] = {}
    for rank, p in enumerate(dense, start=1):
        c = by_id.setdefault(p.chunk_id, EvidenceCandidate(chunk_id=p.chunk_id))
        c.dense_score, c.dense_rank = p.score, rank
        c.fusion_score += weights[0] / (k + rank)
    for rank, p in enumerate(sparse, start=1):
        c = by_id.setdefault(p.chunk_id, EvidenceCandidate(chunk_id=p.chunk_id))
        c.sparse_score, c.sparse_rank = p.score, rank
        c.fusion_score += weights[1] / (k + rank)
    out = sorted(by_id.values(), key=lambda c: (-c.fusion_score, c.chunk_id))
    for i, c in enumerate(out, start=1):
        c.rank = i
    return out


def single_list(points: list[ScoredPoint], kind: str, k: int = 60) -> list[EvidenceCandidate]:
    return rrf(points, [], k) if kind == "dense" else rrf([], points, k)


def dedupe(cands: list[EvidenceCandidate], threshold: float = 0.9) -> list[EvidenceCandidate]:
    """Drop near-identical texts (same passage indexed twice, overlapping windows)."""
    kept: list[EvidenceCandidate] = []
    sigs: list[set[str]] = []
    for c in cands:
        s = set(content_terms(c.text))
        if any(s and len(s & o) / max(1, len(s | o)) >= threshold for o in sigs):
            continue
        kept.append(c)
        sigs.append(s)
    return kept


def diversify(cands: list[EvidenceCandidate], max_per_page: int = 2) -> list[EvidenceCandidate]:
    seen: dict[tuple, int] = {}
    head: list[EvidenceCandidate] = []
    tail: list[EvidenceCandidate] = []
    for c in cands:
        key = (c.version_id, c.locator.get("page"))
        seen[key] = seen.get(key, 0) + 1
        (head if seen[key] <= max_per_page else tail).append(c)
    return head + tail
