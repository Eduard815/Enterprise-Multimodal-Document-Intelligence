"""LLM structured-output router, used only for questions the rules could not classify.
The output is validated with Pydantic; it can never add tenant/ACL constraints (the
plan's filter keys are whitelisted and security scope is injected server-side)."""

from __future__ import annotations

import logging
from typing import get_args

from pydantic import BaseModel, ValidationError

from packages.core.config import Settings
from packages.core.errors import PlatformError
from packages.query_intelligence.plan import QueryPlan, QueryType

log = logging.getLogger(__name__)


class _LLMPlan(BaseModel):
    query_type: QueryType
    rewritten_query: str
    requires_visual: bool


_SCHEMA = {
    "type": "object",
    "properties": {
        "query_type": {"type": "string", "enum": list(get_args(QueryType))},
        "rewritten_query": {"type": "string"},
        "requires_visual": {"type": "boolean"},
    },
    "required": ["query_type", "rewritten_query", "requires_visual"],
    "additionalProperties": False,
}

_PROMPT = (
    "Classify the enterprise document question and rewrite it as a short keyword-rich search query "
    "(no dates, no filler words). query_type meanings: semantic_fact (a fact stated in prose), exact_lookup "
    "(an identifier/code/name), table (a value in a table), visual (a chart or figure), version (a specific "
    "time/version of a policy), comparison (two versions), multi_document (several documents compared), "
    "filtered (metadata restricted)."
)


def llm_route(settings: Settings, question: str, fallback: QueryPlan, structured=None) -> QueryPlan:
    """`structured(system, user, schema) -> dict | None` is the active LLM's schema-constrained call
    (local Qwen via Ollama by default). Any failure returns the rules plan unchanged."""
    if structured is None:
        return fallback
    try:
        raw = structured(_PROMPT, f"<question>{question}</question>", _SCHEMA)
        if raw is None:
            return fallback
        parsed = _LLMPlan.model_validate(raw)
    except (ValidationError, ValueError, TypeError, PlatformError) as exc:
        log.warning("llm router failed, using rules plan: %s", exc)
        return fallback
    expected = {"table": ["table"], "visual": ["figure"]}.get(parsed.query_type, ["text"])
    return fallback.model_copy(
        update={
            "query_type": parsed.query_type,
            "rewritten_query": parsed.rewritten_query or fallback.rewritten_query,
            "requires_visual": parsed.requires_visual,
            "expected_evidence_types": expected,
            "router": "llm",
            "matched_rules": ["llm"],
        }
    )
