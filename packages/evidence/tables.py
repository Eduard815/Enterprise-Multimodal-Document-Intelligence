"""Cell-level table evidence: the evidence names the cells used, not just
the table. Rows/columns are chosen by how many query terms their label/header matches;
only the best-matching ones are kept (APAC x Q2 2026, not the whole APAC row)."""

from __future__ import annotations

from packages.core.text import content_terms, tokenize
from packages.retrieval.models import EvidenceCandidate


def parse_markdown_table(text: str) -> tuple[list[str], list[list[str]]]:
    rows = [ln for ln in text.splitlines() if ln.strip().startswith("|") and "---" not in ln]
    parsed = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    if len(parsed) < 2:
        return [], []
    return parsed[0], parsed[1:]


def _blank(value: str) -> bool:
    """No letter or digit and not a dash (a dash is a real value: nil / not applicable)."""
    v = value.strip()
    return not any(ch.isalnum() for ch in v) and v not in ("-", "—", "–")


def _match(label: str, qset: set[str], q_raw: set[str]) -> int:
    return len(set(content_terms(label)) & qset) + len(
        (set(tokenize(label)) & q_raw) - set(content_terms(label))
    )


def select_cells(c: EvidenceCandidate, q_terms: list[str], max_cells: int = 6) -> list[dict]:
    headers, rows = parse_markdown_table(c.text)
    if not headers or not rows:
        return []
    qset = set(q_terms)
    q_raw = set(tokenize(" ".join(q_terms)))
    col_scores = {j: _match(h, qset, q_raw) for j, h in enumerate(headers) if j > 0}
    row_scores = {i: _match(r[0], qset, q_raw) for i, r in enumerate(rows) if r}
    best_col = max(col_scores.values(), default=0)
    best_row = max(row_scores.values(), default=0)
    if best_col == 0 and best_row == 0:
        return []
    cols = [j for j, s in col_scores.items() if s == best_col and s > 0] or list(col_scores)
    rws = [i for i, s in row_scores.items() if s == best_row and s > 0] or list(row_scores)
    cells = []
    for i in rws:
        for j in cols:
            # skip layout-only cells: SEC tables put "$", "%" and empty spacer columns between values
            if j < len(rows[i]) and not _blank(rows[i][j]):
                cells.append(
                    {"row": i, "col": j, "row_label": rows[i][0], "header": headers[j], "value": rows[i][j]}
                )
    return cells[:max_cells]
