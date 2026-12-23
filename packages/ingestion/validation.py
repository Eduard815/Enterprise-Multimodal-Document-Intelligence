"""Upload validation: MIME type, extension, size, magic bytes, plus a
streaming SHA-256 so large files are never fully loaded in RAM."""

from __future__ import annotations

import contextlib
import hashlib
import os
import tempfile
import zipfile
from dataclasses import dataclass
from typing import BinaryIO

from packages.core.errors import InvalidDocumentError
from packages.parsing.router import DOCX, JPEG, PDF, PNG, PPTX, TIFF

EXTENSIONS = {
    ".pdf": PDF,
    ".docx": DOCX,
    ".pptx": PPTX,
    ".png": PNG,
    ".jpg": JPEG,
    ".jpeg": JPEG,
    ".tif": TIFF,
    ".tiff": TIFF,
}


@dataclass
class SpooledUpload:
    path: str
    sha256: str
    size: int
    mime: str
    filename: str

    def open(self) -> BinaryIO:
        return open(self.path, "rb")

    def cleanup(self) -> None:
        with contextlib.suppress(OSError):
            os.unlink(self.path)


def spool_and_hash(stream: BinaryIO, max_bytes: int, chunk_size: int = 1024 * 1024) -> tuple[str, str, int]:
    """Copy to a temp file while hashing; abort as soon as the size limit is exceeded."""
    h = hashlib.sha256()
    size = 0
    fd, path = tempfile.mkstemp(prefix="edi-upload-")
    try:
        with os.fdopen(fd, "wb") as out:
            while True:
                buf = stream.read(chunk_size)
                if not buf:
                    break
                size += len(buf)
                if size > max_bytes:
                    raise InvalidDocumentError(f"file exceeds the maximum size of {max_bytes} bytes")
                h.update(buf)
                out.write(buf)
    except Exception:
        os.unlink(path)
        raise
    if size == 0:
        os.unlink(path)
        raise InvalidDocumentError("empty file")
    return path, h.hexdigest(), size


def sniff_mime(path: str) -> str | None:
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF-"):
        return PDF
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return TIFF
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            return None
        if "[Content_Types].xml" in names:
            if any(n.startswith("word/") for n in names):
                return DOCX
            if any(n.startswith("ppt/") for n in names):
                return PPTX
    return None


def validate_upload(
    stream: BinaryIO, filename: str, declared_mime: str | None, max_bytes: int
) -> SpooledUpload:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in EXTENSIONS:
        raise InvalidDocumentError(f"unsupported file extension '{ext}'")
    path, sha, size = spool_and_hash(stream, max_bytes)
    sniffed = sniff_mime(path)
    expected = EXTENSIONS[ext]
    if sniffed is None or sniffed != expected:
        os.unlink(path)
        raise InvalidDocumentError(f"file content does not match its extension {ext} (magic bytes check)")
    if declared_mime and declared_mime not in ("application/octet-stream", expected):
        os.unlink(path)
        raise InvalidDocumentError(f"declared content type {declared_mime} does not match the file")
    return SpooledUpload(path=path, sha256=sha, size=size, mime=expected, filename=filename)
