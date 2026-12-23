"""DOCX and PPTX parsers (FORMAT_PARSER route)."""

from __future__ import annotations

import io
import re
import uuid

from packages.core.errors import InvalidDocumentError
from packages.normalization.model import DocumentElement, ElementType, NormalizedDocument, NormalizedPage
from packages.parsing.base import Artifact, ParseOutput, Route

EMU_PER_PT = 12700
_BLIP_RE = re.compile(r'r:embed="([^"]+)"')


# --------------------------------------------------------------------------- DOCX
def parse_docx(data: bytes, *, document_id: uuid.UUID, version_id: uuid.UUID, title: str) -> ParseOutput:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise InvalidDocumentError(f"cannot open DOCX: {exc}") from exc
    sec = d.sections[0] if d.sections else None
    W = (sec.page_width or 7772400) / EMU_PER_PT if sec else 612.0
    H = (sec.page_height or 10058400) / EMU_PER_PT if sec else 792.0
    pages: list[NormalizedPage] = [NormalizedPage(page_no=1, width=W, height=H)]
    artifacts: dict[str, Artifact] = {}
    doc_title = (d.core_properties.title or "").strip() or title
    order = 0

    def add(el: DocumentElement) -> None:
        nonlocal order
        order += 1
        el.payload["order"] = order
        pages[-1].elements.append(el)

    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            xml = child.xml
            if 'w:type="page"' in xml and pages[-1].elements:
                pages.append(NormalizedPage(page_no=len(pages) + 1, width=W, height=H))
            for rid in _BLIP_RE.findall(xml):
                part = d.part.related_parts.get(rid)
                if part is not None and getattr(part, "blob", None):
                    ref = f"fig-{len(artifacts)}"
                    artifacts[ref] = Artifact(kind="figure", data=_to_png(part.blob))
                    add(DocumentElement(element_id="f", type="figure", payload={"crop_ref": ref}))
            text = p.text.strip()
            if not text:
                continue
            style = (p.style.name if p.style is not None else "") or ""
            m = re.match(r"Heading (\d)", style)
            if style == "Title":
                add(DocumentElement(element_id="h", type="heading", text=text, payload={"level": 1}))
            elif m:
                add(
                    DocumentElement(
                        element_id="h", type="heading", text=text, payload={"level": int(m.group(1))}
                    )
                )
            elif "List" in style or re.match(r"^([•\-\*]|\d+[.)])\s", text):
                add(DocumentElement(element_id="l", type="list_item", text=text))
            elif style.lower().startswith("caption"):
                add(DocumentElement(element_id="c", type="caption", text=text))
            else:
                add(DocumentElement(element_id="p", type="paragraph", text=text))
        elif tag == "tbl":
            t = Table(child, d)
            rows = [[c.text.strip() for c in r.cells] for r in t.rows]
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2:
                add(
                    DocumentElement(
                        element_id="t", type="table", payload={"headers": rows[0], "rows": rows[1:]}
                    )
                )
    ndoc = NormalizedDocument(
        document_id=document_id,
        version_id=version_id,
        title=doc_title,
        pages=pages,
        metadata={"route": Route.FORMAT_PARSER.value, "format": "docx", "page_count": len(pages)},
    )
    return ParseOutput(doc=ndoc, route=Route.FORMAT_PARSER, artifacts=artifacts, stats={"pages": len(pages)})


# --------------------------------------------------------------------------- PPTX
def parse_pptx(data: bytes, *, document_id: uuid.UUID, version_id: uuid.UUID, title: str) -> ParseOutput:
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise InvalidDocumentError(f"cannot open PPTX: {exc}") from exc
    sw, sh = float(prs.slide_width or 9144000), float(prs.slide_height or 6858000)
    pages: list[NormalizedPage] = []
    artifacts: dict[str, Artifact] = {}
    for sno, slide in enumerate(prs.slides, start=1):
        page = NormalizedPage(page_no=sno, width=sw / EMU_PER_PT, height=sh / EMU_PER_PT)
        title_shape = slide.shapes.title
        shapes = sorted(_flatten(slide.shapes), key=lambda s: ((s.top or 0), (s.left or 0)))
        for shape in shapes:
            bbox = _shape_bbox(shape, sw, sh)
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                if shape.text_frame.text.strip():
                    page.elements.append(
                        DocumentElement(
                            element_id="h",
                            type="heading",
                            text=shape.text_frame.text.strip(),
                            bbox=bbox,
                            payload={"level": 1},
                        )
                    )
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                if len(rows) >= 2:
                    page.elements.append(
                        DocumentElement(
                            element_id="t",
                            type="table",
                            bbox=bbox,
                            payload={"headers": rows[0], "rows": rows[1:]},
                        )
                    )
                continue
            if getattr(shape, "has_chart", False) and shape.has_chart:
                page.elements.append(_chart_element(shape, bbox))
                continue
            if shape.shape_type == 13 and hasattr(shape, "image"):  # MSO_SHAPE_TYPE.PICTURE
                ref = f"fig-{sno}-{len(artifacts)}"
                artifacts[ref] = Artifact(kind="figure", data=_to_png(shape.image.blob))
                page.elements.append(
                    DocumentElement(element_id="f", type="figure", bbox=bbox, payload={"crop_ref": ref})
                )
                continue
            if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = "".join(r.text for r in para.runs).strip()
                    if not text:
                        continue
                    etype: ElementType = (
                        "list_item" if para.level > 0 or len(shape.text_frame.paragraphs) > 1 else "paragraph"
                    )
                    page.elements.append(DocumentElement(element_id="p", type=etype, text=text, bbox=bbox))
        pages.append(page)
    if not pages:
        raise InvalidDocumentError("presentation has no slides")
    doc_title = (prs.core_properties.title or "").strip() or title
    ndoc = NormalizedDocument(
        document_id=document_id,
        version_id=version_id,
        title=doc_title,
        pages=pages,
        metadata={"route": Route.FORMAT_PARSER.value, "format": "pptx", "page_count": len(pages)},
    )
    return ParseOutput(doc=ndoc, route=Route.FORMAT_PARSER, artifacts=artifacts, stats={"pages": len(pages)})


def _flatten(shapes):
    for s in shapes:
        if s.shape_type == 6:  # GROUP
            yield from _flatten(s.shapes)
        else:
            yield s


def _shape_bbox(shape, sw: float, sh: float) -> list[float] | None:
    if shape.left is None or shape.top is None:
        return None
    x0, y0 = shape.left / sw, shape.top / sh
    return [x0, y0, min(1.0, x0 + (shape.width or 0) / sw), min(1.0, y0 + (shape.height or 0) / sh)]


def _chart_element(shape, bbox) -> DocumentElement:
    chart = shape.chart
    title = chart.chart_title.text_frame.text.strip() if chart.has_title else ""
    data: dict[str, dict[str, float]] = {}
    plot = chart.plots[0]
    cats = [str(c) for c in plot.categories]
    for series in plot.series:
        data[series.name] = {
            cats[i]: float(v) for i, v in enumerate(series.values) if v is not None and i < len(cats)
        }
    data_text = "Chart data: " + "; ".join(
        f"{name}: " + ", ".join(f"{k}={v:g}" for k, v in vals.items()) for name, vals in data.items()
    )
    return DocumentElement(
        element_id="f",
        type="figure",
        bbox=bbox,
        payload={
            "chart": True,
            "chart_title": title,
            "data": data,
            "data_text": data_text,
            "caption": title or None,
        },
    )


def _to_png(blob: bytes) -> bytes:
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(blob))
        out = io.BytesIO()
        img.convert("RGB").save(out, format="PNG")
        return out.getvalue()
    except Exception:
        return blob
