# Benchmark report - 2026-11-24T16:43:36+00:00

git `None` | dataset `golden_v1:09ccb405493a` | 51 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.974 | 0.974 | 0.909 | 0 | 2463.670 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 6 | - | - | - | - | 1.000 | 0 |
| comparison | 4 | 1.000 | 1.000 | 0.750 | 1.000 | 0.000 | 0 |
| exact_lookup | 5 | 1.000 | 1.000 | 0.800 | 1.000 | 0.000 | 0 |
| metadata | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| ocr | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| semantic | 7 | 1.000 | 1.000 | 0.857 | 1.000 | 0.000 | 0 |
| table | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| unanswerable | 5 | - | - | - | - | 1.000 | 0 |
| version | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| visual | 4 | 1.000 | 1.000 | 0.500 | 0.750 | 0.000 | 0 |

### Failures (for error analysis)

- `q_006` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_011` [exact_lookup] abstained=True (required_term_not_grounded:sec-pol-014): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_027` [visual] abstained=False (None): The active users chart shows an increasing trend from Q1 2026 to Q4 2026. [S1]
- `q_029` [visual] abstained=False (None): The phishing incidents chart shows a consistent upward trend from January to June 2026. [S1]
- `q_039` [comparison] abstained=False (None): The Master Services Agreement requires notification within 24 hours, while the Service Level Agreement specifies a 72-hour window. [S1][S2]
