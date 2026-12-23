"""S3-compatible storage (MinIO locally, any S3 endpoint in the cloud)."""

from __future__ import annotations

import io
from datetime import timedelta
from typing import BinaryIO
from urllib.parse import urlparse

from packages.core.errors import TransientError


class S3ObjectStorage:
    def __init__(
        self,
        endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
        secure: bool = False,
        public_endpoint: str = "",
        region: str = "us-east-1",
    ):
        from minio import Minio

        def client(url: str):
            p = urlparse(url if "://" in url else f"http://{url}")
            return Minio(
                p.netloc,
                access_key=access_key,
                secret_key=secret_key,
                secure=secure or p.scheme == "https",
                region=region,
            )

        self.client = client(endpoint)
        # presigned URLs must carry the host the *browser* can reach (localhost:9000 / CDN), not the
        # in-cluster service name; signing is offline so this client never connects anywhere
        self.presign_client = client(public_endpoint) if public_endpoint else self.client
        self.bucket = bucket

    def ensure_bucket(self) -> None:
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def put(self, key: str, stream: BinaryIO, content_type: str, length: int = -1) -> None:
        try:
            self.client.put_object(
                self.bucket, key, stream, length=length, content_type=content_type, part_size=10 * 1024 * 1024
            )
        except Exception as exc:  # network / 5xx -> retryable
            raise TransientError(f"object storage put failed: {exc}") from exc

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.put(key, io.BytesIO(data), content_type, len(data))

    def get_bytes(self, key: str) -> bytes:
        resp = self.client.get_object(self.bucket, key)
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    def exists(self, key: str) -> bool:
        try:
            self.client.stat_object(self.bucket, key)
            return True
        except Exception:
            return False

    def delete(self, key: str) -> None:
        self.client.remove_object(self.bucket, key)

    def signed_get_url(self, key: str, ttl_seconds: int) -> str:
        return self.presign_client.presigned_get_object(
            self.bucket, key, expires=timedelta(seconds=ttl_seconds)
        )

    def ping(self) -> bool:
        return self.client.bucket_exists(self.bucket)
