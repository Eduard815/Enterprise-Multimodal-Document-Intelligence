from __future__ import annotations

import shutil
from pathlib import Path
from typing import BinaryIO

from packages.storage import signing


class LocalObjectStorage:
    """Filesystem-backed storage for tests and the offline demo."""

    def __init__(self, root: Path, secret: str, public_base_url: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.secret = secret
        self.public_base_url = public_base_url.rstrip("/")

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("key escapes storage root")
        return p

    def put(self, key: str, stream: BinaryIO, content_type: str, length: int = -1) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        with tmp.open("wb") as f:
            shutil.copyfileobj(stream, f, length=1024 * 1024)
        tmp.replace(p)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()

    def signed_get_url(self, key: str, ttl_seconds: int) -> str:
        """Relative (/v1/files/...) unless PUBLIC_BASE_URL is set: the UI is served by the API itself."""
        token = signing.sign(self.secret, {"k": key}, ttl_seconds)
        return f"{self.public_base_url}/v1/files/{token}"

    def resolve_token(self, token: str) -> str:
        return signing.verify(self.secret, token)["k"]

    def ping(self) -> bool:
        return self.root.exists()
