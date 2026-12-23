"""Search index contract.

Payload per point: tenant_id, document_id, family_id, version_id, page, section_path,
element_type, effective_from/to, acl_subjects. Every search *requires* a SearchFilter
with a tenant and the caller's ACL subjects - there is no unfiltered search method.
"""

from __future__ import annotations

import zlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Protocol

from packages.core.errors import SecurityError
from packages.embeddings.providers import sparse_terms

BM25_K1 = 1.2
BM25_B = 0.75
BM25_AVGDL = 120.0


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]


@dataclass
class IndexPoint:
    id: str
    chunk_id: str
    dense: list[float]
    sparse: SparseVector
    payload: dict
    terms: dict[str, int] = field(default_factory=dict)


@dataclass
class SearchFilter:
    tenant_id: str
    acl_subjects: list[str]
    version_ids: list[str] | None = None
    element_types: list[str] | None = None
    document_ids: list[str] | None = None

    def __post_init__(self) -> None:
        if not self.tenant_id:
            raise SecurityError("retrieval without tenant_id is forbidden")
        if not self.acl_subjects:
            raise SecurityError("retrieval without ACL subjects is forbidden")

    def matches(self, payload: dict) -> bool:
        if payload.get("tenant_id") != self.tenant_id:
            return False
        if not set(payload.get("acl_subjects", [])) & set(self.acl_subjects):
            return False
        if self.version_ids is not None and payload.get("version_id") not in self.version_ids:
            return False
        if self.document_ids is not None and payload.get("document_id") not in self.document_ids:
            return False
        return not (self.element_types is not None and payload.get("element_type") not in self.element_types)


@dataclass
class ScoredPoint:
    chunk_id: str
    score: float
    payload: dict


def term_id(term: str) -> int:
    return zlib.crc32(term.encode()) & 0x7FFFFFFF


def encode_sparse_doc(text: str) -> tuple[SparseVector, dict[str, int]]:
    """BM25 term-frequency component; IDF is applied by the engine (Qdrant IDF modifier)."""
    tf = Counter(sparse_terms(text))
    dl = sum(tf.values()) or 1
    idx, vals = [], []
    for term, f in tf.items():
        idx.append(term_id(term))
        vals.append(f * (BM25_K1 + 1) / (f + BM25_K1 * (1 - BM25_B + BM25_B * dl / BM25_AVGDL)))
    return SparseVector(idx, vals), dict(tf)


def encode_sparse_query(text: str) -> tuple[SparseVector, list[str]]:
    terms = list(dict.fromkeys(sparse_terms(text)))
    return SparseVector([term_id(t) for t in terms], [1.0] * len(terms)), terms


class VectorIndex(Protocol):
    def ensure_collection(self, name: str, dim: int) -> None: ...

    def upsert(self, name: str, points: list[IndexPoint]) -> None: ...

    def delete_version(self, name: str, version_id: str, keep: list[str] | None = None) -> None: ...

    def set_version_payload(self, name: str, version_id: str, payload: dict) -> None: ...

    def search_dense(
        self, name: str, vector: list[float], flt: SearchFilter, k: int
    ) -> list[ScoredPoint]: ...

    def search_sparse(self, name: str, query: str, flt: SearchFilter, k: int) -> list[ScoredPoint]: ...

    def set_alias(self, alias: str, name: str) -> None: ...

    def get_alias(self, alias: str) -> str | None: ...

    def drop_collection(self, name: str) -> None: ...

    def count(self, name: str, version_id: str | None = None) -> int: ...

    def collections(self) -> list[str]: ...

    def ping(self) -> bool: ...
