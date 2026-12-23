"""Index lifecycle: versioned physical collections behind an alias.

chunks            -> alias used by all queries
chunks__v1        -> physical collection (index_version v1)
chunks__v2        -> new version built in the background, smoke-tested, then the alias
                     is switched atomically; v1 is kept for rollback.
"""

from __future__ import annotations

from datetime import date

from packages.chunking.base import Chunk
from packages.core.errors import IndexUnavailable
from packages.core.ids import index_point_id
from packages.indexing.base import IndexPoint, VectorIndex, encode_sparse_doc


def physical_name(alias: str, index_version: str) -> str:
    return f"{alias}__{index_version}"


def date_int(d: date | None, default: int) -> int:
    return int(d.strftime("%Y%m%d")) if d else default


def build_points(
    chunks: list[Chunk],
    vectors: list[list[float]],
    *,
    index_version: str,
    title: str,
    base_payload: dict,
) -> list[IndexPoint]:
    points = []
    for ch, vec in zip(chunks, vectors, strict=True):
        sparse, terms = encode_sparse_doc(ch.index_text(title))
        loc = ch.locator
        payload = {
            **base_payload,
            "chunk_id": ch.id,
            "parent_id": ch.parent_id,
            "page": loc.get("page"),
            "section_path": ch.section_path,
            "element_type": loc.get("element_type", "paragraph"),
        }
        points.append(
            IndexPoint(
                id=index_point_id(ch.id, index_version),
                chunk_id=ch.id,
                dense=vec,
                sparse=sparse,
                payload=payload,
                terms=terms,
            )
        )
    return points


class IndexManager:
    def __init__(self, index: VectorIndex, alias: str, dim: int):
        self.index = index
        self.alias = alias
        self.dim = dim

    def active_collection(self) -> str | None:
        return self.index.get_alias(self.alias)

    def ensure_active(self, index_version: str) -> str:
        current = self.active_collection()
        if current:
            return current
        name = physical_name(self.alias, index_version)
        self.index.ensure_collection(name, self.dim)
        try:
            self.index.set_alias(self.alias, name)
        except IndexUnavailable:
            # a process starting at the same time (API and worker) created the alias first
            current = self.active_collection()
            if current:
                return current
            raise
        return name

    def create_version(self, index_version: str) -> str:
        name = physical_name(self.alias, index_version)
        self.index.ensure_collection(name, self.dim)
        return name

    def activate(self, name: str) -> str | None:
        previous = self.active_collection()
        self.index.set_alias(self.alias, name)
        return previous
