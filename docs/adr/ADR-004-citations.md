# ADR-004: Locator model and evidence contract

**Status:** accepted

## Decision
Every chunk carries a locator:

```json
{"page": 2, "pages": [2], "section_path": ["3. Access Control", "3.2 Multi-factor Authentication"],
 "element_type": "paragraph", "element_ids": ["p002-e005"], "bbox": [0.094, 0.201, 0.898, 0.263],
 "table_id": null, "figure_id": null, "context_header": "Information Security Policy [SEC-POL-014] > ..."}
```

`bbox` is normalized to the page (0..1, origin top-left) so the viewer can draw it over any rendering
size. Table evidence adds the cells used (`row_label`, `header`, `value`); figure evidence adds the crop
key. The generator receives an evidence pack (`S1..Sn` with document, version, effective dates, page,
section, text, support type) and must return claims bound to evidence ids. The citation verifier
checks id existence, lexical support and that every number in a claim appears in the cited evidence;
unsupported claims are removed, too many → regenerate strictly once → abstain.

Refinements, each found on a correct answer that was rejected (details in EVALUATION.md, rounds 4
and 6):
- numbers are compared as values ("21.6%" = "21.6", "FY2021" is 2021, a rounded value matches), and a
  value computed from two confirmed numbers is accepted and marked `computed`;
- words that restate the question do not count against a claim; with fewer than two new words, a new
  number counts as new content only when one evidence sentence holds the new words and the number
  together ("Gaming ... 64%" is rejected when 64% belongs to Data Center);
- ranking words ("highest") and words that point at the document ("cover page") are not facts to
  support; word forms are compared by root; "1981-82" also names 1982;
- a claim citing a passage whose whole scanned page was shown to the model is checked against the OCR
  text of that page, and a claim supported only by a vision model's chart reading is marked
  `chart_reading`.

Minimum citation rendered to users: `[S1] Security_Policy_2026.pdf  page 2  section: A > B  bbox: [...]`.

## Consequences
Citations are verifiable at page/section/region level, the viewer can highlight them, and evaluation
can compute page accuracy and citation precision/recall automatically.
