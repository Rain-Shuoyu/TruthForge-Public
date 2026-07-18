"""Agent exports."""

from truthforge.agents.baseline import BaselineAgent
from truthforge.agents.claim import ClaimAgent
from truthforge.agents.contradiction import ContradictionAgent
from truthforge.agents.credibility import CredibilityAgent
from truthforge.agents.evidence import EvidenceAgent
from truthforge.agents.evidence_admission import EvidenceAdmissionAgent
from truthforge.agents.explanation import ExplanationAgent
from truthforge.agents.red_team import RedTeamAgent
from truthforge.agents.requirement_support import RequirementSupportAgent
from truthforge.agents.timeline import TimelineAgent
from truthforge.agents.verdict import VerdictAgent

__all__ = [
    "BaselineAgent",
    "ClaimAgent",
    "ContradictionAgent",
    "CredibilityAgent",
    "EvidenceAgent",
    "EvidenceAdmissionAgent",
    "ExplanationAgent",
    "RedTeamAgent",
    "RequirementSupportAgent",
    "TimelineAgent",
    "VerdictAgent",
]
