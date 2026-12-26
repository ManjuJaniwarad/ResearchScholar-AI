"""Research Paper Analysis Agent & Output 2 v2.0.0 Pydantic Schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class GroundedEvidenceExtraction(BaseModel):
    finding: Literal[
        "Research Objective",
        "Problem Statement",
        "Methodology",
        "Experimental Results",
        "Limitations",
        "Future Research",
    ]
    page: Optional[int] = None
    section: str
    excerpt: str


class GeminiPaperAnalysisOutput(BaseModel):
    """Structured LLM extraction strictly bounded to real parsed PDF/abstract content."""
    objective: str
    problem_statement: str
    methodology: str
    algorithms: List[str] = Field(default_factory=list)
    dataset_name: str = "Not reported"
    dataset_size: str = "Not reported"
    dataset_domain: str = "Not reported"
    datasets: List[str] = Field(default_factory=list)
    metrics: List[str] = Field(default_factory=list)
    reported_results: List[str] = Field(default_factory=list)
    reported_performance: str = "Not reported"
    limitations: List[str] = Field(default_factory=list)
    future_work: List[str] = Field(default_factory=list)
    conclusion: str = "Not reported"
    structure_sections_detected: List[str] = Field(default_factory=list)
    evidence: List[GroundedEvidenceExtraction] = Field(default_factory=list)
    extraction_limitations: Optional[str] = None


LocalPaperAnalysisOutput = GeminiPaperAnalysisOutput


class ProcessPapersRequest(BaseModel):
    project_id: Optional[str] = None
    output1Payload: Optional[Dict[str, Any]] = None
    customInstructions: str = ""
    pdfUploads: Dict[str, Any] = Field(default_factory=dict)
    selectedPaperIds: Optional[List[str]] = None
    mergeExisting: bool = False


class PdfBase64ParseRequest(BaseModel):
    base64Data: str
    filename: str = "paper.pdf"
