"""A chart drawn as vector graphics, with its labels as outlines (no text layer), becomes a figure,
is read by the vision model at ingestion, and can then be found and cited."""

import pymupdf
from sqlalchemy import select

from packages.answering.schemas import QueryRequest
from packages.db.models import Chunk, Element
from packages.evaluation.seed import seed_users
from packages.figures.reader import FigureReading
from tests.conftest import USERS, make_container, upload


class FakeVisionReader:
    model = "fake-vlm:1b"
    available = True

    def __init__(self):
        self.images = 0

    def read(self, png: bytes) -> FigureReading:
        self.images += 1
        return FigureReading(
            is_chart=True,
            chart_type="Pie chart",
            title="Discriminatory Taxation Shifts Consumption (Mn Kgs)",
            transcription="Year 1981-82: Others 320\nYear 1981-82: Cigarettes 86\n"
            "Year 2001-02: Others 388\nYear 2001-02: Cigarettes 65",
        )


def _report_with_pie_chart() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Annual Report 2002-03", fontsize=18)
    page.insert_textbox(
        pymupdf.Rect(72, 100, 520, 200),
        "The extent of the discriminatory tax is shown below. Consumption has moved from cigarettes "
        "to cheaper non-cigarette tobacco products over two decades.",
        fontsize=11,
    )
    c = pymupdf.Point(300, 400)
    page.draw_sector(c, pymupdf.Point(400, 400), 290, color=None, fill=(0.5, 0.2, 0.6))
    page.draw_sector(c, pymupdf.Point(400, 400), -70, color=None, fill=(1.0, 0.6, 0.4))
    return doc.tobytes()


def test_vector_pie_chart_is_read_indexed_and_cited(tmp_path):
    reader = FakeVisionReader()
    c = make_container(tmp_path, figure_reader=reader)
    admin = seed_users(c, USERS)["admin@acme.test"]
    upload(c, admin, _report_with_pie_chart(), "annual_report_2003.pdf", title="Godfrey Annual Report 2003")
    assert reader.images == 1  # the pie chart region; the native text page is not an OCR page

    with c.db.session_scope() as s:
        figures = [ch for ch in s.scalars(select(Chunk)) if ch.locator_json.get("element_type") == "figure"]
    assert len(figures) == 1
    fig = figures[0]
    assert "Year 1981-82: Cigarettes 86" in fig.text and fig.locator_json["read_by"] == "fake-vlm:1b"
    assert fig.locator_json["image_key"].endswith(".png") and fig.locator_json["bbox"]

    resp = c.query_service.query(
        admin,
        QueryRequest(question="What are the years in the pie chart of the annual report?", persist=False),
    )
    assert not resp.abstained, resp.abstain_reason
    top = resp.evidence[0]
    assert top.support_type == "figure" and top.locator.get("read_by") == "fake-vlm:1b"
    claims = [cl for cl in resp.citation_report["claims"] if cl["supported"] and cl["evidence_ids"] == ["S1"]]
    assert claims and all(cl["verification"] == "chart_reading" for cl in claims)


def test_without_a_reader_the_chart_is_a_figure_but_adds_nothing_to_search(tmp_path):
    # the default (laptop) setup: the region becomes a figure element with its crop, like a raster
    # figure without a caption, but has no text of its own, so the index is unchanged
    c = make_container(tmp_path)
    admin = seed_users(c, USERS)["admin@acme.test"]
    upload(c, admin, _report_with_pie_chart(), "annual_report_2003.pdf", title="Godfrey Annual Report 2003")
    with c.db.session_scope() as s:
        figures = list(s.scalars(select(Element).where(Element.type == "figure")))
        chunks = list(s.scalars(select(Chunk)))
    assert len(figures) == 1 and figures[0].metadata_json["source"] == "vector"
    assert (
        figures[0].metadata_json["image_key"].endswith(".png") and "read_by" not in figures[0].metadata_json
    )
    assert chunks and not any(ch.locator_json.get("element_type") == "figure" for ch in chunks)
