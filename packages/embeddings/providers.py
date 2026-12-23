"""Embedding providers behind one interface.

* HashEmbedder    - deterministic, offline, zero-download. Lexical-ish dense baseline used
                    by the tests. It is *not* semantic; the benchmark report says so.
* FastEmbedEmbedder - local ONNX sentence embeddings (BAAI/bge-small-en-v1.5 by default),
                    the recommended semantic provider for the demo.
"""

from __future__ import annotations

import itertools
import math
import threading
import zlib
from typing import Protocol

from packages.core.errors import PermanentError
from packages.core.text import content_terms, tokenize


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    @property
    def model_version(self) -> str: ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    name = "hash"

    def __init__(self, dim: int = 384):
        self.dim = dim

    @property
    def model_version(self) -> str:
        return f"hash-v2:{self.dim}"

    def _features(self, text: str) -> dict[str, float]:
        feats: dict[str, float] = {}
        terms = content_terms(text)
        for t in terms:
            feats[f"w:{t}"] = feats.get(f"w:{t}", 0.0) + 1.0
            if len(t) > 4:
                for i in range(len(t) - 2):
                    g = f"c:{t[i : i + 3]}"
                    feats[g] = feats.get(g, 0.0) + 0.25
        for a, b in itertools.pairwise(terms):
            feats[f"b:{a}_{b}"] = feats.get(f"b:{a}_{b}", 0.0) + 0.5
        return feats

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for f, w in self._features(text).items():
            h = zlib.crc32(f.encode())
            idx = h % self.dim
            sign = 1.0 if (h >> 31) & 1 == 0 else -1.0
            vec[idx] += sign * (1.0 + math.log(w)) if w >= 1 else sign * w
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FastEmbedEmbedder:
    name = "fastembed"
    _lock = threading.Lock()
    _models: dict[str, object] = {}

    def __init__(
        self,
        model: str = "BAAI/bge-small-en-v1.5",
        dim: int = 384,
        cache_dir: str | None = None,
        cuda: bool = False,
    ):
        self.model_name = model
        self.dim = dim
        self.cache_dir = cache_dir
        self.cuda = cuda  # ONNX CUDA provider (onnxruntime-gpu); same vectors, faster ingestion

    @property
    def model_version(self) -> str:
        return f"fastembed:{self.model_name}"

    def _model(self):
        with self._lock:
            if self.model_name not in self._models:
                try:
                    from fastembed import TextEmbedding
                except ImportError as exc:  # pragma: no cover
                    raise PermanentError("fastembed not installed (uv sync --extra ml)") from exc
                kw = {"cuda": True} if self.cuda else {}
                self._models[self.model_name] = TextEmbedding(self.model_name, cache_dir=self.cache_dir, **kw)
            return self._models[self.model_name]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model().embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        m = self._model()
        fn = getattr(m, "query_embed", None)
        vecs = list(fn([text])) if fn else list(m.embed([text]))
        return vecs[0].tolist()


def sparse_terms(text: str) -> list[str]:
    """Terms for the lexical index: stemmed content words + raw identifier tokens."""
    terms = content_terms(text)
    terms += [t for t in tokenize(text) if any(c.isdigit() for c in t) and len(t) > 1]
    return terms
