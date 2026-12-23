"""PDF parsing with PyMuPDF: native text layer + per-page OCR fallback (HYBRID)."""

from __future__ import annotations

import re
import uuid
from collections import Counter

import pymupdf

from packages.core.errors import InvalidDocumentError
from packages.normalization.model import DocumentElement, ElementType, NormalizedDocument, NormalizedPage
from packages.ocr.base import OCRProvider
from packages.ocr.layout import lines_to_elements
from packages.parsing.base import Artifact, ParseOutput, Route

_BULLET = re.compile(r"^([•●\-\*–▪]|\d+[.)])\s+")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
OCR_DPI = 200
CROP_DPI = 144


def open_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise InvalidDocumentError(f"cannot open PDF: {exc}") from exc
    if doc.needs_pass:
        raise InvalidDocumentError("encrypted PDF is not supported")
    if doc.page_count == 0:
        raise InvalidDocumentError("PDF has no pages")
    return doc


# a page with almost no text layer but this many vector paths has its text drawn as outlines
# (common in designed annual reports): only OCR can read it
OUTLINED_TEXT_PATHS = 300


def page_needs_ocr(page: pymupdf.Page, min_chars: int) -> bool:
    chars = len(page.get_text("text").strip())
    if chars >= min_chars:
        return False
    area = page.rect.width * page.rect.height or 1.0
    img_area = sum(pymupdf.Rect(i["bbox"]).get_area() for i in page.get_image_info() if i.get("bbox"))
    return img_area / area > 0.3 or chars < 10 or len(page.get_drawings()) >= OUTLINED_TEXT_PATHS


def inspect_pdf(data: bytes, min_chars: int) -> tuple[Route, list[bool]]:
    doc = open_pdf(data)
    flags = [page_needs_ocr(p, min_chars) for p in doc]
    doc.close()
    if all(flags):
        return Route.OCR_LAYOUT, flags
    if any(flags):
        return Route.HYBRID_PARSE, flags
    return Route.LOCAL_PARSE, flags


def chart_regions(page: pymupdf.Page, avoid: list[pymupdf.Rect]) -> list[pymupdf.Rect]:
    """Charts drawn as vector graphics: clusters of drawings (2-90% of the page) holding fills in
    at least two colors (pie slices, bar series) or many curves (pie arcs, text converted to
    outlines), outside detected tables and raster figures. Table rules and single-color row
    shading do not qualify, so 10-K tables are not mistaken for charts."""
    area = page.rect.get_area()
    try:
        drawings = page.get_drawings()
        if not drawings:
            return []
        clusters = [
            r for r in page.cluster_drawings(drawings=drawings) if 0.02 * area <= r.get_area() <= 0.9 * area
        ]
    except Exception:
        return []
    out = []
    for rect in clusters:
        if any((rect & a).get_area() > 0.5 * rect.get_area() for a in avoid):
            continue
        inside = [d for d in drawings if rect.contains(_center(pymupdf.Rect(d["rect"])))]
        colors = {tuple(round(x, 2) for x in d["fill"]) for d in inside if _colored(d.get("fill"))}
        curves = sum(1 for d in inside for item in d["items"] if item[0] == "c")
        if len(colors) >= 2 or curves >= 8:
            out.append(rect)
    return out


def _center(r: pymupdf.Rect) -> pymupdf.Point:
    return pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)


def _colored(fill) -> bool:
    """A saturated fill: not white, black or gray."""
    return bool(fill) and len(fill) >= 3 and (max(fill) - min(fill)) >= 0.15


def render_page_png(data: bytes, page_no: int, dpi: int = 110) -> tuple[bytes, int, int]:
    doc = open_pdf(data)
    pix = doc[page_no - 1].get_pixmap(dpi=dpi)
    out = pix.tobytes("png"), pix.width, pix.height
    doc.close()
    return out


def parse_pdf(
    data: bytes,
    *,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    title: str,
    ocr: OCRProvider,
    min_chars: int = 80,
) -> ParseOutput:
    route, ocr_flags = inspect_pdf(data, min_chars)
    doc = open_pdf(data)
    body_size = _body_font_size(doc)
    heading_sizes = _heading_sizes(doc, body_size)
    artifacts: dict[str, Artifact] = {}
    pages: list[NormalizedPage] = []
    ocr_pages = 0
    for pno, page in enumerate(doc, start=1):
        W, H = page.rect.width, page.rect.height
        if ocr_flags[pno - 1]:
            pix = page.get_pixmap(dpi=OCR_DPI)
            png = pix.tobytes("png")
            lines = ocr.analyze_image(png)
            ocr_elements = lines_to_elements(lines, pix.width, pix.height)
            ref = f"page-{pno}"
            artifacts[ref] = Artifact(kind="page", data=png)
            pages.append(
                NormalizedPage(
                    page_no=pno,
                    width=W,
                    height=H,
                    elements=ocr_elements,
                    ocr_used=True,
                    image_key=f"ref:{ref}",
                )
            )
            ocr_pages += 1
            continue
        elements: list[DocumentElement] = []
        occupied: list[pymupdf.Rect] = []
        # Tables (ruled) -------------------------------------------------------
        try:
            tables = page.find_tables().tables
        except Exception:
            tables = []
        page_words = page.get_text("words") if tables else []
        for t in tables:
            rows = _table_rows(page, t, page_words)
            rows = [r for r in rows if any(r)]
            if len(rows) < 2:
                continue
            rect = pymupdf.Rect(t.bbox)
            occupied.append(rect)
            elements.append(
                DocumentElement(
                    element_id="t",
                    type="table",
                    bbox=_norm(rect, W, H),
                    payload={"headers": rows[0], "rows": rows[1:], "page": pno},
                )
            )
        # Figures (raster images) ------------------------------------------------
        for info in page.get_image_info(xrefs=True):
            rect = pymupdf.Rect(info["bbox"]) & page.rect
            if rect.is_empty or rect.get_area() < 0.02 * W * H:
                continue
            occupied.append(rect)
            ref = f"fig-{pno}-{len(artifacts)}"
            artifacts[ref] = Artifact(
                kind="figure", data=page.get_pixmap(dpi=CROP_DPI, clip=rect).tobytes("png")
            )
            elements.append(
                DocumentElement(
                    element_id="f",
                    type="figure",
                    bbox=_norm(rect, W, H),
                    payload={"crop_ref": ref, "page": pno, "source": "raster"},
                )
            )
        # Figures (charts drawn as vector graphics) -------------------------------------
        # Their text, if any, stays in the text blocks below: a region is only a guess, and a
        # figure reader drops it again when the image holds no chart.
        for rect in chart_regions(page, occupied):
            ref = f"fig-{pno}-{len(artifacts)}"
            artifacts[ref] = Artifact(
                kind="figure",
                data=page.get_pixmap(
                    dpi=CROP_DPI,
                    clip=pymupdf.Rect(rect.x0 - 4, rect.y0 - 4, rect.x1 + 4, rect.y1 + 4) & page.rect,
                ).tobytes("png"),
            )
            elements.append(
                DocumentElement(
                    element_id="f",
                    type="figure",
                    bbox=_norm(rect, W, H),
                    payload={"crop_ref": ref, "page": pno, "source": "vector"},
                )
            )
        # Text blocks ---------------------------------------------------------------
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            rect = pymupdf.Rect(block["bbox"])
            if any(_inside(rect, occ) for occ in occupied):
                continue
            text, size, bold = _block_text(block)
            if not text.strip():
                continue
            etype, payload = _classify(text, size, bold, body_size, heading_sizes)
            elements.append(
                DocumentElement(
                    element_id="b", type=etype, text=text, bbox=_norm(rect, W, H), payload=payload
                )
            )
        elements.sort(key=lambda e: (round((e.bbox or [0, 0])[1], 3), (e.bbox or [0])[0]))
        pages.append(NormalizedPage(page_no=pno, width=W, height=H, elements=elements))
    meta_title = (doc.metadata or {}).get("title") or title
    doc.close()
    ndoc = NormalizedDocument(
        document_id=document_id,
        version_id=version_id,
        title=meta_title or title,
        pages=pages,
        metadata={"route": route.value, "ocr_pages": ocr_pages, "page_count": len(pages)},
    )
    return ParseOutput(
        doc=ndoc, route=route, artifacts=artifacts, stats={"ocr_pages": ocr_pages, "pages": len(pages)}
    )


def _table_rows(page: pymupdf.Page, table, words: list | None = None) -> list[list[str]]:
    """Cell text from the page's word list, read once per page: `get_textbox` per cell re-scans
    every character of the page, which took minutes on a 10-K with thousands of cells. Keeps the
    inter-word spaces that `Table.extract()` sometimes drops; falls back to extract()."""
    try:
        words = page.get_text("words") if words is None else words
        tx0, ty0, tx1, ty1 = table.bbox
        centers = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, w[4]) for w in words]
        inside = [c for c in centers if tx0 <= c[0] <= tx1 and ty0 <= c[1] <= ty1]
        rows = []
        for row in table.rows:
            rows.append(
                [
                    " ".join(t for x, y, t in inside if cell[0] <= x < cell[2] and cell[1] <= y < cell[3])
                    if cell
                    else ""
                    for cell in row.cells
                ]
            )
        if rows and any(any(c for c in r) for r in rows):
            return rows
    except Exception:
        pass
    return [[(c or "").replace("\n", " ").strip() for c in r] for r in table.extract()]


def _norm(r: pymupdf.Rect, W: float, H: float) -> list[float]:
    return [r.x0 / W, r.y0 / H, r.x1 / W, r.y1 / H]


def _inside(r: pymupdf.Rect, container: pymupdf.Rect) -> bool:
    inter = r & container
    return not inter.is_empty and inter.get_area() >= 0.6 * max(r.get_area(), 1e-6)


def _block_text(block: dict) -> tuple[str, float, bool]:
    lines, max_size, bold_chars, chars = [], 0.0, 0, 0
    for line in block.get("lines", []):
        spans = line.get("spans", [])
        t = "".join(s.get("text", "") for s in spans)
        if t.strip():
            lines.append(t.strip())
        for s in spans:
            n = len(s.get("text", "").strip())
            chars += n
            max_size = max(max_size, float(s.get("size", 0)))
            if int(s.get("flags", 0)) & 16 or "bold" in s.get("font", "").lower():
                bold_chars += n
    text = " ".join(lines)
    text = re.sub(r"(\w)- (\w)", r"\1\2", text)  # de-hyphenate line wraps
    return text, max_size, chars > 0 and bold_chars / chars > 0.6


def _body_font_size(doc: pymupdf.Document) -> float:
    sizes: Counter[float] = Counter()
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for s in line.get("spans", []):
                    sizes[round(float(s.get("size", 0)), 1)] += len(s.get("text", ""))
    return sizes.most_common(1)[0][0] if sizes else 11.0


def _heading_sizes(doc: pymupdf.Document, body: float) -> list[float]:
    found: set[float] = set()
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            text, size, _ = _block_text(block)
            if size >= body * 1.15 and len(text) < 120:
                found.add(round(size, 1))
    return sorted(found, reverse=True)


def _classify(
    text: str, size: float, bold: bool, body: float, heading_sizes: list[float]
) -> tuple[ElementType, dict]:
    short = len(text) < 120 and not text.rstrip().endswith((".", ";", ","))
    numbered = _NUMBERED.match(text)
    if short and size >= body * 1.15:
        lvl = heading_sizes.index(round(size, 1)) + 1 if round(size, 1) in heading_sizes else 2
        if numbered:
            lvl = numbered.group(1).count(".") + 1
        return "heading", {"level": min(lvl, 4), "font_size": round(size, 1)}
    if short and bold and len(text) < 80:
        lvl = numbered.group(1).count(".") + 1 if numbered else len(heading_sizes) + 1
        return "heading", {"level": min(lvl, 4), "font_size": round(size, 1)}
    if _BULLET.match(text):
        return "list_item", {}
    return "paragraph", {}
