"""Rerankers. Scores are calibrated to [0, 1] so the abstention threshold
(`rerank_top1 < threshold`) has a stable meaning across providers."""

from __future__ import annotations

import itertools
import math
import re
import threading
from typing import Protocol

from packages.core.errors import PermanentError
from packages.core.text import content_terms, tokenize

_ID_RE = re.compile(r"\b[A-Za-z]{2,}(?:-[A-Za-z0-9]+)*-\d+[A-Za-z0-9-]*\b")


class Reranker(Protocol):
    name: str

    def rerank(self, query: str, docs: list[str]) -> list[float]: ...


class LexicalReranker:
    """Offline cross-feature reranker: IDF-weighted term coverage, bigram/phrase matches,
    exact identifier/number matches and term proximity, squashed into [0, 1]."""

    name = "lexical"

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        q_terms = list(dict.fromkeys(content_terms(query)))
        if not q_terms or not docs:
            return [0.0] * len(docs)
        doc_terms = [content_terms(d) for d in docs]
        n = len(docs)
        idf = {t: math.log(1 + (n + 1) / (1 + sum(1 for dt in doc_terms if t in dt))) + 0.5 for t in q_terms}
        total_idf = sum(idf.values())
        q_bigrams = set(itertools.pairwise(q_terms))
        q_ids = {m.lower() for m in _ID_RE.findall(query)}
        q_nums = {t for t in tokenize(query) if t.isdigit() and len(t) >= 2}
        scores = []
        for d, dt in zip(docs, doc_terms, strict=True):
            dset = set(dt)
            cov = sum(idf[t] for t in q_terms if t in dset) / total_idf
            big = len(q_bigrams & set(itertools.pairwise(dt))) / max(1, len(q_bigrams)) if q_bigrams else 0.0
            dl = d.lower()
            ident = 1.0 if q_ids and all(i in dl for i in q_ids) else (0.0 if q_ids else 0.5)
            nums = len(q_nums & set(tokenize(d))) / len(q_nums) if q_nums else 0.5
            prox = _proximity(q_terms, dt)
            raw = 0.55 * cov + 0.15 * big + 0.12 * ident + 0.08 * nums + 0.10 * prox
            if q_ids and ident == 0.0:
                raw *= 0.6
            scores.append(round(1 / (1 + math.exp(-9 * (raw - 0.45))), 4))
        return scores


def _proximity(q_terms: list[str], dt: list[str], window: int = 12) -> float:
    pos = [i for i, t in enumerate(dt) if t in set(q_terms)]
    if len(pos) < 2:
        return 0.0
    best = 0
    for i, p in enumerate(pos):
        inside = {dt[x] for x in pos[i:] if x - p <= window}
        best = max(best, len(inside))
    return min(1.0, best / max(2, len(set(q_terms))))


class CrossEncoderReranker:
    """fastembed ONNX cross-encoder (ms-marco MiniLM by default; bge-reranker-v2-m3 on a GPU).
    Logits -> sigmoid -> [0, 1]."""

    name = "cross-encoder"
    _lock = threading.Lock()
    _models: dict[str, object] = {}

    def __init__(self, model: str = "Xenova/ms-marco-MiniLM-L-6-v2", cuda: bool = False):
        self.model_name = model
        self.cuda = cuda

    def _model(self):
        with self._lock:
            if self.model_name not in self._models:
                try:
                    from fastembed.rerank.cross_encoder import TextCrossEncoder
                except ImportError as exc:  # pragma: no cover
                    raise PermanentError("fastembed not installed (uv sync --extra ml)") from exc
                kw = {"cuda": True} if self.cuda else {}
                self._models[self.model_name] = TextCrossEncoder(model_name=self.model_name, **kw)
            return self._models[self.model_name]

    # a passage's first ~500 tokens decide its relevance; long financial tables otherwise make the
    # attention buffers of a large cross-encoder (8k-token limit) exhaust GPU memory
    MAX_CHARS = 2000
    BATCH = 8

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        clipped = [d[: self.MAX_CHARS] for d in docs]
        logits = list(self._model().rerank(query, clipped, batch_size=self.BATCH))
        return [round(1 / (1 + math.exp(-float(x))), 4) for x in logits]


class NoReranker:
    name = "none"

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        return [0.0] * len(docs)
