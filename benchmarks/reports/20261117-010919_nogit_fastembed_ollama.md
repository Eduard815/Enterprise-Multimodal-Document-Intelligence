# Benchmark report - 2026-11-17T01:09:19+00:00

git `None` | dataset `golden_v1:09ccb405493a` | 51 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.675 | 0.967 | 0.967 | 0.667 | 0 | 8815.990 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 6 | - | - | - | - | 1.000 | 0 |
| comparison | 4 | 1.000 | 1.000 | 0.500 | 1.000 | 0.000 | 0 |
| exact_lookup | 5 | 1.000 | 1.000 | 0.000 | 1.000 | 0.000 | 0 |
| metadata | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| ocr | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| semantic | 7 | 1.000 | 1.000 | 0.714 | 1.000 | 0.000 | 0 |
| table | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| unanswerable | 5 | - | - | - | - | 1.000 | 0 |
| version | 6 | 1.000 | 1.000 | 0.833 | 1.000 | 0.000 | 0 |
| visual | 4 | 1.000 | 1.000 | 0.250 | 0.500 | 0.000 | 0 |

### Failures (for error analysis)

- `q_001` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_006` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_008` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_009` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_010` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_011` [exact_lookup] abstained=True (required_term_not_grounded:sec-pol-014): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_012` [exact_lookup] abstained=False (None): This limit applies except for breaches of confidentiality and data protection obligations. [S1]
- `q_027` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_028` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_029` [visual] abstained=False (None): The chart shows a consistent upward trend in phishing incidents from January to June 2026. [S1]
- `q_032` [version] abstained=False (None): SMS one-time codes and authenticator apps were accepted as a second factor for MFA. [S1]
- `q_037` [comparison] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_038` [comparison] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
