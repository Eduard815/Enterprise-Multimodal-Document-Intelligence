from __future__ import annotations

import threading
from collections.abc import Callable

from packages.core.errors import PermanentError, ProviderTimeout
from packages.parsing.base import OcrLine


class RapidOCRProvider:
    """Local OCR (ONNX PP-OCR models shipped in the wheel; no system binaries)."""

    name = "rapidocr"
    _lock = threading.Lock()
    _engine = None

    def _get(self):
        with self._lock:
            if RapidOCRProvider._engine is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                except ImportError as exc:  # pragma: no cover - depends on extras
                    raise PermanentError("rapidocr not installed (uv sync --extra ocr)") from exc
                RapidOCRProvider._engine = RapidOCR()
            return RapidOCRProvider._engine

    def analyze_image(self, png: bytes, min_width: int = 1600) -> list[OcrLine]:
        """Low-resolution inputs (phone photos, 100 dpi scans) are upscaled first: the
        detector misses small text lines otherwise. Boxes are mapped back to input pixels."""
        import io

        import numpy as np
        from PIL import Image

        engine = self._get()
        img = Image.open(io.BytesIO(png)).convert("RGB")
        scale = 1.0
        if img.width < min_width:
            scale = min(3.0, min_width / img.width)
            img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
        result, _ = engine(np.asarray(img))
        lines: list[OcrLine] = []
        for box, text, score in result or []:
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            lines.append(
                OcrLine(text=str(text), bbox=[min(xs), min(ys), max(xs), max(ys)], confidence=float(score))
            )
        return lines


class FakeOCRProvider:
    """Deterministic provider for tests: returns canned lines (pixel boxes)."""

    name = "fake"

    def __init__(
        self, lines: list[OcrLine] | None = None, fn: Callable[[bytes], list[OcrLine]] | None = None
    ):
        self.lines = lines or []
        self.fn = fn
        self.calls = 0

    def analyze_image(self, png: bytes) -> list[OcrLine]:
        self.calls += 1
        return self.fn(png) if self.fn else list(self.lines)


class FlakyOCRProvider:
    """Failure injection: times out `failures` times, then delegates."""

    name = "flaky"

    def __init__(self, inner, failures: int):
        self.inner = inner
        self.failures = failures
        self.calls = 0

    def analyze_image(self, png: bytes) -> list[OcrLine]:
        self.calls += 1
        if self.calls <= self.failures:
            raise ProviderTimeout(f"OCR provider timed out (injected #{self.calls})", stage="PARSING")
        return self.inner.analyze_image(png)
