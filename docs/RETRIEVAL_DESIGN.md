# Retrieval design

## Document understanding → chunks

* **Routing** (`packages/parsing/router.py`, `pdf.inspect_pdf`): per page, a PDF page with fewer than
  `OCR_MIN_CHARS_PER_PAGE` extractable characters and an image covering >30% of the page goes to OCR,
  and so does one with at least 300 vector paths (text drawn as outlines, as in designed annual reports).
  All pages → `OCR_LAYOUT`, some → `HYBRID_PARSE` (only those pages are OCR'd), none → `LOCAL_PARSE`.
  DOCX/PPTX → `FORMAT_PARSER`; images → `OCR_LAYOUT`.
* **Native PDF**: PyMuPDF text blocks with font size/weight → headings (size ≥ 1.15× body or bold +
  numbering), list items, paragraphs; ruled tables via `find_tables()` with per-cell `get_textbox`;
  raster figures cropped at 144 dpi.
* **OCR**: RapidOCR (PP-OCR ONNX, no system binaries) on a 200 dpi render; inputs narrower than
  1600 px are upscaled first (the detector missed small lines on a 110 dpi photo); lines are re-segmented
  (`ocr/postprocess.py`: punctuation/camelCase/digit boundaries + wordninja for long non-words) because
  the recognizer drops English spaces; layout reconstruction groups lines into paragraphs and headings.
* **PPTX charts** keep their series data (`Chart data: Q1 2026=40, ...`) so chart questions are answerable
  without a vision model; raster charts need the multimodal generator.
* Every parser emits the **Normalized Document Model**; the normalizer adds section paths, detects
  repeated headers/footers, links captions to tables/figures, assigns stable ids (`p002-e004`,
  `tbl_001`, `fig_001`), extracts document identifiers and validates the contract.
  `normalized/document.json` is persisted, so re-chunking never re-runs OCR.

## Chunking strategies (same `Chunker` protocol)

| strategy | rule | measured (golden v1, hybrid+rerank) |
|---|---|---|
| fixed | 170-word windows, 30-word overlap, blind to structure/pages | Recall@5 0.650, MRR 0.481, page accuracy 0.389 |
| recursive | section → paragraph → sentence, page-bounded | (available, not in default sweep) |
| **structure** (default, version 3) | heading starts a chunk, tables/figures standalone (caption + nearby text, large tables split into row groups with the header repeated), never crosses a page, a page of headings only (a cover) becomes one chunk, context header `Title [DOC-ID] > section path` | Recall@5 0.975, MRR 0.963, page accuracy 0.971 |
| parent_child | children ≤ 110 tokens for retrieval, parent section (≤ 660 tokens) for generation | identical to structure on this corpus: sections are short, so every parent has one child |

Decision recorded in ADR-002. The context header is what lets an exact-id question
(`SLA-NIM-2025-07 … availability`) reach the availability paragraph that does not repeat the id.

## Indexes

Per indexable chunk: a dense vector (`embedding_provider`), a sparse BM25 vector (TF part computed
client-side with `k1=1.2, b=0.75`; Qdrant applies IDF via `Modifier.IDF`), and payload
`tenant_id, document_id, family_id, version_id, page, section_path, element_type, effective_from/to,
acl_subjects, title`. Point ids are `uuid5(chunk_id, index_version)` → idempotent upserts.
Collections are `chunks__<version>` behind the alias `chunks`.

## Query intelligence

`QueryPlan` (Pydantic): `query_type ∈ {semantic_fact, exact_lookup, filtered, table, visual,
comparison, version, multi_document}`, `rewritten_query`, `filters` (whitelisted keys only),
`requires_visual`, `expected_evidence_types`, `retrieval_profile`, temporal scope, comparison scopes,
identifiers. Rules first (identifiers, years + compare verbs, conflict verbs, table cues, figure cues,
"current"/"in 2025"/ISO dates); the LLM router (`QUERY_ROUTER=rules+llm`) only sees questions no rule
matched, and its output is validated and stripped of anything security-related.

Temporal semantics: "current" = version effective today; "in 2025" = version effective on 31 Dec 2025
(or today for the current year); "2025 vs 2026" = two separate retrieval scopes, never mixed in one
context.

## Hybrid retrieval

```
filters = tenant + DB-resolved readable & temporally valid version ids + ACL subjects (+ user scope)
dense(k=60) ∥ sparse(k=60) on the SAME filter → RRF(k=60, profile weights) → hydrate from PostgreSQL
(drop anything outside the DB scope, counted by edi_acl_postfilter_drops_total) → dedupe (Jaccard 0.9)
→ rerank top 40 (FUSION_CANDIDATES; 80 with the GPU cross-encoder) → type preference (+0.08 for
tables/figures when the plan expects them) → named document / named page preference (+0.2)
→ diversity (≤2 per page first) → whole table for a retrieved row group → parent expansion → top k
```

A retrieved row group of a large table is replaced by the whole table (up to 6,000 characters) and the
table's other groups leave the list, so "which region dropped the most?" sees every row (found on the
real corpus, round 6).

Profiles: `balanced (1.0, 1.0)`, `lexical_heavy (0.6, 1.4)` for identifiers, `semantic_heavy (1.3, 0.8)`.
`EvidenceCandidate` keeps dense score/rank, sparse score/rank, fusion and rerank scores separately.

## Rerankers

* `lexical` (default, offline): IDF-weighted coverage, bigram matches, identifier and number matches,
  proximity, squashed to [0, 1].
* `cross-encoder`: fastembed ONNX `Xenova/ms-marco-MiniLM-L-6-v2`, sigmoid to [0, 1]
  (`--cross-encoder` adds it to the benchmark; it downloads the model once). On the GPU pod,
  `RERANKER_MODEL=BAAI/bge-reranker-v2-m3` (see RUNPOD.md); with it, a top score of at least 0.3 counts
  as relevant for the abstention checks.
* Blending the rerank score with the first-stage score was measured twice (round 2 on validation,
  round 6 on all real questions from saved cross-encoder scores) and never put the right page in the
  evidence more often than the reranker alone, so it is not offered.

## Measured comparison (51 questions, same golden dataset)

Quality metrics from the 2 December 2026 runs (`20261202-170058_nogit_hash`,
`20261202-170556_nogit_fastembed`), identical to the 24 November runs; p95 from the 17 November runs
(the 2 December runs shared the laptop with other jobs).

| config | embedder | R@1 | R@5 | MRR | nDCG@10 | answer acc. | citation precision | p95 |
|---|---|---|---|---|---|---|---|---|
| dense | hash | 0.738 | 0.938 | 0.843 | 0.865 | 0.800 | 0.890 | 38 ms |
| sparse | - | 0.875 | 0.975 | 0.950 | 0.957 | 0.825 | 0.921 | 17 ms |
| hybrid | hash | 0.850 | 0.975 | 0.933 | 0.944 | 0.850 | 0.880 | 21 ms |
| hybrid + lexical rerank | hash | 0.900 | 0.975 | 0.963 | 0.966 | 0.825 | 0.948 | 31 ms |
| dense | BGE-small | 0.875 | 1.000 | 0.958 | 0.969 | 0.875 | 0.904 | 101 ms |
| hybrid | BGE-small | 0.925 | 1.000 | 0.988 | 0.991 | 0.875 | 0.842 | 52 ms |
| **hybrid + lexical rerank** | BGE-small | **0.950** | **1.000** | **1.000** | **1.000** | **0.875** | 0.842 | 62 ms |
| hybrid + cross-encoder | BGE-small | 0.950 | 1.000 | 1.000 | 1.000 | 0.900 | 0.851 | 1685 ms |

Reading:

* **Dense alone depends entirely on the embedder**: hash vectors are a second lexical signal
  (R@1 0.738), BGE-small makes dense the strongest single retriever (R@1 0.875, R@5 1.000).
* **Hybrid beats either leg once dense is semantic** (R@1 0.925, MRR 0.988): BM25 keeps exact ids and
  numbers, dense brings paraphrases. With hash vectors, BM25 alone is as good as hybrid on this corpus.
* **The lexical reranker** adds citation precision in offline mode (0.880 -> 0.948) and is what the
  abstention threshold is calibrated on; with BGE-small it moves one more passage to rank 1
  (R@1 0.925 -> 0.950).
* **The cross-encoder** adds one correct answer (0.875 -> 0.900) at ~27x the p95 on CPU (ms-marco
  MiniLM over 40 candidates). It stays an option, not the default.
* **Where the remaining errors are**: with BGE-small the right passage is in the top 5 for every
  answerable question; the misses are in the *answer layer* (extractive sentence choice on paraphrases,
  a raster chart that needs a vision model, one false answer on a question that only shares the vendor
  name with the corpus).

## Semantic answer layer

With a semantic embedder the evidence engine and the offline generator also use meaning:

* abstention: if a top-3 passage has dense similarity >= `ABSTAIN_MIN_DENSE` (0.64, calibrated on the
  validation split), the lexical relevance/coverage checks cannot force an abstention; required-term,
  table and figure rules still apply;
* generator: each sentence's score is `max(lexical, semantic)`, where semantic = cosine(question,
  sentence) mapped from [0.55, 0.85] to [0, 1]; sentence embeddings are cached (LRU);
* figure claims are scored by the figure's relevance to the question (a chart with data no longer wins
  just because it has data).

Effect (BGE-small, hybrid + rerank): paraphrase answer accuracy 0.14 -> 0.57, overall 0.80 -> 0.875,
abstention F1 0.75 -> 0.857, page accuracy 0.971 -> 1.000; citation precision 0.948 -> 0.842 (more,
looser claims on paraphrases) — the trade-off is reported, not hidden.
