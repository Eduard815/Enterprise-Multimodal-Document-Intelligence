"""Charts: vector chart detection in PDFs, chart reading at ingestion, and how claims based on a
chart reading are marked."""

import uuid

import pymupdf

from packages.citations.verifier import verify
from packages.evidence.engine import EvidenceItem, EvidencePack
from packages.figures.reader import FigureReading, read_figures
from packages.generation.base import Claim, GeneratedAnswer
from packages.normalization.model import DocumentElement, NormalizedDocument, NormalizedPage
from packages.parsing.pdf import chart_regions

BLUE, ORANGE, SHADE = (0.2, 0.4, 0.8), (1.0, 0.6, 0.2), (0.85, 0.92, 1.0)


def _page_with(draw) -> pymupdf.Page:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Consumption shifted from cigarettes to other tobacco products.")
    draw(page)
    return page


def test_pie_and_bar_charts_drawn_as_vectors_are_detected():
    def pie(page):
        c = pymupdf.Point(200, 300)
        page.draw_sector(c, pymupdf.Point(280, 300), 300, color=None, fill=BLUE)
        page.draw_sector(c, pymupdf.Point(280, 300), -60, color=None, fill=ORANGE)

    regions = chart_regions(_page_with(pie), [])
    assert len(regions) == 1 and regions[0].contains(pymupdf.Point(200, 300))

    def bars(page):
        for i, (h, fill) in enumerate([(120, BLUE), (60, ORANGE), (90, BLUE), (40, ORANGE)]):
            page.draw_rect(pymupdf.Rect(100 + i * 50, 500 - h, 130 + i * 50, 500), color=None, fill=fill)
        page.draw_line(pymupdf.Point(90, 500), pymupdf.Point(300, 500))  # the baseline joins the bars

    assert len(chart_regions(_page_with(bars), [])) == 1


def test_shaded_tables_and_rules_are_not_charts():
    def table(page):
        for r in range(8):  # one shading color, as in 10-K tables, plus row rules
            if r % 2:
                page.draw_rect(pymupdf.Rect(72, 200 + r * 20, 520, 220 + r * 20), color=None, fill=SHADE)
            page.draw_line(pymupdf.Point(72, 220 + r * 20), pymupdf.Point(520, 220 + r * 20))

    assert chart_regions(_page_with(table), []) == []

    def pie(page):
        c = pymupdf.Point(200, 300)
        page.draw_sector(c, pymupdf.Point(280, 300), 300, color=None, fill=BLUE)
        page.draw_sector(c, pymupdf.Point(280, 300), -60, color=None, fill=ORANGE)

    # a region already taken by a raster figure or a detected table is not detected twice
    assert chart_regions(_page_with(pie), [pymupdf.Rect(100, 200, 300, 400)]) == []


class _Storage:
    def __init__(self, blobs):
        self.blobs = dict(blobs)

    def get_bytes(self, key):
        return self.blobs[key]

    def put_bytes(self, key, data, content_type):
        self.blobs[key] = data


class _Reader:
    model = "fake-vlm:1b"
    available = True

    def __init__(self, readings):
        self.readings, self.calls = readings, 0

    def read(self, png):
        self.calls += 1
        return self.readings[png]


CHART = FigureReading(
    is_chart=True,
    chart_type="Line chart",
    title="Number of Tweets",
    transcription="13:51 CET: 201089\n14:04 CET: 243803",
)
NOT_CHART = FigureReading(is_chart=False)


def _doc():
    p1 = NormalizedPage(
        page_no=1,
        width=1,
        height=1,
        elements=[
            DocumentElement(element_id="p001-e001", type="paragraph", text="Taxation", section_path=["Tax"]),
            DocumentElement(
                element_id="fig_001",
                type="figure",
                text="Figure 1: shift",
                payload={"image_key": "k/fig1", "source": "raster", "caption": "Figure 1: shift"},
            ),
            DocumentElement(
                element_id="fig_002", type="figure", payload={"image_key": "k/fig2", "source": "vector"}
            ),
        ],
    )
    p2 = NormalizedPage(
        page_no=2,
        width=1,
        height=1,
        image_key="k/page2",
        ocr_used=True,
        elements=[
            DocumentElement(element_id="p002-e001", type="paragraph", text="201089", section_path=["Media"])
        ],
    )
    return NormalizedDocument(document_id=uuid.uuid4(), version_id=uuid.uuid4(), title="Deck", pages=[p1, p2])


def test_read_figures_adds_readings_drops_non_charts_and_reads_ocr_pages():
    doc = _doc()
    storage = _Storage({"k/fig1": b"fig1", "k/fig2": b"fig2", "k/page2": b"page2"})
    reader = _Reader({b"fig1": CHART, b"fig2": NOT_CHART, b"page2": CHART})
    stats = read_figures(doc, reader, storage, "pre")
    assert stats["charts"] == 2 and stats["dropped_regions"] == 1 and stats["pages_with_charts"] == 1

    fig1 = doc.pages[0].elements[1]
    assert fig1.payload["read_by"] == "fake-vlm:1b"
    assert fig1.text.startswith("Figure 1: shift\nLine chart: Number of Tweets\n13:51 CET: 201089")
    assert [e.element_id for e in doc.pages[0].elements] == ["p001-e001", "fig_001"]  # vector guess dropped

    page_fig = doc.pages[1].elements[0]
    assert page_fig.type == "figure" and page_fig.payload["image_key"] == "k/page2"
    assert page_fig.payload["source"] == "page" and page_fig.section_path == ["Media"]
    assert "14:04 CET: 243803" in page_fig.text and page_fig.element_id == "fig_003"

    # readings are cached: indexing the same images again does not call the model
    calls = reader.calls
    read_figures(_doc(), reader, storage, "pre")
    assert reader.calls == calls


def test_read_figures_is_a_no_op_without_a_reader_or_on_failure():
    doc = _doc()
    storage = _Storage({"k/fig1": b"fig1", "k/fig2": b"fig2", "k/page2": b"page2"})
    assert read_figures(doc, None, storage, "pre")["images_read"] == 0

    class Broken(_Reader):
        def read(self, png):
            raise TimeoutError("model down")

    stats = read_figures(doc, Broken({}), storage, "pre")
    assert stats["failed"] == 3 and stats["charts"] == 0
    assert len(doc.pages[0].elements) == 3  # nothing removed when the model could not answer


def test_claims_supported_only_by_a_chart_reading_are_marked():
    def item(eid, text, read_by=None):
        loc = {"read_by": read_by} if read_by else {}
        return EvidenceItem(
            evidence_id=eid,
            chunk_id=eid,
            document="Deck",
            document_id="d",
            version_id="v",
            version_no=1,
            filename="deck.pdf",
            page=19,
            text=text,
            support_type="figure" if read_by else "text",
            locator=loc,
        )

    pack = EvidencePack(
        question="When did tweets referencing Germanwings exceed 200,000?",
        query_type="visual",
        evidence=[
            item("S1", "Line chart: Number of Tweets\n13:51 CET: 201089\n14:04 CET: 243803", "qwen3.5:27b"),
            item("S2", "Within six hours the number of tweets had reached nearly 500,000 globally."),
        ],
    )
    ans = GeneratedAnswer(
        claims=[
            Claim(text="Tweets exceeded 200,000 at 13:51 CET (201089 tweets).", evidence_ids=["S1"]),
            Claim(text="Tweets exceeded 200,000 at 12:00 CET (201089 tweets).", evidence_ids=["S1"]),
            Claim(text="The number of tweets reached nearly 500,000 globally.", evidence_ids=["S2"]),
        ]
    )
    rep = verify(ans, pack)
    assert [c.supported for c in rep.claims] == [True, False, True]
    assert [c.verification for c in rep.claims] == ["chart_reading", "lexical", "lexical"]


def test_chart_symbols_count_as_the_words_a_claim_uses():
    # an infographic writes "> $75K: 44%"; the answer says "greater than $75K"
    pack = EvidencePack(
        question="What is the total percentage of income > 75k for the LinkedIn platform?",
        query_type="table",
        evidence=[
            EvidenceItem(
                evidence_id="S1",
                chunk_id="c1",
                document="Slides",
                document_id="d",
                version_id="v",
                version_no=1,
                filename="s.pdf",
                page=20,
                text="Infographic: LinkedIn Usage Among Key Demographics\nINCOME\n> $75K: 44%\n$50K-$75K: 31%",
                support_type="figure",
                locator={"read_by": "qwen3.5:27b"},
            )
        ],
    )
    ans = GeneratedAnswer(
        claims=[
            Claim(
                text="For the LinkedIn platform, 44% of users have an income greater than $75K.",
                evidence_ids=["S1"],
            )
        ]
    )
    check = verify(ans, pack).claims[0]
    assert check.supported and check.verification == "chart_reading"


def test_a_page_of_outlined_text_is_sent_to_ocr():
    # designed annual reports draw some pages' text as vector outlines: no text layer, many paths
    import pymupdf

    from packages.parsing.pdf import OUTLINED_TEXT_PATHS, page_needs_ocr

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "ANNUAL REPORT 20")
    assert not page_needs_ocr(page, 80)  # little text, nothing else: a sparse page, not a scan
    for i in range(OUTLINED_TEXT_PATHS):
        page.draw_rect(
            pymupdf.Rect(50 + i % 30 * 15, 100 + i // 30 * 15, 60 + i % 30 * 15, 110 + i // 30 * 15)
        )
    assert page_needs_ocr(page, 80)
