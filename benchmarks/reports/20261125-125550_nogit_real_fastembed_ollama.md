# Benchmark report - 2026-11-25T12:55:50+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `ollama`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid+rerank | 0.518 | 0.658 | 0.740 | 0.599 | 0.624 | 1.000 | 0.567 | 0.779 | 0.847 | 0.507 | 0 | 33617.800 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 0.500 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.333 | 0.667 | 0.000 | 0.667 | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.824 | 0.933 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | - | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.529 | 1.000 | 0.000 | 0 |
| semantic | 30 | 0.633 | 0.559 | 0.600 | 0.857 | 0.000 | 0 |
| table | 19 | 0.430 | 0.354 | 0.357 | 0.556 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.706 | 0 |
| version | 9 | 0.556 | 0.446 | 0.778 | 0.857 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.250 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_003` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_004` [exact_lookup] abstained=False (None): AMD reported that one customer accounted for approximately 18% of the total consolidated accounts receivable balance as of December 31, 2022. [S1]
- `r_006` [table] abstained=False (None): For AMD in FY22, investing activities brought in the most cash flow at $1,999 million, while financing activities resulted in a net loss of $3,264 million. [S3]
- `r_011` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_012` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_013` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_014` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_017` [semantic] abstained=False (None): Boeing's business is subject to risks related to global trade, including tariffs and stalled U.S.-China relations that could adversely affect operations and mar
- `r_020` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_025` [exact_lookup] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_026` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_027` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_038` [unanswerable] abstained=False (None): Commerce One must provide Corio with access to Commerce One operations personnel as reasonably requested, subject to payment of standard fees. [S1] Commerce One
- `r_047` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_056` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_059` [ocr] abstained=False (None): Steven R. Klee Berger, Ph.D., is the principal investigator on the application for research contract. [S1]
- `r_062` [ocr] abstained=False (None): The October 16, 1987 proposal to Lorillard Corporation quoted prices and terms based on current costs for immediate acceptance. [S2]
- `r_064` [ocr] abstained=False (None): The documents served upon Lorillard, Inc. were enclosed in the Notice of Service of Process. [S1]
- `r_065` [ocr] abstained=False (None): The company named on the notice of service of process for Lorillard, Inc. is PRENTICE HALL CORPORATE SERVICES. [S2]
- `r_066` [ocr] abstained=False (None): The sender voice number on the Davis Polk & Wardwell fax transmittal is 212-450-4000. [S1]
- `r_070` [comparison] abstained=False (None): Revision 1 of NIST SP 800-63B required memorized secrets to be at least 6 characters in length. [S3][S7] Revision 2 of NIST SP 800-63B increased the minimum len
- `r_071` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_073` [comparison] abstained=False (None): In NIST SP 800-63B version 1 (effective 2017-06-22), AAL2 reauthentication requires periodic authentication at least once per 12 hours during an extended usage 
- `r_074` [comparison] abstained=False (None): Revision 1 of NIST SP 800-63B specifies that at AAL2, reauthentication following inactivity SHALL occur after a period lasting 30 minutes or longer. [S1]
- `r_076` [version] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_082` [metadata] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_083` [semantic] abstained=False (None): The second objective of Regulatory Efficiency is to standardize department regulatory systems. [S1][S3]
- `r_084` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_085` [exact_lookup] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_090` [table] abstained=False (None): Among higher-income seniors (earning $75,000 or more), 92% own a cell phone. [S1] Among higher-income seniors (earning $75,000 or more), 90% go online. [S2][S3]
- `r_091` [unanswerable] abstained=False (None): Among higher-income seniors (earning $75,000 or more), 90% go online. [S2] Among higher-income seniors (earning $75,000 or more), 82% have broadband at home. [S
- `r_093` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_094` [unanswerable] abstained=False (None): The license code needed to install Windows 10 in Mainland China is SC. [S1]
- `r_096` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_100` [ocr] abstained=False (None): The account @maddie_irish tweeted content tagged #WednesdayWisdom. [S5]
- `r_101` [visual] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_102` [unanswerable] abstained=False (None): The source of the data for the audience is Pew Research Center's Internet Project September Combined Omnibus Survey and Pew Internet August Tracking Survey. [S1
- `r_104` [semantic] abstained=False (None): The topic of UNIT 14 is 'Working the Net'. [S1]
- `r_105` [semantic] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_107` [ocr] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_110` [unanswerable] abstained=False (None): The Company's plant is situated at Andheri (Mumbai), and its wholly owned subsidiary, International Tobacco Company Limited, has a plant located at Guldhar (Gha
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_120` [acl] abstained=True (model_abstained): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
