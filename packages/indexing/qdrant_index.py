"""Qdrant adapter: named dense vector + sparse BM25 vector (IDF modifier), payload
indexes for tenant/ACL/version filters, and collection aliases for atomic reindex."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

from packages.core.errors import IndexUnavailable
from packages.indexing.base import IndexPoint, ScoredPoint, SearchFilter, encode_sparse_query

DENSE = "dense"
SPARSE = "bm25"


def _wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
    def inner(*a, **kw):
        try:
            return fn(*a, **kw)
        except (ConnectionError, TimeoutError, OSError) as exc:
            raise IndexUnavailable(f"qdrant unavailable: {exc}") from exc
        except Exception as exc:
            name = type(exc).__name__
            if name in ("ResponseHandlingException", "UnexpectedResponse") and "404" not in str(exc):
                raise IndexUnavailable(f"qdrant error: {exc}") from exc
            raise

    return inner


class QdrantIndex:
    def __init__(self, url: str = "", api_key: str = "", client=None):
        from qdrant_client import QdrantClient, models

        self.m = models
        self.client = client or (
            QdrantClient(location=":memory:")
            if url == ":memory:"
            else QdrantClient(url=url, api_key=api_key or None, timeout=30)
        )

    def _filter(self, flt: SearchFilter):
        m = self.m
        must = [
            m.FieldCondition(key="tenant_id", match=m.MatchValue(value=flt.tenant_id)),
            m.FieldCondition(key="acl_subjects", match=m.MatchAny(any=flt.acl_subjects)),
        ]
        if flt.version_ids is not None:
            must.append(
                m.FieldCondition(key="version_id", match=m.MatchAny(any=flt.version_ids or ["__none__"]))
            )
        if flt.document_ids is not None:
            must.append(
                m.FieldCondition(key="document_id", match=m.MatchAny(any=flt.document_ids or ["__none__"]))
            )
        if flt.element_types is not None:
            must.append(m.FieldCondition(key="element_type", match=m.MatchAny(any=flt.element_types)))
        return m.Filter(must=must)

    @_wrap
    def ensure_collection(self, name: str, dim: int) -> None:
        m = self.m
        if self.client.collection_exists(name):
            return
        try:
            self.client.create_collection(
                name,
                vectors_config={DENSE: m.VectorParams(size=dim, distance=m.Distance.COSINE)},
                sparse_vectors_config={SPARSE: m.SparseVectorParams(modifier=m.Modifier.IDF)},
            )
        except Exception as exc:
            # the API and the worker start together on an empty Qdrant: the other one created it
            # between our check and our create (409 "already exists"); that is the state we want
            if "already exists" not in str(exc):
                raise
        for field, schema in (
            ("tenant_id", m.KeywordIndexParams(type="keyword", is_tenant=True)),
            ("version_id", m.PayloadSchemaType.KEYWORD),
            ("document_id", m.PayloadSchemaType.KEYWORD),
            ("acl_subjects", m.PayloadSchemaType.KEYWORD),
            ("element_type", m.PayloadSchemaType.KEYWORD),
            ("page", m.PayloadSchemaType.INTEGER),
        ):
            with contextlib.suppress(Exception):
                self.client.create_payload_index(name, field_name=field, field_schema=schema)

    @_wrap
    def upsert(self, name: str, points: list[IndexPoint]) -> None:
        m = self.m
        structs = [
            m.PointStruct(
                id=p.id,
                vector={
                    DENSE: p.dense,
                    SPARSE: m.SparseVector(indices=p.sparse.indices, values=p.sparse.values),
                },
                payload={**p.payload, "chunk_id": p.chunk_id},
            )
            for p in points
        ]
        for i in range(0, len(structs), 128):
            self.client.upsert(name, points=structs[i : i + 128], wait=True)

    def _version_filter(self, version_id: str):
        m = self.m
        return m.Filter(must=[m.FieldCondition(key="version_id", match=m.MatchValue(value=version_id))])

    @_wrap
    def delete_version(self, name: str, version_id: str, keep: list[str] | None = None) -> None:
        flt = self._version_filter(version_id)
        if keep:
            flt.must_not = [self.m.HasIdCondition(has_id=list(keep))]
        self.client.delete(name, points_selector=self.m.FilterSelector(filter=flt), wait=True)

    @_wrap
    def set_version_payload(self, name: str, version_id: str, payload: dict) -> None:
        self.client.set_payload(name, payload=payload, points=self._version_filter(version_id), wait=True)

    @_wrap
    def search_dense(self, name: str, vector: list[float], flt: SearchFilter, k: int) -> list[ScoredPoint]:
        res = self.client.query_points(
            name, query=vector, using=DENSE, query_filter=self._filter(flt), limit=k, with_payload=True
        )
        return [
            ScoredPoint(chunk_id=(p.payload or {})["chunk_id"], score=float(p.score), payload=p.payload or {})
            for p in res.points
        ]

    @_wrap
    def search_sparse(self, name: str, query: str, flt: SearchFilter, k: int) -> list[ScoredPoint]:
        vec, _ = encode_sparse_query(query)
        if not vec.indices:
            return []
        res = self.client.query_points(
            name,
            query=self.m.SparseVector(indices=vec.indices, values=vec.values),
            using=SPARSE,
            query_filter=self._filter(flt),
            limit=k,
            with_payload=True,
        )
        return [
            ScoredPoint(chunk_id=(p.payload or {})["chunk_id"], score=float(p.score), payload=p.payload or {})
            for p in res.points
        ]

    @_wrap
    def set_alias(self, alias: str, name: str) -> None:
        m = self.m
        ops = []
        if self.get_alias(alias):
            ops.append(m.DeleteAliasOperation(delete_alias=m.DeleteAlias(alias_name=alias)))
        ops.append(m.CreateAliasOperation(create_alias=m.CreateAlias(collection_name=name, alias_name=alias)))
        self.client.update_collection_aliases(change_aliases_operations=ops)  # single atomic request

    @_wrap
    def get_alias(self, alias: str) -> str | None:
        for a in self.client.get_aliases().aliases:
            if a.alias_name == alias:
                return a.collection_name
        return None

    @_wrap
    def drop_collection(self, name: str) -> None:
        self.client.delete_collection(name)

    @_wrap
    def count(self, name: str, version_id: str | None = None) -> int:
        flt = self._version_filter(version_id) if version_id else None
        return self.client.count(name, count_filter=flt, exact=True).count

    @_wrap
    def collections(self) -> list[str]:
        return sorted(c.name for c in self.client.get_collections().collections)

    def ping(self) -> bool:
        self.client.get_collections()
        return True
