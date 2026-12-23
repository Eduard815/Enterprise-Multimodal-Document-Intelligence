"""Document routing.

inspect(file)
  native PDF with reliable text  -> LOCAL_PARSE
  DOCX / PPTX                    -> FORMAT_PARSER
  scanned / low text density     -> OCR_LAYOUT
  mixed pages                    -> HYBRID_PARSE (OCR only the pages that need it)
"""

from __future__ import annotations

import io
import uuid

from packages.core.errors import InvalidDocumentError
from packages.normalization.model import NormalizedDocument, NormalizedPage
from packages.ocr.base import OCRProvider
from packages.ocr.layout import lines_to_elements
from packages.parsing.base import Artifact, ParseOutput, Route

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
PNG = "image/png"
JPEG = "image/jpeg"
TIFF = "image/tiff"
SUPPORTED = {PDF, DOCX, PPTX, PNG, JPEG, TIFF}


def parse(
    data: bytes,
    mime: str,
    *,
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    title: str,
    ocr: OCRProvider,
    min_chars_per_page: int = 80,
) -> ParseOutput:
    if mime == PDF:
        from packages.parsing.pdf import parse_pdf

        return parse_pdf(
            data,
            document_id=document_id,
            version_id=version_id,
            title=title,
            ocr=ocr,
            min_chars=min_chars_per_page,
        )
    if mime == DOCX:
        from packages.parsing.office import parse_docx

        return parse_docx(data, document_id=document_id, version_id=version_id, title=title)
    if mime == PPTX:
        from packages.parsing.office import parse_pptx

        return parse_pptx(data, document_id=document_id, version_id=version_id, title=title)
    if mime in (PNG, JPEG, TIFF):
        return parse_image(data, document_id=document_id, version_id=version_id, title=title, ocr=ocr)
    raise InvalidDocumentError(f"unsupported mime type {mime}")


def parse_image(
    data: bytes, *, document_id: uuid.UUID, version_id: uuid.UUID, title: str, ocr: OCRProvider
) -> ParseOutput:
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise InvalidDocumentError(f"cannot decode image: {exc}") from exc
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    png = buf.getvalue()
    lines = ocr.analyze_image(png)
    elements = lines_to_elements(lines, img.width, img.height)
    page = NormalizedPage(
        page_no=1,
        width=float(img.width),
        height=float(img.height),
        elements=elements,
        ocr_used=True,
        image_key="ref:page-1",
    )
    doc = NormalizedDocument(
        document_id=document_id,
        version_id=version_id,
        title=title,
        pages=[page],
        metadata={"route": Route.OCR_LAYOUT.value, "ocr_pages": 1, "page_count": 1},
    )
    return ParseOutput(
        doc=doc,
        route=Route.OCR_LAYOUT,
        artifacts={"page-1": Artifact(kind="page", data=png)},
        stats={"ocr_pages": 1, "pages": 1},
    )
