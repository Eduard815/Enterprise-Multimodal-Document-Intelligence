# Benchmark report - 2026-11-17T01:21:02+00:00

git `None` | dataset `golden_v1:09ccb405493a` | 51 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `extractive`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.900 | 1.000 | 1.000 | 0.971 | 0.978 | 0.975 | 0.875 | 0.903 | 1.000 | 0.800 | 0 | 100.990 |
| sparse | 0.900 | 0.975 | 0.975 | 0.963 | 0.966 | 0.975 | 0.850 | 0.884 | 1.000 | 0.727 | 0 | 34.750 |
| hybrid | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.842 | 1.000 | 0.800 | 0 | 51.500 |
| hybrid+rerank | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.842 | 1.000 | 0.857 | 0 | 61.970 |
| fixed-chunks hybrid+rerank | 0.375 | 0.637 | 0.688 | 0.497 | 0.542 | 1.000 | 0.850 | 0.356 | 0.417 | 0.727 | 0 | 133.860 |
| parent-child hybrid+rerank | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.842 | 1.000 | 0.857 | 0 | 63.660 |
| hybrid+cross-encoder | 0.950 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.900 | 0.851 | 1.000 | 0.857 | 0 | 1684.970 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 6 | - | - | - | - | 1.000 | 0 |
| comparison | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| exact_lookup | 5 | 1.000 | 1.000 | 0.800 | 1.000 | 0.000 | 0 |
| metadata | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| ocr | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| semantic | 7 | 1.000 | 1.000 | 0.571 | 1.000 | 0.000 | 0 |
| table | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| unanswerable | 5 | - | - | - | - | 0.800 | 0 |
| version | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 0 |
| visual | 4 | 1.000 | 1.000 | 0.750 | 1.000 | 0.000 | 0 |

### Failures (for error analysis)

- `q_001` [semantic] abstained=False (None): Multi-factor authentication (MFA) is required for all user accounts without exception. [S1]
- `q_004` [semantic] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_006` [semantic] abstained=False (None): The company provides the following allowances for home working: [S1] According to Remote Work Guidelines, Home office stipend Allowance is EUR 500 per year. [S2
- `q_011` [exact_lookup] abstained=True (required_term_not_grounded:sec-pol-014): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `q_029` [visual] abstained=False (None): Figure 1: Reported phishing incidents per month, January-June 2026. [S1] Active users per quarter (thousands) - Chart data: Active users (thousands): Q1 2026=40
- `q_044` [unanswerable] abstained=False (None): This Service Level Agreement applies to the Nimbus Cloud Platform services provided to Acme Corp. [S1] This Master Services Agreement is entered into between Ac
