"""Module 2: Research Paper Analysis Agent routes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from backend.app.agents.paper_analysis_agent import ResearchPaperAnalysisAgent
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
    PAPER_ANALYSES_COLLECTION,
    UPLOADED_FILES_COLLECTION,
    new_paper_analysis_doc,
)
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.analysis import ProcessPapersRequest

router = APIRouter(prefix="/api", tags=["Module 2 Paper Analysis"])


def _build_output1_from_project(project: Dict[str, Any], db: Database) -> Dict[str, Any]:
    pid_proj = str(project["id"])
    papers = list(db[DISCOVERED_PAPERS_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
    if papers:
        selected = [p for p in papers if p.get("is_selected")]
        if not selected:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No papers are selected for analysis. Select at least one discovered paper in Module 1.",
            )
        paper_dicts = []
        for p in selected:
            rec = dict(p.get("raw_record_json") or {})
            rec.update(
                {
                    "paper_id": p["paper_id"],
                    "title": p["title"],
                    "authors": p.get("authors_json") or [],
                    "year": p.get("year"),
                    "doi": p.get("doi"),
                    "abstract": p.get("abstract"),
                    "source": p.get("source"),
                    "verified_source_url": p.get("verified_source_url"),
                    "pdf_url": p.get("pdf_url"),
                    "open_access_status": p.get("open_access_status"),
                    "full_text_status": p.get("full_text_status"),
                    "citation_count": p.get("citation_count", 0),
                    "venue": p.get("venue"),
                }
            )
            paper_dicts.append(rec)
        return {
            "schema_version": "1.0.0",
            "project_id": pid_proj,
            "research_topic": project["research_topic"],
            "research_question": project.get("research_question") or "",
            "papers": paper_dicts,
        }
    if project.get("output1_json"):
        return project["output1_json"]
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="No Output 1 papers found for this project. Run Module 1 Paper Discovery first.",
    )


def _persist_analyses(
    db: Database,
    project: Dict[str, Any],
    user: Dict[str, Any],
    output2: Dict[str, Any],
    uploaded_map: Dict[str, Dict[str, Any]],
) -> None:
    pid_proj = str(project["id"])
    uid = str(user["id"])
    now = utcnow()
    db[PAPER_ANALYSES_COLLECTION].delete_many({"project_id": pid_proj})

    docs_to_insert: List[Dict[str, Any]] = []
    model_used = output2.get("analysis_metadata", {}).get("model_used", "qwen2.5:7b-instruct")
    for a in output2.get("papers") or []:
        pid = str(a.get("paper_id") or "paper")
        uf = uploaded_map.get(pid)
        docs_to_insert.append(
            new_paper_analysis_doc(
                project_id=pid_proj,
                user_id=uid,
                paper_id=pid,
                uploaded_file_id=uf["id"] if uf else None,
                title=a.get("title") or "Untitled Paper",
                document_status=a.get("document_status") or "abstract_only",
                analysis_status=a.get("analysis_status") or "complete",
                analysis_engine=f"Ollama Local ({model_used})",
                analysis_json=a,
            )
        )
    if docs_to_insert:
        db[PAPER_ANALYSES_COLLECTION].insert_many([dict(d) for d in docs_to_insert])

    proj_updates: Dict[str, Any] = {
        "output2_json": output2,
        "current_stage": "gap_analysis",
        "updated_at": now,
    }
    if project.get("custom_instructions") is not None:
        proj_updates["custom_instructions"] = project["custom_instructions"]
    project.update(proj_updates)
    db[RESEARCH_PROJECTS_COLLECTION].update_one({"id": pid_proj}, {"$set": proj_updates})


async def _run_analysis(
    payload: ProcessPapersRequest,
    user: Dict[str, Any],
    db: Database,
    project: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    uid = str(user["id"])
    pid_proj = str(project["id"]) if project else None

    output1 = payload.output1Payload
    if project and not output1:
        output1 = _build_output1_from_project(project, db)
    elif not output1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="output1Payload or project_id with discovered papers is required.",
        )

    # Merge any persisted UploadedFile records for this project with request-supplied pdfUploads
    merged_pdfs: Dict[str, Any] = dict(payload.pdfUploads or {})
    uploaded_doc_map: Dict[str, Dict[str, Any]] = {}
    if project:
        files = list(db[UPLOADED_FILES_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
        for f in files:
            uploaded_doc_map[f["paper_id"]] = f
            if f["paper_id"] not in merged_pdfs:
                merged_pdfs[f["paper_id"]] = {
                    "extractionStatus": f["extraction_status"],
                    "isScanned": bool(f.get("is_scanned", False)),
                    "warning": f.get("warning"),
                    "pageCount": f.get("page_count", 0),
                    "sections": f.get("sections_json") or [],
                    "pages": f.get("pages_json") or [],
                    "fullText": f.get("extracted_text"),
                }

    agent = ResearchPaperAnalysisAgent()
    try:
        result = await agent.run(
            output1_payload=output1,
            pdf_uploads=merged_pdfs,
            custom_instructions=payload.customInstructions or (project.get("custom_instructions") if project else "") or "",
            selected_paper_ids=payload.selectedPaperIds,
            db=db if project else None,
            user_id=uid if project else None,
            index_rag=bool(project),
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    output2 = result.output
    if payload.mergeExisting and project:
        existing_records = list((project.get("output2_json") or {}).get("papers") or [])
        if not existing_records:
            existing_rows = list(
                db[PAPER_ANALYSES_COLLECTION].find(
                    {"project_id": pid_proj},
                    {"_id": 0, "analysis_json": 1},
                )
            )
            existing_records = [
                row["analysis_json"] for row in existing_rows if isinstance(row.get("analysis_json"), dict)
            ]
        if existing_records:
            new_by_pid = {
                rec.get("paper_id"): rec
                for rec in (output2.get("papers") or [])
                if rec.get("paper_id")
            }
            merged_records = []
            seen_pids = set()
            for old_rec in existing_records:
                pid = old_rec.get("paper_id")
                if pid in new_by_pid:
                    merged_records.append(new_by_pid[pid])
                    seen_pids.add(pid)
                else:
                    merged_records.append(old_rec)
                    if pid:
                        seen_pids.add(pid)
            for rec in output2.get("papers") or []:
                pid = rec.get("paper_id")
                if not pid or pid not in seen_pids:
                    merged_records.append(rec)

            full_count = sum(1 for a in merged_records if a.get("document_status") == "full_text")
            abs_count = sum(1 for a in merged_records if a.get("document_status") == "abstract_only")
            insuff_count = len(merged_records) - full_count - abs_count
            meta = dict(output2.get("analysis_metadata") or {})
            meta["total_papers"] = len(merged_records)
            meta["full_text_count"] = full_count
            meta["abstract_only_count"] = abs_count
            meta["insufficient_content_count"] = insuff_count
            meta["rag_chunks_indexed"] = sum(int(a.get("rag_chunks_indexed") or 0) for a in merged_records)
            output2["analysis_metadata"] = meta
            output2["papers"] = merged_records
            output2["analyses"] = merged_records
            output2["paper_analyses"] = merged_records
            output2["cross_paper_synthesis"] = ResearchPaperAnalysisAgent._build_quick_synthesis(merged_records)

    if project:
        if payload.customInstructions is not None:
            project["custom_instructions"] = payload.customInstructions
        _persist_analyses(db, project, user, output2, uploaded_doc_map)
        append_project_agent_log(db, project, result.to_log_entry())
        get_agent_coordinator().record_execution(
            db=db,
            user_id=uid,
            result=result,
            stage="analysis",
            project_id=pid_proj,
        )
        log_activity(
            db,
            user_id=uid,
            project_id=pid_proj,
            action=f"Analyzed {len(output2.get('papers') or [])} paper(s)",
            stage="analysis",
            details=result.notes,
        )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "output2": output2,
        "analyses": output2.get("papers") or [],
        "crossPaperSynthesis": output2.get("cross_paper_synthesis"),
    }


@router.post("/projects/{project_id}/analyze")
async def analyze_project_papers(
    project_id: str,
    payload: ProcessPapersRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    return await _run_analysis(payload, current_user, db, project=project)


@router.post("/analysis/process-papers")
async def process_papers_compat(
    payload: ProcessPapersRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, payload.project_id, current_user) if payload.project_id else None
    return await _run_analysis(payload, current_user, db, project=project)


@router.post("/analysis/validate-output1")
def validate_output1_endpoint(
    payload: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    papers = payload.get("papers") if isinstance(payload, dict) else None
    if not isinstance(papers, list) or len(papers) == 0:
        return {"valid": False, "errors": ["Output 1 JSON must include a non-empty 'papers' array."]}
    return {"valid": True, "errors": [], "paperCount": len(papers)}
