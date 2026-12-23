"""Normalizer, chunkers, tables, OCR layout - pure functions on synthetic documents."""

import uuid

import pytest

from packages.chunking.strategies import (
    FixedTokenChunker,
    ParentChildChunker,
    RecursiveChunker,
    StructureAwareChunker,
)
from packages.core.errors import MalformedOutputError
from packages.evidence.tables import select_cells
from packages.normalization.model import DocumentElement as E
from packages.normalization.model import NormalizedDocument, NormalizedPage, table_to_markdown
from packages.normalization.normalizer import normalize_document, validate
from packages.ocr.layout import lines_to_elements
from packages.ocr.postprocess import fix_spacing
from packages.parsing.base import OcrLine
from packages.retrieval.models import EvidenceCandidate


def _doc(pages):
    return NormalizedDocument(
        document_id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        title="Policy",
        pages=[
            NormalizedPage(page_no=i, width=595, height=842, elements=els)
            for i, els in enumerate(pages, start=1)
        ],
    )


def _e(t, text=None, y=0.2, **payload):
    return E(element_id="x", type=t, text=text, bbox=[0.1, y, 0.9, y + 0.03], payload=payload)


def sample():
    long_par = " ".join(["MFA is required for administrators and remote access sessions."] * 30)
    return normalize_document(
        _doc(
            [
                [
                    _e("paragraph", "Acme | Policy", 0.02),
                    _e("heading", "1. Access", 0.1, level=1),
                    _e("heading", "1.1 MFA", 0.15, level=2),
                    _e("paragraph", "MFA is required for all users.", 0.2),
                    _e("paragraph", "Page 1 of 3", 0.95),
                ],
                [
                    _e("paragraph", "Acme | Policy", 0.02),
                    _e("paragraph", long_par, 0.2),
                    _e(
                        "table",
                        None,
                        0.6,
                        headers=["Region", "Q1", "Q2"],
                        rows=[["EMEA", "120", "170"], ["APAC", "130", "141"]],
                    ),
                    _e("paragraph", "Table 1: Revenue by region", 0.7),
                    _e("paragraph", "Page 2 of 3", 0.95),
                ],
                [
                    _e("paragraph", "Acme | Policy", 0.02),
                    _e("heading", "2. Incidents", 0.1, level=1),
                    _e("figure", None, 0.3, crop_ref="r1"),
                    _e("paragraph", "Figure 1: Incidents per month", 0.55),
                    _e("paragraph", "Report incidents within 4 hours.", 0.6),
                    _e("paragraph", "Page 3 of 3", 0.95),
                ],
            ]
        )
    )


def test_normalizer_headers_sections_ids_captions():
    doc = sample()
    p1 = doc.pages[0].elements
    assert p1[0].type == "header" and p1[-1].type == "footer"
    mfa = next(e for e in p1 if e.text == "MFA is required for all users.")
    assert mfa.section_path == ["1. Access", "1.1 MFA"] and mfa.element_id == "p001-e004"
    table = next(e for _, e in doc.iter_elements() if e.type == "table")
    assert table.element_id == "tbl_001" and table.payload["caption"] == "Table 1: Revenue by region"
    assert "APAC: Q1 130; Q2 141." in table.text
    fig = next(e for _, e in doc.iter_elements() if e.type == "figure")
    assert (
        fig.element_id == "fig_001"
        and fig.text.startswith("Figure 1")
        and fig.section_path == ["2. Incidents"]
    )


def test_validation_rejects_malformed_output():
    bad = _doc([[_e("paragraph", "x")]])
    bad.pages[0].elements[0].bbox = [0.9, 0.1, 0.1, 0.2]
    with pytest.raises(MalformedOutputError):
        validate(bad)
    gap = _doc([[_e("paragraph", "a")], [_e("paragraph", "b")]])
    gap.pages[1].page_no = 5
    with pytest.raises(MalformedOutputError):
        validate(gap)


def test_structure_chunker_respects_pages_tables_headings():
    chunks = StructureAwareChunker(max_tokens=120).chunk(sample())
    for ch in chunks:
        assert len(ch.locator["pages"]) == 1, "structure-aware chunks never cross a page"
    tables = [c for c in chunks if c.locator["element_type"] == "table"]
    assert len(tables) == 1 and tables[0].locator["table_id"] == "tbl_001" and "Table 1" in tables[0].text
    figs = [c for c in chunks if c.locator["element_type"] == "figure"]
    assert (
        figs and figs[0].locator["figure_id"] == "fig_001" and "4 hours" in figs[0].text
    )  # nearby text bound
    first = chunks[0]
    assert (
        first.text.startswith("1.1 MFA") and first.locator["context_header"] == "Policy > 1. Access > 1.1 MFA"
    )
    assert all(c.token_count <= 160 for c in chunks if c.locator["element_type"] == "paragraph")
    assert len({c.id for c in chunks}) == len(chunks)


def test_chunk_ids_are_deterministic():
    a = [c.id for c in StructureAwareChunker().chunk(sample())]
    doc = sample()
    doc.version_id = sample().version_id
    assert a != [c.id for c in StructureAwareChunker().chunk(doc)]  # different version -> different ids
    d1 = sample()
    assert [c.id for c in StructureAwareChunker().chunk(d1)] == [
        c.id for c in StructureAwareChunker().chunk(d1)
    ]


def test_fixed_recursive_and_parent_child():
    doc = sample()
    fixed = FixedTokenChunker(max_tokens=65, overlap=13).chunk(doc)
    assert len(fixed) > 3 and all(c.token_count <= 70 for c in fixed)
    assert fixed[0].text.split()[-10:] == fixed[1].text.split()[:10]  # overlap
    rec = RecursiveChunker(max_tokens=80).chunk(doc)
    assert all(len(c.locator["pages"]) == 1 for c in rec)
    pc = ParentChildChunker(max_tokens=120).chunk(doc)
    parents = {c.id for c in pc if c.kind == "parent"}
    children = [c for c in pc if c.kind == "child"]
    assert parents and children and all(c.parent_id in parents for c in children)
    assert not any(c.indexable for c in pc if c.kind == "parent")


def test_table_markdown_and_cell_selection():
    md = table_to_markdown(
        ["Region", "Q1 2026", "Q2 2026"], [["EMEA", "120", "170"], ["APAC", "130", "141"]], "Table 1: Revenue"
    )
    cand = EvidenceCandidate(chunk_id="c", text=md)
    cells = select_cells(cand, ["apac", "revenu", "q2", "2026"])
    assert cells == [{"row": 1, "col": 2, "row_label": "APAC", "header": "Q2 2026", "value": "141"}]
    assert select_cells(cand, ["unrelated"]) == []


def test_ocr_spacing_repair_and_layout():
    assert (
        fix_spacing("Visitorlogsmustberetained for18months") == "Visitor logs must be retained for 18 months"
    )
    assert (
        fix_spacing("Procedure code:DC-ACC-77.Approved on 3February")
        == "Procedure code: DC-ACC-77. Approved on 3 February"
    )
    assert fix_spacing("authorised employee") == "authorised employee"
    # a surname is not two glued words (FUNSD form: "Steven R. Kleeberger" became "Klee berger")
    assert fix_spacing("Steven R. Kleeberger, Ph. D.") == "Steven R. Kleeberger, Ph. D."
    lines = [
        OcrLine("2. Visitor Logs", [100, 100, 400, 140]),
        OcrLine("Visitor logs must be retained", [100, 160, 900, 185]),
        OcrLine("for 18 months.", [100, 190, 500, 215]),
        OcrLine("3. Badges", [100, 260, 300, 300]),
    ]
    els = lines_to_elements(lines, 1000, 1000)
    assert [e.type for e in els] == ["heading", "paragraph", "heading"]
    assert els[1].text == "Visitor logs must be retained for 18 months." and els[1].bbox == [
        0.1,
        0.16,
        0.9,
        0.215,
    ]


def test_a_page_of_headings_only_becomes_a_chunk():
    # a cover page is all large type ("Strategic Plan 2016-2018 / Rick Scott, Governor"); the
    # chunker used to drop heading-only buffers, so the page was never searchable
    doc = _doc(
        [
            [
                _e("heading", "Strategic Plan 2016-2018", 0.2, level=1),
                _e("heading", "Rick Scott, Governor", 0.4, level=1),
            ],
            [_e("heading", "1. Mission", 0.1, level=1), _e("paragraph", "We protect public health.", 0.2)],
        ]
    )
    chunks = StructureAwareChunker().chunk(doc)
    cover = [c for c in chunks if c.locator["page"] == 1]
    assert len(cover) == 1 and "Rick Scott, Governor" in cover[0].text
    # a heading that starts a chunk on a page with body text is not repeated as a chunk of its own
    assert [c.text for c in chunks if c.locator["page"] == 2] == ["1. Mission\nWe protect public health."]
