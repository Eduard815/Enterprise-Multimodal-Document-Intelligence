# Evaluation

The project has two corpora: a generated demo corpus (below, exact ground truth, used by the tests)
and a [real corpus](#real-corpus) of 31 public documents. Sources and licenses are in [DATASETS.md](DATASETS.md).

## Corpus

`packages/evaluation/corpus.py` generates a deterministic, mixed corpus (13 files, 2 tenants):
three versions of an information security policy (2024/2025/2026, native PDF with headers/footers),
a contract (MSA, `group:legal` + `role:security`) and an SLA with a service-credit table and a
**conflicting** incident-notification deadline (24 h vs 72 h), a finance report restricted to
`role:finance` (table + raster bar chart), a SOC report with a raster line chart, an **image-only
scanned** procedure, two DOCX versions where v2 is HR-only, a PPTX with a native chart and a table,
a PNG photo, and a second tenant's confidential plan. Every fact used by a question sits on a known page.

## Golden dataset v1

`benchmarks/datasets/golden_v1.jsonl` — 51 questions, versioned with a content hash in every report.

| slice | n | ground truth |
|---|---|---|
| semantic | 7 | doc + page (paraphrased wording) |
| exact_lookup | 5 | doc + page |
| metadata | 3 | doc + page under an `as_of` or document scope |
| ocr | 5 | page in a scan / photo |
| table | 6 | table element + cell value |
| visual | 4 | figure element (2 native-chart, 2 raster-only) |
| version | 6 | the correct version + page |
| comparison | 4 | evidence from both sides (+ expected conflict) |
| unanswerable | 5 | must abstain |
| acl | 6 | relevant but forbidden → must abstain and must not retrieve |

Each question names the user who asks it, so ACL is part of the ground truth. A `validation` split
(12 questions) is used for calibration only; the rest (39) is `test`.

## Metrics

Retrieval (on the deduplicated ranked list of `doc#page` units): Recall@1/5/10, MRR, nDCG@10, exact
source at rank 1, element hit@5 (table/figure ids), **ACL leakage on the full candidate list**.
Answer/evidence: answer correctness (all reference keywords present, abstention counts as wrong),
supported-claim rate, citation precision/recall, page accuracy, abstention precision/recall/F1,
table-cell correctness, conflict detection, latency p50/p95.

## Protocol

1. `python -m benchmarks.runners.run_benchmark` builds an isolated environment, ingests the corpus
   through the real pipeline (validation → storage → jobs → OCR → chunks → index), then evaluates every
   configuration on the same questions.
2. Reports: `benchmarks/reports/<timestamp>_<git sha>_<embedder>.{json,md}` + `experiments` /
   `experiment_results` rows (config, git SHA, dataset version).
3. Chunker variants re-chunk from the persisted normalized model (no OCR re-run).
4. `--save-baseline` stores the default configuration as `baseline_<embedder>.json`.
5. `tests/regression` fails if Recall@5/MRR/nDCG drop > 0.03, answer accuracy / page accuracy /
   citation precision > 0.05, abstention recall at all, or if any leak appears.
6. Abstention thresholds are calibrated on the validation split only
   (`python -m scripts.calibrate_abstention`); a false answer costs 2× a false abstention.
   Result on v1: `ABSTAIN_MIN_RERANK=0.20`, `ABSTAIN_MIN_COVERAGE=0.34` (0 false answers, 0 false
   abstentions on 12 validation questions — a small sample, re-run when the dataset grows). With
   BGE-small the dense override is swept too: every value in 0.64-0.75 scores the same on validation;
   0.64 (the plateau's lower edge) is used. That choice was informed by the score distribution of the
   whole dataset, so treat it as provisional until the validation split is larger.
7. `python -m benchmarks.runners.load_test` measures throughput and p50/p95/p99 with concurrent
   queries, optionally with ingestion running at the same time; reports go to `benchmarks/reports/load_*.json`.

## Baselines (structure chunker, hybrid + lexical reranker, extractive generator)

| metric | offline (`hash`) | semantic (BGE-small) |
|---|---|---|
| Recall@1 / @5 | 0.900 / 0.975 | 0.950 / 1.000 |
| MRR / nDCG@10 | 0.963 / 0.966 | 1.000 / 1.000 |
| answer accuracy | 0.825 | 0.875 |
| citation precision | 0.948 | 0.842 |
| page accuracy | 0.971 | 1.000 |
| abstention F1 | 0.750 | 0.857 |
| ACL leaks (full candidate lists) | **0** | **0** |
| p95 latency | 31 ms | 62 ms |

Saved as `benchmarks/reports/baseline_hash.json` (regression gate in the test suite, no downloads) and
`baseline_fastembed.json` (manual gate: `make benchmark-semantic`). All configurations of both runs are in
the timestamped reports next to them.

Per slice, semantic mode: table, version, comparison, metadata, OCR 1.00; exact lookup 0.80; visual 0.75;
semantic paraphrase 0.57 (offline 0.29); abstention recall ACL 1.00, unanswerable 0.80.

## Local LLM: Qwen 3.5 4B (Ollama, RTX 4050), same retrieval (BGE-small hybrid + rerank)

| generator | answer acc. | citation precision | page acc. | abstention F1 | unanswerable false answers | p95 |
|---|---|---|---|---|---|---|
| extractive (no LLM) | 0.875 | 0.842 | 1.000 | 0.857 | 1 / 5 | 62 ms |
| Qwen 3.5 4B, prompt v1 | 0.675 | 0.967 | 0.967 | 0.667 | 0 / 5 | 8.8 s |
| **Qwen 3.5 4B, prompt v2** | **0.900** | **0.974** | 0.974 | **0.909** | **0 / 5** | 8.9 s |

Per slice (Qwen v2): table, version, comparison, metadata, OCR 1.00; semantic paraphrase 0.86;
exact id 0.80; visual 0.50 (trends described correctly, values not stated); ACL and unanswerable
abstention recall 1.00. Prompt v1 -> v2 is explained in ADR-006 and was checked on the validation
split before the full run. Baseline: `benchmarks/reports/baseline_fastembed_ollama.json`.

## Real corpus

`golden_real_v1.jsonl` covers 31 public documents (1,892 pages) with 125 questions. Composition,
provenance and scoring rules are in [DATASETS.md](DATASETS.md). Settings: BGE-small, structure chunker,
local index, and the abstention thresholds calibrated on the demo corpus, not recalibrated here.
Ingestion of the full corpus: 1,800 s, about 1 s/page with CPU OCR and embeddings.

```bash
python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --configs "dense,sparse,hybrid,hybrid+rerank,fixed-chunks hybrid+rerank"
```

```bash
python -m benchmarks.runners.run_benchmark --corpus real --embedder fastembed --llm ollama --configs hybrid+rerank --reuse
```

### Current results

| config | Recall@1 | Recall@5 | MRR | nDCG@10 | exact source | answer acc. | citation precision | page acc. | abstention F1 | ACL leaks | p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.425 | 0.703 | 0.555 | 0.600 | 0.980 | 0.278 | 0.346 | 0.554 | 0.300 | 0 | 946 ms |
| sparse (BM25) | 0.371 | 0.629 | 0.487 | 0.538 | 0.990 | 0.227 | 0.327 | 0.487 | 0.281 | 0 | 638 ms |
| hybrid (RRF) | 0.479 | 0.732 | 0.601 | 0.649 | 0.971 | 0.258 | 0.344 | 0.538 | 0.259 | 0 | 275 ms |
| hybrid + rerank | 0.508 | 0.649 | 0.580 | 0.612 | 1.000 | 0.278 | 0.345 | 0.506 | 0.353 | 0 | 390 ms |
| **hybrid + rerank + Qwen 3.5 4B** (default) | 0.508 | 0.649 | 0.580 | 0.612 | 1.000 | **0.505** | **0.840** | **0.898** | 0.447 | **0** | 5.7 s |
| hybrid + rerank + Qwen 3.5 9B (optional) | 0.508 | 0.649 | 0.580 | 0.612 | 1.000 | 0.536 | 0.865 | 0.902 | 0.494 | 0 | 35.2 s |

The first four rows use the extractive generator. "Exact source" means the top-ranked passage comes from a
document the question is about. The Qwen 4B row: p50 1.9 s, measured on an idle machine.

Qwen 9B (`OLLAMA_MODEL=qwen3.5:9b`) is 6.4 GB. Only about 3.5 GB fit in this laptop's 6 GB of VRAM, so
the rest runs on the CPU (p50 9.5 s). The project default stays 4B.

Qwen's results can change by one question between identical runs: GPU inference is not bit-for-bit
reproducible, and on the demo corpus `q_027` flips between 0.875 and 0.900 overall. Differences of one
or two questions are within that noise.

Not re-run after the fixes:
- Fixed-token chunks (before: 0.350 answer accuracy).
- Parent-child chunks: it would mean re-embedding about 13,000 chunks.

Reports: `benchmarks/reports/baseline_real_fastembed{,_ollama}.{json,md}` (4B) and the timestamped
reports next to them. `20261123-*` is the first run. `20261124-1659*` / `20261124-1654*` are the final
4B / extractive runs. `20261124-172511` is 9B.

Per slice with Qwen 4B:

| slice | answer acc. | page acc. | Recall@5 |
|---|---|---|---|
| version | 0.78 | 0.86 | 0.56 |
| exact_lookup | 0.71 | 0.92 | 0.88 |
| semantic | 0.53 | 0.95 | 0.63 |
| ocr | 0.47 | 1.00 | 0.94 |
| table | 0.29 | 0.60 | 0.43 |
| visual | 0.25 | 0.00 | 0.25 |
| comparison | 0.00 | – | 0.00 |

Refusals where refusing is correct:

| slice | Qwen 4B | Qwen 9B | extractive |
|---|---|---|---|
| acl | 6/6 | 6/6 | 6/6 |
| unanswerable | 13/17 (4 false answers) | 15/17 (2 false answers) | 3/17 |

### Improvement round 2: retrieval, reranker, thresholds, model size

The second round tested four steps. Each was chosen on the validation splits only: 31 real questions
(19 scored by keywords) and 12 demo questions.

1. **Prefer the documents named in the question. Kept, `NAMED_DOC_BOOST=0.2`.**
   - Most real questions name their document ("... for AMD", "the NETGEAR distributor agreement"), and
     plain similarity sometimes answered an AMD question from a Pfizer table.
   - `packages/retrieval/targeting.py` treats a title word as a name only when two things hold: few
     accessible titles contain it, and few accessible documents use it in their *text*. So "AMD" is a
     name, while "health" or "business" are not.
   - The named documents are searched separately, so they reach the candidate pool, and are preferred
     in the final order. They are never a filter. Matching only sees titles inside the user's access
     scope, so it cannot reveal anything.
   - Detection on the real questions: the right document in 62 of 80, none in 16, a different document
     in 2. The 2 are NIST questions about 2019 and 2020, where the year selects revision 3 at query time.
   - Validation results: Recall@5 0.58 → 0.63, page accuracy 0.56 → 0.63, answers unchanged. Boosts of
     0.2 and 0.3 scored the same; 0.1 was lower. Demo validation was unchanged.
   - Overall effect: "exact source" went from 0.88 to 1.00 and Recall@5 from 0.629 to 0.649.
2. **Cross-encoder reranker. Rejected.** On real validation, Recall@5 was 0.51 (lexical 0.63), with
   more false refusals and p95 about 5 s.
3. **Abstention thresholds. Unchanged.**
   - `scripts.calibrate_abstention --corpus real` suggested `ABSTAIN_MIN_RERANK=0.25`: one false answer
     fewer on real validation.
   - In offline (`hash`) mode it made two demo paraphrases (`q_005`, `q_006`) refuse, because the
     semantic override that rescues them only exists with BGE.
   - The full real run gave 0.505 answer accuracy with either value, so 0.20 stays.
4. **Qwen 3.5 9B instead of 4B. Optional.**
   - Validation: 0.421 vs 0.368 answer accuracy, 2 vs 4 false answers.
   - Full set: 0.536 vs 0.505.
   - The cost is 3-6x the latency on this laptop, because the model does not fit in VRAM.

Demo corpus after round 2: offline 0.825, BGE 0.875 and Qwen 4B 0.900 (2 of 3 runs; 0.875 in one run,
`q_027`), all as before.

In the non-default configurations, the named-document preference slightly moves rank-1 recall on demo
questions that name a document but whose best passage is elsewhere. For example, BGE dense R@1 went
0.900 → 0.875 with the same answers. The default configuration is unchanged.

### Round 3: a rented GPU (RunPod, NVIDIA A40 48 GB)

Same code, same 31 documents and 125 questions, run on a RunPod pod
([RUNPOD.md](RUNPOD.md)). The laptop's indexed corpus was copied to the pod, so parsing, OCR and chunks
are identical. Choices were made on the validation split only.

**Retrieval on validation (31 questions, extractive generator):**

| embeddings | reranker | Recall@1 | Recall@5 | MRR | page acc. |
|---|---|---|---|---|---|
| bge-small (laptop default) | lexical | 0.49 | 0.65 | 0.62 | 0.65 |
| bge-large-en-v1.5 | lexical | 0.44 | 0.65 | 0.61 | 0.59 |
| Qwen3-Embedding-0.6B | lexical | 0.44 | 0.65 | 0.61 | 0.60 |
| **bge-small** | **bge-reranker-v2-m3 (GPU)** | **0.59** | **0.76** | **0.73** | **0.73** |
| bge-large-en-v1.5 | bge-reranker-v2-m3 | 0.59 | 0.75 | 0.73 | 0.60 |
| Qwen3-Embedding-0.6B | bge-reranker-v2-m3 | 0.59 | 0.71 | 0.72 | 0.64 |

Larger embedding models did not help. The neural reranker did. The earlier MiniLM cross-encoder was
worse than the lexical reranker on this corpus, so the size of the reranker matters.

`bge-reranker-v2-m3` first ran out of GPU memory on long financial tables (8k-token limit, 40 passages
per query). Passages are now clipped to 2,000 characters and scored in batches of 8, which is enough to
judge relevance.

The abstention threshold made no difference between 0.05 and 0.35 with this reranker, so it stays 0.20.

**Answers on validation (19 scored questions):**

| generator + reranker | answer acc. |
|---|---|
| Qwen 4B + lexical (laptop) | 0.368 |
| Qwen 9B + lexical | 0.421 |
| Qwen 27B + lexical | 0.474 |
| **Qwen 27B + bge-reranker-v2-m3, 8 passages** | **0.684** |
| Qwen 27B + bge-reranker-v2-m3, 12 passages | 0.684 (citation precision 0.80 vs 0.86) |

**Final run on all 125 questions** (`benchmarks/reports/20261124-195647_nogit_real_fastembed_ollama_runpod.json`):

| config | Recall@1 | Recall@5 | MRR | answer acc. | validation / test | citation precision | page acc. | abstention F1 | ACL leaks | p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|
| Qwen 27B + lexical (`20261124-185353`) | 0.518 | 0.658 | 0.600 | 0.526 | 0.474 / 0.538 | 0.840 | 0.912 | 0.489 | 0 | – / 22.0 s |
| **Qwen 27B + bge-reranker-v2-m3** | **0.606** | **0.819** | **0.715** | **0.649** | 0.684 / 0.641 | 0.829 | **0.941** | **0.557** | **0** | 7.1 s / 23.1 s |

* **Answers:** 69 given, of which 63 correct, 3 wrong and 1 that should have been a refusal; 2 are
  unscored calculation questions.
* **Refusals where refusing is correct:** unanswerable 16/17, ACL 6/6.
* **The 34 remaining refusals of answerable questions:** model 14, fiscal-period grounding 9,
  unsupported citations 8, low relevance 2, figure 1.
* **Answer accuracy per slice:** version 1.00, metadata 1.00, exact lookup 0.82, comparison 0.67, OCR
  0.65, semantic 0.57, table 0.43, visual 0.25.
* **Example:** "Did AMD report customer concentration in FY22?" is now answered from the revenue note
  ("one customer accounted for 16% of consolidated net revenue", page 12, the gold page). The laptop
  setup answered from the receivables note.
* **Latency:** p95 is dominated by a few long generations of the 27B model; the median is 7 s.

The fiscal-period check (9 refusals) and the visual questions (charts drawn as images) are the clearest
remaining errors.

### Round 4: fixing what was still wrong (25 November 2026)

The 35 questions the pod run got wrong were re-run with their verifier diagnostics
(`benchmarks/reports/runpod_validation/diag_failing_27b_ce.json`). Each claim now records why it was
accepted or rejected.

Most "unsupported citations" were not errors in the answer. They were errors in how the verifier
compared numbers:

| verifier rejection | example | what was wrong |
|---|---|---|
| formatting | "21.6%" vs "21.6" in the table | numbers were compared as strings |
| fiscal labels | "FY2021" became the number "021" | the number pattern started inside a word |
| OCR | "June 27,1986" was read as one number | glued dates were not split |
| copied from the question | "more than 20%" | the user's own number was treated as a new assertion |
| computed values | "25,867 of 66,608, i.e. 38.8%"; "down 3.0 percentage points" | a correct calculation could never pass |
| restated question words | "The case study given under Unit 8 is 'Discrimination in the Workplace Continues'" | the claim's own words were all in the evidence, but the restated words diluted the score |

What changed:

1. **Numbers are compared as values** (`packages/citations/verifier.py`).
   - %, $ and parentheses are formatting.
   - A rounded value matches ("38.8" for 38.83).
   - "FY2021" is the year 2021.
   - Thousands groups must have three digits, so "27,1986" is 27 and 1986.
   - `numbers_in` in `packages/core/text.py` is unchanged; the extractive generator still uses it.
2. **Numbers from the question are allowed.** The user wrote them; repeating them asserts nothing new.
3. **Computed values are accepted only from confirmed operands.** A number missing from the evidence passes
   only if it is a difference, a share (a/b·100) or a percentage change of two numbers that:
   - the answer itself states, and
   - the cited evidence confirms (or the question gives).

   Only precise values qualify (a decimal part, or ≥ 1000), so a small round number cannot match a pair
   by chance. Such claims are marked `verification="computed"`, and the UI shows a "computed" badge.
4. **Lexical support is measured on what the claim adds.**
   - Numbers are no longer counted as words (they are checked by value).
   - When a claim has at least two words that are not in the question, it can also pass on those words
     alone.
   - A claim that only restates the question with an invented title still fails; there is a unit test
     for that.
5. **The fiscal-period check reads the question the right way.**
   - The document title counts, so a "3M 10-Q Q2 2023" page is about Q2 2023.
   - Instructions appended to a question ("If not reported, state 0") no longer dilute the topic.
   - A definition ("Define EBITDA as operating income + depreciation…") still counts, because it names
     the line items on the page. This last point was found on the validation split (`r_022`).
6. **A plain year still in the question must appear in what was retrieved** (text, title or effective
   dates). The 2013 survey cannot answer "...the July-September 2022 tracking survey".
   - Version questions are not affected: the router already turns their year into a date filter.
   - This case (`r_091`) is a test-split question, observed on the laptop run; see the limits below.
7. Smaller fixes from the same reading:
   - "trend" without a chart is no longer a visual question (`r_029`);
   - OCR spacing repair no longer splits surnames ("Kleeberger");
   - the Docker smoke test accepts "72-hour" for "72 hours".

**Results, all 125 questions** (same retrieval as round 3; bge-small + bge-reranker-v2-m3 on the pod,
lexical reranker on the laptop):

| | pod, round 3 | **pod, round 4** | laptop 4B, before | laptop 4B, round 4 |
|---|---|---|---|---|
| answer accuracy | 0.649 | **0.742** | 0.505 | **0.567** |
| validation / test (19 / 78 scored) | 0.684 / 0.641 | **0.842 / 0.718** | 0.368 / 0.538 | 0.421 / 0.603 |
| answers given: correct / wrong / should have refused | 63 / 3 / 1 | **72 / 5 / 1** | 49 / 9 / 4 | 55 / 15 / 5 |
| refusals of answerable questions | 34 | **23** | 43 | 30 |
| abstention F1 | 0.557 | **0.647** | 0.447 | 0.507 |
| citation precision | 0.829 | 0.805 | 0.840 | 0.779 |
| page accuracy of citations | 0.941 | 0.924 | 0.898 | 0.847 |
| claims accepted as computed | – | 4 | – | 1 |
| ACL leaks | 0 | 0 | 0 | 0 |
| latency p50 / p95 | 7.1 s / 23.1 s | 7.0 s / 23.8 s | 1.9 s / 5.7 s | not comparable* |

Reports:
- pod: `benchmarks/reports/20261125-131843_nogit_real_fastembed_ollama_runpod.json`;
- laptop: `benchmarks/reports/20261125-125550_nogit_real_fastembed_ollama.json`.

\* A game was using the laptop GPU at 90-98% during that run, so its latency (p95 33.6 s) does not
describe the system. The earlier clean measurement is 1.9 s / 5.7 s.

* **On the pod, 9 scored questions were gained and none lost** (`r_002`, `r_003`, `r_010`, `r_013`,
  `r_028`, `r_029`, `r_061`, `r_090`, `r_105`).
  - Answer accuracy per slice: table 0.43 → 0.64, semantic 0.57 → 0.70, OCR 0.65 → 0.71, exact lookup
    0.82 → 0.88. Version, metadata and ACL stay at 1.00, comparison at 0.67, visual at 0.25.
  - Refusals of answerable questions: model 14, fiscal-period grounding 4 (was 9), unsupported
    citations 3 (was 8), low relevance 2.
  - Of the given answers, 90% are correct (72/80), as in round 3 (63/69).
* **The new wrong answers are reading errors, not numbers let through.** On the pod, `r_032` cites
  correct percentages but names the wrong region; `r_021` and `r_100` misread the page. None of them
  relies on a number that is missing from its evidence.
* **On the laptop the trade-off is less favourable.** Correct answers rose by 6, but wrong ones rose by 6
  too:
  - 3 NIST comparison questions (`r_070`, `r_073`, `r_074`) that 4B had refused before were now
    answered, with rev 3 / rev 4 mislabelled as "revision 1 / 2";
  - `r_006` states the correct cash-flow numbers but draws the wrong conclusion from them. It used to be
    rejected only because of number formatting;
  - `r_090` is a partial list (the wrong "18%" claim was removed);
  - `r_100` is an OCR misread.

  A stricter verifier was hiding some of the 4B model's reasoning errors. The 27B model makes far fewer.
* **The year check (point 6) made no difference on the pod.** The run with it
  (`20261125-131843`) and the run without it (`20261125-125249`) have identical outcomes for all 125
  questions: the 27B model already refused `r_091`. It targets the laptop's false answer on `r_091`,
  but the laptop was not re-run with it (the GPU was busy).

**Limits.** The diagnosis read the failures of both splits, so the test-split gain is optimistic by an unknown amount, as in round 1. Every change is a general rule (formatting, arithmetic, question reading),
nothing is keyed to a question, and the gains on the validation split (0.684 → 0.842) and on the test
split (0.641 → 0.718) point the same way. Each result is from one run; Qwen can vary by a question or
two between runs.

### Round 5: charts (25 November 2026, pod)

After round 4, chart questions were the weakest slice (0.25). Three of the four failed, each for a
reason text extraction cannot fix:

| question | the page | why it failed |
|---|---|---|
| `r_096` Germanwings tweets | line chart in an image-only slide | OCR gives the values (201089) and the times (13:51 CET) as separate lines; which value goes with which time is lost |
| `r_101` LinkedIn income | infographic in an image-only slide | OCR separates "44%" from "> $75K"; the model paired 50% with > $75K |
| `r_114` Godfrey pie chart | pie charts drawn as vector graphics in a native PDF | not detected as a figure, and the labels ("Year 1981-82") are outlines, not text, so search could not find the page |

The local Qwen 3.5 27B has the `vision` capability. On these three images it transcribed every value
with its label ("13:51 CET: 201089", "> $75K: 44%", "Year 1981-82: Cigarettes 86"), in 7-18 s per chart
(`benchmarks/reports/runpod_validation/`).

What changed:

1. **Charts drawn as vector graphics become figures** (`chart_regions` in `packages/parsing/pdf.py`).
   - A region qualifies if it is a cluster of drawings covering 2-90% of the page, with fills in at
     least two colors or many curves.
   - Regions inside detected tables and raster figures are skipped.
   - Their text stays in the text layer, since a region is only a guess.
   - On the corpus this finds the Godfrey and Pew charts, and also 11 shaded regions that are not
     charts (mostly 10-K tables).
2. **A vision model reads charts while the document is indexed** (`packages/figures/reader.py`,
   `FIGURE_READER=ollama`, off by default).
   - Every figure crop and every OCR page is sent once to the model, which returns whether it holds a
     chart, its type, title and every label with its value.
   - A chart reading becomes the figure's text: searchable, citable with the figure's page and bbox,
     and checked by the citation verifier like any passage.
   - A vector region the model says is not a chart is dropped.
   - An OCR page holding a chart gets a page-wide figure element.
   - Readings are cached by image hash (and prompt, since 21 December), and a failure never fails ingestion.
3. **Readings are labelled as readings.**
   - Chunks carry `read_by=<model>`.
   - Claims supported only by chart readings are marked `verification="chart_reading"`.
   - The UI shows "chart read by qwen3.5:27b" on the evidence and "read from chart" on the answer.
   - Figure images sent to the model at answer time no longer bypass the verifier when the figure
     has a reading to check against.
4. **Two question-reading fixes found on the chart questions:**
   - Coverage and the year check (round 4) ignore instruction sentences. "Format the years in a list
     like ['2006', '2007', '2011']" made `r_114` refuse for lack of the years 2006, 2007 and 2011.
   - The verifier reads chart symbols as words: ">" is "greater", "<" is "less", "%" is "percent".
     "44% have an income greater than $75K" is supported by "> $75K: 44%".
5. **Rebuilding an existing index:** `python -m scripts.rebuild_index --reparse` re-processes every
   document from its original file and resumes after an interruption. `PIPELINE_VERSION` became p2 (p3 in round 6, p4 on 21 December).
   - On the pod it took 58 minutes for the 31 documents.
   - The model read about 185 images (91 of them in the Lenovo manual, none a chart) and found 26
     charts: Godfrey 4, Pew 7, Germanwings 4 slides, social-media metrics 6 slides, American Express
     3, AMD 1, Florida 1.
   - Log: `benchmarks/reports/runpod_validation/reparse_with_chart_reading.log`.

**Results, all 125 questions on the pod**
(`benchmarks/reports/20261125-165120_nogit_real_fastembed_ollama_runpod.json`):

| | round 4 | **round 5 (charts)** |
|---|---|---|
| answer accuracy | 0.742 | **0.763** |
| validation / test | 0.842 / 0.718 | 0.842 / **0.744** |
| chart (visual) questions, 4 in total | 1/4 | **2/4** |
| OCR questions | 0.71 | **0.76** |
| answers: correct / wrong / should have refused | 72 / 5 / 1 | **74 / 6 / 1** |
| refusals of answerable questions | 23 | **20** |
| abstention F1 | 0.647 | **0.677** |
| Recall@1 / Recall@5 / MRR | 0.606 / 0.819 / 0.715 | 0.616 / 0.828 / 0.725 |
| citation precision / page accuracy | 0.805 / 0.924 | 0.812 / 0.927 |
| ACL leaks | 0 | 0 |
| latency p50 / p95 | 7.0 s / 23.8 s | 7.3 s / 29.9 s |

* **2 questions gained and none lost** (72 to 74 of 97, within the run-to-run variance noted above).
  - `r_101` is now answered from the chart reading ("44% … greater than $75K").
  - `r_059`, an OCR question, gained because re-parsing applied the round-4 OCR fix for surnames
    ("Steven R. Kleeberger") to the real index for the first time.
* **The other two chart questions are answered as their charts show, but scored wrong:**
  - `r_096`: the answer is "13:51 CET". On the chart, 201,089 tweets is the fourth point, under
    13:51 CET, so the count had already passed 200,000 then. The dataset says 14:04 CET (one point
    later). The label was not changed.
  - `r_114`: the answer is "1981-82 and 2001-02 (EST)", which are the years printed on the pie charts.
    The scorer looks for 1981, 1982, 2001 and 2002 as separate words, and the model ignored the
    requested list format. The scorer was not changed.
* **Validation did not move (16/19).** Of the 4 chart questions, only `r_114` is in the validation
  split. The two question-reading fixes in point 4 were found on validation (`r_114`) and on test
  (`r_101`).
* **Latency.** The median rose by 0.2 s. The p95 rise comes from a few long generations that vary
  between runs, and from questions now answered instead of refused early. Chart reading happens once,
  at indexing time, not per question.

**Limits.**
- Chart readings are the model's transcriptions, not printed text. They are checked for internal
  consistency (claims must match the reading), not against the pixels, and are labelled so.
- Chart reading with the 4B model on the laptop was not measured; `FIGURE_READER` stays off by default. Instead, the pod's rebuilt index was copied to the laptop
  (`scripts/runpod/pull_index.sh`; the copy of the previous laptop index was deleted later): the laptop
  benchmark index now holds the 27B chart readings. The laptop results above were measured before
  that copy and were not re-run.
- The pod's UI data directory (`.data/real_app`) was not rebuilt either: only the benchmark index
  reads charts. To use charts in the UI, run `python -m scripts.rebuild_index --reparse` there.

### Repeat run (28 November 2026, pod)

The round 5 configuration was run again with the current code on a new pod (`benchmarks/reports/20261128-213443_nogit_real_fastembed_ollama_runpod.json`). The code that
produces answers was byte-identical to the 25 November run, and so were the index (1,466 files, same
SHA-256) and the question set. The model was downloaded again; Ollama reports the same
`qwen35-validation-20261004:27b-q4`, Q4_K_M, 26.9B, but the earlier file digest was not recorded.

| | 25 November | 28 November |
|---|---|---|
| answer accuracy | 0.763 (74/97) | 0.763 (74/97) |
| validation / test | 16/19, 58/78 | 16/19, 58/78 |
| Recall@5 | 0.828 | 0.828 |
| citation precision / page accuracy | 0.812 / 0.927 | 0.811 / 0.928 |
| false answers / ACL leaks | 1 / 0 | 1 / 0 |
| latency p50 / p95 | 7.3 s / 29.9 s | 4.8 s / 17.4 s |

Retrieval metrics are identical for all 125 questions. 14 answers are worded differently; the only
changed outcome is `r_022` (a calculation question, not scored), now answered instead of refused.
Two runs are not a variance estimate, but on this configuration the scored outcome did not move.
Latency varies much more than accuracy.

### Round 6: the 23 remaining errors (2 December 2026, pod)

The 28 November run got 23 of 97 scored questions wrong. Each one was traced through the pipeline
(where the gold page was in the dense, lexical and reranked lists, what the evidence pack held, what
the model answered and why the verifier rejected it). The causes, and what changed:

| cause found | example | change |
|---|---|---|
| a large table is indexed as row groups; the model saw only the group that matched | Pfizer revenue by region: the "Developed Rest of World, (74)%" row was in another group, so the model picked the wrong region | when a row group is retrieved, the evidence gets the whole table (up to 6,000 characters); the table's other groups leave the list (`_complete_tables` in `packages/retrieval/service.py`) |
| a page made only of headings produced no chunk | Florida DOH cover ("Rick Scott, GOVERNOR") and the "Version 1.3, Revised May 2016, Produced by" page were not in the index | such a page becomes one chunk of its headings (structure chunker version 3; 9 pages in the corpus) |
| text drawn as vector outlines has no text layer | Godfrey Phillips page with the board of directors and the bankers | a page with under 80 characters and at least 300 vector paths goes to OCR (`PIPELINE_VERSION` p3; 1 page in the corpus) |
| the fiscal-period check wanted the question's topic words in the passage | "worst topline performance for MGM during FY2022": the page says "MGM China revenue decreased 44%" | a document whose title names the period ("MGM Resorts Q4 and FY2022 Earnings Release") grounds every passage in it |
| the lexical coverage check refused passages the neural reranker judged relevant | same MGM question (rerank score 0.36) | with the cross-encoder, a top score of at least 0.3 counts as relevant, like a strong dense similarity already did |
| a page the question points at could not be found by its words | "the governor mentioned on the first page", "the court noted on the cover page" | the router reads "first / cover / title page" and "page N" (digits or words); those pages get the same preference as a named document and count as relevant |
| OCR loses the layout of scanned pages | Godfrey: bankers and directors in two columns read line by line; FUNSD forms; a tweet on an image-only slide | the vision model also gets the scanned page behind the top passages (at most 2 pages); claims citing it are checked against the OCR text of that whole page |
| the verifier rejected correct answers | "Data Center had the highest proportional increase, 64%"; "the court noted on the cover page is the Superior Court" | ranking words ("highest", "largest") and words that point at the document ("cover", "page", "noted") are not treated as facts to support; word forms are compared by root ("increase" / "increased"); a year range "1981-82" also names 1982; a number the claim adds counts as new content when it shares an evidence sentence with the claim's new words |
| the model listed details instead of the answer, refused to compute, ignored the requested format | "topic of UNIT 14" answered with its learning outcomes | prompt rules: answer what is asked first, compute differences and percentages from cited numbers, compare every row for "which ... most" questions, use the requested format, read OCR text and scanned pages as forms |
| 3 gold pages were ranked by the reranker but outside its pool of 40 | Boeing cyclicality, PepsiCo geographies, Amex card member retention | the GPU reranker reads 80 passages (`FUSION_CANDIDATES=80` in `scripts/runpod/env.runpod.example`; the laptop default stays 40) |

**How the reranker settings were chosen.** The cross-encoder scores of the 80 best first-stage
passages were saved once for every question (98 single-scope questions), and the final order was
recomputed offline for pool sizes 40, 60 and 80 and for blends of the reranker score with the
first-stage score (weights 0.1 to 1.0). The simulation matched the pod's Recall@10 on 92 of the 98
questions; 3 of the 6 differences are pages the new chunker and OCR added, the other 3 come from how it
approximates the named-document candidates. A pool of 80 put the gold page in the evidence for 3 more
questions and dropped it for 1 (which stayed correct). No blend weight put the gold page in the
evidence more often than the reranker alone, so the blend was not added (the same blend had been
rejected in round 2). The other changes have no tuned parameter. The 0.3 threshold changes nothing for
the 17 unanswerable questions: none has a top rerank score between 0.17 and 0.76, and the 7 above 0.76
already passed the coverage check before; 6 of them are refused by the model itself, the seventh is
`r_094`, the false answer that was already there.

**Re-indexing.** On the pod: `python -m scripts.rebuild_index --reparse --only <Godfrey version>`
(the new `--only` option; 3 minutes, chart readings reused from the cache), then `--rechunk` for the
new chunker. The other documents were not re-parsed: the OCR rule changes no other page of the corpus.

**Results, all 125 questions on the pod** (Qwen 3.5 27B, bge-reranker-v2-m3, settings in
`benchmarks/reports/runpod_validation/pod_env_20261202.txt`). The fixes were added in three steps, each
measured on all questions:

| | 28 November | step 1: tables, pages, OCR, prompt, pool 80 | step 2: verifier words, page references, reranker relevance, page images | **step 3: claims checked against the whole scanned page** | repeat of step 3 | final code |
|---|---|---|---|---|---|---|
| report | `20261128-213443` | `20261202-153755` | `20261202-160139` | **`20261202-162225`** | `20261202-165636` | `20261202-173401` |
| answer accuracy | 0.763 (74/97) | 0.835 (81/97) | 0.897 (87/97) | **0.907 (88/97)** | 0.907 (88/97) | 0.907 (88/97) |
| validation / test | 16/19, 58/78 | 16/19, 65/78 | 16/19, 71/78 | **16/19, 72/78** | 16/19, 72/78 | 16/19, 72/78 |
| Recall@1 / Recall@5 / Recall@10 | 0.616 / 0.828 / 0.873 | 0.665 / 0.873 / 0.917 | 0.675 / 0.873 / 0.917 | **0.675 / 0.873 / 0.917** | same | same |
| citation precision / page accuracy | 0.811 / 0.928 | 0.832 / 0.944 | 0.844 / 0.945 | **0.845 / 0.946** | same | same |
| refusals of answerable questions | 19 | 13 | 11 | **10** | 10 | 10 |
| false answers / ACL leaks | 1 / 0 | 1 / 0 | 1 / 0 | **1 / 0** | 1 / 0 | 1 / 0 |
| latency p50 / p95 | 4.8 s / 17.4 s | 5.9 s / 18.4 s | 6.8 s / 18.5 s | **6.9 s / 18.7 s** | 6.8 s / 18.5 s | 6.8 s / 18.5 s |

* **14 questions gained, none lost** against 28 November. Step 1 gained `r_008`, `r_012`, `r_017`,
  `r_020`, `r_031`, `r_032`, `r_084`, `r_104` and lost `r_117` (a correct answer the verifier rejected);
  step 2 gained `r_005`, `r_027`, `r_056`, `r_085`, `r_107` and `r_117` back; step 3 gained `r_064`.
* **Per slice:** semantic 0.70 → 0.90, table 0.64 → 0.86, OCR 0.76 → 0.94, exact lookup 0.88 → 1.00;
  version, metadata and ACL stay at 1.00, comparison at 2/3 and visual at 2/4.
* **The repeat run** (same pod, same code) gave the same retrieval and the same answer, word for word,
  for all 125 questions. The 25 and 28 November runs on different pods also gave the same scored
  outcome. Two runs are not a variance estimate.
* **Final code.** Re-running the demo corpus with Qwen 4B afterwards showed one more verifier gap, from
  round 4: "The minimum length for passphrases is 14 characters" was rejected because "14 characters"
  adds only one word to the question. A number the claim adds now counts as new content when one
  evidence sentence holds it together with the claim's new words (so "Gaming ... 64%" is still
  rejected when 64% belongs to Data Center). The final code was run once more on the pod
  (`20261202-173401`): the same retrieval, answers and claim verdicts for all 125 questions, 0.907.
* **Costs.** The median latency rose from 4.8 s to 6.9 s: scanned pages are sent as images, and 10
  more questions are answered instead of refused (an answer takes longer than a refusal). Table
  Recall@5 fell from 0.84 to 0.79 (`r_021`'s page moved from the top 5 to the top 10) while table
  answer accuracy rose.

**Still wrong (9 of 97).**

| question | why |
|---|---|
| `r_014` Boeing legal proceedings, `r_016` Boeing customers, `r_047` Inktomi agreement term | retrieval: the gold page is not in the top 10 after reranking (for `r_014` it is first in the dense list, the reranker moves it down) |
| `r_070` NIST minimum password length, rev 3 vs rev 4 | retrieval in the two-version comparison path |
| `r_021` PepsiCo restructuring costs | the question asks for costs "directly outlined in the income statements", or 0; the model answers 0 and 347 (both rejected by the verifier), the reference takes 411 from the restructuring note |
| `r_093` RoHS table of the ThinkPad manual | the table is in Chinese; the English answer ("lead (Pb)") cannot be checked word by word |
| `r_100` "Which account tweets #WednesdayWisdom?" | the model now answers "@Target" from the slide image, but the claim adds only one word ("Target") to the question's; with fewer than two new words the verifier scores the whole claim, and the question's words are not on the slide as written |
| `r_114` years on the Godfrey pie chart | the model writes "1981-82 and 2001-02" instead of the requested list, so "1982" and "2002" are not in the answer |
| `r_096` Germanwings tweets | answered as the chart shows (13:51 CET), the dataset says 14:04 CET; the label was not changed |

The one false answer is still `r_094` (a MMLongBench-Doc "Not answerable" question on the ThinkPad
manual, answered "SC").

**What this number is.** All the changes come from reading the 23 failures of the 28 November run, and
they were measured on the same 125 questions. The validation split did not move (16/19); all 14 gains
are on the test split, which therefore no longer measures unseen questions (it already did not after
round 4). So 0.907 is a development-set result: it shows what the system does on these documents after
fixing what it got wrong, not what it would score on new questions. No question answered correctly before
was lost.

**Evaluation content quoted in the prompts of these runs.** The changes to retrieval, parsing and
verification are general rules, but the prompts used until 2 December quoted the evaluation documents:

- Answer prompt: "UNIT 14: Using Financial Information" is the answer to `r_104`, one of the 14 gained
  questions, so that gain does not count as evidence: without it the result is 87/97 (0.897), and 71/78
  on the test split. "1981-82" written as ['1981', '1982'] is half of the answer to `r_114`, still wrong.
- Chart-reading prompt (since round 5): "Year 2001-02: Cigarettes 65" and "13:51 CET: 201089" are values
  printed on two charts of the corpus. The questions about them, `r_114` and `r_096`, are both scored
  wrong, so no point came from it.

Both prompts were replaced and the corpus measured again: the score is the same, see
[Neutral prompts, measured again](#neutral-prompts-measured-again-22-december-2026-pod).

A held-out number needs questions nobody has looked at. MMLongBench-Doc and FinanceBench have 77 more
annotated questions on these same documents that were never used (71 and 6), the natural next test
set.

### Neutral prompts, measured again (22 December 2026, pod)

On 21 December the answer prompt and the chart-reading prompt got neutral wording, with nothing taken
from the evaluation documents. A unit test (`test_the_prompts_quote_no_evaluation_question`) now fails
when a prompt shares text or numbers with a question or its answer, and chart readings are cached per
prompt, so a changed prompt no longer returns the old ones (`PIPELINE_VERSION` p4). The prompts were
fixed before the run, the 125 questions were run once, and nothing was changed afterwards. Same model
file, Ollama version (0.40.19) and settings as on 2 December.

| | 2 December, final code | **22 December, neutral prompts** |
|---|---|---|
| report | `20261202-173401` | **`20261222-160200`** |
| answer accuracy | 0.907 (88/97) | **0.907 (88/97)** |
| validation / test | 16/19, 72/78 | **16/19, 72/78** |
| Recall@1 / Recall@5 / Recall@10 / MRR | 0.675 / 0.873 / 0.917 / 0.781 | **0.665 / 0.873 / 0.917 / 0.776** |
| citation precision / page accuracy | 0.845 / 0.946 | **0.849 / 0.946** |
| refusals of answerable questions / abstention F1 | 10 / 0.800 | **10 / 0.800** |
| false answers / ACL leaks | 1 / 0 | **1 / 0** |
| latency p50 / p95 | 6.8 s / 18.5 s | **6.9 s / 18.9 s** |

* **The same 88 questions are right and the same 9 wrong**; 20 answers are worded differently. `r_104`
  is right without the example ("The topic of UNIT 14 is Using Financial Information and Accounting"),
  so the score does not depend on it.
* **Retrieval changed for one question:** the page of `r_096` moved from first to second place, which
  explains the lower Recall@1 and MRR.
* **Chart readings.** The model read all 186 images again and found 23 charts (26 before). Two
  unlabelled bar charts get no reading, two slides no longer count as charts, and one drawing of the
  Lenovo manual now does. In 8 documents a reading changed; only those were re-parsed (14 minutes).
  Some readings are worse: on one Pew chart the values lost their groups ("Net: 48, Non-Users: 25").
  No scored answer changed because of it, and the prompt was not tuned for it.
* **Demo corpus, Qwen 3.5 4B on the laptop:** 0.875, as before
  (`benchmarks/reports/20261221-200936_nogit_fastembed_ollama.json`).
* **Latency of version comparisons, fixed after this run.** The three NIST rev 3 vs rev 4 questions
  (`r_070`, `r_073`, `r_074`) took 34-40 s here, three of the four slowest answers, because matching the
  sections of two long versions compared every pair of texts in full. `align` in
  `packages/evidence/diff.py` now skips the pairs that cannot match. On the laptop, without a language
  model, `r_070` went from 35.5 s to 3.5 s; the other two now take 5 s. The result does not change:
  old and new code gave identical output on 418 document pairs (38,408 changes). The latencies in the
  table are the measured ones, from before this fix.
* It is still a development-set result, for the reasons given in round 6.

### Progress on the real corpus (Qwen 3.5 4B, hybrid + rerank)

| | first run | after the fixes | after round 2 |
|---|---|---|---|
| answer accuracy | 0.464 | 0.484 | **0.505** |
| validation / test split | 0.316 / 0.500 | 0.368 / 0.513 | 0.368 / 0.538 |
| top passage from the right document | 0.853 | 0.882 | **1.000** |
| Recall@5 / MRR | 0.608 / 0.542 | 0.629 / 0.565 | 0.649 / 0.580 |
| false answers | 5 | 5 | 4 |
| refusals of answerable questions | 50 | 44 | 43 |
| p95 latency | 70.5 s (memory-starved) | 10.1 s | 5.7 s |

Round 2 improved retrieval clearly but answers only modestly. On the validation split, answer accuracy
did not move in round 2; the gain is on the test split and is within a few questions. The remaining
refusals are mostly Qwen declining because the retrieved pages do not hold the answer (24), plus claims
the verifier could not support (6).

### Before and after the fixes (hybrid + rerank)

| | extractive, before | extractive, after | Qwen, before | Qwen, after |
|---|---|---|---|---|
| answer accuracy | 0.278 | 0.289 | 0.464 | **0.484** |
| on the validation split (19 scored) | – | – | 0.316 | 0.368 |
| on the test split (78 scored) | – | – | 0.500 | 0.513 |
| Recall@5 | 0.608 | 0.629 | 0.608 | 0.629 |
| answers given | – | – | 57 (45 correct, 7 wrong, 5 false) | 63 (47 correct, 10 wrong, 5 false, 1 calculation question not scored) |
| refusals of answerable questions | 32 | 17 | 50 | 44 |
| citation precision | 0.363 | 0.341 | 0.904 | 0.851 |

The first run (before) found five causes. What was done about each:

1. **Required-term grounding blocked fiscal labels (19 refusals). Fixed.** "FY22" and "Q2" had to appear
   literally in the evidence, but 10-K filings write "2022" or "fiscal 2022". `term_variants` now accepts
   FY22 = FY2022 = fiscal 2022 = 2022, and Q2 = second quarter. A quarter never accepts a bare year, so a
   Q2 passage still cannot answer a Q3 question. 6 refusals remain, where the year is not in the top
   passages at all.
2. **A year in the question acted as a version filter. Fixed.** "...September 30, 2013 tracking survey"
   set `as_of` to 2013, before the report took effect in 2014, so nothing was retrieved (`r_090`). A date
   inferred from the question now only chooses between versions of a multi-version document. An
   explicit `as_of` stays strict. Both cases are in `tests/integration/test_temporal_scope.py`.
   - Trade-off on the demo corpus: "What did the security policy require for MFA in 2025?" (`q_032`)
     now also sees single-version documents dated 2026.
   - In offline mode, the dense-only and hybrid-only configurations lose it: dense answer accuracy
     0.825 → 0.800.
   - The default configuration and all semantic-mode results are unchanged.
3. **Extractive table answers had empty values (9 answers). Fixed (now 0).** Cell selection skips the
   "$" and spacer columns of SEC tables.
4. **Retrieval on long documents. Partly fixed.**
   - Detected tables start at their first data row, so a table chunk did not say which statement or
     year it was. The structure chunker (version 2; version 3 since round 6) prefixes a table that has no "Table N:" caption
     with the text printed just above it, e.g. "Consolidated Statements of Cash Flows, Year Ended
     December 31, 2022 ...". On table questions, Recall@5 went from 0.32 to 0.38 and Qwen accuracy from
     0.14 to 0.21.
   - Blending the reranker score with the hybrid order was tried on the validation splits only
     (weights 0.25 / 0.5 / 0.75). Recall@5 rose a little, but MRR and answer accuracy did not, and the
     demo corpus did not change. The blend was dropped.
5. **Model abstentions. Not changed.** Of Qwen's 21 refusals in the first run, 9 had no relevant page
   retrieved at all, so refusing was correct. 3 more had the page only at ranks 6-10. After the fixes,
   26 refusals come from Qwen and 6 from unsupported citations: questions that are no longer blocked
   early now reach the model with incomplete evidence. The prompt was not tuned, because the evidence
   points to retrieval, not to the prompt.

**Limits of this comparison.** The causes were found by reading the failures of the whole first run,
test split included, so the "after" numbers are optimistic by an unknown amount. The fixes are general (date
handling, fiscal-period synonyms, table titles) and nothing was tuned per question. The only choice tuned
on data, the blend weight, was evaluated on the validation splits only and then dropped. The abstention
thresholds are still the ones calibrated on the demo corpus.

**Where the remaining errors are.** After round 2, the right document is found for every question, but
the right page is in the top 5 for only 65% of them. Inside a 10-K, dozens of similar tables compete.
For example, "Did AMD report customer concentration?" retrieves the AMD receivables note (18% of
receivables) instead of the revenue note (16% of revenue).

## Load

In-process, offline providers, SQLite + local index, 8 concurrent clients, response cache disabled:

| scenario | queries/s | p50 | p95 | p99 | errors |
|---|---|---|---|---|---|
| queries only (20 s) | 67.9 | 82 ms | 130 ms | 167 ms | 0 |
| queries + continuous ingestion in the same process (30 s, 20 PDFs, 1.5 s each) | 24.3 | 255 ms | 389 ms | 464 ms | 0 |

Docker Compose stack over HTTP (PostgreSQL, Qdrant, MinIO, Redis, one API process, one worker,
semantic mode, response cache disabled, same laptop):

| scenario | queries/s | p50 | p95 | p99 | errors |
|---|---|---|---|---|---|
| queries only (30 s) | 13.8 | 403 ms | 729 ms | 1053 ms | 0 |
| queries + uploads processed by the worker container (30 s, 7 PDFs, 4.3 s each end-to-end) | 8.2 | 740 ms | 1370 ms | 1623 ms | 0 |

The stack is slower than the in-process run because every query pays HTTP + PostgreSQL + Qdrant
round-trips and the semantic answer layer embeds evidence sentences (BGE-small on CPU, one process).
With the response cache on (default 120 s) repeated questions are served at ~88 queries/s - that number
measures the cache, not retrieval, so it is not used as a headline.

The second row is the argument for running ingestion in separate worker processes (as the Compose stack does): parsing/OCR competes with query serving for the same CPU and GIL. Separate
containers on one laptop still share CPU (8.2 vs 13.8 queries/s above); the isolation pays off when
workers run on their own nodes/replicas.

### Known failures (kept visible on purpose)

* Paraphrases: semantic retrieval finds the passage, but the extractive generator picks a neighbouring
  sentence (`q_001`, `q_006`) or nothing (`q_004` offline). An LLM generator is the intended fix.
* `q_029` raster line chart: the trend exists only as pixels. The system retrieves and cites the right
  figure but cannot read it offline; a vision-capable Qwen 3.5 receives the crop at answer time, and
  `FIGURE_READER=ollama` reads charts at indexing time (round 5).
* `q_011` "Who owns SEC-POL-014?": "owns" vs "Owner" defeats the required-term grounding check.
* `q_044` "chief executive of Nimbus Cloud": a false answer — generic sentences about Nimbus pass both
  the lexical and the semantic checks. The only remaining false answer in the unanswerable slice.
