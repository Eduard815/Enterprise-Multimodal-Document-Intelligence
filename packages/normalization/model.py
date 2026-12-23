"""Normalized Document Model.

Every parser (native PDF, DOCX, PPTX, OCR/layout) must emit this contract. Chunkers
and indexers only ever read this model, so a chunker change never requires re-running
OCR: chunks are regenerated from the persisted `normalized/document.json`.

Geometry: `bbox` is normalized to the page, [x0, y0, x1, y1] in 0..1, origin top-left.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

ElementType = Literal["heading", "paragraph", "list_item", "table", "figure", "caption", "header", "footer"]


class DocumentElement(BaseModel):
    element_id: str
    type: ElementType
    text: str | None = None
    bbox: list[float] | None = None
    section_path: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)

    @property
    def level(self) -> int:
        return int(self.payload.get("level", 1))


class NormalizedPage(BaseModel):
    page_no: int
    width: float
    height: float
    elements: list[DocumentElement] = Field(default_factory=list)
    image_key: str | None = None
    ocr_used: bool = False


class NormalizedDocument(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    title: str
    language: str | None = None
    pages: list[NormalizedPage] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def iter_elements(self):
        for page in self.pages:
            for el in page.elements:
                yield page, el

    @property
    def text_chars(self) -> int:
        return sum(len(el.text or "") for _, el in self.iter_elements())


class TableCell(BaseModel):
    row: int
    col: int
    header: str
    row_label: str
    value: str


def table_to_markdown(headers: list[str], rows: list[list[str]], caption: str | None = None) -> str:
    """Deterministic text representation of a table for retrieval."""
    lines: list[str] = []
    if caption:
        lines.append(caption)
    if headers:
        lines.append("| " + " | ".join(h.strip() for h in headers) + " |")
        lines.append("|" + "---|" * len(headers))
    for r in rows:
        lines.append("| " + " | ".join(str(c).strip() for c in r) + " |")
    # Row-wise "header: value" sentences make individual cells retrievable lexically.
    if headers and rows:
        for r in rows:
            label = str(r[0]).strip()
            pairs = [f"{headers[i].strip()} {str(r[i]).strip()}" for i in range(1, min(len(headers), len(r)))]
            if label and pairs:
                lines.append(f"{label}: " + "; ".join(pairs) + ".")
    return "\n".join(lines)
