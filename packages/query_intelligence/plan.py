from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

QueryType = Literal[
    "semantic_fact", "exact_lookup", "filtered", "table", "visual", "comparison", "version", "multi_document"
]

# Keys the planner (rules or LLM) may set. Tenant / ACL constraints are NEVER part of the
# plan: they are injected server-side after planning.
ALLOWED_FILTER_KEYS = {"as_of", "element_types", "document_ids", "family_ids"}


class ComparisonScope(BaseModel):
    label: str
    as_of: date | None = None
    document_ids: list[str] | None = None
    version_ids: list[str] | None = None


class QueryPlan(BaseModel):
    query_type: QueryType = "semantic_fact"
    rewritten_query: str
    filters: dict = Field(default_factory=dict)
    requires_visual: bool = False
    target_versions: list[str] | None = None
    target_pages: list[int] = Field(default_factory=list)  # "on the cover page", "on page fourteen"
    expected_evidence_types: list[str] = Field(default_factory=lambda: ["text"])
    retrieval_profile: str = "balanced"
    as_of: date | None = None
    temporal_label: str = "current"
    comparison_scopes: list[ComparisonScope] = Field(default_factory=list)
    identifiers: list[str] = Field(default_factory=list)
    matched_rules: list[str] = Field(default_factory=list)
    router: str = "rules"

    @field_validator("filters")
    @classmethod
    def _only_allowed(cls, v: dict) -> dict:
        return {k: val for k, val in v.items() if k in ALLOWED_FILTER_KEYS}
