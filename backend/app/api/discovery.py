"""Module 1: Discovery Agent, Paper Selection, and Saved Papers routes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.discovery_agent import AcademicDiscoveryAgent
from backend.app.api.helpers import (
    append_project_agent_log,
    get_owned_project,
    log_activity,
    raise_for_llm_error,
)
from backend.app.core.database import get_db, utcnow
from backend.app.core.security import get_current_user
from backend.app.llm.exceptions import LLMExecutionError
from backend.app.models.paper import (
    DISCOVERED_PAPERS_COLLECTION,
    UPLOADED_FILES_COLLECTION,
    new_discovered_paper_doc,
)
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.discovery import (
    BibliographicImportRequest,
    DiscoverySearchRequest,
    PaperSelectionRequest,
    SavePaperToggleRequest,
)
from backend.app.services.academic_search_service import (
    normalize_doi,
    normalize_title,
    parse_bibliographic_records,
)

router = APIRouter(prefix="/api", tags=["Module 1 Discovery"])


def _persist_discovered_papers(
    db: Database,
    project: Dict[str, Any],
    user: Dict[str, Any],
    output1: Dict[str, Any],
) -> None:
    pid_proj = str(project["id"])
    uid = str(user["id"])
    now = utcnow()

    existing_rows = list(db[DISCOVERED_PAPERS_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
    uploaded_pids = set(db[UPLOADED_FILES_COLLECTION].distinct("paper_id", {"project_id": pid_proj}))
    existing_by_pid = {r["paper_id"]: r for r in existing_rows}
    new_papers = output1.get("papers") or []
    new_pids = {p.get("paper_id") or "paper-unknown" for p in new_papers}

    for row in existing_rows:
        if row["paper_id"] in new_pids:
            continue
        is_imported = row.get("open_access_status") == "imported_metadata" or bool(
            (row.get("raw_record_json") or {}).get("is_imported")
        )
        if row.get("is_saved") or is_imported or row["paper_id"] in uploaded_pids:
            db[DISCOVERED_PAPERS_COLLECTION].update_one(
                {"id": row["id"]},
                {"$set": {"is_selected": False, "updated_at": now}},
            )
        else:
            db[DISCOVERED_PAPERS_COLLECTION].delete_one({"id": row["id"]})

    for p in new_papers:
        pid = str(p.get("paper_id") or "paper-unknown")
        existing = existing_by_pid.get(pid)
        raw_score = p.get("relevance_score")
        if existing:
            merged_raw = dict(existing.get("raw_record_json") or {})
            merged_raw.update(p)
            db[DISCOVERED_PAPERS_COLLECTION].update_one(
                {"id": existing["id"]},
                {
                    "$set": {
                        "title": p.get("title") or existing["title"],
                        "authors_json": p.get("authors") or existing.get("authors_json") or [],
                        "year": p.get("year") if isinstance(p.get("year"), int) else existing.get("year"),
                        "doi": p.get("doi") or existing.get("doi"),
                        "abstract": p.get("abstract") if p.get("abstract") is not None else existing.get("abstract"),
                        "source": p.get("source") or p.get("source_database") or existing.get("source"),
                        "verified_source_url": p.get("verified_source_url") or p.get("url") or existing.get("verified_source_url"),
                        "pdf_url": p.get("pdf_url"),
                        "open_access_status": p.get("open_access_status") or existing.get("open_access_status") or "closed",
                        "full_text_status": p.get("full_text_status") or existing.get("full_text_status") or "restricted",
                        "citation_count": int(p.get("citation_count") or existing.get("citation_count") or 0),
                        "venue": p.get("venue") or existing.get("venue"),
                        "keywords_json": p.get("keywords") or existing.get("keywords_json") or [],
                        "relevance_score": float(raw_score) if isinstance(raw_score, (int, float)) else None,
                        "relevance_explanation": p.get("relevance_explanation"),
                        "is_selected": bool(p.get("is_selected", True)),
                        "metadata_warnings_json": p.get("metadata_warnings") or [],
                        "raw_record_json": merged_raw,
                        "updated_at": now,
                    }
                },
            )
        else:
            doc = new_discovered_paper_doc(
                project_id=pid_proj,
                user_id=uid,
                paper_id=pid,
                title=p.get("title") or "Untitled Paper",
                authors_json=p.get("authors") or [],
                year=p.get("year") if isinstance(p.get("year"), int) else None,
                doi=p.get("doi"),
                abstract=p.get("abstract"),
                source=p.get("source") or p.get("source_database") or None,
                verified_source_url=p.get("verified_source_url") or p.get("url"),
                pdf_url=p.get("pdf_url"),
                open_access_status=p.get("open_access_status") or "closed",
                full_text_status=p.get("full_text_status") or "restricted",
                citation_count=int(p.get("citation_count") or 0),
                venue=p.get("venue"),
                keywords_json=p.get("keywords") or [],
                relevance_score=float(raw_score) if isinstance(raw_score, (int, float)) else None,
                relevance_explanation=p.get("relevance_explanation"),
                is_selected=bool(p.get("is_selected", True)),
                metadata_warnings_json=p.get("metadata_warnings") or [],
                raw_record_json=p,
            )
            db[DISCOVERED_PAPERS_COLLECTION].insert_one(dict(doc))

    proj_updates: Dict[str, Any] = {
        "discovery_metadata_json": output1.get("search_metadata"),
        "output1_json": output1,
        "updated_at": now,
    }
    if output1.get("papers"):
        proj_updates["current_stage"] = "selection"
    project.update(proj_updates)
    db[RESEARCH_PROJECTS_COLLECTION].update_one({"id": pid_proj}, {"$set": proj_updates})


async def _execute_discovery(
    payload: DiscoverySearchRequest,
    user: Dict[str, Any],
    db: Database,
    project: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    agent = AcademicDiscoveryAgent()
    uid = str(user["id"])
    pid_proj = str(project["id"]) if project else payload.project_id
    try:
        result = await agent.run(
            request=payload,
            project_id=pid_proj,
            ieee_institutional_url=user.get("ieee_institutional_url"),
            db=db,
            user_id=uid,
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    output1 = result.output
    if project:
        _persist_discovered_papers(db, project, user, output1)
        append_project_agent_log(db, project, result.to_log_entry())
        get_agent_coordinator().record_execution(
            db=db,
            user_id=uid,
            result=result,
            stage="discovery",
            project_id=str(project["id"]),
        )
        log_activity(
            db,
            user_id=uid,
            project_id=str(project["id"]),
            action=f"Discovered {len(output1.get('papers') or [])} paper(s)",
            stage="discovery",
            details=f"Query: {payload.topic}",
        )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "output1": output1,
        "papers": output1.get("papers") or [],
        "searchMetadata": output1.get("search_metadata"),
        "expansion": (output1.get("search_metadata") or {}).get("query_expansion"),
        "sourcesSucceeded": (output1.get("search_metadata") or {}).get("sources_succeeded"),
        "sourceAttribution": (output1.get("search_metadata") or {}).get("source_attribution"),
    }


@router.post("/projects/{project_id}/discover")
async def discover_for_project(
    project_id: str,
    payload: DiscoverySearchRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    return await _execute_discovery(payload, current_user, db, project=project)


@router.post("/academic/search")
async def search_academic_compat(
    payload: DiscoverySearchRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, payload.project_id, current_user) if payload.project_id else None
    return await _execute_discovery(payload, current_user, db, project=project)


@router.post("/projects/{project_id}/papers/selection")
def update_paper_selections(
    project_id: str,
    payload: PaperSelectionRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])
    sel_map = {str(item.paper_id): bool(item.is_selected) for item in payload.selections}
    now = utcnow()

    papers = list(db[DISCOVERED_PAPERS_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
    for p in papers:
        pid = p["paper_id"]
        if pid in sel_map:
            new_sel = sel_map[pid]
            p["is_selected"] = new_sel
            update_fields: Dict[str, Any] = {"is_selected": new_sel, "updated_at": now}
            if p.get("raw_record_json"):
                updated_raw = dict(p["raw_record_json"])
                updated_raw["is_selected"] = new_sel
                update_fields["raw_record_json"] = updated_raw
            db[DISCOVERED_PAPERS_COLLECTION].update_one({"id": p["id"]}, {"$set": update_fields})

    proj_updates: Dict[str, Any] = {"last_opened_at": now, "updated_at": now}
    if project.get("output1_json"):
        o1 = dict(project["output1_json"])
        source_records = o1.get("all_papers") or o1.get("papers") or []
        selected_records = []
        all_updated = []
        for rec in source_records:
            pid = rec.get("paper_id")
            r = dict(rec)
            if pid in sel_map:
                r["is_selected"] = sel_map[pid]
            all_updated.append(r)
            if r.get("is_selected", True):
                selected_records.append(r)
        o1["all_papers"] = all_updated
        o1["papers"] = selected_records
        proj_updates["output1_json"] = o1

    db[RESEARCH_PROJECTS_COLLECTION].update_one({"id": pid_proj}, {"$set": proj_updates})
    selected_count = sum(1 for p in papers if p.get("is_selected"))
    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action=f"Updated paper selection ({selected_count} selected)",
        stage="selection",
    )
    return {"success": True, "selected_count": selected_count, "total_count": len(papers)}


@router.post("/projects/{project_id}/papers/save")
def toggle_save_paper(
    project_id: str,
    payload: SavePaperToggleRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])
    paper_id = str(payload.paper_id)
    now = utcnow()

    row = db[DISCOVERED_PAPERS_COLLECTION].find_one(
        {"project_id": pid_proj, "paper_id": paper_id},
        {"_id": 0},
    )
    if not row:
        if not payload.paper:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found in project.")
        p = payload.paper
        row = new_discovered_paper_doc(
            project_id=pid_proj,
            user_id=uid,
            paper_id=paper_id,
            title=p.get("title") or "Untitled Paper",
            authors_json=p.get("authors") or [],
            year=p.get("year") if isinstance(p.get("year"), int) else None,
            doi=p.get("doi"),
            abstract=p.get("abstract"),
            source=p.get("source") or p.get("source_database") or None,
            verified_source_url=p.get("verified_source_url") or p.get("url"),
            pdf_url=p.get("pdf_url"),
            open_access_status=p.get("open_access_status") or "closed",
            full_text_status=p.get("full_text_status") or "restricted",
            citation_count=int(p.get("citation_count") or 0),
            venue=p.get("venue"),
            keywords_json=p.get("keywords") or [],
            is_saved=True if payload.is_saved is None else bool(payload.is_saved),
            tags_json=payload.tags if payload.tags is not None else [],
            notes=payload.notes,
            raw_record_json=p,
        )
        db[DISCOVERED_PAPERS_COLLECTION].insert_one(dict(row))
    else:
        new_saved = payload.is_saved if payload.is_saved is not None else not bool(row.get("is_saved"))
        updates: Dict[str, Any] = {"is_saved": bool(new_saved), "updated_at": now}
        if payload.tags is not None:
            updates["tags_json"] = payload.tags
        if payload.notes is not None:
            updates["notes"] = payload.notes
        db[DISCOVERED_PAPERS_COLLECTION].update_one({"id": row["id"]}, {"$set": updates})
        row.update(updates)

    return {
        "success": True,
        "paper_id": row["paper_id"],
        "is_saved": bool(row.get("is_saved")),
        "tags": row.get("tags_json") or [],
        "notes": row.get("notes"),
    }


@router.get("/saved-papers")
def list_saved_papers(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    uid = str(current_user["id"])
    rows = list(
        db[DISCOVERED_PAPERS_COLLECTION]
        .find({"user_id": uid, "is_saved": True}, {"_id": 0})
        .sort("updated_at", DESCENDING)
    )
    items: List[Dict[str, Any]] = []
    for r in rows:
        item = dict(r.get("raw_record_json") or {})
        item.update(
            {
                "id": r["id"],
                "project_id": r["project_id"],
                "paper_id": r["paper_id"],
                "title": r["title"],
                "authors": r.get("authors_json") or [],
                "year": r.get("year"),
                "doi": r.get("doi"),
                "abstract": r.get("abstract"),
                "source": r.get("source"),
                "verified_source_url": r.get("verified_source_url"),
                "is_saved": bool(r.get("is_saved")),
                "tags": r.get("tags_json") or [],
                "notes": r.get("notes"),
            }
        )
        items.append(item)
    return {"success": True, "papers": items}


@router.post("/projects/{project_id}/papers/import", status_code=status.HTTP_201_CREATED)
def import_bibliographic_papers(
    project_id: str,
    payload: BibliographicImportRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    """Import local bibliographic records (JSON, BibTeX, or RIS) into the project corpus."""
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])
    try:
        parsed_records = parse_bibliographic_records(
            content=payload.content,
            records=payload.records,
            fmt=payload.format,
            source_label=payload.sourceLabel,
            ieee_institutional_url=current_user.get("ieee_institutional_url"),
        )
    except (ValueError, Exception) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    existing_rows = list(
        db[DISCOVERED_PAPERS_COLLECTION].find(
            {"project_id": pid_proj},
            {"_id": 0, "paper_id": 1, "doi": 1, "title": 1},
        )
    )
    seen_pids = {r["paper_id"] for r in existing_rows}
    seen_dois = {normalize_doi(r.get("doi")) for r in existing_rows if normalize_doi(r.get("doi"))}
    seen_titles = {normalize_title(r.get("title")) for r in existing_rows if normalize_title(r.get("title"))}

    imported_papers: List[Dict[str, Any]] = []
    docs_to_insert: List[Dict[str, Any]] = []
    skipped_duplicates = 0

    for rec in parsed_records:
        pid = rec["paper_id"]
        norm_d = normalize_doi(rec.get("doi"))
        norm_t = normalize_title(rec.get("title"))
        if pid in seen_pids or (norm_d and norm_d in seen_dois) or (norm_t and norm_t in seen_titles):
            skipped_duplicates += 1
            continue
        seen_pids.add(pid)
        if norm_d:
            seen_dois.add(norm_d)
        if norm_t:
            seen_titles.add(norm_t)

        doc = new_discovered_paper_doc(
            project_id=pid_proj,
            user_id=uid,
            paper_id=pid,
            title=rec["title"],
            authors_json=rec.get("authors") or [],
            year=rec.get("year"),
            doi=rec.get("doi"),
            abstract=rec.get("abstract"),
            source=rec.get("source") or None,
            verified_source_url=rec.get("verified_source_url"),
            pdf_url=None,
            open_access_status="imported_metadata",
            full_text_status="restricted",
            citation_count=int(rec.get("citation_count") or 0),
            venue=rec.get("venue"),
            keywords_json=rec.get("keywords") or [],
            relevance_score=None,
            relevance_explanation=None,
            is_selected=True,
            is_saved=True,
            metadata_warnings_json=rec.get("metadata_warnings") or [],
            raw_record_json=rec,
        )
        docs_to_insert.append(doc)
        imported_papers.append(rec)

    if docs_to_insert:
        db[DISCOVERED_PAPERS_COLLECTION].insert_many([dict(d) for d in docs_to_insert])

    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action=f"Imported {len(imported_papers)} bibliographic record(s)",
        stage="discovery",
        details=f"Format: {payload.format}, Skipped duplicates: {skipped_duplicates}",
    )
    return {
        "success": True,
        "imported_count": len(imported_papers),
        "skipped_duplicates": skipped_duplicates,
        "papers": imported_papers,
    }
