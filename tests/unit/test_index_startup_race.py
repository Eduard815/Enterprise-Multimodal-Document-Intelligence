"""The API and the worker start together on an empty index (docker compose up from scratch): each
checks that the collection and the alias are missing, then both create them. The loser must accept
what the winner created instead of failing to start (found on a fresh Docker stack: 409 Conflict)."""

import pytest

from packages.core.errors import IndexUnavailable
from packages.core.ids import index_point_id
from packages.indexing.base import IndexPoint, encode_sparse_doc
from packages.indexing.qdrant_index import QdrantIndex
from packages.indexing.service import IndexManager


def test_creating_a_collection_another_process_just_created_is_not_an_error():
    idx = QdrantIndex(url=":memory:")
    idx.ensure_collection("chunks__v1", 4)  # the worker wins the race
    idx.client.collection_exists = lambda name: False  # the API checked before the worker created it
    idx.ensure_collection("chunks__v1", 4)  # must not raise
    assert idx.client.get_collection("chunks__v1") is not None


class _RacingIndex:
    """Alias set by the other process between our check and our create."""

    def __init__(self, fail_for_real: bool = False):
        self.alias_target = None
        self.fail_for_real = fail_for_real

    def ensure_collection(self, name, dim):
        pass

    def get_alias(self, alias):
        return self.alias_target

    def set_alias(self, alias, name):
        if not self.fail_for_real:
            self.alias_target = name  # the winner
        raise IndexUnavailable("qdrant error: alias already exists")


def test_alias_created_by_a_concurrent_starter_is_used():
    mgr = IndexManager(_RacingIndex(), alias="chunks", dim=4)
    assert mgr.ensure_active("v1") == "chunks__v1"


def test_a_real_index_failure_still_fails_startup():
    mgr = IndexManager(_RacingIndex(fail_for_real=True), alias="chunks", dim=4)
    with pytest.raises(IndexUnavailable):
        mgr.ensure_active("v1")


def test_stale_points_of_a_version_are_dropped_and_the_new_ones_kept():
    idx = QdrantIndex(url=":memory:")
    idx.ensure_collection("chunks__v1", 4)

    def point(chunk_id, version_id):
        sparse, terms = encode_sparse_doc(chunk_id)
        return IndexPoint(
            id=index_point_id(chunk_id, "chunks__v1"),
            chunk_id=chunk_id,
            dense=[1.0, 0.0, 0.0, 0.0],
            sparse=sparse,
            payload={"version_id": version_id, "tenant_id": "t"},
            terms=terms,
        )

    old, new, other = point("old chunk", "v1"), point("new chunk", "v1"), point("other chunk", "v2")
    idx.upsert("chunks__v1", [old, new, other])
    idx.delete_version("chunks__v1", "v1", keep=[new.id])
    assert idx.count("chunks__v1", "v1") == 1 and idx.count("chunks__v1", "v2") == 1
    idx.delete_version("chunks__v1", "v1")
    assert idx.count("chunks__v1", "v1") == 0 and idx.count("chunks__v1", "v2") == 1
