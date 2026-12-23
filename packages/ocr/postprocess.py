"""OCR text repair.

The bundled PP-OCR recognizer often drops spaces in English text ("Visitorlogsmustberetained").
Merged tokens break BM25 and citation verification, so OCR lines are re-segmented:
punctuation / camelCase / digit boundaries first, then dictionary-based segmentation
(wordninja, unigram language model) for long tokens that are not English words.
Measured on the OCR slice of the golden dataset (see docs/EVALUATION.md).
"""

from __future__ import annotations

import re

_PUNCT_UPPER = re.compile(r"(?<=[A-Za-z0-9])([.,;:])(?=[A-Z])")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z][a-z])|(?<=[a-z]{2})(?=[A-Z]{2,}\b)")
_DIGIT_WORD = re.compile(r"(?<=\d)(?=[A-Z][a-z]{2,})|(?<=[a-z]{3})(?=\d)|(?<=\d)(?=[a-z]{3,})")
_TOKEN = re.compile(r"^([A-Za-z]+)([.,;:!?)]*)$")


def _lm():
    import wordninja

    return wordninja


def fix_spacing(text: str, min_len: int = 9) -> str:
    text = _PUNCT_UPPER.sub(r"\1 ", text)
    text = _CAMEL.sub(" ", text)
    text = _DIGIT_WORD.sub(" ", text)
    try:
        wn = _lm()
        vocab = wn.DEFAULT_LANGUAGE_MODEL._wordcost
    except Exception:
        return text
    out = []
    for tok in text.split(" "):
        m = _TOKEN.match(tok)
        if m and len(m.group(1)) >= min_len and m.group(1).lower() not in vocab:
            parts = wn.split(m.group(1))
            if (
                len(parts) > 1
                and all(len(p) > 1 or p.lower() in ("a", "i") for p in parts)
                and not _looks_like_name(m.group(1), parts)
            ):
                tok = " ".join(parts) + m.group(2)
        out.append(tok)
    return " ".join(out)


def _looks_like_name(word: str, parts: list[str]) -> bool:
    """A short capitalised word that would split in two is a surname or a company name
    ("Kleeberger" -> "Klee berger"), not words glued by OCR ("Visitorlogsmustberetained")."""
    return word[:1].isupper() and word[1:].islower() and len(parts) == 2 and len(word) < 14
