"""Human Validation & Report Generation / Export Schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class ClaimDecisionUpdate(BaseModel):
    claim_id: str
    status: Literal[
        "unreviewed",
        "supported",
        "partially_supported",
        "unsupported",
        "requires_further_investigation",
        "revision_requested",
    ]
    note: str = ""


class GapReviewUpdate(BaseModel):
    gap_id: str
    decision: Literal[
        "unreviewed",
        "approved",
        "needs_revision",
        "rejected",
    ]
    note: str = ""
    scores: Dict[str, int] = Field(default_factory=dict)


class RqAlignmentUpdate(BaseModel):
    gap_id: str
    alignment: Literal["unreviewed", "strong", "partial", "weak"]
    note: str = ""


class ValidationSaveRequest(BaseModel):
    output3_fingerprint: str
    claim_verifications: Dict[str, Any] = Field(default_factory=dict)
    gap_reviews: Dict[str, Any] = Field(default_factory=dict)
    rq_alignments: Dict[str, Any] = Field(default_factory=dict)
    completeness_checklist: Dict[str, Any] = Field(default_factory=dict)
    reviewer_notes: str = ""
    reviewer_name: Optional[str] = None
    edited_claims: Dict[str, Any] = Field(default_factory=dict)
    removed_claim_ids: List[str] = Field(default_factory=list)
    audit_entry: Optional[Dict[str, Any]] = None


class ReportGenerateRequest(BaseModel):
    project_id: Optional[str] = None
    output3Payload: Optional[Dict[str, Any]] = None
    output2Payload: Optional[Dict[str, Any]] = None
    validationRecord: Optional[Dict[str, Any]] = None
    targetVenue: str = "Peer-Reviewed Academic Synthesis Standard"


class ReportExportRequest(BaseModel):
    format: Literal["pdf", "docx", "markdown", "json", "bibtex"]
