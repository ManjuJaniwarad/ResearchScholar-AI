"""Pydantic-validated Gemini AI Agents for ResearchScholar AI."""

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.agents.discovery_agent import AcademicDiscoveryAgent
from backend.app.agents.paper_analysis_agent import ResearchPaperAnalysisAgent
from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent
from backend.app.agents.evidence_verification_agent import EvidenceVerificationAgent
from backend.app.agents.report_generation_agent import AcademicReportGenerationAgent

__all__ = [
    "AgentExecutionResult",
    "AcademicDiscoveryAgent",
    "ResearchPaperAnalysisAgent",
    "ResearchGapAnalysisAgent",
    "EvidenceVerificationAgent",
    "AcademicReportGenerationAgent",
]
