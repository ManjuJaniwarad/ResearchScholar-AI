"""Dashboard Overview and Research Project CRUD routes with strict user ownership isolation."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from backend.app.api.helpers import (
    enrich_report_summaries,
    get_owned_project,
    get_project_counts_map,
    log_activity,
    serialize_project_summary,
    serialize_validation_row,
)
from backend.app.core.database import get_db, to_iso, utcnow
from backend.app.core.security import get_current_user
from backend.app.models.agent_rag import (
    AGENT_EXECUTIONS_COLLECTION,
    AGENT_MESSAGES_COLLECTION,
    DOCUMENT_CHUNKS_COLLECTION,
)
from backend.app.models.paper import (
    DISCOVERED_PAPERS_COLLECTION,
    PAPER_ANALYSES_COLLECTION,
    UPLOADED_FILES_COLLECTION,
)
from backend.app.models.project import (
    ACTIVITY_LOGS_COLLECTION,
    RESEARCH_PROJECTS_COLLECTION,
    new_project_doc,
)
from backend.app.models.report import (
    EVIDENCE_RECORDS_COLLECTION,
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    RESEARCH_GAPS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
)
from backend.app.rag.rag_service import get_rag_service
from backend.app.schemas.project import (
    ActivityItem,
    DashboardStatsResponse,
    ProjectCreateRequest,
    ProjectDetailResponse,
    ProjectSummary,
    ProjectUpdateRequest,
)
from backend.app.services.storage_service import get_storage_backend

router = APIRouter(prefix="/api", tags=["Dashboard & Projects"])


@router.get("/dashboard", response_model=DashboardStatsResponse)
def get_dashboard(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    uid = str(current_user["id"])
    projects = list(
        db[RESEARCH_PROJECTS_COLLECTION]
        .find({"user_id": uid}, {"_id": 0})
        .sort("last_opened_at", DESCENDING)
    )
    total_papers = db[DISCOVERED_PAPERS_COLLECTION].count_documents({"user_id": uid})
    reports = list(
        db[GENERATED_REPORTS_COLLECTION]
        .find({"user_id": uid}, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(8)
    )
    total_reports = db[GENERATED_REPORTS_COLLECTION].count_documents({"user_id": uid})
    activities = list(
        db[ACTIVITY_LOGS_COLLECTION]
        .find({"user_id": uid}, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(12)
    )

    in_progress = sum(1 for p in projects if p.get("status") != "completed")
    completed = sum(1 for p in projects if p.get("status") == "completed")

    recent_projects_docs = projects[:6]
    counts_map = get_project_counts_map(db, [p["id"] for p in recent_projects_docs])
    recent_reports_list = enrich_report_summaries(db, reports)

    return DashboardStatsResponse(
        total_projects=len(projects),
        projects_in_progress=in_progress,
        completed_projects=completed,
        total_papers_discovered=total_papers,
        total_reports_generated=total_reports,
        recent_projects=[
            serialize_project_summary(db, p, counts=counts_map.get(p["id"]))
            for p in recent_projects_docs
        ],
        recent_reports=recent_reports_list,
        recent_activity=[ActivityItem.model_validate(a) for a in activities],
    )


@router.get("/projects", response_model=List[ProjectSummary])
def list_projects(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    uid = str(current_user["id"])
    projects = list(
        db[RESEARCH_PROJECTS_COLLECTION]
        .find({"user_id": uid}, {"_id": 0})
        .sort("last_opened_at", DESCENDING)
    )
    counts_map = get_project_counts_map(db, [p["id"] for p in projects])
    return [serialize_project_summary(db, p, counts=counts_map.get(p["id"])) for p in projects]


@router.post("/projects", response_model=ProjectSummary, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    uid = str(current_user["id"])
    y_min = min(payload.year_min, payload.year_max)
    y_max = max(payload.year_min, payload.year_max)

    project_doc = new_project_doc(
        user_id=uid,
        title=payload.title.strip(),
        research_topic=payload.research_topic.strip(),
        research_question=(payload.research_question or "").strip() or None,
        objectives_json=[o.strip() for o in payload.objectives if o and o.strip()],
        domain=(payload.domain or "").strip() or None,
        keywords_json=[k.strip() for k in payload.keywords if k and k.strip()],
        year_min=y_min,
        year_max=y_max,
        paper_count_pref=payload.paper_count_pref,
        preferred_sources_json=payload.preferred_sources or ["OpenAlex", "arXiv", "Semantic Scholar", "Crossref"],
        inclusion_terms_json=[t.strip() for t in payload.inclusion_terms if t and t.strip()],
        exclusion_terms_json=[t.strip() for t in payload.exclusion_terms if t and t.strip()],
        current_stage="created",
        status="in_progress",
    )
    db[RESEARCH_PROJECTS_COLLECTION].insert_one(dict(project_doc))

    log_activity(
        db,
        user_id=uid,
        project_id=project_doc["id"],
        action=f"Created project \"{project_doc['title']}\"",
        stage="created",
        details=f"Topic: {project_doc['research_topic']}",
    )
    return serialize_project_summary(
        db,
        project_doc,
        counts={
            "paper_count": 0,
            "selected_paper_count": 0,
            "analysis_count": 0,
            "gap_count": 0,
            "report_count": 0,
        },
    )


@router.get("/projects/{project_id}", response_model=ProjectDetailResponse)
def get_project_detail(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid = str(project["id"])
    now = utcnow()
    db[RESEARCH_PROJECTS_COLLECTION].update_one(
        {"id": pid},
        {"$set": {"last_opened_at": now}},
    )
    project["last_opened_at"] = now

    paper_docs = list(
        db[DISCOVERED_PAPERS_COLLECTION]
        .find({"project_id": pid}, {"_id": 0})
        .sort("created_at", ASCENDING)
    )
    papers_out = []
    for p in paper_docs:
        rec = dict(p.get("raw_record_json") or {})
        rec.update(
            {
                "id": p["id"],
                "paper_id": p["paper_id"],
                "title": p["title"],
                "authors": p.get("authors_json") or [],
                "year": p.get("year"),
                "doi": p.get("doi"),
                "abstract": p.get("abstract"),
                "source": p.get("source"),
                "source_database": p.get("source"),
                "verified_source_url": p.get("verified_source_url"),
                "url": p.get("verified_source_url"),
                "pdf_url": p.get("pdf_url"),
                "open_access_status": p.get("open_access_status"),
                "full_text_status": p.get("full_text_status"),
                "citation_count": p.get("citation_count", 0),
                "venue": p.get("venue"),
                "keywords": p.get("keywords_json") or [],
                "relevance_score": p.get("relevance_score"),
                "relevance_explanation": p.get("relevance_explanation"),
                "is_selected": bool(p.get("is_selected", False)),
                "is_saved": bool(p.get("is_saved", False)),
                "tags": p.get("tags_json") or [],
                "notes": p.get("notes"),
                "metadata_warnings": p.get("metadata_warnings_json") or [],
            }
        )
        papers_out.append(rec)

    file_docs = list(
        db[UPLOADED_FILES_COLLECTION]
        .find({"project_id": pid}, {"_id": 0})
        .sort("created_at", ASCENDING)
    )
    files_out = [
        {
            "id": f["id"],
            "paper_id": f["paper_id"],
            "original_filename": f["original_filename"],
            "file_size": f["file_size"],
            "extraction_status": f["extraction_status"],
            "is_scanned": bool(f.get("is_scanned", False)),
            "warning": f.get("warning"),
            "page_count": f.get("page_count", 0),
            "section_count": f.get("section_count", 0),
            "sections": f.get("sections_json") or [],
            "created_at": to_iso(f.get("created_at")),
        }
        for f in file_docs
    ]

    analysis_docs = list(
        db[PAPER_ANALYSES_COLLECTION]
        .find({"project_id": pid}, {"_id": 0})
        .sort("created_at", ASCENDING)
    )

    latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid},
        {"_id": 0},
        sort=[("updated_at", DESCENDING)],
    )
    validation_out = serialize_validation_row(db, latest_val, pid) if latest_val else None

    report_docs = list(
        db[GENERATED_REPORTS_COLLECTION]
        .find({"project_id": pid}, {"_id": 0})
        .sort("created_at", DESCENDING)
    )
    reports_out = enrich_report_summaries(db, report_docs)

    return ProjectDetailResponse(
        project=serialize_project_summary(db, project),
        custom_instructions=project.get("custom_instructions"),
        inclusion_terms=project.get("inclusion_terms_json") or [],
        exclusion_terms=project.get("exclusion_terms_json") or [],
        discovery_metadata=project.get("discovery_metadata_json"),
        output1=project.get("output1_json"),
        output2=project.get("output2_json"),
        output3=project.get("output3_json"),
        papers=papers_out,
        uploaded_files=files_out,
        analyses=[a["analysis_json"] for a in analysis_docs if a.get("analysis_json") is not None],
        validation=validation_out,
        reports=reports_out,
        agent_execution_log=project.get("agent_execution_log_json") or [],
    )


@router.patch("/projects/{project_id}", response_model=ProjectSummary)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid = str(project["id"])
    uid = str(current_user["id"])

    updates: Dict[str, Any] = {"updated_at": utcnow()}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.research_topic is not None:
        updates["research_topic"] = payload.research_topic.strip()
    if payload.research_question is not None:
        updates["research_question"] = payload.research_question.strip() or None
    if payload.objectives is not None:
        updates["objectives_json"] = [o.strip() for o in payload.objectives if o and o.strip()]
    if payload.domain is not None:
        updates["domain"] = payload.domain.strip() or None
    if payload.keywords is not None:
        updates["keywords_json"] = [k.strip() for k in payload.keywords if k and k.strip()]
    if payload.year_min is not None:
        updates["year_min"] = int(payload.year_min)
    if payload.year_max is not None:
        updates["year_max"] = int(payload.year_max)
    if payload.paper_count_pref is not None:
        updates["paper_count_pref"] = int(payload.paper_count_pref)
    if payload.preferred_sources is not None:
        updates["preferred_sources_json"] = payload.preferred_sources
    if payload.inclusion_terms is not None:
        updates["inclusion_terms_json"] = payload.inclusion_terms
    if payload.exclusion_terms is not None:
        updates["exclusion_terms_json"] = payload.exclusion_terms
    if payload.custom_instructions is not None:
        updates["custom_instructions"] = payload.custom_instructions

    db[RESEARCH_PROJECTS_COLLECTION].update_one({"id": pid}, {"$set": updates})
    updated = db[RESEARCH_PROJECTS_COLLECTION].find_one({"id": pid}, {"_id": 0})
    log_activity(db, user_id=uid, project_id=pid, action="Updated project settings")
    return serialize_project_summary(db, updated)


@router.delete("/projects/{project_id}")
def delete_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid = str(project["id"])
    uid = str(current_user["id"])

    storage = get_storage_backend()
    for uf in db[UPLOADED_FILES_COLLECTION].find({"project_id": pid}, {"_id": 0, "storage_key": 1}):
        try:
            storage.delete(uf["storage_key"])
        except Exception:
            pass

    try:
        get_rag_service().store.delete_project(pid)
    except Exception:
        pass

    # Deterministic, idempotent cascade deletion across all project-scoped collections
    for coll_name in [
        DISCOVERED_PAPERS_COLLECTION,
        UPLOADED_FILES_COLLECTION,
        PAPER_ANALYSES_COLLECTION,
        RESEARCH_GAPS_COLLECTION,
        EVIDENCE_RECORDS_COLLECTION,
        VALIDATION_DECISIONS_COLLECTION,
        GENERATED_REPORTS_COLLECTION,
        DOCUMENT_CHUNKS_COLLECTION,
        AGENT_MESSAGES_COLLECTION,
        AGENT_EXECUTIONS_COLLECTION,
        ACTIVITY_LOGS_COLLECTION,
    ]:
        db[coll_name].delete_many({"project_id": pid})

    # Preserve orchestration history records while detaching the deleted project reference (matches SQLite ON DELETE SET NULL)
    db[ORCHESTRATION_RUNS_COLLECTION].update_many(
        {"project_id": pid},
        {"$set": {"project_id": None, "updated_at": utcnow()}},
    )
    db[RESEARCH_PROJECTS_COLLECTION].delete_one({"id": pid, "user_id": uid})
    log_activity(db, user_id=uid, action=f"Deleted project \"{project['title']}\"")
    return {"success": True, "deleted_project_id": pid}
