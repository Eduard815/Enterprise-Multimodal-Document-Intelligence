# ADR-002: Structure-aware chunking is the default

**Status:** accepted (based on golden dataset v1)

## Context
Four strategies exist behind one `Chunker` protocol: fixed-token (baseline), recursive,
structure-aware and parent-child. Rule: no strategy becomes default without a benchmark on the same
golden dataset.

## Evidence (hybrid + reranker, hash embeddings, 51 questions)

| chunker | Recall@5 | MRR | page accuracy | citation precision |
|---|---|---|---|---|
| fixed (170 words, 30 overlap) | 0.650 | 0.481 | 0.389 | 0.370 |
| structure-aware | **0.975** | **0.963** | **0.971** | **0.948** |
| parent-child | 0.975 | 0.963 | 0.971 | 0.948 |

With semantic embeddings (BGE-small) the gap is the same: fixed 0.637 / 0.497 / 0.417 vs structure
1.000 / 1.000 / 1.000 (Recall@5 / MRR / page accuracy).

Fixed windows cross page and section boundaries, so citations point at the wrong page and tables are
cut mid-row. Structure-aware chunks start at headings, keep tables/figures whole (with caption and
nearby text), never cross a page, and carry a `Title [DOC-ID] > section` context header.

## Decision
`CHUNKER=structure`. Parent-child stays available: on this corpus sections are short, so every parent
has exactly one child and the result is identical (with a higher p95). It should be re-measured on a
corpus with long sections before being considered.

## Consequences
Chunks are regenerated from the persisted normalized model (`reindex`), so changing this decision
never requires re-running OCR.

Later changes found on the real corpus: large tables are indexed as row groups with the header
repeated, and retrieval gives the generator the whole table when one group is retrieved (a question
comparing rows needs every row); version 3 (round 6) also turns a page made only of headings, such as
a cover page, into one chunk instead of dropping it. Both are in EVALUATION.md, round 6.
