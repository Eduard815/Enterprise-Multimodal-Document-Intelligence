"""Cross-package contracts that are not tied to a single component."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class UserContext(BaseModel):
    """Security context resolved server-side from the authenticated principal.

    Never built from client input: roles/groups are loaded from the DB on every request.
    """

    tenant_id: uuid.UUID
    user_id: uuid.UUID
    email: str = ""
    roles: list[str] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)

    @property
    def subjects(self) -> list[str]:
        subs = ["tenant:*", f"user:{self.user_id}"]
        subs += [f"role:{r}" for r in self.roles]
        subs += [f"group:{g}" for g in self.groups]
        return subs

    def has_role(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)

    def cache_key(self) -> str:
        """Security context fingerprint; must be part of any retrieval cache key."""
        return f"{self.tenant_id}|{self.user_id}|{','.join(sorted(self.subjects))}"


class Locator(BaseModel):
    """Where a piece of evidence lives."""

    page: int | None = None
    section_path: list[str] = Field(default_factory=list)
    element_type: str = "paragraph"
    element_ids: list[str] = Field(default_factory=list)
    bbox: list[float] | None = None
    char_start: int | None = None
    char_end: int | None = None
    table_id: str | None = None
    figure_id: str | None = None
    cells: list[dict[str, Any]] | None = None


class TemporalScope(BaseModel):
    as_of: date | None = None
    label: str = "current"
