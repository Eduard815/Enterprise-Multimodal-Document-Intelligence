# Benchmark report - 2026-11-17T01:19:45+00:00

git `None` | dataset `golden_v1:09ccb405493a` | 51 questions | embedder `hash-v2:384` | generator `extractive`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.688 | 0.938 | 0.938 | 0.821 | 0.849 | 0.850 | 0.825 | 0.893 | 0.972 | 0.727 | 0 | 38.240 |
| sparse | 0.900 | 0.975 | 0.975 | 0.963 | 0.966 | 0.975 | 0.825 | 0.921 | 0.972 | 0.727 | 0 | 16.890 |
| hybrid | 0.850 | 0.975 | 0.975 | 0.938 | 0.947 | 0.950 | 0.850 | 0.880 | 0.972 | 0.727 | 0 | 21.390 |
| hybrid+rerank | 0.900 | 0.975 | 0.975 | 0.963 | 0.966 | 0.975 | 0.825 | 0.948 | 0.971 | 0.750 | 0 | 30.800 |
| fixed-chunks hybrid+rerank | 0.350 | 0.650 | 0.675 | 0.481 | 0.524 | 0.975 | 0.825 | 0.370 | 0.389 | 0.727 | 0 | 27.530 |
| parent-child hybrid+rerank | 0.900 | 0.975 | 0.975 | 0.963 | 0.966 | 0.975 | 0.825 | 0.948 | 0.971 | 0.750 | 0 | 38.600 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 6 | - | - | - | - | 1.000 | 0 |
| comparison | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| exact_lookup | 5 | 1.000 | 1.000 | 0.800 | 1.000 | 0.000 | 0 |
| metadata | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| ocr | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| semantic | 7 | 0.857 | 0.786 | 0.286 | 1.000 | 0.000 | 0 |
| table | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| unanswerable | 5 | - | - | - | - | 0.800 | 0 |
| version | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| visual | 4 | 1.000 | 1.000 | 0.750 | 0.750 | 0.000 | 0 |

### Failures (for error analysis)

- `q_001` [semantic] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_003` [semantic] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_004` [semantic] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_005` [semantic] abstained=False (None): All visitors must be escorted at all times by an authorised employee. [S1]
- `q_007` [semantic] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_011` [exact_lookup] abstained=True (required_term_not_grounded:sec-pol-014): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_029` [visual] abstained=False (None): Figure 1: Reported phishing incidents per month, January-June 2026. [S1]
- `q_044` [unanswerable] abstained=False (None): This Service Level Agreement applies to the Nimbus Cloud Platform services provided to Acme Corp. [S1] This Master Services Agreement is entered into between Ac
