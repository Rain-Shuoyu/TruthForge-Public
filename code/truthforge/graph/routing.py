"""Deterministic routing functions for the TruthForge graph."""

from __future__ import annotations

from typing import Literal

from truthforge.models.state import TruthForgeState


def route_after_evidence(state: TruthForgeState) -> Literal["evidence", "credibility"]:
    claim_ids = {claim.id for claim in state.get("claims", [])}
    finished = set(state.get("evidence_finished_claim_ids", []))
    return "credibility" if claim_ids.issubset(finished) else "evidence"


def route_after_red_team(state: TruthForgeState) -> Literal["evidence", "verdict", "explanation"]:
    revision_count = state.get("revision_count", 0)
    maximum = state["run_options"]["max_revision_count"]
    issues = state.get("red_team_issues", [])
    if revision_count >= maximum or not issues:
        return "explanation"
    if any(issue.recommended_route == "evidence" for issue in issues):
        return "evidence"
    if any(issue.recommended_route == "verdict" for issue in issues):
        return "verdict"
    return "explanation"
