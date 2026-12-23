"""Cross-document comparison matrix + potential contradiction detection.

Values are extracted per source (durations, percentages, money, counts) from the
evidence closest to the topic. Differing values are reported as `potential_conflict`,
never as a definitive legal conclusion.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from packages.core.text import content_terms, split_sentences
from packages.evidence.engine import EvidenceItem

_DURATION = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(?:\(\w+\)\s*)?(hours?|hrs?|h|days?|business days?|calendar days?|weeks?|minutes?|mins?)\b",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_MONEY = re.compile(r"(?:EUR|USD|\$|€)\s?(\d[\d,]*(?:\.\d+)?)")
_UNIT_HOURS = {
    "h": 1,
    "hr": 1,
    "hrs": 1,
    "hour": 1,
    "hours": 1,
    "minute": 1 / 60,
    "minutes": 1 / 60,
    "min": 1 / 60,
    "mins": 1 / 60,
    "day": 24,
    "days": 24,
    "calendar day": 24,
    "calendar days": 24,
    "business day": 24,
    "business days": 24,
    "week": 168,
    "weeks": 168,
}


class ExtractedValue(BaseModel):
    raw: str
    kind: str  # duration | percent | money
    normalized: float
    unit: str


class MatrixCell(BaseModel):
    value: str | None = None
    normalized: float | None = None
    unit: str | None = None
    evidence: str | None = None
    sentence: str | None = None


class MatrixRow(BaseModel):
    topic: str
    sources: dict[str, MatrixCell] = Field(default_factory=dict)
    status: str = "insufficient_evidence"  # consistent | potential_conflict | insufficient_evidence
    note: str | None = None


def extract_values(sentence: str) -> list[ExtractedValue]:
    out: list[ExtractedValue] = []
    for m in _DURATION.finditer(sentence):
        unit = m.group(2).lower()
        factor = _UNIT_HOURS.get(unit, _UNIT_HOURS.get(unit.rstrip("s"), 1))
        out.append(
            ExtractedValue(
                raw=m.group(0), kind="duration", normalized=float(m.group(1)) * factor, unit="hours"
            )
        )
    for m in _PERCENT.finditer(sentence):
        out.append(ExtractedValue(raw=m.group(0), kind="percent", normalized=float(m.group(1)), unit="%"))
    for m in _MONEY.finditer(sentence):
        out.append(
            ExtractedValue(
                raw=m.group(0), kind="money", normalized=float(m.group(1).replace(",", "")), unit="currency"
            )
        )
    return out


def build_matrix(topic: str, items: list[EvidenceItem]) -> MatrixRow:
    t_terms = set(content_terms(topic))
    row = MatrixRow(topic=topic)
    by_scope: dict[str, list[EvidenceItem]] = {}
    for it in items:
        by_scope.setdefault(it.scope or it.document, []).append(it)
    kinds: dict[str, ExtractedValue] = {}
    for scope, evs in by_scope.items():
        best: tuple[float, str, ExtractedValue, EvidenceItem] | None = None
        for ev in evs:
            for s in split_sentences(ev.text):
                vals = extract_values(s)
                if not vals:
                    continue
                overlap = len(t_terms & set(content_terms(s))) / max(1, len(t_terms))
                if best is None or overlap > best[0]:
                    best = (overlap, s, vals[0], ev)
        if best and best[0] > 0:
            _, sentence, val, ev = best
            row.sources[scope] = MatrixCell(
                value=val.raw,
                normalized=val.normalized,
                unit=val.unit,
                evidence=ev.evidence_id,
                sentence=sentence,
            )
            kinds[scope] = val
        else:
            row.sources[scope] = MatrixCell()
    found = [v for v in kinds.values()]
    if len(found) >= 2 and len({v.kind for v in found}) == 1:
        if len({round(v.normalized, 4) for v in found}) == 1:
            row.status = "consistent"
        else:
            row.status = "potential_conflict"
            row.note = (
                "Sources state different values for the same topic; review before drawing a legal conclusion."
            )
    return row
