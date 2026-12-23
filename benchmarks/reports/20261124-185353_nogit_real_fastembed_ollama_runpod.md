# Benchmark report - 2026-11-24T18:53:53+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.518 | 0.658 | 0.740 | 0.600 | 0.624 | 1.000 | 0.526 | 0.840 | 0.912 | 0.489 | 0 | 21994.530 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 1.000 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.333 | 0.667 | 0.000 | - | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.647 | 0.917 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.529 | 1.000 | 0.000 | 0 |
| semantic | 30 | 0.633 | 0.560 | 0.533 | 1.000 | 0.000 | 0 |
| table | 19 | 0.430 | 0.354 | 0.357 | 0.714 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.941 | 0 |
| version | 9 | 0.556 | 0.446 | 0.778 | 0.857 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.250 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_003` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_004` [exact_lookup] abstained=False (None): AMD reported that one customer accounted for approximately 18% of the total consolidated accounts receivable balance as of December 31, 2022. [S1]
- `r_005` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_008` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_010` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_012` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_013` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_017` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_020` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_025` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_026` [table] abstained=False (None): Regional Operations had an Adjusted Property EBITDAR of $1.3 billion for FY2022. [S1] MGM China reported an Adjusted Property EBITDAR loss of $203 million for F
- `r_027` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_028` [exact_lookup] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_029` [semantic] abstained=True (no_figure_evidence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_031` [semantic] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_047` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_056` [ocr] abstained=False (None): The corporation that filed the corrected Report of Corporate Treasurer with the Massachusetts Office of Campaign and Political Finance is One Park Avenue. [S1][
- `r_059` [ocr] abstained=False (None): The principal investigator on the application for research contract is Steven R. Kleeburger, Ph.D. [S1]
- `r_061` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_062` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_064` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_065` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_070` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_071` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_073` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_074` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_076` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_082` [metadata] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_083` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_084` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_085` [exact_lookup] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_090` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_093` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_094` [unanswerable] abstained=False (None): The license code needed to install Windows 10 in Mainland China is SC. [S1]
- `r_096` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_100` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_101` [visual] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_104` [semantic] abstained=False (None): Unit 14 covers topics including financial reports, accounting information, public and private accountants, the accounting cycle, balance sheets, income statemen
- `r_105` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_107` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_117` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
