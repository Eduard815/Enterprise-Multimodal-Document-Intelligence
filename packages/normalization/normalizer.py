"""Turns raw parser output into a validated NormalizedDocument.

Responsibilities (independent of which parser ran):
* text clean-up and empty-element removal,
* repeated header/footer detection across pages,
* section_path assignment from heading levels,
* caption <-> table/figure linking,
* deterministic element ids (p001-e003, tbl_001, fig_001),
* contract validation (raises MalformedOutputError -> retried once, then manual review).
"""

from __future__ import annotations

import re
from collections import Counter

from packages.core.errors import MalformedOutputError
from packages.core.text import normalize
from packages.normalization.model import DocumentElement, NormalizedDocument, table_to_markdown

_CAPTION_RE = re.compile(r"^(figure|fig\.|table|chart|exhibit)\s*\d+\s*[:.\-–—]", re.IGNORECASE)
_PAGE_NUM_RE = re.compile(r"^(page\s*)?\d+(\s*(/|of)\s*\d+)?$", re.IGNORECASE)


def normalize_document(doc: NormalizedDocument) -> NormalizedDocument:
    _clean(doc)
    _mark_headers_footers(doc)
    _assign_ids(doc)
    _link_captions(doc)
    _assign_sections(doc)
    doc.metadata["identifiers"] = document_identifiers(doc)
    validate(doc)
    return doc


def document_identifiers(doc: NormalizedDocument, max_ids: int = 3) -> list[str]:
    """Document-level codes (policy / contract / procedure ids) found on the first pages.
    Added to every chunk's context header so an exact-id question reaches all sections."""
    from packages.core.text import ID_RE

    found: list[str] = []
    for page in doc.pages[:2]:
        for el in page.elements:
            for m in ID_RE.findall(el.text or ""):
                if m not in found:
                    found.append(m)
    return found[:max_ids]


def _clean(doc: NormalizedDocument) -> None:
    for page in doc.pages:
        kept: list[DocumentElement] = []
        for el in page.elements:
            if el.text is not None:
                el.text = normalize(el.text)
            if el.type in ("paragraph", "list_item", "heading", "caption") and not el.text:
                continue
            if el.type == "paragraph" and el.text and _CAPTION_RE.match(el.text) and len(el.text) < 200:
                el.type = "caption"
            if el.bbox is not None:
                el.bbox = [round(min(1.0, max(0.0, float(v))), 4) for v in el.bbox]
            kept.append(el)
        page.elements = kept


def _mark_headers_footers(doc: NormalizedDocument) -> None:
    if len(doc.pages) < 3:
        return
    sig: Counter[str] = Counter()

    def key(text: str) -> str:
        return re.sub(r"\d+", "#", text.lower())[:80]

    for page in doc.pages:
        for el in page.elements:
            if el.bbox and el.text and (el.bbox[1] < 0.07 or el.bbox[3] > 0.93):
                sig[key(el.text)] += 1
    repeated = {k for k, n in sig.items() if n >= max(2, len(doc.pages) // 2)}
    for page in doc.pages:
        for el in page.elements:
            if not (el.bbox and el.text):
                continue
            top, bottom = el.bbox[1] < 0.07, el.bbox[3] > 0.93
            if (top or bottom) and (key(el.text) in repeated or _PAGE_NUM_RE.match(el.text.strip())):
                el.type = "header" if top else "footer"


def _assign_ids(doc: NormalizedDocument) -> None:
    t = f = 0
    for page in doc.pages:
        for i, el in enumerate(page.elements, start=1):
            if el.type == "table":
                t += 1
                el.element_id = f"tbl_{t:03d}"
                el.payload["table_id"] = el.element_id
            elif el.type == "figure":
                f += 1
                el.element_id = f"fig_{f:03d}"
                el.payload["figure_id"] = el.element_id
            else:
                el.element_id = f"p{page.page_no:03d}-e{i:03d}"


def _link_captions(doc: NormalizedDocument) -> None:
    for page in doc.pages:
        visuals = [e for e in page.elements if e.type in ("table", "figure")]
        for cap in (e for e in page.elements if e.type == "caption"):
            want = "table" if cap.text and cap.text.lower().startswith("table") else "figure"
            cands = [v for v in visuals if v.type == want] or visuals
            if not cands:
                continue
            target = min(cands, key=lambda v: _distance(v, cap))
            if not target.payload.get("caption"):
                target.payload["caption"] = cap.text
                cap.payload["caption_of"] = target.element_id
        for v in visuals:
            if v.type == "table":
                v.text = table_to_markdown(
                    v.payload.get("headers", []), v.payload.get("rows", []), v.payload.get("caption")
                )
            elif v.type == "figure":
                v.text = figure_text(v)


def figure_text(el: DocumentElement) -> str | None:
    """A figure's searchable text: caption, description (alt text, or a chart reading by the
    vision model) and native chart data (PPTX)."""
    parts = [el.payload.get(k) or "" for k in ("caption", "description", "data_text")]
    return "\n".join(p for p in parts if p) or el.text


def _distance(a: DocumentElement, b: DocumentElement) -> float:
    if not a.bbox or not b.bbox:
        return 0.0
    return min(abs(a.bbox[1] - b.bbox[3]), abs(b.bbox[1] - a.bbox[3]))


def _assign_sections(doc: NormalizedDocument) -> None:
    stack: list[tuple[int, str]] = []
    for page in doc.pages:
        for el in page.elements:
            if el.type in ("header", "footer"):
                el.section_path = []
                continue
            if el.type == "heading" and el.text:
                level = max(1, int(el.payload.get("level", 1)))
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, el.text.strip()[:120]))
            if not el.section_path:
                el.section_path = [s for _, s in stack]


def validate(doc: NormalizedDocument) -> None:
    seen: set[str] = set()
    expected = 1
    for page in doc.pages:
        if page.page_no != expected:
            raise MalformedOutputError(f"page numbers not sequential at {page.page_no}", stage="NORMALIZING")
        expected += 1
        if page.width <= 0 or page.height <= 0:
            raise MalformedOutputError(f"page {page.page_no} has invalid geometry", stage="NORMALIZING")
        for el in page.elements:
            if el.element_id in seen:
                raise MalformedOutputError(f"duplicate element id {el.element_id}", stage="NORMALIZING")
            seen.add(el.element_id)
            if el.bbox is not None:
                if len(el.bbox) != 4 or el.bbox[0] > el.bbox[2] or el.bbox[1] > el.bbox[3]:
                    raise MalformedOutputError(f"bad bbox on {el.element_id}", stage="NORMALIZING")
            if el.type == "table" and not el.payload.get("rows"):
                raise MalformedOutputError(f"table {el.element_id} without rows", stage="NORMALIZING")
