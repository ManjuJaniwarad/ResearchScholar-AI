"""Research Gap Analysis Agent, Evidence Verification Agent & Output 3 v3.0.0 Schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class GapSupportingQuoteRef(BaseModel):
    paper_id: str
    finding: str = "Limitations"
    excerpt: str
    page: Optional[int] = None
    section: str = "Body"
    relevance: str = ""


class GeminiGapCandidate(BaseModel):
    gap_id: str
    title: str
    gap_type: str
    is_speculative: bool
    gap_category: Literal["Evidence-Supported Gap", "Speculative Opportunity", "Unverified Candidate (Requires Review)"]
    description: str
    why_gap_exists: str
    research_significance: str
    scope_relevance: Literal["directly_relevant", "potentially_relevant", "out_of_scope"]
    scope_relevance_explanation: str
    affected_paper_ids: List[str]
    relevant_limitations: List[str] = Field(default_factory=list)
    supporting_evidence: List[GapSupportingQuoteRef] = Field(default_factory=list)
    evidence_strength: Literal["strong", "moderate", "weak", "speculative"]
    evidence_strength_rationale: str
    potential_methodology: str
    future_directions: List[str] = Field(default_factory=list)
    proposed_research_questions: List[str] = Field(default_factory=list)
    proposed_objectives: List[str] = Field(default_factory=list)


class GeminiGapTension(BaseModel):
    conflict_type: Literal[
        "Genuine Empirical Contradiction",
        "Methodological Divergence",
        "Evaluation Protocol Fragmentation",
        "Performance vs Practicality Trade-off",
    ]
    topic: str
    paper_ids: List[str]
    observation_a: str
    observation_b: str
    comparability_basis: str
    implication: str


class GeminiClusterTheme(BaseModel):
    cluster_id: str
    theme: str
    name: str
    description: str
    affected_paper_ids: List[str]


class GeminiGapSynthesisOutput(BaseModel):
    """Structured contextual gap reasoning output from Gemini."""
    is_evidence_sufficient: bool
    sufficiency_level: Literal["sufficient", "limited", "insufficient"]
    sufficiency_message: str
    sufficiency_recommendation: str
    themes: List[GeminiClusterTheme] = Field(default_factory=list)
    tensions: List[GeminiGapTension] = Field(default_factory=list)
    gaps: List[GeminiGapCandidate] = Field(default_factory=list)
    rejected_out_of_scope: List[Dict[str, str]] = Field(default_factory=list)
    objectives_summary: str = ""
    methodologies_summary: str = ""
    datasets_summary: str = ""
    metrics_summary: str = ""
    results_summary: str = ""
    consensus_findings: str = ""
    executive_summary: str = ""
    overall_conclusion: str = ""


class GapAnalyzeRequest(BaseModel):
    project_id: Optional[str] = None
    output2Payload: Optional[Dict[str, Any]] = None
    preferences: Dict[str, Any] = Field(default_factory=dict)


class VerificationIssue(BaseModel):
    claim_id: str
    paper_id: Optional[str] = None
    issue_type: Literal[
        "missing_evidence",
        "invalid_paper_id",
        "quote_mismatch",
        "page_mismatch",
        "boilerplate_detected",
        "overstatement",
        "beyond_evidence_rq",
        "unrelated_evidence",
        "abstract_only_caution",
    ]
    severity: Literal["high", "medium", "low"]
    description: str
    requires_human_review: bool = True


class GeminiSemanticAuditItem(BaseModel):
    claim_id: str
    overstates_source: bool = False
    rq_beyond_evidence: bool = False
    unrelated_evidence: bool = False
    rationale: str = ""


class GeminiSemanticAuditOutput(BaseModel):
    audited_claims: List[GeminiSemanticAuditItem] = Field(default_factory=list)


LocalClusterTheme = GeminiClusterTheme
LocalGapCandidate = GeminiGapCandidate
LocalGapTension = GeminiGapTension
LocalGapSynthesisOutput = GeminiGapSynthesisOutput
LocalSemanticAuditItem = GeminiSemanticAuditItem
LocalSemanticAuditOutput = GeminiSemanticAuditOutput


class ReportValidationIssue(BaseModel):
    section: str
    issue_type: Literal[
        "missing_section",
        "citation_mismatch",
        "evidence_gap_mismatch",
        "rq_traceability_gap",
        "contradiction_or_duplication",
        "overclaim_or_scope_drift",
        "formatting_disclosure_gap",
    ]
    severity: Literal["high", "medium", "low"]
    description: str
    recommendation: str = ""


class ReportValidationAuditOutput(BaseModel):
    overall_assessment: str
    section_alignment_ok: bool = True
    citation_integrity_ok: bool = True
    rq_ro_traceability_ok: bool = True
    issues: List[ReportValidationIssue] = Field(default_factory=list)


class EvidenceVerificationRequest(BaseModel):
    project_id: Optional[str] = None
    output3Payload: Optional[Dict[str, Any]] = None
    output2Payload: Optional[Dict[str, Any]] = None


class ReportValidationRequest(BaseModel):
    project_id: Optional[str] = None
    reportId: Optional[str] = None
    output3Payload: Optional[Dict[str, Any]] = None
    output2Payload: Optional[Dict[str, Any]] = None
    documentModel: Optional[Dict[str, Any]] = None

