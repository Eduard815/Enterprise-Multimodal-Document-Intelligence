from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from packages.normalization.model import NormalizedDocument


class Route(StrEnum):
    LOCAL_PARSE = "LOCAL_PARSE"  # native PDF with reliable text layer
    FORMAT_PARSER = "FORMAT_PARSER"  # DOCX / PPTX
    OCR_LAYOUT = "OCR_LAYOUT"  # scanned PDF / image
    HYBRID_PARSE = "HYBRID_PARSE"  # mixed: native pages + OCR pages


@dataclass
class Artifact:
    """Binary produced while parsing (figure crop, page render) - stored by the pipeline."""

    kind: str  # figure | page
    data: bytes
    content_type: str = "image/png"


@dataclass
class ParseOutput:
    doc: NormalizedDocument
    route: Route
    artifacts: dict[str, Artifact] = field(default_factory=dict)  # ref -> artifact
    stats: dict = field(default_factory=dict)


@dataclass
class OcrLine:
    text: str
    bbox: list[float]  # pixels x0, y0, x1, y1
    confidence: float = 1.0
