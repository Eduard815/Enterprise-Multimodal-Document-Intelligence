"""Chunking contract. Four strategies share one interface so they
can be benchmarked on the same golden dataset; none becomes default without a benchmark."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, Field

from packages.core.ids import chunk_key, content_hash, sha256_hex
from packages.core.text import count_tokens
from packages.normalization.model import DocumentElement, NormalizedDocument


class Chunk(BaseModel):
    id: str
    version_id: uuid.UUID
    parent_id: str | None = None
    kind: str = "chunk"  # chunk | child | parent
    ord: int = 0
    text: str
    element_ids: list[str] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    locator: dict = Field(default_factory=dict)
    token_count: int = 0
    content_hash: str = ""

    @property
    def indexable(self) -> bool:
        return self.kind != "parent"

    def index_text(self, title: str) -> str:
        """Text sent to embeddings / BM25. Structure-aware chunkers add a context header."""
        header = self.locator.get("context_header")
        return f"{header}\n{self.text}" if header else self.text


class Chunker(Protocol):
    name: str
    version: str

    def chunk(self, doc: NormalizedDocument) -> list[Chunk]: ...


BODY_TYPES = {"heading", "paragraph", "list_item", "table", "figure", "caption"}


@dataclass
class Piece:
    """An element (or part of one) with its geometry, used while packing chunks."""

    el: DocumentElement
    page_no: int
    text: str
    char_start: int = 0
    char_end: int = 0
    extra: dict = field(default_factory=dict)


def body_pieces(doc: NormalizedDocument) -> list[Piece]:
    out = []
    for page in doc.pages:
        for el in page.elements:
            if el.type in BODY_TYPES and (el.text or "").strip():
                out.append(
                    Piece(el=el, page_no=page.page_no, text=el.text or "", char_end=len(el.text or ""))
                )
    return out


def make_chunk(
    doc: NormalizedDocument,
    pieces: list[Piece],
    *,
    chunker: str,
    version: str,
    ord_: int,
    text: str | None = None,
    kind: str = "chunk",
    parent_id: str | None = None,
    context_header: bool = False,
) -> Chunk:
    text = text if text is not None else "\n".join(p.text for p in pieces)
    first = pieces[0]
    section = first.el.section_path
    boxes = [p.el.bbox for p in pieces if p.page_no == first.page_no and p.el.bbox]
    bbox = None
    if boxes:
        bbox = [
            round(min(b[0] for b in boxes), 4),
            round(min(b[1] for b in boxes), 4),
            round(max(b[2] for b in boxes), 4),
            round(max(b[3] for b in boxes), 4),
        ]
    types = [p.el.type for p in pieces if p.el.type not in ("heading", "caption")] or [first.el.type]
    etype = (
        "table" if "table" in types else "figure" if "figure" in types else max(set(types), key=types.count)
    )
    element_ids = list(dict.fromkeys(p.el.element_id for p in pieces))
    locator: dict = {
        "page": first.page_no,
        "pages": sorted({p.page_no for p in pieces}),
        "section_path": section,
        "element_type": etype,
        "element_ids": element_ids,
        "bbox": bbox,
        "char_start": first.char_start if len(pieces) == 1 else None,
        "char_end": first.char_end if len(pieces) == 1 else None,
    }
    for p in pieces:
        if p.el.type == "table":
            locator["table_id"] = p.el.element_id
            locator["bbox"] = p.el.bbox or bbox
        if p.el.type == "figure":
            locator["figure_id"] = p.el.element_id
            locator["bbox"] = p.el.bbox or bbox
            if p.el.payload.get("image_key"):
                locator["image_key"] = p.el.payload["image_key"]
            if p.el.payload.get("read_by"):  # the figure's text is a vision model's chart reading
                locator["read_by"] = p.el.payload["read_by"]
        locator.update(p.extra)
    if context_header:
        ids = doc.metadata.get("identifiers") or []
        title = f"{doc.title} [{', '.join(ids)}]" if ids else doc.title
        locator["context_header"] = " > ".join([title, *section]) if section else title
    chash = content_hash(text)
    cid = sha256_hex(f"{chunk_key(doc.version_id, chash, f'{chunker}:{version}')}:{ord_}:{kind}")[:32]
    return Chunk(
        id=cid,
        version_id=doc.version_id,
        parent_id=parent_id,
        kind=kind,
        ord=ord_,
        text=text,
        element_ids=element_ids,
        section_path=section,
        locator=locator,
        token_count=count_tokens(text),
        content_hash=chash,
    )
