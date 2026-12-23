"""Chart reading at ingestion (FIGURE_READER=ollama).

Charts lose their meaning in text extraction:
* OCR of an image-only slide gives the values and the labels as separate lines, so "201089" and
  "13:51 CET" end up unrelated;
* charts drawn as vector graphics often have their labels converted to outlines, so the text
  layer holds none of "Year 1981-82", "Cigarettes 86".

A local vision model (Qwen 3.5 via Ollama, `vision` capability) reads each figure crop and each
OCR page once, while the document is indexed. When the image holds a chart, graph, diagram or
infographic, its reading ("13:51 CET: 201089", "> $75K: 44%") becomes the figure's text: it is
searchable, can be cited with the figure's page and bbox, and the citation verifier checks claims
against it like any other passage.

The reading is machine-generated, not printed text. Every figure read this way carries
`read_by=<model>` in its payload and its chunk locator, and claims supported only by such figures
are marked `verification="chart_reading"` instead of passing as quoted text.

Off by default: on a laptop GPU, reading ~300 images with a 4B model is slow, and answers do not
depend on it. Failures never fail ingestion; the figure keeps its caption and nearby text.
"""

from __future__ import annotations

import hashlib
import logging
import re

from pydantic import BaseModel, ValidationError

from packages.normalization.model import DocumentElement, NormalizedDocument
from packages.normalization.normalizer import figure_text

log = logging.getLogger(__name__)

SYSTEM = "You transcribe charts from document images exactly as printed. You never guess values."
PROMPT = (
    "Transcribe the chart, graph, diagram or infographic in this image so that someone who cannot see "
    "it can answer questions about it. Give the chart type and title, then every label with its value, "
    "one per line (as 'label: value', or 'period, series: value'), keeping units, years and periods "
    "exactly as printed. Pair each value with the label it belongs "
    "to on the chart (the x-axis position, the slice, the bar). Do not interpret or summarise. If the "
    "image holds no chart, graph, diagram or infographic (only text, a table, a photo or a logo), set "
    "is_chart to false and leave the other fields empty."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "is_chart": {"type": "boolean"},
        "chart_type": {"type": "string"},
        "title": {"type": "string"},
        "transcription": {"type": "string"},
    },
    "required": ["is_chart", "chart_type", "title", "transcription"],
}
# part of the cache key: a changed prompt must not return readings made with the old one
PROMPT_KEY = hashlib.sha256(f"{SYSTEM}\n{PROMPT}".encode()).hexdigest()[:8]
MAX_CHARS = 4000  # a reading longer than this is not a chart transcription


class FigureReading(BaseModel):
    is_chart: bool
    chart_type: str = ""
    title: str = ""
    transcription: str = ""

    def description(self) -> str:
        head = ": ".join(p for p in (self.chart_type.strip(), self.title.strip()) if p)
        return "\n".join(p for p in (head, self.transcription.strip()) if p)


class OllamaFigureReader:
    """Reads chart images with the local Ollama vision model (FIGURE_READER_MODEL, default
    OLLAMA_MODEL)."""

    def __init__(self, settings, client=None):
        from packages.generation.ollama_generator import OllamaGenerator

        self.model = settings.figure_reader_model or settings.ollama_model
        self._llm = OllamaGenerator(settings.model_copy(update={"ollama_model": self.model}), client=client)

    @property
    def available(self) -> bool:
        return self._llm.supports_images

    def read(self, png: bytes) -> FigureReading | None:
        data = self._llm.structured(SYSTEM, PROMPT, SCHEMA, images=[png])
        if not data:
            return None
        try:
            reading = FigureReading.model_validate(data)
        except ValidationError:
            return None
        if reading.is_chart and not (0 < len(reading.transcription.strip()) <= MAX_CHARS):
            return None
        return reading


def read_figures(doc: NormalizedDocument, reader, storage, prefix: str) -> dict:
    """Read every figure crop and every OCR page image of a normalized document (in place).

    * figure with a chart -> its payload gets the reading and `read_by`, its text is rebuilt;
    * vector region the parser only *guessed* was a chart, and the model says it is not -> removed;
    * OCR page holding a chart -> a page-wide figure element is added, pointing at the page image.

    Readings are cached next to the version's artifacts (by image hash, model and prompt), so a retried
    or repeated normalization does not call the model again."""
    stats = {"images_read": 0, "charts": 0, "pages_with_charts": 0, "dropped_regions": 0, "failed": 0}
    if reader is None or not getattr(reader, "available", False):
        return stats
    model = reader.model
    taken = [
        int(el.element_id[4:])
        for p in doc.pages
        for el in p.elements
        if re.fullmatch(r"fig_\d+", el.element_id)
    ]
    next_fig = 1 + max(taken, default=0)

    def reading_for(image_key: str) -> FigureReading | None:
        try:
            png = storage.get_bytes(image_key)
        except Exception:
            return None
        digest = hashlib.sha256(png).hexdigest()[:32]
        name = f"{model.replace(':', '_').replace('/', '_')}-{PROMPT_KEY}-{digest}.json"
        cache = f"{prefix}/figures/readings/{name}"
        try:
            return FigureReading.model_validate_json(storage.get_bytes(cache))
        except Exception:
            pass
        stats["images_read"] += 1
        try:
            reading = reader.read(png)
        except Exception as exc:  # the model is optional: keep the figure as it was
            log.warning("figure reading failed for %s: %s", image_key, exc)
            reading = None
        if reading is None:
            stats["failed"] += 1
            return None
        storage.put_bytes(cache, reading.model_dump_json().encode(), "application/json")
        return reading

    for page in doc.pages:
        keep: list[DocumentElement] = []
        for el in page.elements:
            key = el.payload.get("image_key") if el.type == "figure" else None
            if not key:
                keep.append(el)
                continue
            reading = reading_for(key)
            if reading is not None and reading.is_chart:
                _apply(el, reading, model)
                stats["charts"] += 1
            elif reading is not None and el.payload.get("source") == "vector":
                stats["dropped_regions"] += 1
                continue  # a drawing cluster that is not a chart (a shaded box, a logo)
            keep.append(el)
        page.elements = keep
        if page.ocr_used and page.image_key:
            reading = reading_for(page.image_key)
            if reading is not None and reading.is_chart:
                section = next((e.section_path for e in page.elements if e.section_path), [])
                fid = f"fig_{next_fig:03d}"
                next_fig += 1
                el = DocumentElement(
                    element_id=fid,
                    type="figure",
                    bbox=[0.0, 0.0, 1.0, 1.0],
                    section_path=list(section),
                    payload={
                        "figure_id": fid,
                        "image_key": page.image_key,
                        "source": "page",
                        "page": page.page_no,
                    },
                )
                _apply(el, reading, model)
                page.elements.insert(0, el)
                stats["charts"] += 1
                stats["pages_with_charts"] += 1
    return stats


def _apply(el: DocumentElement, reading: FigureReading, model: str) -> None:
    el.payload.update(
        {
            "description": reading.description(),
            "chart_type": reading.chart_type.strip(),
            "read_by": model,
        }
    )
    el.text = figure_text(el)
