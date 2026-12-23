"""Golden dataset schema. Versioned JSONL under benchmarks/datasets/."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

SLICES = [
    "semantic",
    "exact_lookup",
    "metadata",
    "ocr",
    "table",
    "visual",
    "version",
    "comparison",
    "unanswerable",
    "acl",
]


class Relevant(BaseModel):
    doc: str  # corpus key (resolved to document/version ids at run time)
    pages: list[int] = Field(default_factory=list)
    elements: list[str] = Field(default_factory=list)


class GoldenQuestion(BaseModel):
    id: str
    slice: str
    question: str
    user: str
    relevant: list[Relevant] = Field(default_factory=list)
    reference_answer: str = ""
    answer_keywords: list[str] = Field(default_factory=list)
    must_abstain: bool | None = False
    forbidden_docs: list[str] = Field(default_factory=list)
    expect_conflict: bool = False
    as_of: date | None = None
    scope_docs: list[str] | None = None
    split: str = "test"
    notes: str = ""

    def relevant_units(self) -> set[str]:
        return {f"{r.doc}#p{p}" for r in self.relevant for p in r.pages}

    def relevant_docs(self) -> set[str]:
        return {r.doc for r in self.relevant}

    def relevant_elements(self) -> set[str]:
        return {f"{r.doc}#{e}" for r in self.relevant for e in r.elements}


def load(path: Path) -> list[GoldenQuestion]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(GoldenQuestion.model_validate(json.loads(line)))
    ids = [q.id for q in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate question ids in golden dataset")
    for q in out:
        if q.slice not in SLICES:
            raise ValueError(f"{q.id}: unknown slice {q.slice}")
    return out


def dataset_version(path: Path) -> str:
    return f"{path.stem}:{hashlib.sha256(path.read_bytes()).hexdigest()[:12]}"
