"""Object storage contract and key layout.

bucket: documents
tenants/{tenant_id}/documents/{document_id}/versions/{version_id}/
    original/<filename>
    pages/page-0001.png
    figures/figure-0001.png
    tables/table-0001.json
    normalized/document.json

Keys are always generated server-side (no client-controlled path segments except a
sanitized file name), so path traversal is impossible by construction.
"""

from __future__ import annotations

import re
import uuid
from typing import BinaryIO, Protocol

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    name = _SAFE_NAME.sub("_", name).strip("._") or "file"
    return name[:150]


def version_prefix(tenant_id: uuid.UUID, document_id: uuid.UUID, version_id: uuid.UUID) -> str:
    return f"tenants/{tenant_id}/documents/{document_id}/versions/{version_id}"


def original_key(tenant_id, document_id, version_id, filename: str) -> str:
    return f"{version_prefix(tenant_id, document_id, version_id)}/original/{safe_filename(filename)}"


def page_image_key(prefix: str, page_no: int) -> str:
    return f"{prefix}/pages/page-{page_no:04d}.png"


def figure_key(prefix: str, n: int) -> str:
    return f"{prefix}/figures/figure-{n:04d}.png"


def table_key(prefix: str, n: int) -> str:
    return f"{prefix}/tables/table-{n:04d}.json"


def normalized_key(prefix: str) -> str:
    return f"{prefix}/normalized/document.json"


def prefix_of(original: str) -> str:
    return original.split("/original/")[0]


class ObjectStorage(Protocol):
    def put(self, key: str, stream: BinaryIO, content_type: str, length: int = -1) -> None: ...

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...

    def signed_get_url(self, key: str, ttl_seconds: int) -> str: ...

    def ping(self) -> bool: ...
