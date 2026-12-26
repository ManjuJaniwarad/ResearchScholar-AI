"""Research Project, Dashboard, and Activity Schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=300)
    research_topic: str = Field(..., min_length=2, max_length=400)
    research_question: Optional[str] = Field(default="", max_length=2000)
    objectives: List[str] = Field(default_factory=list)
    domain: Optional[str] = Field(default="", max_length=180)
    keywords: List[str] = Field(default_factory=list)
    year_min: int = Field(default=2018, ge=1950, le=2026)
    year_max: int = Field(default=2026, ge=1950, le=2026)
    paper_count_pref: int = Field(default=15, ge=1, le=50)
    preferred_sources: List[str] = Field(
        default_factory=lambda: ["OpenAlex", "arXiv", "Semantic Scholar", "Crossref"]
    )
    inclusion_terms: List[str] = Field(default_factory=list)
    exclusion_terms: List[str] = Field(default_factory=list)

    @field_validator("research_topic")
    @classmethod
    def _validate_topic_not_blank(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 2:
            raise ValueError("research_topic must be at least 2 non-whitespace characters.")
        return cleaned


class ProjectUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=300)
    research_topic: Optional[str] = Field(default=None, min_length=2, max_length=400)
    research_question: Optional[str] = None
    objectives: Optional[List[str]] = None
    domain: Optional[str] = None
    keywords: Optional[List[str]] = None
    year_min: Optional[int] = Field(default=None, ge=1950, le=2026)
    year_max: Optional[int] = Field(default=None, ge=1950, le=2026)
    paper_count_pref: Optional[int] = Field(default=None, ge=1, le=50)
    preferred_sources: Optional[List[str]] = None
    inclusion_terms: Optional[List[str]] = None
    exclusion_terms: Optional[List[str]] = None
    custom_instructions: Optional[str] = None


class ProjectSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    research_topic: str
    research_question: Optional[str] = None
    objectives_json: List[str] = Field(default_factory=list)
    domain: Optional[str] = None
    keywords_json: List[str] = Field(default_factory=list)
    year_min: int
    year_max: int
    paper_count_pref: int
    preferred_sources_json: List[str] = Field(default_factory=list)
    inclusion_terms_json: List[str] = Field(default_factory=list)
    exclusion_terms_json: List[str] = Field(default_factory=list)
    custom_instructions: Optional[str] = None
    current_stage: str
    status: str
    last_opened_at: datetime
    created_at: datetime
    updated_at: datetime
    paper_count: int = 0
    selected_paper_count: int = 0
    analysis_count: int = 0
    gap_count: int = 0
    report_count: int = 0


class ProjectDetailResponse(BaseModel):
    project: ProjectSummary
    custom_instructions: Optional[str] = None
    inclusion_terms: List[str] = Field(default_factory=list)
    exclusion_terms: List[str] = Field(default_factory=list)
    discovery_metadata: Optional[Dict[str, Any]] = None
    output1: Optional[Dict[str, Any]] = None
    output2: Optional[Dict[str, Any]] = None
    output3: Optional[Dict[str, Any]] = None
    papers: List[Dict[str, Any]] = Field(default_factory=list)
    uploaded_files: List[Dict[str, Any]] = Field(default_factory=list)
    analyses: List[Dict[str, Any]] = Field(default_factory=list)
    validation: Optional[Dict[str, Any]] = None
    reports: List[Dict[str, Any]] = Field(default_factory=list)
    agent_execution_log: List[Dict[str, Any]] = Field(default_factory=list)


class ActivityItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: Optional[str] = None
    action: str
    stage: Optional[str] = None
    status: str
    details: Optional[str] = None
    created_at: datetime


class DashboardStatsResponse(BaseModel):
    total_projects: int
    projects_in_progress: int
    completed_projects: int
    total_papers_discovered: int
    total_reports_generated: int
    recent_projects: List[ProjectSummary]
    recent_reports: List[Dict[str, Any]]
    recent_activity: List[ActivityItem]
