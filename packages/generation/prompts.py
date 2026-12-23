"""Evidence-bound answer contract for the LLM generator (self-hosted Qwen via Ollama): the system
prompt, evidence formatting, JSON schema and output normalization, so the citation verifier and the
evaluation treat LLM and extractive answers identically."""

from __future__ import annotations

import re

from packages.evidence.engine import EvidencePack
from packages.generation.base import Claim
from packages.query_intelligence.plan import QueryPlan

# Property order matters for constrained decoding: claims are written first and the abstain
# decision comes last, so the model reads the evidence before committing to "insufficient".
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text", "evidence_ids"],
                "additionalProperties": False,
            },
        },
        "abstain": {"type": "boolean"},
    },
    "required": ["claims", "abstain"],
    "additionalProperties": False,
}

_INLINE_CITE = re.compile(r"\s*\[(?:S\d+(?:\s*,\s*S\d+)*)\]")
_ID = re.compile(r"S\d+")


def format_evidence(pack: EvidencePack) -> str:
    blocks = []
    for e in pack.evidence:
        attrs = (
            f'id="{e.evidence_id}" document="{e.document}" version="{e.version_no}" '
            f'effective_from="{e.effective_from}" page="{e.page}" section="{e.section}" type="{e.support_type}"'
        )
        if e.scope:
            attrs += f' scope="{e.scope}"'
        if e.locator.get("context_header"):  # carries document ids such as SLA-NIM-2025-07
            attrs += f' context="{e.locator["context_header"]}"'
        body = e.text
        if e.locator.get("cells"):
            body += "\nRelevant cells: " + "; ".join(
                f"{c['row_label']} / {c['header']} = {c['value']}" for c in e.locator["cells"]
            )
        if e.context:
            body += f"\n<surrounding_context>{e.context}</surrounding_context>"
        blocks.append(f"<evidence {attrs}>\n{body}\n</evidence>")
    return "\n".join(blocks)


def user_prompt(pack: EvidencePack, plan: QueryPlan, strict: bool = False) -> str:
    text = f"Question type: {plan.query_type}.\n<question>{pack.question}</question>\n{format_evidence(pack)}"
    text += (
        '\nReturn JSON: {"claims": [{"text": "...", "evidence_ids": ["S1"]}], "abstain": bool}. '
        "Each claim is one short sentence supported by the cited evidence ids."
    )
    if strict:
        text += (
            "\nA previous draft contained claims not supported by the cited evidence. "
            "Only state what the cited passage literally says."
        )
    return text


def parse_claims(data: dict, valid_ids: set[str]) -> tuple[list[Claim], bool]:
    """Normalize model output: ids like '[S1]' or 's1' -> 'S1'; inline '[S1]' markers removed from
    the claim text (ids are rendered separately); claims citing no valid id are kept so the
    verifier can count them as unsupported instead of silently dropping them."""
    claims: list[Claim] = []
    for c in data.get("claims") or []:
        if not isinstance(c, dict) or not str(c.get("text", "")).strip():
            continue
        raw_ids = [str(i).upper() for i in c.get("evidence_ids") or []]
        ids = list(dict.fromkeys(m for i in raw_ids for m in _ID.findall(i)))
        if not ids:  # some small models put the ids only inline
            ids = list(dict.fromkeys(_ID.findall(str(c["text"]).upper())))
        text = _INLINE_CITE.sub("", str(c["text"])).strip()
        claims.append(Claim(text=text, evidence_ids=[i for i in ids if i in valid_ids] or ids))
    abstained = bool(data.get("abstain")) or not claims
    return ([] if abstained else claims), abstained
