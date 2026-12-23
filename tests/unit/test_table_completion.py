"""A table indexed as row groups is given whole to the generator (found on the real corpus: the
Pfizer revenue-by-region table was split after two rows, so "which region dropped the most?" was
answered without the region that dropped 74%)."""

from packages.normalization.model import table_to_markdown
from packages.retrieval.service import merge_table_parts

HEADERS = ["(MILLIONS)", "Q2 2023", "Q2 2022", "% Change"]
ROWS = [
    ["United States", "6,185", "11,222", "(45)"],
    ["Developed Europe", "2,415", "5,480", "(56)"],
    ["Developed Rest of World", "1,305", "5,034", "(74)"],
    ["Emerging Markets", "2,828", "6,006", "(53)"],
]


def test_row_groups_merge_into_one_table_in_row_order():
    parts = [table_to_markdown(HEADERS, ROWS[:2], "Revenues by region"), table_to_markdown(HEADERS, ROWS[2:])]
    merged = merge_table_parts(parts)
    assert merged == table_to_markdown(HEADERS, ROWS, "Revenues by region")


def test_merged_table_keeps_one_header():
    merged = merge_table_parts([table_to_markdown(HEADERS, [r]) for r in ROWS])
    assert merged.count("| (MILLIONS) |") == 1
    assert sum(ln.startswith("|---") for ln in merged.splitlines()) == 1
    assert "Developed Rest of World: Q2 2023 1,305; Q2 2022 5,034; % Change (74)." in merged
