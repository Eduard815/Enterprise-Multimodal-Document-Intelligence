"""OCR provider contract.

Providers work on a rendered page image (PNG bytes) so routing can be decided per page
(HYBRID_PARSE) and OCR cost is only paid for pages without a usable text layer.
Adapters must translate provider failures into the error taxonomy (TransientError /
ProviderTimeout / PermanentError) so the worker can apply the retry policy.
"""

from __future__ import annotations

from typing import Protocol

from packages.parsing.base import OcrLine


class OCRProvider(Protocol):
    name: str

    def analyze_image(self, png: bytes) -> list[OcrLine]: ...


class NoOCR:
    name = "none"

    def analyze_image(self, png: bytes) -> list[OcrLine]:
        from packages.core.errors import PermanentError

        raise PermanentError("document needs OCR but OCR_PROVIDER=none", stage="PARSING")
