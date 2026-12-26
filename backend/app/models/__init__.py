"""MongoDB collection definitions, document factories, and schemas for ResearchScholar AI."""

from __future__ import annotations

from typing import Any, Dict

from backend.app.models.agent_rag import (
    AGENT_EXECUTIONS_COLLECTION,
    AGENT_MESSAGES_COLLECTION,
    AGENT_RAG_COLLECTION_DEFINITIONS,
    DOCUMENT_CHUNKS_COLLECTION,
    new_agent_execution_doc,
    new_agent_message_doc,
    new_document_chunk_doc,
)
from backend.app.models.paper import (
    DISCOVERED_PAPERS_COLLECTION,
    PAPER_ANALYSES_COLLECTION,
    PAPER_COLLECTION_DEFINITIONS,
    UPLOADED_FILES_COLLECTION,
    new_discovered_paper_doc,
    new_paper_analysis_doc,
    new_uploaded_file_doc,
)
from backend.app.models.project import (
    ACTIVITY_LOGS_COLLECTION,
    PROJECT_COLLECTION_DEFINITIONS,
    RESEARCH_PROJECTS_COLLECTION,
    new_activity_log_doc,
    new_project_doc,
)
from backend.app.models.report import (
    EVIDENCE_RECORDS_COLLECTION,
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    REPORT_COLLECTION_DEFINITIONS,
    RESEARCH_GAPS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_evidence_record_doc,
    new_generated_report_doc,
    new_orchestration_run_doc,
    new_research_gap_doc,
    new_validation_decision_doc,
)
from backend.app.models.user import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    REFRESH_SESSIONS_COLLECTION,
    USER_COLLECTION_DEFINITIONS,
    USERS_COLLECTION,
    new_password_reset_token_doc,
    new_refresh_session_doc,
    new_user_doc,
)

COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    **USER_COLLECTION_DEFINITIONS,
    **PROJECT_COLLECTION_DEFINITIONS,
    **PAPER_COLLECTION_DEFINITIONS,
    **REPORT_COLLECTION_DEFINITIONS,
    **AGENT_RAG_COLLECTION_DEFINITIONS,
}

__all__ = [
    "COLLECTION_DEFINITIONS",
    "USERS_COLLECTION",
    "REFRESH_SESSIONS_COLLECTION",
    "PASSWORD_RESET_TOKENS_COLLECTION",
    "RESEARCH_PROJECTS_COLLECTION",
    "ACTIVITY_LOGS_COLLECTION",
    "DISCOVERED_PAPERS_COLLECTION",
    "UPLOADED_FILES_COLLECTION",
    "PAPER_ANALYSES_COLLECTION",
    "RESEARCH_GAPS_COLLECTION",
    "EVIDENCE_RECORDS_COLLECTION",
    "VALIDATION_DECISIONS_COLLECTION",
    "GENERATED_REPORTS_COLLECTION",
    "ORCHESTRATION_RUNS_COLLECTION",
    "DOCUMENT_CHUNKS_COLLECTION",
    "AGENT_MESSAGES_COLLECTION",
    "AGENT_EXECUTIONS_COLLECTION",
    "new_user_doc",
    "new_refresh_session_doc",
    "new_password_reset_token_doc",
    "new_project_doc",
    "new_activity_log_doc",
    "new_discovered_paper_doc",
    "new_uploaded_file_doc",
    "new_paper_analysis_doc",
    "new_research_gap_doc",
    "new_evidence_record_doc",
    "new_validation_decision_doc",
    "new_generated_report_doc",
    "new_orchestration_run_doc",
    "new_document_chunk_doc",
    "new_agent_message_doc",
    "new_agent_execution_doc",
]
