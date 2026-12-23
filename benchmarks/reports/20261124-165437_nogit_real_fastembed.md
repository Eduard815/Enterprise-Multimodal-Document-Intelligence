# Benchmark report - 2026-11-24T16:54:37+00:00

git `None` | dataset `golden_real_v1:67df306366d9` | 125 questions | embedder `fastembed:BAAI/bge-small-en-v1.5` | generator `extractive`

## Configurations (same golden dataset)

| config | recall@1 | recall@5 | recall@10 | mrr | ndcg@10 | exact_source | answer_correct | citation_precision | page_accuracy | abstention_f1 | acl_leaks | latency_p95_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dense | 0.425 | 0.703 | 0.765 | 0.555 | 0.600 | 0.980 | 0.278 | 0.346 | 0.554 | 0.300 | 0 | 945.610 |
| sparse | 0.371 | 0.629 | 0.711 | 0.487 | 0.538 | 0.990 | 0.227 | 0.327 | 0.487 | 0.281 | 0 | 638.110 |
| hybrid | 0.479 | 0.732 | 0.819 | 0.601 | 0.649 | 0.971 | 0.258 | 0.344 | 0.538 | 0.259 | 0 | 275.430 |
| hybrid+rerank | 0.508 | 0.649 | 0.730 | 0.580 | 0.612 | 1.000 | 0.278 | 0.345 | 0.506 | 0.353 | 0 | 390.280 |

## Per-slice results (hybrid+rerank)

| slice | n | recall@5 | mrr | answer_correct | page_accuracy | abstention_recall | acl_leaks |
|---|---|---|---|---|---|---|---|
| acl | 8 | 1.000 | 0.750 | 0.500 | 1.000 | 1.000 | 0 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0 |
| exact_lookup | 17 | 0.882 | 0.762 | 0.412 | 0.571 | 0.000 | 0 |
| metadata | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0 |
| ocr | 17 | 0.941 | 0.941 | 0.059 | 0.500 | 0.000 | 0 |
| semantic | 30 | 0.633 | 0.559 | 0.333 | 0.520 | 0.000 | 0 |
| table | 19 | 0.430 | 0.354 | 0.286 | 0.615 | 0.000 | 0 |
| unanswerable | 17 | - | - | - | - | 0.176 | 0 |
| version | 9 | 0.556 | 0.446 | 0.444 | 0.444 | 0.000 | 0 |
| visual | 4 | 0.250 | 0.286 | 0.000 | 0.000 | 0.000 | 0 |

### Failures (for error analysis)

- `r_002` [semantic] abstained=False (None): The forward-looking statements relate to, among other things: possible impact of future accounting rules on AMD’s consolidated financial statements; demand for 
- `r_003` [semantic] abstained=False (None): Critical estimates in valuing intangible assets include, but are not limited to, expected future revenue growth rates and margins, future changes in technology,
- `r_004` [exact_lookup] abstained=False (None): The Company believes that concentrations of credit risk with respect to trade receivables are limited because a large number of geographically diverse customers
- `r_005` [table] abstained=False (None): According to  after the segment change and determined that no indicators of impairment to goodwill existed. The carrying amount of goodwill as of December 31, 2
- `r_009` [semantic] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_011` [table] abstained=False (None): According to CONSOLIDATED BALANCE SHEETS December 31 (Millions, except share data) 2022 2021, Total liabilities and shareholders’ equity  is 228,354; Total liab
- `r_013` [table] abstained=False (None): According to The Boeing Company and Subsidiaries Consolidated Statements of Operations (Dollars in millions, except per share data) Years ended December 31, 202
- `r_014` [semantic] abstained=True (required_term_not_grounded:fy2022): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_016` [semantic] abstained=False (None): The war in Ukraine continues to impact our airline and lessor customers. [S1] BCC seeks to ensure that Boeing customers have the financing they need to buy and 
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
- `r_031` [semantic] abstained=True (required_term_not_grounded:q2): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_032` [table] abstained=False (None): According to Revenues––Selected Product Discussion Biopharma, Product Revenue is July 2, 2023;  Revenue is $ 17;  Revenue is 1,471;  Revenue is $ 1,488. [S1] Ac
- `r_035` [semantic] abstained=False (None): According to  as that Protected Entity has a license from Commerce One or Corio to the Software, or to a product that is a modification of, derivative work base
- `r_037` [semantic] abstained=False (None): According to  as that Protected Entity has a license from Commerce One or Corio to the Software, or to a product that is a modification of, derivative work base
- `r_038` [unanswerable] abstained=False (None): According to Corio / Commerce One License and Hosting Agreement, 13 including all Updates and Upgrades thereto, documentation and similar materials (the SOURCE 
- `r_039` [exact_lookup] abstained=True (no_supporting_sentence): Insufficient evidence: the documents you can access do not contain enough information to answer this reliably.
- `r_040` [semantic] abstained=False (None): Fifty percent of the Termination for Convenience Fee shall be paid to M&I within thirty (30) days following the date of Customer's notice and the remaining 50% 
- `r_041` [exact_lookup] abstained=False (None): According to Appendix D Appendix D Work Plan and Alignment, By 2018, reduce the average time to issue a license by 25% from 65 days (2015) to 49 days. LRPP is M
- `r_044` [semantic] abstained=False (None): M&I ceases to do business or refuses to provide the Services to Customer; or [S1] "Effective Date of Termination" shall mean the last day on which M&I provides 
- `r_045` [exact_lookup] abstained=False (None): 4.4.3 Inktomi agrees and acknowledges that it will be responsible for all of its federal and state taxes, withholding, social security, unemployment and other r
- `r_047` [semantic] abstained=False (None): 1.2 "Deployment, Hosting and Maintenance Specifications" shall mean the specifications for the Services attached to this Agreement as Exhibit A, as it may be am
- `r_048` [unanswerable] abstained=False (None): Except as may be expressly provided to the contrary elsewhere in this Agreement, nothing in this Agreement will be deemed to (i) limit or restrict Inktomi from 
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
- `r_070` [comparison] abstained=False (None): • Section 3.1.1.2: Increases the minimum length of passwords used as a single authentication factor [S1] • Changes the name of memorized secrets to passwords [S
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
