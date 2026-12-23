"""Opaque, short-lived signed tokens for local-storage downloads.

The token carries the key and expiry, HMAC-signed with the server secret, so the
client never sees or chooses a storage key (S3/MinIO use native presigned URLs).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time


class SignatureError(Exception):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(secret: str, payload: dict, ttl_seconds: int) -> str:
    body = dict(payload, exp=int(time.time()) + ttl_seconds)
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    return f"{_b64(raw)}.{_b64(sig)}"


def verify(secret: str, token: str) -> dict:
    try:
        raw_b64, sig_b64 = token.split(".", 1)
        raw = _unb64(raw_b64)
        sig = _unb64(sig_b64)
    except Exception as exc:
        raise SignatureError("malformed token") from exc
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise SignatureError("bad signature")
    body = json.loads(raw)
    if int(body.get("exp", 0)) < int(time.time()):
        raise SignatureError("expired")
    return body
