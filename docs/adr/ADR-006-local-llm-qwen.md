# ADR-006: Local LLM - Qwen 3.5 4B via Ollama (no paid model APIs)

**Status:** accepted

## Context
The project must not depend on purchased/hosted model APIs. Answers must still be generated from
evidence with per-claim citations, visual questions need a model that can read figure crops, and
everything has to run on the development laptop (RTX 4050, 6 GB VRAM, 16 GB RAM).

## Decision
* **Generator / query-router LLM: Qwen 3.5 4B** (`qwen3.5:4b`, Q4_K_M GGUF, 3.3 GB) served by
  **Ollama** on the host GPU. Capabilities reported by Ollama: completion, vision, tools, thinking.
* Integration through Ollama's HTTP API (`/api/chat`) with **schema-constrained decoding**
  (`format` = the answer JSON schema): every claim carries evidence ids, or the model abstains.
  Same prompt contract (`packages/generation/prompts.py`) and the same citation verifier as any
  other generator; temperature 0; thinking off (short extraction tasks, latency budget).
* **Vision**: figure crops retrieved for a visual question are attached as images. Claims that cite
  only such figures are accepted as `verification="visual"` (read from pixels, not checkable against
  text) and shown that way, instead of being silently treated as text-verified. Since round 6, the
  scanned pages behind the top three passages (at most two) are attached too, because OCR loses their
  layout (columns, form fields, posts on a slide); claims citing them are still checked against the
  page's OCR text.
* **Fallbacks**: if Ollama is unreachable or times out, the query is answered by the offline
  extractive generator and the response says so (`model = "extractive (fallback: ...)"`,
  `citation_report.generator_fallback`). `/health` reports the LLM separately.
* Embeddings (BGE-small) and OCR (PP-OCR) were already local ONNX models; with this decision the whole
  pipeline runs without any paid service. There is no hosted-LLM provider in the code.

## Alternatives
* **Extractive only (no LLM)**: cannot hallucinate and is the default in the tests, but misses paraphrases and
  cannot read raster charts.
* **Qwen 3.5 9B** (already present on the machine): better reasoning, but 6.6 GB does not fit in 6 GB
  VRAM next to the OCR/embedding models without CPU offload; 4B fits fully on the GPU.
* **llama.cpp / vLLM directly**: more control, more operational surface; Ollama gives model management,
  GPU offload and JSON-schema decoding with one HTTP endpoint.

## Evidence (golden dataset v1, 51 questions, BGE-small hybrid + rerank, same retrieval)

| generator | answer acc. | citation precision | page acc. | abstention F1 | false answers (unanswerable) | p95 |
|---|---|---|---|---|---|---|
| extractive (no LLM) | 0.875 | 0.842 | 1.000 | 0.857 | 1 of 5 | 62 ms |
| Qwen 3.5 4B, prompt v1 | 0.675 | 0.967 | 0.967 | 0.667 | 0 of 5 | 8.8 s |
| **Qwen 3.5 4B, prompt v2** | **0.900** | **0.974** | 0.974 | **0.909** | **0 of 5** | 8.9 s |
| Qwen 3.5 4B, prompt v3 (2 Dec, `20261202-171809`) | 0.875 | 0.974 | 0.974 | 0.909 | 0 of 5 | 7.0 s |
| Qwen 3.5 4B, prompt v3, neutral examples (21 Dec, `20261221-200936`) | 0.875 | 0.974 | 0.974 | 0.909 | 0 of 5 | 6.6 s |

Prompt v1 over-abstained (exact-id lookups 0/5): the schema made the model decide `abstain` before
writing claims, passages did not carry their document ids, and the verifier rejected claims that used
the version/date metadata the model had been given. v2 fixes those three things (decision field last,
`context` attribute with document ids, verifier sees the same metadata) and an abstain rule that only
fires when no passage answers. The change was checked on the 12-question validation split first
(7/9 -> 9/9 correct, 0 false answers) before the full run.

Remaining gaps: raster charts are described qualitatively ("consistent upward trend") without the
values the golden answers ask for; one paraphrase (`q_006`) is still declined. Latency is the price:
~9 s p95 per answer on an RTX 4050 laptop GPU versus 62 ms extractive.

Prompt v3 (round 6, written for the 27B model on the real corpus; EVALUATION.md) adds rules: answer
what is asked first (a name, title, date or amount as written), use the format the question asks for,
compute differences and percentages from cited numbers, compare every row before "which ... most",
and read OCR text and scanned page images as forms. With the 27B model on the real corpus it is part of
the 0.763 → 0.907 change. Two of its examples came from evaluation questions (`r_104`, `r_114`) and
were replaced by neutral ones on 21 December; measured again, the score is still 0.907 (EVALUATION.md,
"Neutral prompts"). On the demo corpus the 4B model scores 0.875 with it (the five 24 November
runs with v2 gave 0.875–0.900): `q_039` is gained and `q_033` lost ("How long did passwords have to
be in 2024?" is now answered with the rotation period, "every 90 days", instead of the minimum length).

## Consequences
* No per-token cost (`cost_usd = 0`); the cost is local GPU time - latency is reported instead.
* Ollama must run on the host (`ollama serve` or the Ollama app; `ollama pull qwen3.5:4b`). Containers
  reach it at `host.docker.internal:11434`.
* Small-model answers are verified like any other; the benchmark reports Qwen separately from the
  extractive generator so the trade-off stays visible (see EVALUATION.md).
