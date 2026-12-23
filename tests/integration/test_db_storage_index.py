"""Integration: migrations from zero, connectivity to every backing service, Qdrant adapter.

PostgreSQL / Redis / MinIO / Qdrant-server tests run when their URL env vars are set
(`docker compose up`); the Qdrant adapter is also exercised in
qdrant-client local mode so it is always tested."""

from __future__ import annotations

import os
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from packages.db.migrate import downgrade_base, upgrade_head
from packages.db.models import Base
from packages.indexing.base import IndexPoint, SearchFilter, encode_sparse_doc
from packages.indexing.qdrant_index import QdrantIndex

pytestmark = pytest.mark.integration


def _assert_migrated(url: str) -> None:
    upgrade_head(url)
    engine = create_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    assert diff == [], f"models and migrations drifted: {diff}"
    tables = set(inspect(engine).get_table_names())
    assert {
        "tenants",
        "documents",
        "document_versions",
        "document_acl",
        "chunks",
        "ingestion_jobs",
        "audit_events",
        "experiments",
        "query_evidence",
    } <= tables
    downgrade_base(url)
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    engine.dispose()


def test_migrations_run_from_zero_sqlite(tmp_path):
    _assert_migrated(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL (PostgreSQL) not set")
def test_migrations_and_connectivity_postgres():
    _assert_migrated(os.environ["TEST_DATABASE_URL"])


@pytest.mark.skipif(not os.getenv("TEST_REDIS_URL"), reason="TEST_REDIS_URL not set")
def test_redis_queue_roundtrip_and_dlq():
    from packages.ingestion.queue import RedisQueue

    q = RedisQueue(os.environ["TEST_REDIS_URL"], name=f"edi:test:{uuid.uuid4().hex}")
    assert q.ping()
    q.enqueue("job-1")
    assert q.dequeue(timeout=1) == "job-1"
    assert q.depth()["processing"] == 1
    q.dead_letter("job-1", "boom")
    assert q.depth() == {"ready": 0, "delayed": 0, "processing": 0, "dead_letter": 1}


@pytest.mark.skipif(not os.getenv("TEST_S3_ENDPOINT"), reason="TEST_S3_ENDPOINT (MinIO) not set")
def test_minio_put_get_presign():
    from packages.storage.s3 import S3ObjectStorage

    st = S3ObjectStorage(
        os.environ["TEST_S3_ENDPOINT"],
        "edi-test",
        os.getenv("TEST_S3_ACCESS_KEY", "minioadmin"),
        os.getenv("TEST_S3_SECRET_KEY", "minioadmin"),
    )
    st.ensure_bucket()
    st.put_bytes("t/x.txt", b"hello", "text/plain")
    assert st.get_bytes("t/x.txt") == b"hello" and st.exists("t/x.txt")
    assert "X-Amz-Signature" in st.signed_get_url("t/x.txt", 60)


def _qdrant():
    url = os.getenv("TEST_QDRANT_URL")
    return QdrantIndex(url) if url else QdrantIndex(":memory:")


def _point(i: int, tenant: str, acl: list[str], version: str, text: str, vec: list[float]) -> IndexPoint:
    sparse, terms = encode_sparse_doc(text)
    return IndexPoint(
        id=str(uuid.uuid5(uuid.NAMESPACE_OID, f"{i}{tenant}{version}")),
        chunk_id=f"c{i}",
        dense=vec,
        sparse=sparse,
        terms=terms,
        payload={
            "tenant_id": tenant,
            "acl_subjects": acl,
            "version_id": version,
            "element_type": "paragraph",
        },
    )


def test_qdrant_adapter_filters_alias_and_deletes():
    idx = _qdrant()
    name_v1, name_v2, alias = (
        f"t_{uuid.uuid4().hex[:8]}__v1",
        f"t_{uuid.uuid4().hex[:8]}__v2",
        f"a_{uuid.uuid4().hex[:8]}",
    )
    idx.ensure_collection(name_v1, 4)
    idx.upsert(
        name_v1,
        [
            _point(1, "A", ["tenant:*"], "v1", "MFA is required for all user accounts", [1, 0, 0, 0]),
            _point(2, "A", ["role:finance"], "v1", "APAC revenue was 141 million", [0.9, 0.1, 0, 0]),
            _point(3, "B", ["tenant:*"], "v9", "Globex MFA rules", [1, 0, 0, 0]),
        ],
    )
    idx.set_alias(alias, name_v1)
    flt = SearchFilter(tenant_id="A", acl_subjects=["tenant:*", "role:viewer"])
    hits = idx.search_dense(alias, [1, 0, 0, 0], flt, 10)
    assert [h.chunk_id for h in hits] == [
        "c1"
    ]  # other tenant and finance-only point filtered inside the engine
    assert [h.chunk_id for h in idx.search_sparse(alias, "MFA accounts", flt, 10)] == ["c1"]
    fin = SearchFilter(tenant_id="A", acl_subjects=["tenant:*", "role:finance"], version_ids=["v1"])
    assert {h.chunk_id for h in idx.search_dense(alias, [1, 0, 0, 0], fin, 10)} == {"c1", "c2"}
    # ACL change propagated as payload update
    idx.set_version_payload(name_v1, "v1", {"acl_subjects": ["role:finance"]})
    assert idx.search_dense(alias, [1, 0, 0, 0], flt, 10) == []
    # atomic alias switch to a new index version, then rollback
    idx.ensure_collection(name_v2, 4)
    idx.upsert(name_v2, [_point(1, "A", ["tenant:*"], "v1", "new index MFA", [1, 0, 0, 0])])
    idx.set_alias(alias, name_v2)
    assert idx.get_alias(alias) == name_v2 and idx.count(alias) == 1
    idx.set_alias(alias, name_v1)
    assert idx.get_alias(alias) == name_v1
    idx.delete_version(name_v1, "v1")
    assert idx.count(name_v1) == 1
    # leave a real Qdrant server as we found it
    m = idx.m
    idx.client.update_collection_aliases(
        change_aliases_operations=[m.DeleteAliasOperation(delete_alias=m.DeleteAlias(alias_name=alias))]
    )
    idx.drop_collection(name_v1)
    idx.drop_collection(name_v2)
    assert name_v1 not in idx.collections()


def test_search_filter_requires_tenant_and_subjects():
    from packages.core.errors import SecurityError

    with pytest.raises(SecurityError):
        SearchFilter(tenant_id="", acl_subjects=["tenant:*"])
    with pytest.raises(SecurityError):
        SearchFilter(tenant_id="A", acl_subjects=[])
