"""Module 3: Research Gap Analysis Agent routes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent
from backend.app.api.helpers import (
    append_project_agent_log,
    get_owned_project,
    log_activity,
    raise_for_llm_error,
)
from backend.app.core.database import get_db, utcnow
from backend.app.core.security import get_current_user
from backend.app.llm.exceptions import LLMExecutionError
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.models.report import (
    EVIDENCE_RECORDS_COLLECTION,
    RESEARCH_GAPS_COLLECTION,
    new_evidence_record_doc,
    new_research_gap_doc,
)
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.gap_analysis import GapAnalyzeRequest

router = APIRouter(prefix="/api", tags=["Module 3 Research Gap Analysis"])


def _persist_gaps_and_evidence(
    db: Database,
    project: Dict[str, Any],
    user: Dict[str, Any],
    output3: Dict[str, Any],
) -> None:
    pid_proj = str(project["id"])
    uid = str(user["id"])
    now = utcnow()
    db[RESEARCH_GAPS_COLLECTION].delete_many({"project_id": pid_proj})
    db[EVIDENCE_RECORDS_COLLECTION].delete_many({"project_id": pid_proj})

    gap_docs: List[Dict[str, Any]] = []
    ev_docs: List[Dict[str, Any]] = []

    for g in output3.get("identified_research_gaps") or []:
        gap_docs.append(
            new_research_gap_doc(
                project_id=pid_proj,
                user_id=uid,
                gap_id=g.get("gap_id") or "gap-001",
                title=g.get("title") or "Research Gap",
                gap_category=g.get("gap_category") or "Evidence-Supported Gap",
                is_speculative=bool(g.get("is_speculative")),
                evidence_strength=g.get("evidence_strength") or "moderate",
                gap_json=g,
            )
        )

        for ev in g.get("supporting_evidence") or []:
            ev_docs.append(
                new_evidence_record_doc(
                    project_id=pid_proj,
                    user_id=uid,
                    paper_id=ev.get("paper_id") or "unknown",
                    gap_id=g.get("gap_id"),
                    finding_type=ev.get("finding") or "Limitations",
                    page=ev.get("page") if isinstance(ev.get("page"), int) else None,
                    section=ev.get("section") or "Body",
                    excerpt=ev.get("excerpt") or "",
                    evidence_status="verbatim_pdf" if isinstance(ev.get("page"), int) and ev.get("page") else "verbatim_abstract",
                    verification_status="unverified",
                )
            )

    if gap_docs:
        db[RESEARCH_GAPS_COLLECTION].insert_many([dict(d) for d in gap_docs])
    if ev_docs:
        db[EVIDENCE_RECORDS_COLLECTION].insert_many([dict(d) for d in ev_docs])

    proj_updates = {
        "output3_json": output3,
        "current_stage": "validation",
        "updated_at": now,
    }
    project.update(proj_updates)
    db[RESEARCH_PROJECTS_COLLECTION].update_one({"id": pid_proj}, {"$set": proj_updates})


async def _run_gap_analysis(
    payload: GapAnalyzeRequest,
    user: Dict[str, Any],
    db: Database,
    project: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    uid = str(user["id"])
    output2 = payload.output2Payload
    if project and not output2:
        if not project.get("output2_json"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No Output 2 analyses found for this project. Run Module 2 Paper Analysis first.",
            )
        output2 = project["output2_json"]
    elif not output2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="output2Payload or project_id with analyzed papers is required.",
        )

    prefs = dict(payload.preferences or {})
    if project:
        prefs.setdefault("researchTopic", project["research_topic"])
        prefs.setdefault("researchQuestion", project.get("research_question") or "")
        prefs.setdefault("objectives", project.get("objectives_json") or [])

    agent = ResearchGapAnalysisAgent()
    try:
        result = await agent.run(output2_payload=output2, preferences=prefs, db=db)
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    output3 = result.output
    if project:
        pid_proj = str(project["id"])
        _persist_gaps_and_evidence(db, project, user, output3)
        append_project_agent_log(db, project, result.to_log_entry())
        get_agent_coordinator().record_execution(
            db=db,
            user_id=uid,
            result=result,
            stage="gap_analysis",
            project_id=pid_proj,
        )
        log_activity(
            db,
            user_id=uid,
            project_id=pid_proj,
            action="Completed Research Gap Synthesis",
            stage="gap_analysis",
            details=result.notes,
        )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "output3": output3,
        "finalReport": output3,
        "candidateGaps": output3.get("identified_research_gaps") or [],
        "evidenceSufficiency": output3.get("evidence_sufficiency"),
    }


@router.post("/projects/{project_id}/gap-analysis")
async def run_project_gap_analysis(
    project_id: str,
    payload: GapAnalyzeRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    return await _run_gap_analysis(payload, current_user, db, project=project)


@router.post("/gap/analyze")
async def gap_analyze_compat(
    payload: GapAnalyzeRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, payload.project_id, current_user) if payload.project_id else None
    return await _run_gap_analysis(payload, current_user, db, project=project)


@router.post("/gap/validate-output2")
def validate_output2_endpoint(
    payload: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    papers = payload.get("papers") or payload.get("paper_analyses") or payload.get("analyses")
    if not isinstance(papers, list) or len(papers) == 0:
        return {"valid": False, "errors": ["Output 2 JSON must contain a non-empty 'papers' or 'paper_analyses' array."]}
    return {"valid": True, "errors": [], "paperCount": len(papers)}
