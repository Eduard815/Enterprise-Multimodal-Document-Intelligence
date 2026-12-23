# Benchmark report - 2026-11-24T15:33:16+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.498 | 0.629 | 0.701 | 0.565 | 0.593 | 0.882 | 0.484 | 0.851 | 0.897 | 0.423 | 0 | 10127.140 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 0.500 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.706 | 0.923 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.471 | 1.000 | 0.000 | 0 |
| semantic | 30 | 0.600 | 0.517 | 0.500 | 0.842 | 0.000 | 0 |
| table | 19 | 0.377 | 0.340 | 0.214 | 1.000 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.706 | 0 |
| version | 9 | 0.556 | 0.446 | 0.778 | 0.857 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.250 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_003` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_004` [exact_lookup] abstained=False (None): AMD reported that one customer accounted for approximately 18% of the total consolidated accounts receivable balance as of December 31, 2022. [S2]
- `r_005` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_006` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_009` [semantic] abstained=False (None): As of 2022, American Express primarily operates in the United States and outside the United States. [S1]
- `r_010` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_011` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_012` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_013` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_017` [semantic] abstained=False (None): Boeing's business is subject to risks related to global trade environments, including tariffs and disputes with authorities in non-U.S. jurisdictions that could
- `r_020` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_025` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_026` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_027` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_028` [exact_lookup] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_029` [semantic] abstained=True (no_figure_evidence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_031` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_038` [unanswerable] abstained=False (None): Commerce One must maintain an escrow agreement containing all Updates and Upgrades, documentation, and similar materials (the SOURCE CODE) under Section 12 of t
- `r_047` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_048` [unanswerable] abstained=False (None): The warranty period for each Product under the Inktomi software hosting agreement is specified in the Price List that is in effect on the date NETGEAR receives 
- `r_056` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_059` [ocr] abstained=False (None): Steven R. Klee Berger, Ph.D., is the principal investigator on the application for research contract. [S1]
- `r_061` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_062` [ocr] abstained=False (None): The October 16, 1987 proposal to Lorillard Corporation quoted prices and terms based on current costs for immediate acceptance. [S2]
- `r_064` [ocr] abstained=False (None): The documents served upon Lorillard, Inc. according to the notice of service of process are not explicitly listed in the provided text. [S1]
- `r_065` [ocr] abstained=False (None): The company named on the notice of service of process for Lorillard, Inc. is PRENTICE HALL CORPORATE SERVICES. [S2]
- `r_066` [ocr] abstained=False (None): The sender voice number on the Davis Polk & Wardwell fax transmittal is 212-450-4000. [S1]
- `r_070` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_071` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_073` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_074` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_076` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_082` [metadata] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_083` [semantic] abstained=False (None): The second objective of Regulatory Efficiency is to standardize department regulatory systems. [S1][S3]
- `r_084` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_085` [exact_lookup] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_090` [table] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_093` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_094` [unanswerable] abstained=False (None): The license code needed to install Windows 10 in Mainland China is SC. [S1]
- `r_096` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_100` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_101` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_102` [unanswerable] abstained=False (None): The source of the data for the audience is Pew Research Center's Internet Project September Combined Omnibus Survey and Pew Internet August Tracking Survey. [S1
- `r_104` [semantic] abstained=False (None): The topic of UNIT 14 is 'Working the Net'. [S1]
- `r_105` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_107` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_110` [unanswerable] abstained=False (None): According to Godfrey Phillips India Limited's Annual Report 2002-03, the Company's plant is situated at Andheri (Mumbai) and its wholly owned subsidiary, Intern
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_117` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_120` [acl] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
