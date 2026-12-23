# Benchmark report - 2026-11-23T17:25:44+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.480 | 0.608 | 0.696 | 0.542 | 0.579 | 0.853 | 0.464 | 0.904 | 0.942 | 0.396 | 0 | 70548.150 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 0.500 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.732 | 0.706 | 1.000 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.471 | 1.000 | 0.000 | 0 |
| semantic | 30 | 0.567 | 0.543 | 0.467 | 0.938 | 0.000 | 0 |
| table | 19 | 0.316 | 0.206 | 0.143 | 1.000 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.706 | 0 |
| version | 9 | 0.556 | 0.446 | 0.778 | 0.857 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.250 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_001` [semantic] abstained=True (required_term_not_grounded:fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_002` [semantic] abstained=True (required_term_not_grounded:fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_003` [semantic] abstained=True (required_term_not_grounded:fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_004` [exact_lookup] abstained=True (required_term_not_grounded:fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_005` [table] abstained=True (required_term_not_grounded:fy21,fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_006` [table] abstained=True (required_term_not_grounded:fy22): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_008` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_010` [table] abstained=True (required_term_not_grounded:fy2021,fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_011` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_012` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_013` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_017` [semantic] abstained=False (None): Boeing's business is subject to risks related to global trade relationships and tariffs, which could adversely affect its operations and market share. [S1][S2]
- `r_018` [semantic] abstained=True (required_term_not_grounded:fy2023): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_020` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_026` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_027` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_028` [exact_lookup] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_029` [semantic] abstained=True (no_figure_evidence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_031` [semantic] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_038` [unanswerable] abstained=False (None): Commerce One must provide Corio with access to Commerce One operations personnel as reasonably requested, subject to payment of standard fees. [S1] Commerce One
- `r_047` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_048` [unanswerable] abstained=False (None): The warranty period for each Product under the Inktomi / Microsoft Software Hosting Agreement is specified in the Price List that is in effect on the date NETGE
- `r_056` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_059` [ocr] abstained=False (None): Steven R. Klee Berger, Ph.D., is the principal investigator on the application for research contract. [S1]
- `r_061` [ocr] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_062` [ocr] abstained=False (None): The October 16, 1987 proposal to Lorillard Corporation quoted prices based on current costs and for immediate acceptance. [S2]
- `r_064` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_065` [ocr] abstained=False (None): The company named on the notice of service of process for Lorillard, Inc. is PRENTICE HALL CORPORATE SERVICES. [S2]
- `r_066` [ocr] abstained=False (None): The sender voice number on the Davis Polk & Wardwell fax transmittal is 212-450-4000. [S1]
- `r_070` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_071` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_073` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_074` [comparison] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_076` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_082` [metadata] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_083` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_084` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_085` [exact_lookup] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_090` [table] abstained=True (no_candidates): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_093` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_094` [unanswerable] abstained=False (None): The license code needed to install Windows 10 in Mainland China is SC. [S1]
- `r_096` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_100` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_101` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_102` [unanswerable] abstained=False (None): The source of the data for the audience is Pew Research Center's Internet Project September Combined Omnibus Survey and Pew Internet August Tracking Survey. [S1
- `r_104` [semantic] abstained=False (None): The topic of Unit 14 is 'Working the Net'. [S1]
- `r_105` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_107` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_110` [unanswerable] abstained=False (None): According to the document, Godfrey Phillips India Limited has plants located at Andheri (Mumbai) and Guldhar (Ghaziabad). [S1]
- `r_113` [table] abstained=False (None): The non-executive and independent directors of Godfrey Phillips India Limited were Mr. O.P. Vaish, Mr. Anup N. Kothari, and Mr. Lalit Bhasin. [S1][S2][S3]
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_117` [exact_lookup] abstained=True (citations_unsupported): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_120` [acl] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
