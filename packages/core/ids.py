"""Identifier helpers.

Entity IDs are random UUIDs (no enumeration / object-count leakage). Index point IDs
and idempotency keys are *deterministic* so retries and re-runs converge to the same
state instead of creating duplicates.
"""

from __future__ import annotations

import hashlib
import uuid

_NAMESPACE = uuid.UUID("7d3c1d2e-5b2a-4c1e-9a55-3f1e0c2a9b10")


def new_id() -> uuid.UUID:
    return uuid.uuid4()


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def content_hash(text: str) -> str:
    return sha256_hex(" ".join(text.split()))[:32]


def deterministic_uuid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, "|".join(str(p) for p in parts))


def ingestion_key(tenant_id: object, version_id: object, stage: str, pipeline_version: str) -> str:
    return f"{tenant_id}:{version_id}:{stage}:{pipeline_version}"


def chunk_key(version_id: object, chash: str, chunker_version: str) -> str:
    return f"{version_id}:{chash}:{chunker_version}"


def embedding_key(chunk_id: str, embedding_model_version: str) -> str:
    return sha256_hex(f"{chunk_id}:{embedding_model_version}")


def index_point_id(chunk_id: str, index_version: str) -> str:
    return str(deterministic_uuid("point", chunk_id, index_version))
