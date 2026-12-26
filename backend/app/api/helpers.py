"""Shared router helpers: project ownership checks, activity logging, MongoDB serialization, and LLM error mapping."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException, status
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.core.database import to_iso, utcnow
from backend.app.core.logging import logger
from backend.app.llm.exceptions import (
    LLMConfigurationError,
    LLMExecutionError,
    LLMOutputValidationError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.models.paper import DISCOVERED_PAPERS_COLLECTION, PAPER_ANALYSES_COLLECTION
from backend.app.models.project import (
    ACTIVITY_LOGS_COLLECTION,
    RESEARCH_PROJECTS_COLLECTION,
    new_activity_log_doc,
)
from backend.app.models.report import (
    GENERATED_REPORTS_COLLECTION,
    RESEARCH_GAPS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
)
from backend.app.models.user import USERS_COLLECTION
from backend.app.schemas.project import ProjectSummary


def get_owned_project(db: Database, project_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    pid = str(project_id)
    uid = str(user["id"])
    project = db[RESEARCH_PROJECTS_COLLECTION].find_one({"id": pid}, {"_id": 0})
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found.")
    if project.get("user_id") != uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this research project.",
        )
    return project


def log_activity(
    db: Database,
    user_id: str,
    action: str,
    project_id: Optional[str] = None,
    stage: Optional[str] = None,
    status_str: str = "success",
    details: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    entry = new_activity_log_doc(
        user_id=str(user_id),
        project_id=str(project_id) if project_id is not None else None,
        action=action,
        stage=stage,
        status=status_str,
        details=details,
        metadata_json=metadata,
    )
    db[ACTIVITY_LOGS_COLLECTION].insert_one(dict(entry))
    return entry


def get_project_counts_map(db: Database, project_ids: Iterable[str]) -> Dict[str, Dict[str, int]]:
    pids = [str(pid) for pid in project_ids if pid]
    counts: Dict[str, Dict[str, int]] = {
        pid: {
            "paper_count": 0,
            "selected_paper_count": 0,
            "analysis_count": 0,
            "gap_count": 0,
            "report_count": 0,
        }
        for pid in pids
    }
    if not pids:
        return counts

    for row in db[DISCOVERED_PAPERS_COLLECTION].aggregate(
        [
            {"$match": {"project_id": {"$in": pids}}},
            {
                "$group": {
                    "_id": "$project_id",
                    "total": {"$sum": 1},
                    "selected": {"$sum": {"$cond": [{"$eq": ["$is_selected", True]}, 1, 0]}},
                }
            },
        ]
    ):
        pid = row["_id"]
        if pid in counts:
            counts[pid]["paper_count"] = int(row.get("total", 0))
            counts[pid]["selected_paper_count"] = int(row.get("selected", 0))

    for coll_name, key, extra_match in [
        (PAPER_ANALYSES_COLLECTION, "analysis_count", {}),
        (RESEARCH_GAPS_COLLECTION, "gap_count", {"is_speculative": False}),
        (GENERATED_REPORTS_COLLECTION, "report_count", {}),
    ]:
        match_filter: Dict[str, Any] = {"project_id": {"$in": pids}, **extra_match}
        for row in db[coll_name].aggregate(
            [
                {"$match": match_filter},
                {"$group": {"_id": "$project_id", "total": {"$sum": 1}}},
            ]
        ):
            pid = row["_id"]
            if pid in counts:
                counts[pid][key] = int(row.get("total", 0))

    return counts


def serialize_project_summary(
    db: Database,
    project: Dict[str, Any],
    counts: Optional[Dict[str, int]] = None,
) -> ProjectSummary:
    pid = str(project["id"])
    if counts is None:
        counts = {
            "paper_count": db[DISCOVERED_PAPERS_COLLECTION].count_documents({"project_id": pid}),
            "selected_paper_count": db[DISCOVERED_PAPERS_COLLECTION].count_documents(
                {"project_id": pid, "is_selected": True}
            ),
            "analysis_count": db[PAPER_ANALYSES_COLLECTION].count_documents({"project_id": pid}),
            "gap_count": db[RESEARCH_GAPS_COLLECTION].count_documents({"project_id": pid, "is_speculative": False}),
            "report_count": db[GENERATED_REPORTS_COLLECTION].count_documents({"project_id": pid}),
        }

    return ProjectSummary(
        id=pid,
        title=project["title"],
        research_topic=project["research_topic"],
        research_question=project.get("research_question"),
        objectives_json=project.get("objectives_json") or [],
        domain=project.get("domain"),
        keywords_json=project.get("keywords_json") or [],
        year_min=project["year_min"],
        year_max=project["year_max"],
        paper_count_pref=project["paper_count_pref"],
        preferred_sources_json=project.get("preferred_sources_json") or [],
        inclusion_terms_json=project.get("inclusion_terms_json") or [],
        exclusion_terms_json=project.get("exclusion_terms_json") or [],
        custom_instructions=project.get("custom_instructions"),
        current_stage=project["current_stage"],
        status=project["status"],
        last_opened_at=project["last_opened_at"],
        created_at=project["created_at"],
        updated_at=project["updated_at"],
        paper_count=counts.get("paper_count", 0),
        selected_paper_count=counts.get("selected_paper_count", 0),
        analysis_count=counts.get("analysis_count", 0),
        gap_count=counts.get("gap_count", 0),
        report_count=counts.get("report_count", 0),
    )


VALIDATION_META_KEY = "_validation_meta"


def pack_validation_checklist(
    checklist: Optional[Dict[str, Any]],
    reviewer_name: Optional[str] = None,
    edited_claims: Optional[Dict[str, Any]] = None,
    removed_claim_ids: Optional[list] = None,
) -> Dict[str, Any]:
    cleaned = {k: v for k, v in (checklist or {}).items() if k != VALIDATION_META_KEY}
    meta: Dict[str, Any] = {}
    if reviewer_name is not None and str(reviewer_name).strip():
        meta["reviewer_name"] = str(reviewer_name).strip()
    if edited_claims:
        meta["edited_claims"] = dict(edited_claims)
    if removed_claim_ids:
        meta["removed_claim_ids"] = list(removed_claim_ids)
    if meta:
        cleaned[VALIDATION_META_KEY] = meta
    return cleaned


def unpack_validation_checklist(checklist: Optional[Dict[str, Any]]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    raw = dict(checklist or {})
    meta = raw.pop(VALIDATION_META_KEY, None)
    if not isinstance(meta, dict):
        meta = {}
    return raw, meta


def serialize_validation_row(db: Database, val_doc: Dict[str, Any], project_id: str) -> Dict[str, Any]:
    checklist, meta = unpack_validation_checklist(val_doc.get("completeness_checklist_json"))
    reviewer_name = meta.get("reviewer_name")
    if not reviewer_name:
        audit = val_doc.get("audit_trail_json") if isinstance(val_doc.get("audit_trail_json"), list) else []
        for entry in reversed(audit):
            if isinstance(entry, dict) and entry.get("actor") and entry.get("actor") != "Evidence Verification Agent":
                reviewer_name = str(entry["actor"]).strip()
                break
    if not reviewer_name and val_doc.get("user_id"):
        user_obj = db[USERS_COLLECTION].find_one(
            {"id": str(val_doc["user_id"])},
            {"_id": 0, "full_name": 1},
        )
        if user_obj and user_obj.get("full_name"):
            reviewer_name = user_obj["full_name"]

    return {
        "id": val_doc["id"],
        "project_id": project_id,
        "output3_fingerprint": val_doc["output3_fingerprint"],
        "report_version_number": val_doc["report_version_number"],
        "claim_verifications": val_doc.get("claim_verifications_json") or {},
        "gap_reviews": val_doc.get("gap_reviews_json") or {},
        "rq_alignments": val_doc.get("rq_alignments_json") or {},
        "completeness_checklist": checklist,
        "verification_agent_result": val_doc.get("verification_agent_result_json"),
        "report_validation_result": val_doc.get("report_validation_result_json"),
        "audit_trail": val_doc.get("audit_trail_json") or [],
        "reviewer_notes": val_doc.get("reviewer_notes") or "",
        "reviewer_name": reviewer_name or "",
        "edited_claims": meta.get("edited_claims") or {},
        "removed_claim_ids": meta.get("removed_claim_ids") or [],
        "overall_status": val_doc["overall_status"],
        "updated_at": to_iso(val_doc.get("updated_at")),
    }


def compute_validation_flags(validation_dict: Optional[dict], snapshot_status: str) -> tuple[str, bool]:
    if not validation_dict:
        return snapshot_status, False
    live_status = validation_dict.get("overall_status") or snapshot_status
    claims = validation_dict.get("claim_verifications") or {}
    reviews = validation_dict.get("gap_reviews") or {}
    reviewed_claims = sum(
        1 for v in claims.values() if isinstance(v, dict) and v.get("status") not in (None, "", "unreviewed")
    )
    reviewed_gaps = sum(1 for v in reviews.values() if isinstance(v, dict) and len(v) > 0)
    is_validated = (
        live_status in ("approved", "validated", "completed", "reviewed", "in_review", "revisions_required")
        or reviewed_claims > 0
        or reviewed_gaps > 0
    )
    return live_status, is_validated


def serialize_report_summary(
    r: Dict[str, Any],
    live_review_status: Optional[str] = None,
    is_validated_export: Optional[bool] = None,
) -> dict:
    payload = {
        "id": r["id"],
        "project_id": r["project_id"],
        "title": r["title"],
        "research_topic": r["research_topic"],
        "report_version": r["report_version"],
        "output3_fingerprint": r.get("output3_fingerprint"),
        "review_status": live_review_status or r["review_status"],
        "snapshot_review_status": r["review_status"],
        "created_at": to_iso(r.get("created_at")),
        "updated_at": to_iso(r.get("updated_at")),
    }
    if is_validated_export is not None:
        payload["is_validated_export"] = is_validated_export
    return payload


def enrich_report_summaries(db: Database, rows: List[Dict[str, Any]]) -> list[dict]:
    val_by_pid: Dict[str, Optional[dict]] = {}
    for pid in {str(r["project_id"]) for r in rows if r.get("project_id")}:
        latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
            {"project_id": pid},
            {"_id": 0},
            sort=[("updated_at", DESCENDING)],
        )
        val_by_pid[pid] = serialize_validation_row(db, latest_val, pid) if latest_val else None

    result = []
    for r in rows:
        live_status, is_validated = compute_validation_flags(val_by_pid.get(r["project_id"]), r["review_status"])
        result.append(serialize_report_summary(r, live_review_status=live_status, is_validated_export=is_validated))
    return result


def append_project_agent_log(db: Database, project: Dict[str, Any], log_entry: Dict[str, Any]) -> None:
    logs = list(project.get("agent_execution_log_json") or [])
    logs.append(log_entry)
    trimmed = logs[-50:]
    now = utcnow()
    project["agent_execution_log_json"] = trimmed
    project["last_opened_at"] = now
    project["updated_at"] = now
    db[RESEARCH_PROJECTS_COLLECTION].update_one(
        {"id": str(project["id"])},
        {
            "$set": {
                "agent_execution_log_json": trimmed,
                "last_opened_at": now,
                "updated_at": now,
            }
        },
    )


def raise_for_llm_error(exc: Exception) -> None:
    if isinstance(exc, (LLMUnavailableError, LLMConfigurationError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "LLM_UNAVAILABLE",
                "message": str(exc),
                "instructions": getattr(exc, "instructions", []),
                "action": "Start Ollama locally (ollama serve) and pull the configured LLM and embedding models.",
            },
        )
    if isinstance(exc, LLMTimeoutError):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={
                "code": "LLM_TIMEOUT",
                "message": str(exc),
                "retryable": True,
            },
        )
    if isinstance(exc, LLMOutputValidationError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "LLM_INVALID_OUTPUT",
                "message": str(exc),
                "retryable": False,
            },
        )
    if isinstance(exc, LLMExecutionError):
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": "LLM_EXECUTION_ERROR",
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    logger.exception("Unhandled error in LLM/analysis API endpoint: %s", exc)
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected internal server error occurred. Please try again or inspect server logs.",
    )
