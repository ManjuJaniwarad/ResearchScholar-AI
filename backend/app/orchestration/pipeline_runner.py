"""Unified Python 6-Agent Pipeline Runner backed by MongoDB and FastAPI asyncio tasks.

Executes Agents 1 -> 2 -> 3 -> 4 sequentially, pauses strictly at AWAITING_HUMAN_VALIDATION
(enforcing auto_approved=False), and resumes on explicit researcher confirmation to run
Agent 5 (13-Section Report Generation) and Agent 6 (Report Validation).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Dict, List, Optional

from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.discovery_agent import AcademicDiscoveryAgent
from backend.app.agents.evidence_verification_agent import EvidenceVerificationAgent
from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent
from backend.app.agents.paper_analysis_agent import ResearchPaperAnalysisAgent
from backend.app.agents.report_generation_agent import AcademicReportGenerationAgent
from backend.app.agents.report_validation_agent import ReportValidationAgent
from backend.app.api.analysis import _build_output1_from_project, _persist_analyses
from backend.app.api.discovery import _persist_discovered_papers
from backend.app.api.gap_analysis import _persist_gaps_and_evidence
from backend.app.api.helpers import (
    append_project_agent_log,
    log_activity,
    serialize_validation_row,
)
from backend.app.core.database import get_mongo_manager, to_iso, utcnow
from backend.app.core.logging import logger
from backend.app.models.paper import DISCOVERED_PAPERS_COLLECTION, UPLOADED_FILES_COLLECTION
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.models.report import (
    EVIDENCE_RECORDS_COLLECTION,
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_generated_report_doc,
    new_orchestration_run_doc,
    new_validation_decision_doc,
)
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.discovery import DiscoverySearchRequest
from backend.app.services.report_service import compute_output3_fingerprint

PIPELINE_STAGES: List[Dict[str, str]] = [
    {"id": "discovery", "label": "Agent 1 · Academic Discovery"},
    {"id": "analysis", "label": "Agent 2 · Paper Analysis & RAG"},
    {"id": "gap_analysis", "label": "Agent 3 · Research Gap Synthesis"},
    {"id": "evidence_verification", "label": "Agent 4 · Evidence Verification"},
    {"id": "report_generation", "label": "Agent 5 · 13-Section Report Generation"},
    {"id": "report_validation", "label": "Agent 6 · Report Validation"},
]

PRE_PAUSE_STAGE_IDS = ["discovery", "analysis", "gap_analysis", "evidence_verification"]
POST_PAUSE_STAGE_IDS = ["report_generation", "report_validation"]

_ACTIVE_TASKS: Dict[str, asyncio.Task] = {}


def shutdown_pipeline_tasks() -> None:
    for exec_id, task in list(_ACTIVE_TASKS.items()):
        if not task.done():
            task.cancel()
        _ACTIVE_TASKS.pop(exec_id, None)


def _initial_stages_map() -> Dict[str, Dict[str, Any]]:
    return {
        st["id"]: {
            "id": st["id"],
            "label": st["label"],
            "status": "pending",
            "started_at": None,
            "completed_at": None,
            "duration_ms": None,
            "notes": None,
            "error": None,
        }
        for st in PIPELINE_STAGES
    }


def serialize_pipeline_run(doc: Dict[str, Any]) -> Dict[str, Any]:
    snap = dict(doc.get("snapshot_json") or {})
    return {
        "id": doc.get("id"),
        "execution_id": doc.get("execution_id"),
        "project_id": doc.get("project_id"),
        "research_topic": doc.get("research_topic"),
        "execution_status": doc.get("execution_status"),
        "engine": snap.get("engine", "python_pipeline_v1"),
        "current_stage": snap.get("current_stage"),
        "last_completed_stage": snap.get("last_completed_stage"),
        "pause_reason": snap.get("pause_reason"),
        "error_message": snap.get("error_message"),
        "report_id": snap.get("report_id"),
        "stages": snap.get("stages") or _initial_stages_map(),
        "logs": snap.get("logs") or [],
        "options": snap.get("options") or {},
        "created_at": to_iso(doc.get("created_at")),
        "updated_at": to_iso(doc.get("updated_at")),
    }


def _load_run(db: Database, execution_id: str) -> Optional[Dict[str, Any]]:
    return db[ORCHESTRATION_RUNS_COLLECTION].find_one({"execution_id": execution_id}, {"_id": 0})


def _update_run_state(
    db: Database,
    execution_id: str,
    *,
    execution_status: Optional[str] = None,
    current_stage: Optional[str] = None,
    last_completed_stage: Optional[str] = None,
    pause_reason: Optional[str] = None,
    error_message: Optional[str] = None,
    report_id: Optional[str] = None,
    stage_patch: Optional[tuple[str, Dict[str, Any]]] = None,
    log_line: Optional[str] = None,
) -> Dict[str, Any]:
    row = _load_run(db, execution_id)
    if not row:
        return {}
    snap = dict(row.get("snapshot_json") or {})
    stages = dict(snap.get("stages") or _initial_stages_map())
    logs = list(snap.get("logs") or [])
    now = utcnow()

    if stage_patch:
        sid, sdata = stage_patch
        cur_stage_obj = dict(stages.get(sid) or {"id": sid, "label": sid})
        cur_stage_obj.update(sdata)
        stages[sid] = cur_stage_obj
        snap["stages"] = stages

    if current_stage is not None:
        snap["current_stage"] = current_stage
    if last_completed_stage is not None:
        snap["last_completed_stage"] = last_completed_stage
    if pause_reason is not None:
        snap["pause_reason"] = pause_reason
    if error_message is not None:
        snap["error_message"] = error_message
    if report_id is not None:
        snap["report_id"] = report_id

    if log_line:
        logs.append({"timestamp": now.isoformat(), "message": log_line})
        snap["logs"] = logs[-120:]

    updates: Dict[str, Any] = {"snapshot_json": snap, "updated_at": now}
    if execution_status is not None:
        updates["execution_status"] = execution_status
        row["execution_status"] = execution_status

    db[ORCHESTRATION_RUNS_COLLECTION].update_one(
        {"execution_id": execution_id},
        {"$set": updates},
    )
    row["snapshot_json"] = snap
    row["updated_at"] = now
    return row


def _is_cancelled(db: Database, execution_id: str) -> bool:
    row = _load_run(db, execution_id)
    if not row:
        return True
    if row.get("execution_status") == "CANCELLED":
        return True
    return bool((row.get("snapshot_json") or {}).get("cancelled"))


def _build_pdf_uploads_map(db: Database, project_id: str) -> tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    files = list(db[UPLOADED_FILES_COLLECTION].find({"project_id": project_id}, {"_id": 0}))
    merged_pdfs: Dict[str, Any] = {}
    uploaded_doc_map: Dict[str, Dict[str, Any]] = {}
    for f in files:
        uploaded_doc_map[f["paper_id"]] = f
        merged_pdfs[f["paper_id"]] = {
            "extractionStatus": f["extraction_status"],
            "isScanned": bool(f.get("is_scanned", False)),
            "warning": f.get("warning"),
            "pageCount": f.get("page_count", 0),
            "sections": f.get("sections_json") or [],
            "pages": f.get("pages_json") or [],
            "fullText": f.get("extracted_text"),
        }
    return merged_pdfs, uploaded_doc_map


async def _execute_pre_pause_stages(
    *,
    db: Database,
    execution_id: str,
    project_id: str,
    user: Dict[str, Any],
    options: Dict[str, Any],
) -> None:
    uid = str(user["id"])
    coord = get_agent_coordinator()
    row = _load_run(db, execution_id)
    snap = dict((row or {}).get("snapshot_json") or {})
    stages = snap.get("stages") or {}

    try:
        for stage_id in PRE_PAUSE_STAGE_IDS:
            if _is_cancelled(db, execution_id):
                return

            if (stages.get(stage_id) or {}).get("status") == "completed":
                continue

            project = db[RESEARCH_PROJECTS_COLLECTION].find_one({"id": project_id}, {"_id": 0})
            if not project:
                raise RuntimeError("Research project no longer exists.")

            started = time.monotonic()
            _update_run_state(
                db,
                execution_id,
                execution_status="RUNNING",
                current_stage=stage_id,
                stage_patch=(
                    stage_id,
                    {"status": "running", "started_at": utcnow().isoformat(), "error": None},
                ),
                log_line=f"Starting stage '{stage_id}'...",
            )

            if stage_id == "discovery":
                existing_selected = db[DISCOVERED_PAPERS_COLLECTION].count_documents(
                    {"project_id": project_id, "is_selected": True}
                )
                skip_if_ready = bool(options.get("skipDiscoveryIfPopulated", True))
                if skip_if_ready and existing_selected > 0:
                    dur = int((time.monotonic() - started) * 1000)
                    note = f"Reused {existing_selected} already-selected paper(s) in project corpus."
                    _update_run_state(
                        db,
                        execution_id,
                        last_completed_stage=stage_id,
                        stage_patch=(
                            stage_id,
                            {
                                "status": "completed",
                                "completed_at": utcnow().isoformat(),
                                "duration_ms": dur,
                                "notes": note,
                            },
                        ),
                        log_line=note,
                    )
                    continue

                req = DiscoverySearchRequest(
                    project_id=project_id,
                    topic=options.get("topic") or project["research_topic"],
                    researchQuestion=options.get("researchQuestion") or project.get("research_question") or "",
                    domain=options.get("domain") or project.get("domain") or "",
                    keywords=options.get("keywords") or project.get("keywords_json") or [],
                    yearRange=[project.get("year_min", 2018), project.get("year_max", 2026)],
                    preferredSources=options.get("preferredSources")
                    or project.get("preferred_sources_json")
                    or ["OpenAlex", "arXiv", "Crossref", "Local Corpus"],
                    paperCount=int(options.get("paperCount") or project.get("paper_count_pref") or 12),
                )
                result = await AcademicDiscoveryAgent().run(
                    request=req,
                    project_id=project_id,
                    ieee_institutional_url=user.get("ieee_institutional_url"),
                    db=db,
                    user_id=uid,
                )
                _persist_discovered_papers(db, project, user, result.output)
                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(db=db, user_id=uid, result=result, stage="discovery", project_id=project_id)
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=result.notes,
                )

            elif stage_id == "analysis":
                output1 = _build_output1_from_project(project, db)
                merged_pdfs, uploaded_doc_map = _build_pdf_uploads_map(db, project_id)
                result = await ResearchPaperAnalysisAgent().run(
                    output1_payload=output1,
                    pdf_uploads=merged_pdfs,
                    custom_instructions=options.get("customInstructions")
                    or project.get("custom_instructions")
                    or "",
                    db=db,
                    user_id=uid,
                    index_rag=True,
                )
                _persist_analyses(db, project, user, result.output, uploaded_doc_map)
                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(db=db, user_id=uid, result=result, stage="analysis", project_id=project_id)
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=result.notes,
                )

            elif stage_id == "gap_analysis":
                output2 = project.get("output2_json")
                if not output2:
                    raise RuntimeError("Output 2 paper analyses missing before gap synthesis.")
                prefs = {
                    "researchTopic": project["research_topic"],
                    "researchQuestion": project.get("research_question") or "",
                    "objectives": project.get("objectives_json") or [],
                    **(options.get("preferences") or {}),
                }
                result = await ResearchGapAnalysisAgent().run(
                    output2_payload=output2,
                    preferences=prefs,
                    db=db,
                )
                _persist_gaps_and_evidence(db, project, user, result.output)
                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(db=db, user_id=uid, result=result, stage="gap_analysis", project_id=project_id)
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=result.notes,
                )

            elif stage_id == "evidence_verification":
                output3 = project.get("output3_json")
                output2 = project.get("output2_json")
                if not output3 or not output2:
                    raise RuntimeError("Output 2 and Output 3 are required for Evidence Verification.")
                files = list(db[UPLOADED_FILES_COLLECTION].find({"project_id": project_id}, {"_id": 0}))
                files_map = {
                    f["paper_id"]: {
                        "extractionStatus": f["extraction_status"],
                        "pages": f.get("pages_json") or [],
                        "fullText": f.get("extracted_text"),
                    }
                    for f in files
                }
                result = await EvidenceVerificationAgent().run(
                    output3_payload=output3,
                    output2_payload=output2,
                    uploaded_files_map=files_map,
                    db=db,
                )
                verification_out = result.output
                fingerprint = compute_output3_fingerprint(output3)
                now = utcnow()
                val_row = db[VALIDATION_DECISIONS_COLLECTION].find_one(
                    {"project_id": project_id, "output3_fingerprint": fingerprint},
                    {"_id": 0},
                )
                audit_entry = {
                    "timestamp": now.isoformat(),
                    "actor": "Evidence Verification Agent",
                    "action": result.notes,
                }
                if not val_row:
                    val_doc = new_validation_decision_doc(
                        project_id=project_id,
                        user_id=uid,
                        output3_fingerprint=fingerprint,
                        report_version_number=1,
                        verification_agent_result_json=verification_out,
                        audit_trail_json=[audit_entry],
                        overall_status="pending_review",
                    )
                    db[VALIDATION_DECISIONS_COLLECTION].insert_one(dict(val_doc))
                else:
                    audit = list(val_row.get("audit_trail_json") or [])
                    audit.append(audit_entry)
                    db[VALIDATION_DECISIONS_COLLECTION].update_one(
                        {"id": val_row["id"]},
                        {
                            "$set": {
                                "verification_agent_result_json": verification_out,
                                "audit_trail_json": audit[-100:],
                                "updated_at": now,
                            }
                        },
                    )
                for ev_rec in db[EVIDENCE_RECORDS_COLLECTION].find(
                    {"project_id": project_id}, {"_id": 0, "id": 1, "paper_id": 1}
                ):
                    matching = [
                        iss["description"]
                        for iss in (verification_out.get("issues") or [])
                        if iss.get("paper_id") == ev_rec["paper_id"] and iss.get("severity") in ("high", "medium")
                    ]
                    if matching:
                        db[EVIDENCE_RECORDS_COLLECTION].update_one(
                            {"id": ev_rec["id"]},
                            {
                                "$set": {
                                    "verification_status": "flagged_for_review",
                                    "verification_notes": " | ".join(matching[:2]),
                                }
                            },
                        )

                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(db=db, user_id=uid, result=result, stage="verification", project_id=project_id)
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=result.notes,
                )

        if _is_cancelled(db, execution_id):
            return

        pause_msg = (
            "Agent 4 completed with strict auto_approved=false. "
            "Review claims and gap decisions, then continue to generate and validate the 13-section formal report."
        )
        _update_run_state(
            db,
            execution_id,
            execution_status="AWAITING_HUMAN_VALIDATION",
            current_stage="human_validation",
            pause_reason=pause_msg,
            log_line="Paused at AWAITING_HUMAN_VALIDATION for researcher sign-off.",
        )
        log_activity(
            db,
            user_id=uid,
            project_id=project_id,
            action="6-Agent Pipeline paused for human evidence validation",
            stage="validation",
            details=pause_msg,
        )
    except asyncio.CancelledError:
        _update_run_state(
            db,
            execution_id,
            execution_status="CANCELLED",
            log_line="Pipeline task cancelled by user or shutdown.",
        )
    except Exception as exc:
        logger.exception("Python 6-agent pipeline %s failed: %s", execution_id, exc)
        row_cur = _load_run(db, execution_id)
        failing_stage = ((row_cur or {}).get("snapshot_json") or {}).get("current_stage") or "discovery"
        _update_run_state(
            db,
            execution_id,
            execution_status="FAILED",
            error_message=str(exc),
            stage_patch=(
                failing_stage,
                {"status": "failed", "completed_at": utcnow().isoformat(), "error": str(exc)},
            ),
            log_line=f"Pipeline failed at '{failing_stage}': {exc}",
        )
    finally:
        _ACTIVE_TASKS.pop(execution_id, None)
        get_mongo_manager().persist_if_needed(db)


async def _execute_post_pause_stages(
    *,
    db: Database,
    execution_id: str,
    project_id: str,
    user: Dict[str, Any],
    target_venue: str = "IEEE / Academic Review",
) -> None:
    uid = str(user["id"])
    coord = get_agent_coordinator()
    row = _load_run(db, execution_id)
    snap = dict((row or {}).get("snapshot_json") or {})
    stages = snap.get("stages") or {}
    report_id: Optional[str] = snap.get("report_id")

    try:
        for stage_id in POST_PAUSE_STAGE_IDS:
            if _is_cancelled(db, execution_id):
                return
            if (stages.get(stage_id) or {}).get("status") == "completed":
                continue

            project = db[RESEARCH_PROJECTS_COLLECTION].find_one({"id": project_id}, {"_id": 0})
            if not project:
                raise RuntimeError("Research project no longer exists.")

            started = time.monotonic()
            _update_run_state(
                db,
                execution_id,
                execution_status="RUNNING",
                current_stage=stage_id,
                pause_reason="",
                stage_patch=(
                    stage_id,
                    {"status": "running", "started_at": utcnow().isoformat(), "error": None},
                ),
                log_line=f"Starting stage '{stage_id}'...",
            )

            output3 = project.get("output3_json")
            output2 = project.get("output2_json")
            if not output3:
                raise RuntimeError("Output 3 synthesis missing before report generation.")

            latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
                {"project_id": project_id},
                {"_id": 0},
                sort=[("updated_at", DESCENDING)],
            )
            val_dict = serialize_validation_row(db, latest_val, project_id) if latest_val else None

            if stage_id == "report_generation":
                result = AcademicReportGenerationAgent().run(
                    output3_payload=output3,
                    output2_payload=output2,
                    validation_record=val_dict,
                    target_venue=target_venue,
                )
                doc_model = result.output["document_model"]
                markdown_text = result.output["markdown"]
                fingerprint = result.output["fingerprint"]
                review_status = result.output["review_status"]

                report_doc = new_generated_report_doc(
                    project_id=project_id,
                    user_id=uid,
                    title=doc_model["titlePage"]["legacyReportTitle"],
                    research_topic=doc_model["titlePage"]["researchTopic"],
                    report_version=doc_model["titlePage"]["reportVersion"],
                    output3_fingerprint=fingerprint,
                    review_status=review_status,
                    output3_json=output3,
                    document_model_json=doc_model,
                    markdown_content=markdown_text,
                    exports_json=["pdf", "docx", "markdown", "json", "bibtex"],
                )
                db[GENERATED_REPORTS_COLLECTION].insert_one(dict(report_doc))
                report_id = report_doc["id"]

                now = utcnow()
                db[RESEARCH_PROJECTS_COLLECTION].update_one(
                    {"id": project_id},
                    {"$set": {"current_stage": "completed", "status": "completed", "updated_at": now}},
                )
                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(db=db, user_id=uid, result=result, stage="report", project_id=project_id)
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    report_id=report_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=f"Generated 13-section formal report ({report_id}).",
                )

            elif stage_id == "report_validation":
                doc_model = None
                if report_id:
                    rep = db[GENERATED_REPORTS_COLLECTION].find_one({"id": report_id}, {"_id": 0})
                    if rep:
                        doc_model = rep.get("document_model_json")

                result = await ReportValidationAgent().run(
                    output3_payload=output3,
                    output2_payload=output2,
                    document_model=doc_model,
                    validation_record=val_dict,
                )
                now = utcnow()
                fingerprint = compute_output3_fingerprint(output3)
                target_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
                    {"project_id": project_id, "output3_fingerprint": fingerprint},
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
                        project_id=project_id,
                        user_id=uid,
                        output3_fingerprint=fingerprint,
                        report_version_number=1,
                        report_validation_result_json=result.output,
                        audit_trail_json=[audit_entry],
                        overall_status="pending_review",
                    )
                    db[VALIDATION_DECISIONS_COLLECTION].insert_one(dict(created_val))

                append_project_agent_log(db, project, result.to_log_entry())
                coord.record_execution(
                    db=db, user_id=uid, result=result, stage="report_validation", project_id=project_id
                )
                dur = int((time.monotonic() - started) * 1000)
                _update_run_state(
                    db,
                    execution_id,
                    last_completed_stage=stage_id,
                    stage_patch=(
                        stage_id,
                        {
                            "status": "completed",
                            "completed_at": utcnow().isoformat(),
                            "duration_ms": dur,
                            "notes": result.notes,
                        },
                    ),
                    log_line=result.notes,
                )

        if _is_cancelled(db, execution_id):
            return

        _update_run_state(
            db,
            execution_id,
            execution_status="COMPLETED",
            current_stage="completed",
            log_line="All 6 agents completed successfully.",
        )
        log_activity(
            db,
            user_id=uid,
            project_id=project_id,
            action="Completed 6-Agent Research Pipeline",
            stage="completed",
            details=f"Run {execution_id} produced report {report_id or ''}".strip(),
        )
    except asyncio.CancelledError:
        _update_run_state(
            db,
            execution_id,
            execution_status="CANCELLED",
            log_line="Pipeline continuation cancelled.",
        )
    except Exception as exc:
        logger.exception("Python 6-agent pipeline continuation %s failed: %s", execution_id, exc)
        row_cur = _load_run(db, execution_id)
        failing_stage = ((row_cur or {}).get("snapshot_json") or {}).get("current_stage") or "report_generation"
        _update_run_state(
            db,
            execution_id,
            execution_status="FAILED",
            error_message=str(exc),
            stage_patch=(
                failing_stage,
                {"status": "failed", "completed_at": utcnow().isoformat(), "error": str(exc)},
            ),
            log_line=f"Pipeline failed at '{failing_stage}': {exc}",
        )
    finally:
        _ACTIVE_TASKS.pop(execution_id, None)
        get_mongo_manager().persist_if_needed(db)


def start_pipeline_run(
    *,
    db: Database,
    project: Dict[str, Any],
    user: Dict[str, Any],
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    execution_id = f"py-pipe-{uuid.uuid4().hex[:12]}"
    opts = dict(options or {})
    snap = {
        "engine": "python_pipeline_v1",
        "current_stage": "discovery",
        "last_completed_stage": None,
        "pause_reason": None,
        "error_message": None,
        "report_id": None,
        "cancelled": False,
        "options": opts,
        "stages": _initial_stages_map(),
        "logs": [{"timestamp": utcnow().isoformat(), "message": "Initialized 6-agent Python research pipeline."}],
    }
    doc = new_orchestration_run_doc(
        execution_id=execution_id,
        user_id=str(user["id"]),
        project_id=str(project["id"]),
        research_topic=project.get("research_topic") or project.get("title") or "Research Project",
        execution_status="RUNNING",
        snapshot_json=snap,
    )
    db[ORCHESTRATION_RUNS_COLLECTION].insert_one(dict(doc))
    task = asyncio.create_task(
        _execute_pre_pause_stages(
            db=db,
            execution_id=execution_id,
            project_id=str(project["id"]),
            user=user,
            options=opts,
        )
    )
    _ACTIVE_TASKS[execution_id] = task
    return serialize_pipeline_run(doc)


def continue_pipeline_run(
    *,
    db: Database,
    run_doc: Dict[str, Any],
    user: Dict[str, Any],
    target_venue: str = "IEEE / Academic Review",
) -> Dict[str, Any]:
    execution_id = run_doc["execution_id"]
    updated = _update_run_state(
        db,
        execution_id,
        execution_status="RUNNING",
        current_stage="report_generation",
        pause_reason="",
        error_message="",
        log_line="Researcher confirmed continuation; executing Agents 5 & 6.",
    )
    task = asyncio.create_task(
        _execute_post_pause_stages(
            db=db,
            execution_id=execution_id,
            project_id=str(run_doc["project_id"]),
            user=user,
            target_venue=target_venue,
        )
    )
    _ACTIVE_TASKS[execution_id] = task
    return serialize_pipeline_run(updated)


def cancel_pipeline_run(db: Database, execution_id: str) -> Dict[str, Any]:
    row = _load_run(db, execution_id)
    if not row:
        return {}
    snap = dict(row.get("snapshot_json") or {})
    snap["cancelled"] = True
    logs = list(snap.get("logs") or [])
    now = utcnow()
    logs.append({"timestamp": now.isoformat(), "message": "Cancellation requested by user."})
    snap["logs"] = logs[-120:]
    db[ORCHESTRATION_RUNS_COLLECTION].update_one(
        {"execution_id": execution_id},
        {"$set": {"execution_status": "CANCELLED", "snapshot_json": snap, "updated_at": now}},
    )
    task = _ACTIVE_TASKS.get(execution_id)
    if task and not task.done():
        task.cancel()
    row["execution_status"] = "CANCELLED"
    row["snapshot_json"] = snap
    return serialize_pipeline_run(row)


def retry_pipeline_run(
    *,
    db: Database,
    run_doc: Dict[str, Any],
    user: Dict[str, Any],
) -> Dict[str, Any]:
    execution_id = run_doc["execution_id"]
    snap = dict(run_doc.get("snapshot_json") or {})
    snap["cancelled"] = False
    snap["error_message"] = ""
    stages = dict(snap.get("stages") or _initial_stages_map())
    for sid, st in list(stages.items()):
        if isinstance(st, dict) and st.get("status") == "failed":
            st["status"] = "pending"
            st["error"] = None
            stages[sid] = st
    snap["stages"] = stages
    last_done = snap.get("last_completed_stage")
    pre_done = all((stages.get(s) or {}).get("status") == "completed" for s in PRE_PAUSE_STAGE_IDS)
    now = utcnow()
    logs = list(snap.get("logs") or [])
    logs.append({"timestamp": now.isoformat(), "message": f"Retrying pipeline from after '{last_done or 'start'}'."})
    snap["logs"] = logs[-120:]
    db[ORCHESTRATION_RUNS_COLLECTION].update_one(
        {"execution_id": execution_id},
        {"$set": {"execution_status": "RUNNING", "snapshot_json": snap, "updated_at": now}},
    )
    run_doc["execution_status"] = "RUNNING"
    run_doc["snapshot_json"] = snap

    if pre_done or last_done in ("evidence_verification", "report_generation"):
        task = asyncio.create_task(
            _execute_post_pause_stages(
                db=db,
                execution_id=execution_id,
                project_id=str(run_doc["project_id"]),
                user=user,
            )
        )
    else:
        task = asyncio.create_task(
            _execute_pre_pause_stages(
                db=db,
                execution_id=execution_id,
                project_id=str(run_doc["project_id"]),
                user=user,
                options=dict(snap.get("options") or {}),
            )
        )
    _ACTIVE_TASKS[execution_id] = task
    return serialize_pipeline_run(run_doc)
