"""MongoDB document schemas, factories, validators, and indexes for gaps, evidence, validation, reports, and orchestration."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING

from backend.app.core.database import ensure_utc, utcnow

RESEARCH_GAPS_COLLECTION = "research_gaps"
EVIDENCE_RECORDS_COLLECTION = "evidence_records"
VALIDATION_DECISIONS_COLLECTION = "validation_decisions"
GENERATED_REPORTS_COLLECTION = "generated_reports"
ORCHESTRATION_RUNS_COLLECTION = "orchestration_runs"


def _uuid() -> str:
    return str(uuid.uuid4())


def new_research_gap_doc(
    *,
    project_id: str,
    user_id: str,
    gap_id: str,
    title: str,
    gap_json: Dict[str, Any],
    gap_category: str = "Evidence-Supported Gap",
    is_speculative: bool = False,
    evidence_strength: str = "moderate",
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "gap_id": gap_id,
        "title": title,
        "gap_category": gap_category or "Evidence-Supported Gap",
        "is_speculative": bool(is_speculative),
        "evidence_strength": evidence_strength or "moderate",
        "gap_json": gap_json,
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_evidence_record_doc(
    *,
    project_id: str,
    user_id: str,
    paper_id: str,
    excerpt: str,
    gap_id: Optional[str] = None,
    finding_type: str = "General",
    page: Optional[int] = None,
    section: Optional[str] = None,
    evidence_status: str = "verbatim_abstract",
    verification_status: str = "unverified",
    verification_notes: Optional[str] = None,
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "paper_id": paper_id,
        "gap_id": gap_id,
        "finding_type": finding_type or "General",
        "page": int(page) if isinstance(page, int) else None,
        "section": section,
        "excerpt": excerpt,
        "evidence_status": evidence_status or "verbatim_abstract",
        "verification_status": verification_status or "unverified",
        "verification_notes": verification_notes,
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_validation_decision_doc(
    *,
    project_id: str,
    user_id: str,
    output3_fingerprint: str,
    report_version_number: int = 1,
    claim_verifications_json: Optional[Dict[str, Any]] = None,
    gap_reviews_json: Optional[Dict[str, Any]] = None,
    rq_alignments_json: Optional[Dict[str, Any]] = None,
    completeness_checklist_json: Optional[Dict[str, Any]] = None,
    verification_agent_result_json: Optional[Dict[str, Any]] = None,
    report_validation_result_json: Optional[Dict[str, Any]] = None,
    audit_trail_json: Optional[List[Dict[str, Any]]] = None,
    reviewer_notes: Optional[str] = None,
    overall_status: str = "pending_review",
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "output3_fingerprint": output3_fingerprint,
        "report_version_number": int(report_version_number),
        "claim_verifications_json": dict(claim_verifications_json or {}),
        "gap_reviews_json": dict(gap_reviews_json or {}),
        "rq_alignments_json": dict(rq_alignments_json or {}),
        "completeness_checklist_json": dict(completeness_checklist_json or {}),
        "verification_agent_result_json": verification_agent_result_json,
        "report_validation_result_json": report_validation_result_json,
        "audit_trail_json": list(audit_trail_json or []),
        "reviewer_notes": reviewer_notes,
        "overall_status": overall_status or "pending_review",
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


def new_generated_report_doc(
    *,
    project_id: str,
    user_id: str,
    title: str,
    research_topic: str,
    output3_json: Dict[str, Any],
    document_model_json: Dict[str, Any],
    markdown_content: str,
    report_version: str = "3.0.0",
    output3_fingerprint: Optional[str] = None,
    review_status: str = "unreviewed",
    exports_json: Optional[List[Any]] = None,
    report_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": report_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "title": title,
        "research_topic": research_topic,
        "report_version": report_version or "3.0.0",
        "output3_fingerprint": output3_fingerprint,
        "review_status": review_status or "unreviewed",
        "output3_json": output3_json,
        "document_model_json": document_model_json,
        "markdown_content": markdown_content,
        "exports_json": list(exports_json or []),
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


def new_orchestration_run_doc(
    *,
    execution_id: str,
    user_id: str,
    research_topic: str,
    project_id: Optional[str] = None,
    execution_status: str = "INITIALIZING",
    snapshot_json: Optional[Dict[str, Any]] = None,
    run_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": run_id or _uuid(),
        "execution_id": execution_id,
        "user_id": user_id,
        "project_id": project_id,
        "research_topic": research_topic,
        "execution_status": execution_status or "INITIALIZING",
        "snapshot_json": snapshot_json,
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


RESEARCH_GAPS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "project_id", "user_id", "gap_id", "title", "is_speculative", "gap_json", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "gap_id": {"bsonType": "string"},
        "title": {"bsonType": "string"},
        "gap_category": {"bsonType": "string"},
        "is_speculative": {"bsonType": "bool"},
        "evidence_strength": {"bsonType": "string"},
        "gap_json": {"bsonType": "object"},
        "created_at": {"bsonType": "date"},
    },
}

EVIDENCE_RECORDS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "project_id", "user_id", "paper_id", "excerpt", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "paper_id": {"bsonType": "string"},
        "gap_id": {"bsonType": ["string", "null"]},
        "finding_type": {"bsonType": "string"},
        "page": {"bsonType": ["int", "null"]},
        "section": {"bsonType": ["string", "null"]},
        "excerpt": {"bsonType": "string"},
        "evidence_status": {"bsonType": "string"},
        "verification_status": {"bsonType": "string"},
        "verification_notes": {"bsonType": ["string", "null"]},
        "created_at": {"bsonType": "date"},
    },
}

VALIDATION_DECISIONS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "project_id", "user_id", "output3_fingerprint", "report_version_number", "overall_status", "created_at", "updated_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "output3_fingerprint": {"bsonType": "string"},
        "report_version_number": {"bsonType": "int"},
        "claim_verifications_json": {"bsonType": "object"},
        "gap_reviews_json": {"bsonType": "object"},
        "rq_alignments_json": {"bsonType": "object"},
        "completeness_checklist_json": {"bsonType": "object"},
        "verification_agent_result_json": {"bsonType": ["object", "null"]},
        "report_validation_result_json": {"bsonType": ["object", "null"]},
        "audit_trail_json": {"bsonType": "array"},
        "reviewer_notes": {"bsonType": ["string", "null"]},
        "overall_status": {"bsonType": "string"},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

GENERATED_REPORTS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "id",
        "project_id",
        "user_id",
        "title",
        "research_topic",
        "report_version",
        "review_status",
        "output3_json",
        "document_model_json",
        "markdown_content",
        "created_at",
        "updated_at",
    ],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "title": {"bsonType": "string"},
        "research_topic": {"bsonType": "string"},
        "report_version": {"bsonType": "string"},
        "output3_fingerprint": {"bsonType": ["string", "null"]},
        "review_status": {"bsonType": "string"},
        "output3_json": {"bsonType": "object"},
        "document_model_json": {"bsonType": "object"},
        "markdown_content": {"bsonType": "string"},
        "exports_json": {"bsonType": "array"},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

ORCHESTRATION_RUNS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "execution_id", "user_id", "research_topic", "execution_status", "created_at", "updated_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "execution_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "project_id": {"bsonType": ["string", "null"]},
        "research_topic": {"bsonType": "string"},
        "execution_status": {"bsonType": "string"},
        "snapshot_json": {"bsonType": ["object", "null"]},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

REPORT_COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    RESEARCH_GAPS_COLLECTION: {
        "validator": RESEARCH_GAPS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_research_gaps_id"}),
            ([("project_id", ASCENDING), ("gap_id", ASCENDING)], {"name": "ix_research_gaps_proj_gap"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING)], {"name": "ix_research_gaps_user_proj"}),
        ],
    },
    EVIDENCE_RECORDS_COLLECTION: {
        "validator": EVIDENCE_RECORDS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_evidence_records_id"}),
            ([("project_id", ASCENDING), ("paper_id", ASCENDING)], {"name": "ix_evidence_records_proj_paper"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING)], {"name": "ix_evidence_records_user_proj"}),
        ],
    },
    VALIDATION_DECISIONS_COLLECTION: {
        "validator": VALIDATION_DECISIONS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_validation_decisions_id"}),
            (
                [("project_id", ASCENDING), ("output3_fingerprint", ASCENDING)],
                {"unique": True, "name": "ux_validation_decisions_proj_fp"},
            ),
            ([("project_id", ASCENDING), ("updated_at", DESCENDING)], {"name": "ix_validation_decisions_proj_updated"}),
            ([("user_id", ASCENDING)], {"name": "ix_validation_decisions_user"}),
        ],
    },
    GENERATED_REPORTS_COLLECTION: {
        "validator": GENERATED_REPORTS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_generated_reports_id"}),
            ([("user_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_generated_reports_user_created"}),
            ([("project_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_generated_reports_proj_created"}),
        ],
    },
    ORCHESTRATION_RUNS_COLLECTION: {
        "validator": ORCHESTRATION_RUNS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_orchestration_runs_id"}),
            ([("execution_id", ASCENDING)], {"unique": True, "name": "ux_orchestration_runs_exec_id"}),
            ([("user_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_orchestration_runs_user_created"}),
            ([("project_id", ASCENDING)], {"name": "ix_orchestration_runs_proj"}),
        ],
    },
}
