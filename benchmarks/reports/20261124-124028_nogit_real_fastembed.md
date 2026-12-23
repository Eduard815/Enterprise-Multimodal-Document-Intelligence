# Benchmark report - 2026-11-24T12:40:28+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `extractive`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.425 | 0.693 | 0.755 | 0.551 | 0.595 | 0.961 | 0.289 | 0.359 | 0.568 | 0.300 | 0 | 2037.540 |
| sparse | 0.366 | 0.600 | 0.672 | 0.468 | 0.515 | 0.882 | 0.237 | 0.304 | 0.463 | 0.302 | 0 | 1401.550 |
| hybrid | 0.469 | 0.722 | 0.809 | 0.590 | 0.638 | 0.941 | 0.258 | 0.338 | 0.538 | 0.259 | 0 | 540.080 |
| hybrid+rerank | 0.498 | 0.629 | 0.701 | 0.565 | 0.593 | 0.882 | 0.289 | 0.341 | 0.494 | 0.367 | 0 | 925.070 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 0.500 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.471 | 0.643 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.059 | 0.500 | 0.000 | 0 |
| semantic | 30 | 0.600 | 0.517 | 0.333 | 0.444 | 0.000 | 0 |
| table | 19 | 0.377 | 0.340 | 0.286 | 0.615 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.176 | 0 |
| version | 9 | 0.556 | 0.446 | 0.444 | 0.444 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.000 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=False (None): According to Revenues––Selected Product Discussion Biopharma,  Revenue is 284;  % Change is (18). [S1]
- `r_003` [semantic] abstained=False (None): • Operating income (loss), segment operating income (loss) and operating income (loss) margin [S1] Core Operating Loss, Core Operating Margin and Core Loss Per 
- `r_004` [exact_lookup] abstained=False (None): The Company believes that concentrations of credit risk with respect to trade receivables are limited because a large number of geographically diverse customers
- `r_005` [table] abstained=False (None): According to  after the segment change and determined that no indicators of impairment to goodwill existed. The carrying amount of goodwill as of December 31, 2
- `r_009` [semantic] abstained=False (None): According to PARENT COMPANY – CONDENSED STATEMENTS OF CASH FLOWS Years Ended December 31 (Millions) 2022 2021 2020, Other operating activities, primarily with s
- `r_011` [table] abstained=False (None): According to CONSOLIDATED BALANCE SHEETS December 31 (Millions, except share data) 2022 2021, Total liabilities and shareholders’ equity  is 228,354; Total liab
- `r_013` [table] abstained=False (None): According to Revenues––Selected Product Discussion Biopharma,  Revenue is $ 825; Prevnar family Revenue is 563 $ 1,388;  Revenue is $ 1,900;  Revenue is 1,081. 
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=False (None): Our primary performance obligation is the distribution and sales of beverage and convenient food products to our customers. [S1] Our primary performance obligat
- `r_017` [semantic] abstained=False (None): Certain aircraft parts and components that Boeing procures are subject to these tariffs. [S1] We derive a significant portion of our revenues from non-U.S. sale
- `r_018` [semantic] abstained=False (None): If production rate changes at any of our [S1] We have previously announced plans to adjust production rates on several of our commercial aircraft programs. [S1]
- `r_020` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_021` [table] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_023` [semantic] abstained=False (None): (August 30, 2023) – Johnson & Johnson (NYSE: JNJ) (“the Company”) today announced updates to its financials and [S2] According to Johnson & Johnson and Subsidia
- `r_025` [exact_lookup] abstained=False (None): According to x months of 2023. The amounts in the “Translation and other” row in the following table primarily relate to changes in foreign currency exchange ra
- `r_026` [table] abstained=False (None): • Net revenues of $3.8 billion in the current year compared to $3.4 billion in the prior year, an increase of 12%; • Adjusted Property EBITDAR of $1.3 billion i
- `r_027` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_028` [exact_lookup] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_029` [semantic] abstained=True (no_figure_evidence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_031` [semantic] abstained=False (None): According to ing segment and, accordingly, we do not report asset information by operating segment. Total assets were $220 billion as of July 2, 2023 and $197 b
- `r_032` [table] abstained=False (None): According to  by geographic region. As a result, prior period pretax income (loss) from continuing operations by geography has been recast to conform to current
- `r_035` [semantic] abstained=False (None): According to  as that Protected Entity has a license from Commerce One or Corio to the Software, or to a product that is a modification of, derivative work base
- `r_037` [semantic] abstained=False (None): According to  as that Protected Entity has a license from Commerce One or Corio to the Software, or to a product that is a modification of, derivative work base
- `r_038` [unanswerable] abstained=False (None): According to Corio / Commerce One License and Hosting Agreement, 13 including all Updates and Upgrades thereto, documentation and similar materials (the SOURCE 
- `r_039` [exact_lookup] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_040` [semantic] abstained=False (None): Fifty percent of the Termination for Convenience Fee shall be paid to M&I within thirty (30) days following the date of Customer's notice and the remaining 50% 
- `r_041` [exact_lookup] abstained=False (None): According to Appendix D Appendix D Work Plan and Alignment, By 2018, reduce the average time to issue a license by 25% from 65 days (2015) to 49 days. LRPP is M
- `r_044` [semantic] abstained=False (None): M&I ceases to do business or refuses to provide the Services to Customer; or [S1] "Effective Date of Termination" shall mean the last day on which M&I provides 
- `r_047` [semantic] abstained=False (None): 1.2 "Deployment, Hosting and Maintenance Specifications" shall mean the specifications for the Services attached to this Agreement as Exhibit A, as it may be am
- `r_048` [unanswerable] abstained=False (None): The warranty period for each Product is specified in the Price List that is in effect on the date NETGEAR receives Distributor's order, and shall apply regardle
- `r_051` [exact_lookup] abstained=False (None): The initial Discount offered Distributor for purchase or license of NETGEAR Products included on the NETGEAR Price List in effect on the Effective Date of this 
- `r_053` [unanswerable] abstained=False (None): The foregoing notwithstanding, the parties agree that payment for the initial order placed by Distributor under this Agreement shall be due and payable within [
- `r_054` [ocr] abstained=False (None): According to Corio / Commerce One License and Hosting Agreement, 13.2 including all Updates and Upgrades thereto, documentation and similar materials (the SOURC
- `r_055` [ocr] abstained=False (None): According to r Professional Service Fees: Net 30 days from date of Commerce One invoice, which shall be issued only after successful completion of each agreed u
- `r_056` [ocr] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_057` [ocr] abstained=False (None): Total Expenditures or Disbursements on This Report Total Expenditures or Disbursements Previously Reported [S2]
- `r_058` [ocr] abstained=False (None): *Note: If this expenditure is made to influence a local ballot question, a copy of this form should be filed with the city or [S1] submitted to the voters on [S
- `r_059` [ocr] abstained=False (None): PRINCIPAL INVESTIGATOR IN THE UPPER RIGHT HAND CORNER AND PAGE NUMBER AT THE BOTTOM. [S2]
- `r_061` [ocr] abstained=False (None): PART OF FINAL REPORT TO BE AMENDED (EXACT LOCATION) Page 14 and Table 4 [S2]
- `r_062` [ocr] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_063` [ocr] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_064` [ocr] abstained=False (None): According to Dynamex Transportation Services Agreement,  SERVICE FAILURE REMEDIES is (c) take possession, immediately, without demand or notice, without any cou
- `r_065` [ocr] abstained=False (None): According to Dynamex Transportation Services Agreement, 12 SERVICE FAILURE REMEDIES is - 12 -;  SERVICE FAILURE REMEDIES is (d) if it commits or threatens to co
- `r_066` [ocr] abstained=False (None): According to r Professional Service Fees: Net 30 days from date of Commerce One invoice, which shall be issued only after successful completion of each agreed u
- `r_067` [ocr] abstained=False (None): According to r Professional Service Fees: Net 30 days from date of Commerce One invoice, which shall be issued only after successful completion of each agreed u
- `r_068` [version] abstained=False (None): • Section 3.1.1.2: Increases the minimum length of passwords used as a single authentication factor [S1] • Section 2.3.2: Requires a non-exportable cryptographi
- `r_070` [comparison] abstained=False (None): • Section 3.1.1.2: Increases the minimum length of passwords used as a single authentication factor [S1] This appendix provides an overview of the changes made 
- `r_071` [version] abstained=False (None): Supersedes NIST SP 800-63B (June 2017; updated March 2, 2020) https://doi.org/10. [S1] This publication supersedes NIST Special Publication (SP) 800-63B. [S2] U
- `r_073` [comparison] abstained=False (None): Supersedes NIST SP 800-63B (June 2017; updated March 2, 2020) https://doi.org/10. [S1] This publication supersedes NIST Special Publication (SP) 800-63B. [S2] U
- `r_074` [comparison] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_075` [version] abstained=False (None): Supersedes NIST SP 800-63B (June 2017; updated March 2, 2020) https://doi.org/10. [S1] Phishing Resistance Phishing attacks, previously referred to in SP 800-63
- `r_076` [version] abstained=False (None): • Changes the name of memorized secrets to passwords [S1] This appendix provides an overview of the changes made to SP 800-63B since its initial release. [S1] S
- `r_078` [unanswerable] abstained=False (None): According to The following table states which sections of the document are normative and which are informative: Table 2-1 Normative and Informative Sections of 
- `r_080` [version] abstained=False (None): NIST SP 800-63B Digital Identity Guidelines - Authentication: The biometric system SHOULD demonstrate a false non-match rate (FNMR) of less than 5 %. [S2]
- `r_082` [metadata] abstained=False (None): Unauthorized access to sync fabric and recovery: Description Synced keys are accessible via cloud-based account recovery processes, which represent a potential 
- `r_083` [semantic] abstained=False (None): According to Strategic Priority 5: Regulatory Efficiency Goal 5.1: Establish a regulatory structure that supports the state’s strategic priorities related to gl
- `r_084` [semantic] abstained=False (None): According to Appendix D Appendix D Work Plan and Alignment, By 2016, reduce the time to disseminate information on emerging health threats by 50% from 24 hours 
- `r_085` [exact_lookup] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_086` [unanswerable] abstained=False (None): The revised proposal was then routed back to executive leadership for comment and approval. [S1] The SPIL Team will revise the Agency Strategic Plan annually, b
- `r_087` [unanswerable] abstained=False (None): According to Appendix D Appendix D Work Plan and Alignment, By December 31, 2017, establish enterprise solutions for all department regulatory functions. LRPP i
- `r_088` [unanswerable] abstained=False (None): The revised proposal was then routed back to executive leadership for comment and approval. [S1] To protect, promote and improve the health of all people in Flo
- `r_089` [visual] abstained=False (None): Today, 59% of seniors report they go online—a six-percentage point increase in the course of a year—and 47% say they have a high-speed broadband connection at h
- `r_090` [table] abstained=False (None): Pew Research Center’s Internet Project July 18-September 30, 2013 tracking survey.: Cell phone ; Smartphone . [S1] Cell phone and smartphone adoption among seni
- `r_091` [unanswerable] abstained=False (None): Pew Research Center’s Internet Project July 18-September 30, 2013 tracking survey.: Cell phone ; Smartphone . [S1] Cell phone and smartphone adoption among seni
- `r_092` [table] abstained=False (None): According to When you install the Windows 10 operating system, you might need one of the following country or region codes:, Mainland China Country or region is
- `r_093` [table] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_094` [unanswerable] abstained=False (None): According to When you install the Windows 10 operating system, you might need one of the following country or region codes:, Mainland China Code is SC; Mainland
- `r_096` [visual] abstained=False (None): Within the first 60 minutes,#Germanwingshadbecomethetop trending topicon Twitter Within the first 60 minutes,accordingto Sysomos,morethan 60,0oo Tweetswereposte
- `r_097` [ocr] abstained=False (None): Within the first 60 minutes,#Germanwingshadbecomethetop trending topicon Twitter Within the first 60 minutes,accordingto Sysomos,morethan 60,0oo Tweetswereposte
- `r_098` [unanswerable] abstained=False (None): Airbus.comincorporatesapop-upnotification acknowledging the incident. [S4] (Airbus.com Hour 3) CAIRBUS [S5] German wings focuses the majority of its digital act
- `r_099` [unanswerable] abstained=False (None): tweetsreferencing#Germanwingshadreached [S1] German wings focuses the majority of its digital activity on Twitter-postinginboth English(10)and [S5] German wings
- `r_100` [ocr] abstained=False (None): News Re tweeted Reuters Pictures @reuterspictures·54m A lookat some of the foreigners who have been detained in North Korea REUTERS [S1]
- `r_101` [visual] abstained=False (None): marginoferrorforallintemetusersis+/-2.9 percentagepoints.2013 date from Pew Internet August Tracking Survey, August 07-September 16,2013,n=1,445 internet users 
- `r_102` [unanswerable] abstained=False (None): marginoferrorforallintemetusersis+/-2.9 percentagepoints.2013 date from Pew Internet August Tracking Survey, August 07-September 16,2013,n=1,445 internet users 
- `r_104` [semantic] abstained=False (None): • Quiz #7Comprehension of Twenty Core Concepts from Unit 13 & 14 • Working the Net [S1]
- `r_106` [unanswerable] abstained=False (None): o Pick a specific product that you use frequently, such as a cosmetic or toiletry item, snack food, article of clothing, book, computer program, or video game. 
- `r_107` [ocr] abstained=False (None): According to pany, one-third of the total strength of the Board (i.e. three directors at present namely Mr. R.A. Shah, Mr. S.V. Shanbhag and Mr. C.M. Maniar sha
- `r_110` [unanswerable] abstained=False (None): The Company’s plant is situated at Andheri(Mumbai) and the other one owned by the Company’s wholly owned subsidiary, International Tobacco Company Limited, is l
- `r_111` [semantic] abstained=False (None): According to ry items as recommended by the SEBI committee on Corporate Governance were placed before the Board. iv) The details of pecuniary relationship or tr
- `r_114` [visual] abstained=True (low_relevance): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_116` [exact_lookup] abstained=False (None): INF LLP Mtre Marianne Ignacz Mtre Laurent Nahmiash mignacz@infavocats.com lnahmiash@infavocats.com [S1]
- `r_117` [exact_lookup] abstained=False (None): It adds that the March 10th News Article (Exhibit P-14) relied upon by Plaintiffs also indicates that one analyst at Barclays likened the story to a “Wells Farg
- `r_120` [acl] abstained=False (None): According to CONSOLIDATED BALANCE SHEETS December 31 (Millions, except share data) 2022 2021, Total liabilities and shareholders’ equity  is 228,354; Total liab
