"""Provider-independent LLM plumbing: evidence formatting for the prompt, and the LLM query router
(validation, no scope widening). No network."""

from __future__ import annotations

from packages.core.config import Settings
from packages.evidence.engine import EvidenceItem, EvidencePack
from packages.generation.prompts import format_evidence
from packages.query_intelligence.router import route


def pack():
    return EvidencePack(
        question="What is required for MFA?",
        query_type="semantic_fact",
        evidence=[
            EvidenceItem(
                evidence_id="S1",
                chunk_id="c1",
                document="Policy",
                document_id="d",
                version_id="v",
                version_no=3,
                filename="p.pdf",
                page=2,
                section="3.2 MFA",
                text="MFA is required for all user accounts.",
                support_type="text",
                locator={"cells": [{"row_label": "APAC", "header": "Q2", "value": "141"}]},
            )
        ],
    )


def test_evidence_formatting_keeps_ids_pages_and_context():
    p = pack()
    p.evidence[0].context = "parent section text"
    txt = format_evidence(p)
    assert 'page="2"' in txt and 'version="3"' in txt and "<surrounding_context>parent section text" in txt


def test_llm_router_validates_and_never_widens_scope():
    from packages.query_intelligence import llm_router

    answers = [
        {"query_type": "table", "rewritten_query": "headcount retrieval team", "requires_visual": False},
        {"query_type": "delete_everything", "rewritten_query": "x", "requires_visual": False},
        None,
    ]
    calls = []

    def structured(system, user, schema):
        calls.append(schema)
        return answers.pop(0)

    fallback = route("tell me something about our people")
    plan = llm_router.llm_route(
        Settings(), "tell me something about our people", fallback, structured=structured
    )
    assert plan.query_type == "table" and plan.router == "llm" and plan.expected_evidence_types == ["table"]
    assert plan.filters == fallback.filters  # the LLM cannot add tenant/ACL filters
    assert "delete_everything" not in calls[0]["properties"]["query_type"]["enum"]
    assert llm_router.llm_route(Settings(), "x", fallback, structured=structured) is fallback  # invalid enum
    assert llm_router.llm_route(Settings(), "x", fallback, structured=structured) is fallback  # unparseable
    assert llm_router.llm_route(Settings(), "x", fallback) is fallback  # no LLM configured


def test_the_prompts_quote_no_evaluation_question():
    # an example taken from a question or its answer would inflate the score it is measured by
    import re

    from packages.evaluation.dataset import load
    from packages.evaluation.runner import DATASETS
    from packages.figures import reader
    from packages.generation.base import SYSTEM_PROMPT
    from packages.query_intelligence.llm_router import _PROMPT as ROUTER_PROMPT

    prompts = f"{SYSTEM_PROMPT} | {reader.SYSTEM} {reader.PROMPT} | {ROUTER_PROMPT}"

    def grams(text: str, n: int) -> set[tuple[str, ...]]:
        words = re.findall(r"\w+", text.lower())
        return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}

    prompt_words = set(re.findall(r"\w+", prompts.lower()))
    for path in DATASETS.values():
        for q in load(path):
            shared = grams(prompts, 3) & grams(q.reference_answer, 3)
            shared |= grams(prompts, 5) & grams(q.question, 5)
            assert not shared, (q.id, shared)
            numbers = set(re.findall(r"\d{2,}", f"{q.question} {q.reference_answer}"))
            assert not numbers & prompt_words, (q.id, numbers & prompt_words)
