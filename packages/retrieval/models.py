from __future__ import annotations

from pydantic import BaseModel, Field


class EvidenceCandidate(BaseModel):
    """Retrieval output with *separate* scores - never a single opaque score."""

    chunk_id: str
    dense_score: float | None = None
    sparse_score: float | None = None
    dense_rank: int | None = None
    sparse_rank: int | None = None
    fusion_score: float = 0.0
    rerank_score: float | None = None
    rank: int = 0
    locator: dict = Field(default_factory=dict)
    text: str = ""
    parent_text: str | None = None
    document_id: str = ""
    version_id: str = ""
    family_id: str = ""
    document_title: str = ""
    version_no: int = 0
    effective_from: str | None = None
    effective_to: str | None = None
    filename: str = ""
    scope: str | None = None  # comparison scope label

    @property
    def final_score(self) -> float:
        return self.rerank_score if self.rerank_score is not None else self.fusion_score
