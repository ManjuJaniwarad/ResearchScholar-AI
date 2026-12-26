"""Agent 5: Academic Report Generation, Retrieval, and Multi-Format Export (PDF, DOCX, Markdown, JSON)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.report_generation_agent import AcademicReportGenerationAgent
from backend.app.api.helpers import (
    append_project_agent_log,
    compute_validation_flags,
    enrich_report_summaries,
    get_owned_project,
    log_activity,
    serialize_report_summary,
    serialize_validation_row,
)
from backend.app.core.database import get_db, utcnow
from backend.app.core.security import get_current_user
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.models.report import (
    GENERATED_REPORTS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_generated_report_doc,
)
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.report import ReportGenerateRequest
from backend.app.services.report_service import build_academic_report_document_model, generate_markdown_report

router = APIRouter(prefix="/api", tags=["Academic Reports & Exports"])


def _safe_slug(title: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (title or "Research_Report").strip()).strip("_")
    return slug[:60] or "Research_Report"


def _load_latest_validation_context(db: Database, project_id: str) -> tuple[Optional[dict], Optional[dict]]:
    pid = str(project_id)
    project = db[RESEARCH_PROJECTS_COLLECTION].find_one(
        {"id": pid},
        {"_id": 0, "output2_json": 1},
    )
    output2 = project.get("output2_json") if project else None
    latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid},
        {"_id": 0},
        sort=[("updated_at", DESCENDING)],
    )
    if not latest_val:
        return output2, None
    return output2, serialize_validation_row(db, latest_val, pid)


def _build_snapshot_validation_context(row: Dict[str, Any]) -> Optional[dict]:
    doc_model = row.get("document_model_json") if isinstance(row.get("document_model_json"), dict) else {}
    title_page = doc_model.get("titlePage") if isinstance(doc_model.get("titlePage"), dict) else {}
    snap_summary = title_page.get("validationSummary")
    if isinstance(snap_summary, dict) and snap_summary.get("status"):
        return {"_prebuilt_validation_summary": snap_summary}
    review_status = row.get("review_status")
    if review_status and review_status != "unreviewed":
        return {"overall_status": review_status, "claim_verifications": {}}
    return None


@router.post("/projects/{project_id}/reports/generate", status_code=status.HTTP_201_CREATED)
def generate_project_report(
    project_id: str,
    payload: ReportGenerateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])

    output3 = payload.output3Payload or project.get("output3_json")
    output2 = payload.output2Payload or project.get("output2_json")

    if not output3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Output 3 synthesis is required before generating a formal report. Run Module 3 first.",
        )

    validation_dict = payload.validationRecord
    if not validation_dict:
        latest_val = db[VALIDATION_DECISIONS_COLLECTION].find_one(
            {"project_id": pid_proj},
            {"_id": 0},
            sort=[("updated_at", DESCENDING)],
        )
        if latest_val:
            validation_dict = serialize_validation_row(db, latest_val, pid_proj)

    agent = AcademicReportGenerationAgent()
    result = agent.run(
        output3_payload=output3,
        output2_payload=output2,
        validation_record=validation_dict,
        target_venue=payload.targetVenue,
    )

    doc_model = result.output["document_model"]
    markdown_text = result.output["markdown"]
    fingerprint = result.output["fingerprint"]
    review_status = result.output["review_status"]

    report_doc = new_generated_report_doc(
        project_id=pid_proj,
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

    now = utcnow()
    project["current_stage"] = "completed"
    project["status"] = "completed"
    db[RESEARCH_PROJECTS_COLLECTION].update_one(
        {"id": pid_proj},
        {"$set": {"current_stage": "completed", "status": "completed", "updated_at": now}},
    )

    append_project_agent_log(db, project, result.to_log_entry())
    get_agent_coordinator().record_execution(
        db=db,
        user_id=uid,
        result=result,
        stage="report",
        project_id=pid_proj,
    )
    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action=f"Generated academic report \"{report_doc['title']}\"",
        stage="report",
        details=result.notes,
    )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "report": {
            **serialize_report_summary(report_doc),
            "document_model": report_doc["document_model_json"],
            "markdown": report_doc["markdown_content"],
            "output3": report_doc["output3_json"],
        },
    }


@router.get("/reports")
def list_all_user_reports(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    rows = list(
        db[GENERATED_REPORTS_COLLECTION]
        .find({"user_id": str(current_user["id"])}, {"_id": 0})
        .sort("created_at", DESCENDING)
    )
    return {"success": True, "reports": enrich_report_summaries(db, rows)}


@router.get("/projects/{project_id}/reports")
def list_project_reports(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    rows = list(
        db[GENERATED_REPORTS_COLLECTION]
        .find({"project_id": str(project["id"])}, {"_id": 0})
        .sort("created_at", DESCENDING)
    )
    return {"success": True, "reports": enrich_report_summaries(db, rows)}


@router.get("/reports/{report_id}")
def get_report_detail(
    report_id: str,
    snapshot: bool = Query(False),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    rid = str(report_id)
    uid = str(current_user["id"])
    row = db[GENERATED_REPORTS_COLLECTION].find_one({"id": rid}, {"_id": 0})
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report not found.")
    if row.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this report.")

    output2, validation_dict = _load_latest_validation_context(db, row["project_id"])
    live_review_status, is_validated_export = compute_validation_flags(validation_dict, row["review_status"])

    if snapshot:
        doc_model = row["document_model_json"]
        markdown_text = row["markdown_content"]
    else:
        doc_model = build_academic_report_document_model(
            output3=row["output3_json"],
            output2=output2,
            validation_record=validation_dict,
        )
        markdown_text = generate_markdown_report(
            output3=row["output3_json"],
            output2=output2,
            validation_record=validation_dict,
        )

    snap_is_validated = (row.get("review_status") or "").lower() not in ("", "unreviewed")
    return {
        "success": True,
        "report": {
            **serialize_report_summary(
                row,
                live_review_status=row["review_status"] if snapshot else live_review_status,
                is_validated_export=snap_is_validated if snapshot else is_validated_export,
            ),
            "document_model": doc_model,
            "markdown": markdown_text,
            "output3": row["output3_json"],
        },
    }


@router.get("/reports/{report_id}/export")
def export_report_file(
    report_id: str,
    format: str = Query("pdf", pattern="^(pdf|docx|markdown|md|json|bibtex|bib)$"),
    snapshot: bool = Query(False),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    rid = str(report_id)
    uid = str(current_user["id"])
    row = db[GENERATED_REPORTS_COLLECTION].find_one({"id": rid}, {"_id": 0})
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report not found.")
    if row.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this report.")

    output2, validation_dict = _load_latest_validation_context(db, row["project_id"])
    effective_val = _build_snapshot_validation_context(row) if snapshot else validation_dict

    slug = _safe_slug(row.get("research_topic") or row.get("title") or "Research_Report")
    fmt = format.lower()

    if fmt in ("markdown", "md"):
        md_content = (
            row["markdown_content"]
            if snapshot
            else generate_markdown_report(
                row["output3_json"],
                output2=output2,
                validation_record=effective_val,
            )
        )
        return Response(
            content=md_content.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}_Report.md"'},
        )

    if fmt == "json":
        payload_bytes = json.dumps(row["output3_json"], indent=2).encode("utf-8")
        return Response(
            content=payload_bytes,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{slug}_Output3.json"'},
        )

    if fmt in ("bibtex", "bib"):
        bib_content = AcademicReportGenerationAgent.export_bibtex(
            row["output3_json"], output2_payload=output2
        )
        return Response(
            content=bib_content.encode("utf-8"),
            media_type="application/x-bibtex; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{slug}_References.bib"'},
        )

    if fmt == "docx":
        docx_bytes = AcademicReportGenerationAgent.export_docx(
            row["output3_json"], output2_payload=output2, validation_record=effective_val
        )
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{slug}_Report.docx"'},
        )

    pdf_bytes = AcademicReportGenerationAgent.export_pdf(
        row["output3_json"], output2_payload=output2, validation_record=effective_val
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{slug}_Report.pdf"'},
    )
