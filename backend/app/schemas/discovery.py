"""Discovery Agent & Output 1 v1.0.0 Pydantic Schemas."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class DiscoveryQueryPlan(BaseModel):
    """Structured LLM output from Gemini for Discovery Query Planning."""
    classified_domain: str
    research_concepts: List[str] = Field(default_factory=list)
    synonyms: List[str] = Field(default_factory=list)
    search_queries: List[str] = Field(default_factory=list, min_length=1, max_length=6)
    recommended_sources: List[str] = Field(default_factory=list)
    reasoning_summary: str


class PaperRelevanceAssessment(BaseModel):
    paper_id: str
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    relevance_label: Literal["highly_relevant", "relevant", "adjacent", "off_topic"]
    relevance_explanation: str
    recommend_select: bool
    metadata_warnings: List[str] = Field(default_factory=list)


class DiscoveryRelevanceBatch(BaseModel):
    """Structured LLM output from Gemini evaluating genuine retrieved papers."""
    assessments: List[PaperRelevanceAssessment]
    corpus_observations: str


class DiscoverySearchRequest(BaseModel):
    project_id: Optional[str] = None
    topic: str = Field(..., min_length=2, max_length=500)
    question: Optional[str] = Field(default="", max_length=2000)
    objectives: List[str] = Field(default_factory=list)
    domain: Optional[str] = Field(default="")
    keywords: List[str] = Field(default_factory=list)
    yearRange: List[int] = Field(default_factory=lambda: [2018, 2026], min_length=2, max_length=2)
    preferredSources: List[str] = Field(
        default_factory=lambda: ["Local Corpus"]
    )
    papersRequired: int = Field(default=15, ge=1, le=50)
    inclusionTerms: List[str] = Field(default_factory=list)
    exclusionTerms: List[str] = Field(default_factory=list)
    ieeeApiKey: Optional[str] = None
    includeLocalCorpus: bool = True
    searchScope: Literal["project", "library", "all"] = "all"

    @field_validator("topic")
    @classmethod
    def _validate_topic_not_blank(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 2:
            raise ValueError("Research topic must be a non-empty string of at least 2 characters.")
        return cleaned


class BibliographicImportRequest(BaseModel):
    format: Literal["auto", "json", "bibtex", "ris"] = "auto"
    content: Optional[str] = None
    records: Optional[List[Dict[str, Any]]] = None
    sourceLabel: Optional[str] = None


class PaperSelectionItem(BaseModel):
    paper_id: str
    is_selected: bool


class PaperSelectionRequest(BaseModel):
    selections: List[PaperSelectionItem]


class SavePaperToggleRequest(BaseModel):
    paper_id: str
    is_saved: Optional[bool] = None
    tags: Optional[List[str]] = None
    notes: Optional[str] = None
    paper: Optional[Dict[str, Any]] = None
