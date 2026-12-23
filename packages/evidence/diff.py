"""Document diff: section alignment between two normalized versions, then
sentence-level change detection -> structured change set with locators on both sides."""

from __future__ import annotations

import difflib
import re

from pydantic import BaseModel, Field

from packages.core.text import split_sentences
from packages.normalization.model import NormalizedDocument

_NUM_PREFIX = re.compile(r"^\s*\d+(\.\d+)*\.?\s*")
MIN_SECTION_MATCH = 0.75
MIN_SENTENCE_MATCH = 0.5


class SectionText(BaseModel):
    key: str
    title: str
    sentences: list[tuple[str, int, list[float] | None]] = Field(default_factory=list)  # text, page, bbox


class Change(BaseModel):
    type: str  # added | removed | modified
    section: str
    before: str | None = None
    after: str | None = None
    page_a: int | None = None
    page_b: int | None = None
    bbox_a: list[float] | None = None
    bbox_b: list[float] | None = None
    similarity: float | None = None


class DiffResult(BaseModel):
    version_a: str
    version_b: str
    sections_aligned: int
    changes: list[Change] = Field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out = {"added": 0, "removed": 0, "modified": 0}
        for c in self.changes:
            out[c.type] += 1
        return out


def _sections(doc: NormalizedDocument) -> dict[str, SectionText]:
    out: dict[str, SectionText] = {}
    for page, el in doc.iter_elements():
        if el.type in ("header", "footer", "heading", "caption") or not el.text:
            continue
        path = el.section_path or ["(preamble)"]
        title = " > ".join(path)
        key = " > ".join(_NUM_PREFIX.sub("", p).strip().lower() for p in path)
        sec = out.setdefault(key, SectionText(key=key, title=title))
        for s in split_sentences(el.text) if el.type != "table" else el.text.splitlines():
            if s.strip():
                sec.sentences.append((s.strip(), page.page_no, el.bbox))
    return out


def _section_number(title: str) -> str | None:
    m = re.match(r"^\s*(\d+(?:\.\d+)*)", title.split(" > ")[-1])
    return m.group(1) if m else None


def _ratio_if_better(sm: difflib.SequenceMatcher[str], best: float, minimum: float) -> float:
    """`sm.ratio()`, or 0.0 when a cheap upper bound shows it cannot beat `best` or reach `minimum`."""
    for upper_bound in (sm.real_quick_ratio, sm.quick_ratio):
        limit = upper_bound()
        if limit <= best or limit < minimum:
            return 0.0
    return sm.ratio()


def align(
    a: dict[str, SectionText], b: dict[str, SectionText]
) -> list[tuple[SectionText | None, SectionText | None]]:
    pairs: list[tuple[SectionText | None, SectionText | None]] = []
    used_b: set[str] = set()
    matchers: dict[str, difflib.SequenceMatcher[str]] = {}  # indexing a section's text is slow: do it once
    for ka, sa in a.items():
        if ka in b:
            pairs.append((sa, b[ka]))
            used_b.add(ka)
            continue
        best, score = None, 0.0
        num_a = _section_number(sa.title)
        text_a = " ".join(s[0] for s in sa.sentences)
        for kb, sb in b.items():
            if kb in used_b:
                continue
            r = difflib.SequenceMatcher(None, ka.split(" > ")[-1], kb.split(" > ")[-1]).ratio()
            if num_a and num_a == _section_number(sb.title):
                r = max(r, 0.8)  # renamed section keeping its number ("3.2 MFA" -> "3.2 Multi-factor")
            if kb not in matchers:
                matchers[kb] = difflib.SequenceMatcher(None, "", " ".join(s[0] for s in sb.sentences))
            matchers[kb].set_seq1(text_a)
            # same content under a new heading
            r = max(r, _ratio_if_better(matchers[kb], max(r, score), MIN_SECTION_MATCH))
            if r > score:
                best, score = kb, r
        if best is not None and score >= MIN_SECTION_MATCH:
            pairs.append((sa, b[best]))
            used_b.add(best)
        else:
            pairs.append((sa, None))
    for kb, sb in b.items():
        if kb not in used_b:
            pairs.append((None, sb))
    return pairs


def diff_documents(a: NormalizedDocument, b: NormalizedDocument) -> DiffResult:
    sa, sb = _sections(a), _sections(b)
    pairs = align(sa, sb)
    result = DiffResult(
        version_a=str(a.version_id),
        version_b=str(b.version_id),
        sections_aligned=sum(1 for x, y in pairs if x and y),
    )
    for x, y in pairs:
        if x and not y:
            for t, p, bb in x.sentences:
                result.changes.append(Change(type="removed", section=x.title, before=t, page_a=p, bbox_a=bb))
            continue
        if y and not x:
            for t, p, bb in y.sentences:
                result.changes.append(Change(type="added", section=y.title, after=t, page_b=p, bbox_b=bb))
            continue
        assert x and y
        ta = [s[0] for s in x.sentences]
        tb = [s[0] for s in y.sentences]
        sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == "equal":
                continue
            olds, news = x.sentences[i1:i2], y.sentences[j1:j2]
            # pair up modified sentences by similarity, rest are added/removed
            used = set()
            for old in olds:
                best_j, best_r = None, 0.0
                for j, new in enumerate(news):
                    if j in used:
                        continue
                    sentence_sm = difflib.SequenceMatcher(None, old[0], new[0])
                    r = _ratio_if_better(sentence_sm, best_r, MIN_SENTENCE_MATCH)
                    if r > best_r:
                        best_j, best_r = j, r
                if best_j is not None and best_r >= MIN_SENTENCE_MATCH:
                    used.add(best_j)
                    new = news[best_j]
                    result.changes.append(
                        Change(
                            type="modified",
                            section=y.title,
                            before=old[0],
                            after=new[0],
                            page_a=old[1],
                            page_b=new[1],
                            bbox_a=old[2],
                            bbox_b=new[2],
                            similarity=round(best_r, 3),
                        )
                    )
                else:
                    result.changes.append(
                        Change(type="removed", section=x.title, before=old[0], page_a=old[1], bbox_a=old[2])
                    )
            for j, new in enumerate(news):
                if j not in used:
                    result.changes.append(
                        Change(type="added", section=y.title, after=new[0], page_b=new[1], bbox_b=new[2])
                    )
    return result
