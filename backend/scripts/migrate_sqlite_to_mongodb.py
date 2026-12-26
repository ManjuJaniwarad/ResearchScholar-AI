"""Idempotent, non-destructive SQLite-to-MongoDB migration & post-migration verification utility.

Reads an existing SQLite database strictly in read-only mode (`?mode=ro`), preserves all record IDs,
JSON payloads, booleans, and UTC timestamps, ensures MongoDB collections/validators/indexes exist,
and runs post-migration count, ownership/reference, uploaded PDF file, and FAISS index verification.

Never modifies or deletes the source SQLite database, `.data/uploads/`, `.data/vectorstore/`, or `.data/orchestrations/`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import mongomock
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from backend.app.core.config import get_settings
from backend.app.core.database import ensure_schema_and_indexes, ensure_utc, sanitize_mongo_uri
from backend.app.models import (
    ACTIVITY_LOGS_COLLECTION,
    AGENT_EXECUTIONS_COLLECTION,
    AGENT_MESSAGES_COLLECTION,
    DISCOVERED_PAPERS_COLLECTION,
    DOCUMENT_CHUNKS_COLLECTION,
    EVIDENCE_RECORDS_COLLECTION,
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    PAPER_ANALYSES_COLLECTION,
    PASSWORD_RESET_TOKENS_COLLECTION,
    REFRESH_SESSIONS_COLLECTION,
    RESEARCH_GAPS_COLLECTION,
    RESEARCH_PROJECTS_COLLECTION,
    UPLOADED_FILES_COLLECTION,
    USERS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_activity_log_doc,
    new_agent_execution_doc,
    new_agent_message_doc,
    new_discovered_paper_doc,
    new_document_chunk_doc,
    new_evidence_record_doc,
    new_generated_report_doc,
    new_orchestration_run_doc,
    new_paper_analysis_doc,
    new_password_reset_token_doc,
    new_project_doc,
    new_refresh_session_doc,
    new_research_gap_doc,
    new_uploaded_file_doc,
    new_user_doc,
    new_validation_decision_doc,
)


def _row_val(row: sqlite3.Row, key: str, default: Any = None) -> Any:
    return row[key] if key in row.keys() else default


def _parse_bool(val: Any, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off", ""):
            return False
    return bool(val)


def _parse_int(val: Any, default: Optional[int] = None) -> Optional[int]:
    if val is None or val == "":
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _parse_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _parse_dt(val: Any) -> Optional[datetime]:
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return ensure_utc(val)
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(val, tz=timezone.utc)
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return None
        try:
            return ensure_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
    return None


def _parse_json_list(val: Any, default: Optional[List[Any]] = None) -> List[Any]:
    if val is None:
        return list(default) if default is not None else []
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return list(default) if default is not None else []
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass
    return list(default) if default is not None else []


def _parse_json_dict(val: Any, default: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    if val is None:
        return dict(default) if default is not None else None
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return dict(default) if default is not None else None
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return dict(default) if default is not None else None


def _map_user(row: sqlite3.Row) -> Dict[str, Any]:
    return new_user_doc(
        user_id=str(row["id"]),
        full_name=str(row["full_name"]),
        email=str(row["email"]),
        password_hash=str(row["password_hash"]),
        institution=_row_val(row, "institution"),
        orcid=_row_val(row, "orcid"),
        research_field=_row_val(row, "research_field"),
        ieee_institutional_url=_row_val(row, "ieee_institutional_url"),
        role=str(_row_val(row, "role", "scholar") or "scholar"),
        terms_accepted=_parse_bool(_row_val(row, "terms_accepted"), default=True),
        terms_accepted_at=_parse_dt(_row_val(row, "terms_accepted_at")),
        is_active=_parse_bool(_row_val(row, "is_active"), default=True),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
        last_login_at=_parse_dt(_row_val(row, "last_login_at")),
    )


def _map_refresh_session(row: sqlite3.Row) -> Dict[str, Any]:
    return new_refresh_session_doc(
        session_id=str(row["id"]),
        user_id=str(row["user_id"]),
        token_hash=str(row["token_hash"]),
        user_agent=_row_val(row, "user_agent"),
        ip_address=_row_val(row, "ip_address"),
        is_revoked=_parse_bool(_row_val(row, "is_revoked"), default=False),
        expires_at=_parse_dt(_row_val(row, "expires_at")) or datetime.now(timezone.utc),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_password_reset_token(row: sqlite3.Row) -> Dict[str, Any]:
    return new_password_reset_token_doc(
        token_id=str(row["id"]),
        user_id=str(row["user_id"]),
        token_hash=str(row["token_hash"]),
        used=_parse_bool(_row_val(row, "used"), default=False),
        expires_at=_parse_dt(_row_val(row, "expires_at")) or datetime.now(timezone.utc),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_project(row: sqlite3.Row) -> Dict[str, Any]:
    status_val = str(_row_val(row, "status", "in_progress") or "in_progress")
    if status_val not in ("in_progress", "completed"):
        status_val = "completed" if status_val == "complete" else "in_progress"
    return new_project_doc(
        project_id=str(row["id"]),
        user_id=str(row["user_id"]),
        title=str(row["title"]),
        research_topic=str(row["research_topic"]),
        research_question=_row_val(row, "research_question"),
        objectives_json=_parse_json_list(_row_val(row, "objectives_json"), default=[]),
        domain=_row_val(row, "domain"),
        keywords_json=_parse_json_list(_row_val(row, "keywords_json"), default=[]),
        year_min=_parse_int(_row_val(row, "year_min"), 2018) or 2018,
        year_max=_parse_int(_row_val(row, "year_max"), 2026) or 2026,
        paper_count_pref=_parse_int(_row_val(row, "paper_count_pref"), 15) or 15,
        preferred_sources_json=_parse_json_list(
            _row_val(row, "preferred_sources_json"),
            default=["OpenAlex", "arXiv", "Semantic Scholar", "Crossref"],
        ),
        inclusion_terms_json=_parse_json_list(_row_val(row, "inclusion_terms_json"), default=[]),
        exclusion_terms_json=_parse_json_list(_row_val(row, "exclusion_terms_json"), default=[]),
        current_stage=str(_row_val(row, "current_stage", "created") or "created"),
        status=status_val,
        custom_instructions=_row_val(row, "custom_instructions"),
        discovery_metadata_json=_parse_json_dict(_row_val(row, "discovery_metadata_json")),
        output1_json=_parse_json_dict(_row_val(row, "output1_json")),
        output2_json=_parse_json_dict(_row_val(row, "output2_json")),
        output3_json=_parse_json_dict(_row_val(row, "output3_json")),
        agent_execution_log_json=_parse_json_list(_row_val(row, "agent_execution_log_json"), default=[]),
        last_opened_at=_parse_dt(_row_val(row, "last_opened_at")),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_activity_log(row: sqlite3.Row) -> Dict[str, Any]:
    return new_activity_log_doc(
        activity_id=str(row["id"]),
        user_id=str(row["user_id"]),
        project_id=str(row["project_id"]) if _row_val(row, "project_id") is not None else None,
        action=str(row["action"]),
        stage=_row_val(row, "stage"),
        status=str(_row_val(row, "status", "success") or "success"),
        details=_row_val(row, "details"),
        metadata_json=_parse_json_dict(_row_val(row, "metadata_json")),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_discovered_paper(row: sqlite3.Row) -> Dict[str, Any]:
    return new_discovered_paper_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        paper_id=str(row["paper_id"]),
        title=str(row["title"]),
        authors_json=_parse_json_list(_row_val(row, "authors_json"), default=[]),
        year=_parse_int(_row_val(row, "year")),
        doi=_row_val(row, "doi"),
        abstract=_row_val(row, "abstract"),
        source=_row_val(row, "source"),
        verified_source_url=_row_val(row, "verified_source_url"),
        pdf_url=_row_val(row, "pdf_url"),
        open_access_status=str(_row_val(row, "open_access_status", "closed") or "closed"),
        full_text_status=str(_row_val(row, "full_text_status", "restricted") or "restricted"),
        citation_count=_parse_int(_row_val(row, "citation_count"), 0) or 0,
        venue=_row_val(row, "venue"),
        keywords_json=_parse_json_list(_row_val(row, "keywords_json"), default=[]),
        relevance_score=_parse_float(_row_val(row, "relevance_score")),
        relevance_explanation=_row_val(row, "relevance_explanation"),
        is_selected=_parse_bool(_row_val(row, "is_selected"), default=True),
        is_saved=_parse_bool(_row_val(row, "is_saved"), default=False),
        tags_json=_parse_json_list(_row_val(row, "tags_json"), default=[]),
        notes=_row_val(row, "notes"),
        metadata_warnings_json=_parse_json_list(_row_val(row, "metadata_warnings_json"), default=[]),
        raw_record_json=_parse_json_dict(_row_val(row, "raw_record_json")),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_uploaded_file(row: sqlite3.Row) -> Dict[str, Any]:
    return new_uploaded_file_doc(
        file_id=str(row["id"]),
        user_id=str(row["user_id"]),
        project_id=str(row["project_id"]),
        paper_id=str(row["paper_id"]),
        original_filename=str(row["original_filename"]),
        storage_backend=str(_row_val(row, "storage_backend", "local") or "local"),
        storage_key=str(row["storage_key"]),
        content_type=str(_row_val(row, "content_type", "application/pdf") or "application/pdf"),
        file_size=_parse_int(_row_val(row, "file_size"), 0) or 0,
        sha256=str(row["sha256"]),
        extraction_status=str(_row_val(row, "extraction_status", "full_text") or "full_text"),
        is_scanned=_parse_bool(_row_val(row, "is_scanned"), default=False),
        warning=_row_val(row, "warning"),
        page_count=_parse_int(_row_val(row, "page_count"), 0) or 0,
        section_count=_parse_int(_row_val(row, "section_count"), 0) or 0,
        sections_json=_parse_json_list(_row_val(row, "sections_json"), default=[]),
        pages_json=_parse_json_list(_row_val(row, "pages_json"), default=[]),
        extracted_text=_row_val(row, "extracted_text"),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_paper_analysis(row: sqlite3.Row) -> Dict[str, Any]:
    return new_paper_analysis_doc(
        analysis_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        paper_id=str(row["paper_id"]),
        uploaded_file_id=str(row["uploaded_file_id"]) if _row_val(row, "uploaded_file_id") is not None else None,
        title=str(row["title"]),
        document_status=str(_row_val(row, "document_status", "abstract_only") or "abstract_only"),
        analysis_status=str(_row_val(row, "analysis_status", "complete") or "complete"),
        analysis_engine=str(_row_val(row, "analysis_engine", "Ollama Local Research Paper Analysis Agent")),
        analysis_json=_parse_json_dict(_row_val(row, "analysis_json"), default={}) or {},
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_research_gap(row: sqlite3.Row) -> Dict[str, Any]:
    return new_research_gap_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        gap_id=str(row["gap_id"]),
        title=str(row["title"]),
        gap_category=str(_row_val(row, "gap_category", "Evidence-Supported Gap") or "Evidence-Supported Gap"),
        is_speculative=_parse_bool(_row_val(row, "is_speculative"), default=False),
        evidence_strength=str(_row_val(row, "evidence_strength", "moderate") or "moderate"),
        gap_json=_parse_json_dict(_row_val(row, "gap_json"), default={}) or {},
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_evidence_record(row: sqlite3.Row) -> Dict[str, Any]:
    return new_evidence_record_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        paper_id=str(row["paper_id"]),
        gap_id=_row_val(row, "gap_id"),
        finding_type=str(_row_val(row, "finding_type", "General") or "General"),
        page=_parse_int(_row_val(row, "page")),
        section=_row_val(row, "section"),
        excerpt=str(row["excerpt"]),
        evidence_status=str(_row_val(row, "evidence_status", "verbatim_abstract") or "verbatim_abstract"),
        verification_status=str(_row_val(row, "verification_status", "unverified") or "unverified"),
        verification_notes=_row_val(row, "verification_notes"),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_validation_decision(row: sqlite3.Row) -> Dict[str, Any]:
    return new_validation_decision_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        output3_fingerprint=str(row["output3_fingerprint"]),
        report_version_number=_parse_int(_row_val(row, "report_version_number"), 1) or 1,
        claim_verifications_json=_parse_json_dict(_row_val(row, "claim_verifications_json"), default={}),
        gap_reviews_json=_parse_json_dict(_row_val(row, "gap_reviews_json"), default={}),
        rq_alignments_json=_parse_json_dict(_row_val(row, "rq_alignments_json"), default={}),
        completeness_checklist_json=_parse_json_dict(_row_val(row, "completeness_checklist_json"), default={}),
        verification_agent_result_json=_parse_json_dict(_row_val(row, "verification_agent_result_json")),
        audit_trail_json=_parse_json_list(_row_val(row, "audit_trail_json"), default=[]),
        reviewer_notes=_row_val(row, "reviewer_notes"),
        overall_status=str(_row_val(row, "overall_status", "pending_review") or "pending_review"),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_generated_report(row: sqlite3.Row) -> Dict[str, Any]:
    return new_generated_report_doc(
        report_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        title=str(row["title"]),
        research_topic=str(row["research_topic"]),
        report_version=str(_row_val(row, "report_version", "3.0.0") or "3.0.0"),
        output3_fingerprint=_row_val(row, "output3_fingerprint"),
        review_status=str(_row_val(row, "review_status", "unreviewed") or "unreviewed"),
        output3_json=_parse_json_dict(_row_val(row, "output3_json"), default={}) or {},
        document_model_json=_parse_json_dict(_row_val(row, "document_model_json"), default={}) or {},
        markdown_content=str(_row_val(row, "markdown_content", "") or ""),
        exports_json=_parse_json_list(_row_val(row, "exports_json"), default=[]),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_orchestration_run(row: sqlite3.Row) -> Dict[str, Any]:
    return new_orchestration_run_doc(
        run_id=str(row["id"]),
        execution_id=str(row["execution_id"]),
        user_id=str(row["user_id"]),
        project_id=str(row["project_id"]) if _row_val(row, "project_id") is not None else None,
        research_topic=str(row["research_topic"]),
        execution_status=str(_row_val(row, "execution_status", "INITIALIZING") or "INITIALIZING"),
        snapshot_json=_parse_json_dict(_row_val(row, "snapshot_json")),
        created_at=_parse_dt(_row_val(row, "created_at")),
        updated_at=_parse_dt(_row_val(row, "updated_at")),
    )


def _map_document_chunk(row: sqlite3.Row) -> Dict[str, Any]:
    return new_document_chunk_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        paper_id=str(row["paper_id"]),
        uploaded_file_id=str(row["uploaded_file_id"]) if _row_val(row, "uploaded_file_id") is not None else None,
        chunk_id=str(row["chunk_id"]),
        document_id=str(row["document_id"]),
        title=str(row["title"]),
        authors_json=_parse_json_list(_row_val(row, "authors_json"), default=[]),
        year=_parse_int(_row_val(row, "year")),
        doi=_row_val(row, "doi"),
        source=_row_val(row, "source"),
        page=_parse_int(_row_val(row, "page")),
        section=str(_row_val(row, "section", "Body") or "Body"),
        chunk_index=_parse_int(_row_val(row, "chunk_index"), 1) or 1,
        content_scope=str(_row_val(row, "content_scope", "abstract_only") or "abstract_only"),
        original_document_ref=_row_val(row, "original_document_ref"),
        chunk_text=str(row["chunk_text"]),
        word_count=_parse_int(_row_val(row, "word_count"), 0) or 0,
        embedding_model=str(_row_val(row, "embedding_model", "nomic-embed-text") or "nomic-embed-text"),
        embedding_dim=_parse_int(_row_val(row, "embedding_dim"), 0) or 0,
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_agent_message(row: sqlite3.Row) -> Dict[str, Any]:
    return new_agent_message_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]),
        user_id=str(row["user_id"]),
        execution_id=_row_val(row, "execution_id"),
        sender_agent=str(row["sender_agent"]),
        recipient_agent=str(row["recipient_agent"]),
        message_type=str(_row_val(row, "message_type", "evidence_request") or "evidence_request"),
        payload_json=_parse_json_dict(_row_val(row, "payload_json"), default={}),
        status=str(_row_val(row, "status", "delivered") or "delivered"),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


def _map_agent_execution(row: sqlite3.Row) -> Dict[str, Any]:
    return new_agent_execution_doc(
        doc_id=str(row["id"]),
        project_id=str(row["project_id"]) if _row_val(row, "project_id") is not None else None,
        user_id=str(row["user_id"]),
        agent_name=str(row["agent_name"]),
        stage=str(_row_val(row, "stage", "analysis") or "analysis"),
        model_used=str(_row_val(row, "model_used", "qwen2.5:7b-instruct") or "qwen2.5:7b-instruct"),
        status=str(_row_val(row, "status", "completed") or "completed"),
        duration_ms=_parse_int(_row_val(row, "duration_ms"), 0) or 0,
        token_usage_json=_parse_json_dict(_row_val(row, "token_usage_json"), default={}),
        task_plan_json=_parse_json_list(_row_val(row, "task_plan_json"), default=[]),
        reasoning_trace_json=_parse_json_list(_row_val(row, "reasoning_trace_json"), default=[]),
        tools_used_json=_parse_json_list(_row_val(row, "tools_used_json"), default=[]),
        warnings_json=_parse_json_list(_row_val(row, "warnings_json"), default=[]),
        notes=str(_row_val(row, "notes", "") or ""),
        error_detail=_row_val(row, "error_detail"),
        created_at=_parse_dt(_row_val(row, "created_at")),
    )


TABLE_MIGRATION_PLAN: List[Tuple[str, str, Callable[[sqlite3.Row], Dict[str, Any]], List[str]]] = [
    ("users", USERS_COLLECTION, _map_user, ["email"]),
    ("refresh_sessions", REFRESH_SESSIONS_COLLECTION, _map_refresh_session, ["token_hash"]),
    ("password_reset_tokens", PASSWORD_RESET_TOKENS_COLLECTION, _map_password_reset_token, ["token_hash"]),
    ("research_projects", RESEARCH_PROJECTS_COLLECTION, _map_project, []),
    ("activity_logs", ACTIVITY_LOGS_COLLECTION, _map_activity_log, []),
    ("discovered_papers", DISCOVERED_PAPERS_COLLECTION, _map_discovered_paper, ["project_id", "paper_id"]),
    ("uploaded_files", UPLOADED_FILES_COLLECTION, _map_uploaded_file, []),
    ("paper_analyses", PAPER_ANALYSES_COLLECTION, _map_paper_analysis, []),
    ("research_gaps", RESEARCH_GAPS_COLLECTION, _map_research_gap, []),
    ("evidence_records", EVIDENCE_RECORDS_COLLECTION, _map_evidence_record, []),
    ("validation_decisions", VALIDATION_DECISIONS_COLLECTION, _map_validation_decision, ["project_id", "output3_fingerprint"]),
    ("generated_reports", GENERATED_REPORTS_COLLECTION, _map_generated_report, []),
    ("orchestration_runs", ORCHESTRATION_RUNS_COLLECTION, _map_orchestration_run, ["execution_id"]),
    ("document_chunks", DOCUMENT_CHUNKS_COLLECTION, _map_document_chunk, ["chunk_id"]),
    ("agent_messages", AGENT_MESSAGES_COLLECTION, _map_agent_message, []),
    ("agent_executions", AGENT_EXECUTIONS_COLLECTION, _map_agent_execution, []),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _upsert_doc_idempotently(
    coll,
    doc: Dict[str, Any],
    natural_key_fields: List[str],
) -> Tuple[str, str]:
    """Upsert document by `id`, falling back to unique natural keys if legacy SQLite had duplicate natural keys."""
    existing_by_id = coll.find_one({"id": doc["id"]}, {"_id": 1})
    if existing_by_id is not None:
        coll.replace_one({"id": doc["id"]}, dict(doc), upsert=True)
        return ("updated", str(doc["id"]))

    if natural_key_fields:
        nat_filter = {field: doc.get(field) for field in natural_key_fields}
        existing_nat = coll.find_one(nat_filter, {"_id": 0, "id": 1})
        if existing_nat is not None:
            merged = dict(doc)
            merged["id"] = str(existing_nat["id"])
            coll.replace_one({"id": merged["id"]}, merged, upsert=True)
            return ("deduped_updated", merged["id"])

    try:
        coll.replace_one({"id": doc["id"]}, dict(doc), upsert=True)
        return ("inserted", str(doc["id"]))
    except DuplicateKeyError:
        if natural_key_fields:
            nat_filter = {field: doc.get(field) for field in natural_key_fields}
            existing_nat = coll.find_one(nat_filter, {"_id": 0, "id": 1})
            if existing_nat is not None:
                merged = dict(doc)
                merged["id"] = str(existing_nat["id"])
                coll.replace_one({"id": merged["id"]}, merged, upsert=True)
                return ("deduped_updated", merged["id"])
        raise


def _verify_migration(
    *,
    db: Optional[Database],
    staged_docs: Dict[str, List[Dict[str, Any]]],
    table_stats: Dict[str, Dict[str, Any]],
    migrated_ids_by_coll: Dict[str, List[str]],
    upload_dir: Path,
    vector_store_dir: Path,
    dry_run: bool,
) -> Dict[str, Any]:
    """Run non-destructive post-migration verification across counts, refs, uploads, and FAISS indexes."""
    warnings: List[str] = []
    errors: List[str] = []

    if dry_run:
        user_ids = {d["id"] for d in staged_docs.get(USERS_COLLECTION, [])}
        project_ids = {d["id"] for d in staged_docs.get(RESEARCH_PROJECTS_COLLECTION, [])}
        docs_by_coll = staged_docs
    else:
        assert db is not None
        for table_name, coll_name, _mapper, _nat_keys in TABLE_MIGRATION_PLAN:
            stat = table_stats.get(table_name)
            if not stat or not stat["table_exists"]:
                continue
            expected_ids = list(dict.fromkeys(migrated_ids_by_coll.get(coll_name, [])))
            matched = db[coll_name].count_documents({"id": {"$in": expected_ids}}) if expected_ids else 0
            total_in_mongo = db[coll_name].count_documents({})
            stat["mongo_matched_count"] = matched
            stat["mongo_total_count"] = total_in_mongo
            if matched != len(expected_ids):
                errors.append(
                    f"Count mismatch on {coll_name}: expected {len(expected_ids)} migrated docs, found {matched}."
                )
        user_ids = {d["id"] for d in db[USERS_COLLECTION].find({}, {"_id": 0, "id": 1})}
        project_ids = {d["id"] for d in db[RESEARCH_PROJECTS_COLLECTION].find({}, {"_id": 0, "id": 1})}
        docs_by_coll = {
            coll_name: list(db[coll_name].find({}, {"_id": 0}))
            for _t, coll_name, _m, _nk in TABLE_MIGRATION_PLAN
        }

    # Check user_id and project_id referential integrity
    orphan_counts: Dict[str, int] = {}
    nullable_project_colls = {ACTIVITY_LOGS_COLLECTION, ORCHESTRATION_RUNS_COLLECTION, AGENT_EXECUTIONS_COLLECTION}
    for _t, coll_name, _m, _nk in TABLE_MIGRATION_PLAN:
        if coll_name == USERS_COLLECTION:
            continue
        orphans = 0
        for doc in docs_by_coll.get(coll_name, []):
            uid = doc.get("user_id")
            if uid is not None and uid not in user_ids:
                orphans += 1
            if coll_name != RESEARCH_PROJECTS_COLLECTION and "project_id" in doc:
                pid = doc.get("project_id")
                if pid is not None and pid not in project_ids:
                    orphans += 1
                elif pid is None and coll_name not in nullable_project_colls:
                    orphans += 1
        if orphans:
            orphan_counts[coll_name] = orphans
            errors.append(f"Detected {orphans} orphan reference(s) in {coll_name}.")

    # Check uploaded local PDFs still exist on disk (non-destructive check)
    files_checked = 0
    files_present_on_disk = 0
    missing_files: List[str] = []
    for fdoc in docs_by_coll.get(UPLOADED_FILES_COLLECTION, []):
        if fdoc.get("storage_backend", "local") != "local":
            continue
        files_checked += 1
        storage_key = str(fdoc.get("storage_key") or "").strip()
        candidate = Path(storage_key) if Path(storage_key).is_absolute() else (upload_dir / storage_key)
        if candidate.exists():
            files_present_on_disk += 1
        else:
            missing_files.append(storage_key)
    if missing_files:
        warnings.append(
            f"{len(missing_files)} uploaded file reference(s) not present under {upload_dir}: {missing_files[:3]}"
        )

    # Check FAISS vector store metadata matches document_chunks without modifying FAISS indexes
    chunks_by_proj: Dict[str, set[str]] = {}
    for ch in docs_by_coll.get(DOCUMENT_CHUNKS_COLLECTION, []):
        chunks_by_proj.setdefault(str(ch["project_id"]), set()).add(str(ch["chunk_id"]))

    faiss_projects_checked = 0
    faiss_chunks_matched = 0
    for pid, chunk_ids in chunks_by_proj.items():
        meta_path = vector_store_dir / pid / "meta.json"
        if meta_path.exists():
            faiss_projects_checked += 1
            try:
                meta_items = json.loads(meta_path.read_text(encoding="utf-8"))
                meta_chunk_ids = {str(m.get("chunk_id")) for m in meta_items if isinstance(m, dict) and m.get("chunk_id")}
                matched_here = len(chunk_ids & meta_chunk_ids)
                faiss_chunks_matched += matched_here
                if matched_here < len(chunk_ids):
                    warnings.append(
                        f"Project {pid} has {len(chunk_ids)} document_chunks in MongoDB vs {matched_here} matching FAISS meta entries."
                    )
            except Exception as exc:
                warnings.append(f"Could not inspect FAISS metadata for project {pid}: {exc.__class__.__name__}")
        elif chunk_ids:
            warnings.append(f"FAISS index directory not yet present on disk for project {pid} ({len(chunk_ids)} chunks).")

    return {
        "verified": len(errors) == 0,
        "orphan_counts": orphan_counts,
        "files_checked": files_checked,
        "files_present_on_disk": files_present_on_disk,
        "missing_files": missing_files,
        "faiss_projects_checked": faiss_projects_checked,
        "faiss_chunks_matched": faiss_chunks_matched,
        "warnings": warnings,
        "errors": errors,
    }


def migrate_sqlite_to_mongodb(
    sqlite_path: Path | str = Path(".data/researchscholar.db"),
    *,
    mongo_uri: Optional[str] = None,
    db_name: Optional[str] = None,
    db: Optional[Database] = None,
    dry_run: bool = False,
    upload_dir: Optional[Path | str] = None,
    vector_store_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Migrate records non-destructively from SQLite to MongoDB and verify integrity."""
    settings = get_settings()
    sqlite_file = Path(sqlite_path).resolve()
    if not sqlite_file.exists():
        raise FileNotFoundError(f"SQLite database not found at {sqlite_file}")

    source_sha256_before = _sha256_file(sqlite_file)
    resolved_upload_dir = Path(upload_dir or settings.UPLOAD_DIRECTORY).resolve()
    resolved_vector_dir = Path(vector_store_dir or settings.VECTOR_STORE_DIR).resolve()

    resolved_uri = (mongo_uri or settings.resolved_mongodb_uri).strip()
    resolved_db_name = (db_name or settings.resolved_mongodb_db_name).strip()

    owned_client: Optional[Any] = None
    target_db: Optional[Database] = db
    if not dry_run and target_db is None:
        if resolved_uri.startswith("mongomock://"):
            owned_client = mongomock.MongoClient(tz_aware=True)
        else:
            owned_client = MongoClient(
                resolved_uri,
                serverSelectionTimeoutMS=settings.MONGODB_SERVER_SELECTION_TIMEOUT_MS,
                connectTimeoutMS=settings.MONGODB_CONNECT_TIMEOUT_MS,
                socketTimeoutMS=settings.MONGODB_SOCKET_TIMEOUT_MS,
                retryWrites=True,
                retryReads=True,
                tz_aware=True,
            )
            owned_client.admin.command("ping")
        target_db = owned_client[resolved_db_name]

    sqlite_conn = sqlite3.connect(f"file:{sqlite_file.as_posix()}?mode=ro", uri=True)
    sqlite_conn.row_factory = sqlite3.Row

    try:
        if not dry_run and target_db is not None:
            ensure_schema_and_indexes(target_db)

        existing_tables = {
            row["name"]
            for row in sqlite_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        table_stats: Dict[str, Dict[str, Any]] = {}
        staged_docs: Dict[str, List[Dict[str, Any]]] = {}
        migrated_ids_by_coll: Dict[str, List[str]] = {}
        migration_warnings: List[str] = []

        for table_name, coll_name, mapper, nat_keys in TABLE_MIGRATION_PLAN:
            if table_name not in existing_tables:
                table_stats[table_name] = {
                    "collection": coll_name,
                    "table_exists": False,
                    "sqlite_count": 0,
                    "inserted": 0,
                    "updated": 0,
                    "deduped_updated": 0,
                    "mongo_matched_count": 0,
                    "mongo_total_count": 0,
                }
                continue

            rows = sqlite_conn.execute(f"SELECT * FROM {table_name}").fetchall()
            stat = {
                "collection": coll_name,
                "table_exists": True,
                "sqlite_count": len(rows),
                "inserted": 0,
                "updated": 0,
                "deduped_updated": 0,
                "mongo_matched_count": 0,
                "mongo_total_count": 0,
            }
            mapped_list: List[Dict[str, Any]] = []
            id_list: List[str] = []

            for row in rows:
                doc = mapper(row)
                mapped_list.append(doc)
                if not dry_run and target_db is not None:
                    action, effective_id = _upsert_doc_idempotently(target_db[coll_name], doc, nat_keys)
                    stat[action] = stat.get(action, 0) + 1
                    id_list.append(effective_id)
                    if action == "deduped_updated":
                        migration_warnings.append(
                            f"Deduplicated legacy SQLite natural key collision on {table_name} ({nat_keys}) -> kept id {effective_id}"
                        )
                else:
                    id_list.append(str(doc["id"]))

            staged_docs[coll_name] = mapped_list
            migrated_ids_by_coll[coll_name] = id_list
            table_stats[table_name] = stat

        verification = _verify_migration(
            db=target_db,
            staged_docs=staged_docs,
            table_stats=table_stats,
            migrated_ids_by_coll=migrated_ids_by_coll,
            upload_dir=resolved_upload_dir,
            vector_store_dir=resolved_vector_dir,
            dry_run=dry_run,
        )
        verification["warnings"] = migration_warnings + verification["warnings"]

        source_sha256_after = _sha256_file(sqlite_file)
        if source_sha256_before != source_sha256_after:
            verification["verified"] = False
            verification["errors"].append("Source SQLite checksum changed unexpectedly during migration.")

        return {
            "success": bool(verification["verified"]),
            "dry_run": dry_run,
            "sqlite_path": str(sqlite_file),
            "sqlite_sha256": source_sha256_after,
            "sqlite_preserved": source_sha256_before == source_sha256_after,
            "mongo_uri": sanitize_mongo_uri(resolved_uri),
            "database_name": target_db.name if target_db is not None else resolved_db_name,
            "tables": table_stats,
            "total_sqlite_rows": sum(s["sqlite_count"] for s in table_stats.values()),
            "total_migrated_docs": sum(
                s["inserted"] + s["updated"] + s["deduped_updated"] for s in table_stats.values()
            )
            if not dry_run
            else sum(s["sqlite_count"] for s in table_stats.values()),
            "verification": verification,
        }
    finally:
        sqlite_conn.close()
        if owned_client is not None:
            owned_client.close()


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Non-destructive SQLite-to-MongoDB migration and verification tool for ResearchScholar AI."
    )
    parser.add_argument(
        "--sqlite-path",
        default=".data/researchscholar.db",
        help="Path to the source SQLite database file (default: .data/researchscholar.db).",
    )
    parser.add_argument(
        "--mongo-uri",
        default=settings.resolved_mongodb_uri,
        help="Target MongoDB connection URI (defaults to MONGODB_URI / DATABASE_URL).",
    )
    parser.add_argument(
        "--db-name",
        default=None,
        help="Optional target MongoDB database name override.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate SQLite records, references, and storage without writing to MongoDB.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        report = migrate_sqlite_to_mongodb(
            sqlite_path=Path(args.sqlite_path),
            mongo_uri=args.mongo_uri,
            db_name=args.db_name,
            dry_run=bool(args.dry_run),
        )
    except Exception as exc:
        print(json.dumps({"success": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, default=str))
    return 0 if report.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
