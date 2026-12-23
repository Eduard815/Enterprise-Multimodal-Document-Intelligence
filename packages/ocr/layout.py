"""Layout reconstruction from OCR lines: reading order, paragraphs, headings, bboxes."""

from __future__ import annotations

import re
import statistics

from packages.normalization.model import DocumentElement, ElementType
from packages.parsing.base import OcrLine

_BULLET = re.compile(r"^([•●\-\*–]|\d+[.)])\s+")
_NUMBERED_HEADING = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z]")


def lines_to_elements(
    lines: list[OcrLine], width_px: float, height_px: float, min_conf: float = 0.5
) -> list[DocumentElement]:
    from packages.ocr.postprocess import fix_spacing

    lines = [
        OcrLine(text=fix_spacing(ln.text.strip()), bbox=ln.bbox, confidence=ln.confidence)
        for ln in lines
        if ln.text.strip() and ln.confidence >= min_conf
    ]
    if not lines:
        return []
    lines.sort(key=lambda ln: (round(ln.bbox[1] / 8), ln.bbox[0]))
    heights = [ln.bbox[3] - ln.bbox[1] for ln in lines]
    med_h = statistics.median(heights) or 1.0

    blocks: list[list[OcrLine]] = []
    for ln in lines:
        if blocks:
            prev = blocks[-1][-1]
            gap = ln.bbox[1] - prev.bbox[3]
            same_col = abs(ln.bbox[0] - blocks[-1][0].bbox[0]) < 0.06 * width_px
            similar_h = abs((ln.bbox[3] - ln.bbox[1]) - (prev.bbox[3] - prev.bbox[1])) < 0.35 * med_h
            starts_item = bool(_BULLET.match(ln.text)) or _is_heading(ln, med_h)
            if (
                0 <= gap < 0.9 * med_h
                and same_col
                and similar_h
                and not starts_item
                and not _is_heading(prev, med_h)
            ):
                blocks[-1].append(ln)
                continue
        blocks.append([ln])

    out: list[DocumentElement] = []
    etype: ElementType
    payload: dict
    for i, blk in enumerate(blocks):
        text = " ".join(ln.text.strip() for ln in blk)
        x0 = min(ln.bbox[0] for ln in blk) / width_px
        y0 = min(ln.bbox[1] for ln in blk) / height_px
        x1 = max(ln.bbox[2] for ln in blk) / width_px
        y1 = max(ln.bbox[3] for ln in blk) / height_px
        conf = sum(ln.confidence for ln in blk) / len(blk)
        if len(blk) == 1 and _is_heading(blk[0], med_h):
            etype, payload = "heading", {"level": _heading_level(blk[0], med_h)}
        elif _BULLET.match(text):
            etype, payload = "list_item", {}
        else:
            etype, payload = "paragraph", {}
        payload["ocr_confidence"] = round(conf, 3)
        out.append(
            DocumentElement(
                element_id=f"ocr-{i}", type=etype, text=text, bbox=[x0, y0, x1, y1], payload=payload
            )
        )
    return out


def _is_heading(ln: OcrLine, med_h: float) -> bool:
    h = ln.bbox[3] - ln.bbox[1]
    text = ln.text.strip()
    if len(text) > 90 or text.endswith((".", ",", ";")):
        return False
    return h > 1.3 * med_h or (bool(_NUMBERED_HEADING.match(text)) and len(text) < 60)


def _heading_level(ln: OcrLine, med_h: float) -> int:
    m = re.match(r"^(\d+(?:\.\d+)*)", ln.text.strip())
    if m:
        return min(4, m.group(1).count(".") + 1)
    h = ln.bbox[3] - ln.bbox[1]
    return 1 if h > 1.6 * med_h else 2
