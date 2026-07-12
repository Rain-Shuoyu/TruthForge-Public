"""Structured output contracts for model-driven review agents."""

from __future__ import annotations

from pydantic import BaseModel, Field

from truthforge.models.domain import Contradiction, RedTeamIssue


class ContradictionOutput(BaseModel):
    contradictions: list[Contradiction] = Field(default_factory=list)


class RedTeamOutput(BaseModel):
    issues: list[RedTeamIssue] = Field(default_factory=list)
