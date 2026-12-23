from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class QueryScope(BaseModel):
    document_family_ids: list[str] | None = None
    document_ids: list[str] | None = None


class QueryOptions(BaseModel):
    """Experiment knobs (benchmarks / demo). Never affect security filters."""

    retrieval_mode: str | None = Field(default=None, pattern="^(dense|sparse|hybrid)$")
    rerank: bool | None = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    scope: QueryScope = Field(default_factory=QueryScope)
    as_of: date | None = None
    top_k: int = Field(default=8, ge=1, le=30)
    options: QueryOptions = Field(default_factory=QueryOptions)
    persist: bool = True


class EvidenceOut(BaseModel):
    evidence_id: str
    chunk_id: str
    document: str
    document_id: str
    version_id: str
    version_no: int
    filename: str
    effective_from: str | None
    effective_to: str | None
    page: int | None
    section: str
    text: str
    support_type: str
    locator: dict
    scores: dict
    scope: str | None = None
    citation: str = ""


class QueryResponse(BaseModel):
    query_id: str | None = None
    answer: str
    claims: list[dict] = Field(default_factory=list)
    evidence: list[EvidenceOut] = Field(default_factory=list)
    abstained: bool
    abstain_reason: str | None = None
    query_plan: dict
    trace_id: str
    latency_ms: float
    latency_breakdown: dict = Field(default_factory=dict)
    citation_report: dict = Field(default_factory=dict)
    comparison: dict | None = None
    changes: list[dict] | None = None
    retrieval_debug: dict = Field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""


class CompareRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=1000)
    family_id: str | None = None
    version_a: str | None = None
    version_b: str | None = None
    as_of_a: date | None = None
    as_of_b: date | None = None
    document_ids: list[str] | None = None
    top_k_per_scope: int = Field(default=4, ge=1, le=10)
