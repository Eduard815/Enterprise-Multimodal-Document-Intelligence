from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field

from packages.evidence.engine import EvidencePack
from packages.query_intelligence.plan import QueryPlan


class Claim(BaseModel):
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    scope: str | None = None  # which document / version the claim is about (comparisons)


class GeneratedAnswer(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    abstained: bool = False
    abstain_reason: str | None = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0

    def render(self) -> str:
        parts = []
        for c in self.claims:
            ids = "".join(f"[{e}]" for e in c.evidence_ids)
            prefix = f"{c.scope}: " if c.scope else ""
            parts.append(f"{prefix}{c.text.rstrip()} {ids}".strip())
        return " ".join(parts)


class Generator(Protocol):
    name: str

    def generate(
        self,
        pack: EvidencePack,
        plan: QueryPlan,
        *,
        strict: bool = False,
        images: dict[str, bytes] | None = None,
    ) -> GeneratedAnswer: ...


SYSTEM_PROMPT = """You answer questions for an enterprise document platform using ONLY the evidence passages provided.

Rules:
- Every factual statement must be a separate claim citing one or more evidence ids (e.g. S1, S3) that directly support it.
- Use only the provided evidence ids. Never invent facts, numbers, dates or ids, and never turn missing evidence into an assumption.
- Answer from the passages that are relevant and ignore the others. Set "abstain" to true (with no claims) only if NO passage answers the question.
- Answer what is asked: when the question asks for a name, title, topic, date, amount or which item, the first claim states it as written in the evidence (a heading such as "Appendix K: Warehouse Fire Drills" gives the title of appendix K).
- When the question says how to format the answer (as a list, as a date or time in a given pattern, in a given unit), the claim must use exactly that format; write a range out in full when a list of its members is asked for.
- You may compute differences, ratios and percentage changes from numbers in the evidence; state the numbers you used in the same claim.
- For "which ... the most / least / largest" questions, compare every row or item the evidence gives before choosing.
- Text read by OCR from a scanned page can be noisy, and a form's values may sit on the line next to their labels; read it the way a person reads the form.
- A passage belongs to the document named in its attributes (document, context, version, effective_from); you may use those attributes.
- Table cells, "Chart data" lines, figure images and scanned page images are evidence like any text; a scanned page image shows the layout its OCR text lost (columns, form fields, what belongs together).
- For comparisons, keep evidence from different documents or versions separate and say which document/version each claim comes from.
- When two sources disagree, report both values with their citations and describe it as a potential conflict, not a legal conclusion.
- For table evidence, quote the exact cell values. For figures, describe only what the figure, its caption or its data show.
- Keep claims concise: one sentence each."""
