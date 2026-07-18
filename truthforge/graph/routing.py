"""Deterministic routing functions for the TruthForge graph."""

from __future__ import annotations

from typing import Literal

from truthforge.models.state import TruthForgeState

InitializeDestination = Literal["baseline_claim", "claim"]
ClaimDestination = Literal["baseline", "memory"]
EvidenceDestination = Literal["evidence", "credibility"]
VerdictDestination = Literal["red_team", "explanation"]
RedTeamDestination = Literal["evidence", "verdict", "explanation"]
CitationDestination = Literal["formatter", "citation_repair", "citation_downgrade"]


def route_after_initialize(state: TruthForgeState) -> InitializeDestination:
    return "baseline_claim" if state["run_options"].get("run_mode") == "single_agent" else "claim"


def route_after_claim(state: TruthForgeState) -> ClaimDestination:
    return "baseline" if state["run_options"].get("run_mode") == "single_agent" else "memory"


def route_after_evidence(state: TruthForgeState) -> EvidenceDestination:
    claim_ids = {claim.id for claim in state.get("claims", [])}
    finished = set(state.get("evidence_finished_claim_ids", []))
    forced = set(state.get("forced_evidence_claim_ids", [])) & claim_ids
    return "credibility" if claim_ids.issubset(finished) and not forced else "evidence"


def route_after_verdict(state: TruthForgeState) -> VerdictDestination:
    return "red_team" if state["run_options"].get("enable_reflection", True) else "explanation"


def route_after_red_team(state: TruthForgeState) -> RedTeamDestination:
    if state.get("revision_count", 0) >= 1:
        return "explanation"
    issues = [
        issue
        for issue in state.get("red_team_issues", [])
        if issue.resolution == "pending" and issue.recommended_route != "none"
    ]
    if not issues:
        return "explanation"
    if any(issue.recommended_route == "evidence" for issue in issues):
        return "evidence"
    return "verdict"


def route_after_citation_guard(state: TruthForgeState) -> CitationDestination:
    if state.get("citation_guard_passed"):
        return "formatter"
    if state.get("citation_repair_count", 0) < 1:
        return "citation_repair"
    return "citation_downgrade"
