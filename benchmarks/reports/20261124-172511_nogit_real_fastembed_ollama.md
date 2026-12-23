# Benchmark report - 2026-11-24T17:25:11+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.508 | 0.649 | 0.730 | 0.580 | 0.612 | 1.000 | 0.536 | 0.865 | 0.902 | 0.494 | 0 | 35206.200 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 1.000 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.706 | 1.000 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.529 | 1.000 | 0.000 | 0 |
| semantic | 30 | 0.633 | 0.559 | 0.600 | 0.809 | 0.000 | 0 |
| table | 19 | 0.430 | 0.354 | 0.286 | 0.833 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.882 | 0 |
| version | 9 | 0.556 | 0.446 | 0.667 | 1.000 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.250 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=False (None): AMD's total net revenue increased from $16,434 million in 2021 to $23,601 million in 2022. [S4][S5] The Data Center segment contributed $6,043 million to net re
- `r_003` [semantic] abstained=False (None): Operating margin is a useful metric for evaluating AMD's performance, as the company reports revenue and operating income attributable to its segments in its Co
- `r_004` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_005` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_006` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_010` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_013` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_020` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_025` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_026` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_027` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_028` [exact_lookup] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_029` [semantic] abstained=True (no_figure_evidence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_031` [semantic] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_047` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_056` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_059` [ocr] abstained=False (None): Steven R. Klee berger, Ph. D. is the principal investigator on the application for research contract. [S1]
- `r_061` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_062` [ocr] abstained=False (None): The proposal dated October 16, 1987 is addressed to Lorillard Corporation. [S1]
- `r_064` [ocr] abstained=False (None): The documents served upon Lorillard, Inc. are enclosed with the Notice of Service of Process. [S1]
- `r_065` [ocr] abstained=False (None): The company named after 'vs.' on the notice of service of process for Lorillard, Inc. is PRENTICE HALL CORPORATE SERVICES. [S2]
- `r_069` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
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
- `r_101` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_102` [unanswerable] abstained=False (None): The source of the data for the audience on the slide deck is the Pew Research Center's Internet Project September Combined Omnibus Survey and the Pew Internet A
- `r_104` [semantic] abstained=False (None): The topic of Unit 14 is 'Working the Net', which covers financial reports, accounting information, public and private accountants, the accounting cycle, balance
- `r_105` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_107` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_117` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
