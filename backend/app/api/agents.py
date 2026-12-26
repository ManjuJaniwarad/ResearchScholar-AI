"""Multi-Agent Health, Inter-Agent Messaging, Agent 6 Report Validation, and History Routes."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.report_validation_agent import ReportValidationAgent
from backend.app.api.helpers import (
    append_project_agent_log,
    enrich_report_summaries,
    get_owned_project,
    log_activity,
    raise_for_llm_error,
)
from backend.app.core.database import get_db, to_iso, utcnow
from backend.app.core.security import get_current_user
from backend.app.llm.exceptions import LLMExecutionError
from backend.app.llm.ollama_client import get_ollama_client
from backend.app.models.project import ACTIVITY_LOGS_COLLECTION, RESEARCH_PROJECTS_COLLECTION
from backend.app.models.report import (
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_validation_decision_doc,
)
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.rag.rag_service import get_rag_service
from backend.app.schemas.gap_analysis import ReportValidationRequest
from backend.app.services.report_service import compute_output3_fingerprint

router = APIRouter(prefix="/api", tags=["Multi-Agent & History"])


class SendAgentMessageRequest(BaseModel):
    sender_agent: str = Field(default="Researcher Coordinator", max_length=120)
    recipient_agent: str = Field(..., min_length=2, max_length=120)
    message_type: str = Field(default="reanalysis_request", max_length=60)
    payload: Dict[str, Any] = Field(default_factory=dict)


@router.get("/llm/health")
async def llm_health():
    ollama = get_ollama_client()
    rag = get_rag_service()
    llm_status = await ollama.health_check()
    emb_status = await rag.embeddings.health_check()
    return {
        **llm_status,
        "vector_store": "faiss",
        "embedding_health": emb_status,
    }


@router.get("/agents/status")
async def agents_status(current_user: Dict[str, Any] = Depends(get_current_user)):
    ollama = get_ollama_client()
    llm_health_data = await ollama.health_check()
    agents = [
        {
            "id": "agent-1-discovery",
            "name": "Academic Discovery Agent",
            "role": "Query Planning, Federated Retrieval & Relevance Scoring",
            "engine": f"Ollama ({ollama.model_name})",
            "tools": ["ollama_structured_llm", "federated_scholarly_search", "doi_title_deduplicator"],
            "status": llm_health_data["status"],
        },
        {
            "id": "agent-2-analysis",
            "name": "Research Paper Analysis Agent",
            "role": "PyMuPDF Full-Text Extraction, FAISS Chunking & Structured Insights",
            "engine": f"Ollama ({ollama.model_name}) + {ollama.embedding_model_name}",
            "tools": ["pymupdf_pdf_extractor", "faiss_vector_indexer", "ollama_structured_llm", "quote_page_verifier"],
            "status": llm_health_data["status"],
        },
        {
            "id": "agent-3-gap",
            "name": "Research Gap Analysis Agent",
            "role": "RAG-Grounded Cross-Paper Synthesis & Epistemic Gap Discovery",
            "engine": f"Ollama ({ollama.model_name}) + FAISS RAG",
            "tools": ["faiss_rag_retriever", "ollama_structured_llm", "quote_grounding_validator"],
            "status": llm_health_data["status"],
        },
        {
            "id": "agent-4-verification",
            "name": "Evidence Verification Agent",
            "role": "Verbatim Quote, PDF Page, Boilerplate & Semantic Overstatement Audit",
            "engine": f"Ollama ({ollama.model_name}) + FAISS RAG",
            "tools": ["deterministic_quote_matcher", "faiss_rag_verifier", "ollama_structured_llm"],
            "status": llm_health_data["status"],
        },
        {
            "id": "agent-5-report-gen",
            "name": "Academic Report Generation Agent",
            "role": "13-Section Academic Synthesis & Multi-Format Export (PDF, DOCX, MD, JSON)",
            "engine": "Deterministic 13-Section Formatter",
            "tools": ["13_section_report_builder", "markdown_renderer", "python_docx_exporter", "reportlab_pdf_exporter"],
            "status": "ready",
        },
        {
            "id": "agent-6-report-val",
            "name": "Report Validation Agent",
            "role": "13-Section Completeness, Citation Integrity, RQ/RO Traceability & Coherence",
            "engine": f"Ollama ({ollama.model_name})",
            "tools": ["13_section_schema_validator", "citation_reference_matcher", "rq_ro_traceability_checker", "ollama_structured_llm"],
            "status": llm_health_data["status"],
        },
    ]
    return {
        "success": True,
        "llm_health": llm_health_data,
        "orchestrator": "Preserved Immutable ResearchOrchestrator + AgentCoordinator",
        "agents": agents,
    }


@router.get("/projects/{project_id}/agents/messages")
def list_project_agent_messages(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])
    coord = get_agent_coordinator()
    return {
        "success": True,
        "project_id": pid_proj,
        "messages": coord.list_project_messages(db, pid_proj, limit=limit),
        "executions": coord.list_user_executions(db, uid, project_id=pid_proj, limit=limit),
    }


@router.post("/projects/{project_id}/agents/messages", status_code=status.HTTP_201_CREATED)
def post_project_agent_message(
    project_id: str,
    payload: SendAgentMessageRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    row = get_agent_coordinator().send_message(
        db=db,
        project_id=str(project["id"]),
        user_id=str(current_user["id"]),
        sender_agent=payload.sender_agent,
        recipient_agent=payload.recipient_agent,
        message_type=payload.message_type,
        payload=payload.payload,
    )
    return {
        "success": True,
        "message": {
            "id": row["id"],
            "project_id": row["project_id"],
            "sender_agent": row["sender_agent"],
            "recipient_agent": row["recipient_agent"],
            "message_type": row["message_type"],
            "payload": row.get("payload_json") or {},
            "status": row.get("status", "delivered"),
            "created_at": to_iso(row.get("created_at")),
        },
    }


@router.post("/projects/{project_id}/validate-report")
async def validate_project_report_agent6(
    project_id: str,
    payload: ReportValidationRequest = ReportValidationRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])

    output3 = payload.output3Payload or project.get("output3_json")
    output2 = payload.output2Payload or project.get("output2_json")
    doc_model = payload.documentModel

    if payload.reportId:
        rep = db[GENERATED_REPORTS_COLLECTION].find_one(
            {"id": str(payload.reportId), "project_id": pid_proj},
            {"_id": 0},
        )
        if not rep:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        output3 = output3 or rep.get("output3_json")
        doc_model = doc_model or rep.get("document_model_json")

    if not output3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Output 3 synthesis or a generated report is required for Report Validation.",
        )

    latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid_proj},
        {"_id": 0},
        sort=[("updated_at", DESCENDING)],
    )
    val_dict: Optional[Dict[str, Any]] = None
    if latest_val:
        val_dict = {
            "overall_status": latest_val.get("overall_status"),
            "claim_verifications": latest_val.get("claim_verifications_json") or {},
            "gap_reviews": latest_val.get("gap_reviews_json") or {},
            "rq_alignments": latest_val.get("rq_alignments_json") or {},
            "completeness_checklist": latest_val.get("completeness_checklist_json") or {},
            "reviewer_notes": latest_val.get("reviewer_notes"),
        }

    agent = ReportValidationAgent()
    try:
        result = await agent.run(
            output3_payload=output3,
            output2_payload=output2,
            document_model=doc_model,
            validation_record=val_dict,
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    now = utcnow()
    fingerprint = compute_output3_fingerprint(output3)
    target_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid_proj, "output3_fingerprint": fingerprint},
        {"_id": 0},
    ) or latest_val
    audit_entry = {
        "timestamp": now.isoformat(),
        "actor": "Report Validation Agent (Agent 6)",
        "action": result.notes,
    }
    if target_val:
        audit = list(target_val.get("audit_trail_json") or [])
        audit.append(audit_entry)
        db[VALIDATION_DECISIONS_COLLECTION].update_one(
            {"id": target_val["id"]},
            {
                "$set": {
                    "report_validation_result_json": result.output,
                    "audit_trail_json": audit[-100:],
                    "updated_at": now,
                }
            },
        )
    else:
        created_val = new_validation_decision_doc(
            project_id=pid_proj,
            user_id=uid,
            output3_fingerprint=fingerprint,
            report_version_number=1,
            report_validation_result_json=result.output,
            audit_trail_json=[audit_entry],
            overall_status="pending_review",
        )
        db[VALIDATION_DECISIONS_COLLECTION].insert_one(dict(created_val))

    append_project_agent_log(db, project, result.to_log_entry())
    get_agent_coordinator().record_execution(
        db=db,
        user_id=uid,
        result=result,
        stage="report_validation",
        project_id=pid_proj,
    )
    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action="Ran Report Validation Agent (Agent 6)",
        stage="validation",
        details=result.notes,
    )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "reportValidation": result.output,
    }


@router.get("/history")
def get_research_history(
    project_id: Optional[str] = Query(default=None),
    limit: int = Query(default=60, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    uid = str(current_user["id"])
    filt: Dict[str, Any] = {"user_id": uid}
    if project_id:
        filt["project_id"] = str(project_id)

    activities = list(
        db[ACTIVITY_LOGS_COLLECTION]
        .find(filt, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(int(limit))
    )
    reports = list(
        db[GENERATED_REPORTS_COLLECTION]
        .find(filt, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(30)
    )
    runs = list(
        db[ORCHESTRATION_RUNS_COLLECTION]
        .find(filt, {"_id": 0})
        .sort("created_at", DESCENDING)
        .limit(30)
    )
    projects = list(
        db[RESEARCH_PROJECTS_COLLECTION]
        .find({"user_id": uid}, {"_id": 0, "id": 1, "title": 1})
        .sort("updated_at", DESCENDING)
    )
    executions = get_agent_coordinator().list_user_executions(
        db=db,
        user_id=uid,
        project_id=str(project_id) if project_id else None,
        limit=int(limit),
    )

    project_title_map = {p["id"]: p["title"] for p in projects}

    return {
        "success": True,
        "summary": {
            "total_projects": len(projects),
            "total_agent_executions": len(executions),
            "total_reports": len(reports),
            "total_orchestrator_runs": len(runs),
        },
        "activities": [
            {
                "id": a["id"],
                "project_id": a.get("project_id"),
                "project_title": project_title_map.get(a.get("project_id")) if a.get("project_id") else None,
                "action": a["action"],
                "stage": a.get("stage"),
                "status": a.get("status", "success"),
                "details": a.get("details"),
                "created_at": to_iso(a.get("created_at")),
            }
            for a in activities
        ],
        "agent_executions": [
            {
                **ex,
                "project_title": project_title_map.get(ex.get("project_id")) if ex.get("project_id") else None,
            }
            for ex in executions
        ],
        "reports": enrich_report_summaries(db, reports),
        "orchestration_runs": [
            {
                "id": o["id"],
                "execution_id": o["execution_id"],
                "project_id": o.get("project_id"),
                "research_topic": o["research_topic"],
                "execution_status": o["execution_status"],
                "created_at": to_iso(o.get("created_at")),
                "updated_at": to_iso(o.get("updated_at")),
            }
            for o in runs
        ],
    }
