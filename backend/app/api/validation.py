"""Evidence Verification Agent & Human Research Validation Persistence routes."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.evidence_verification_agent import EvidenceVerificationAgent
from backend.app.api.helpers import (
    append_project_agent_log,
    get_owned_project,
    log_activity,
    pack_validation_checklist,
    raise_for_llm_error,
    serialize_validation_row,
)
from backend.app.core.database import get_db, utcnow
from backend.app.core.security import get_current_user
from backend.app.llm.exceptions import LLMExecutionError
from backend.app.models.paper import UPLOADED_FILES_COLLECTION
from backend.app.models.project import RESEARCH_PROJECTS_COLLECTION
from backend.app.models.report import (
    EVIDENCE_RECORDS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
    new_validation_decision_doc,
)
from backend.app.orchestration.agent_coordinator import get_agent_coordinator
from backend.app.schemas.gap_analysis import EvidenceVerificationRequest
from backend.app.schemas.report import ValidationSaveRequest
from backend.app.services.report_service import compute_output3_fingerprint

router = APIRouter(prefix="/api", tags=["Evidence Verification & Validation"])


def _compute_overall_validation_status(payload: ValidationSaveRequest) -> str:
    claims = payload.claim_verifications or {}
    reviews = payload.gap_reviews or {}
    if not claims and not reviews:
        return "pending_review"
    claim_statuses = [(v or {}).get("status", "unreviewed") for v in claims.values()]
    review_decisions = []
    for v in reviews.values():
        vd = v or {}
        explicit_decision = vd.get("decision")
        if explicit_decision and explicit_decision != "unreviewed":
            review_decisions.append(explicit_decision)
        else:
            scores = vd.get("scores") if isinstance(vd.get("scores"), dict) else vd
            has_score = any(
                isinstance(scores.get(k), (int, float)) and 1 <= scores.get(k) <= 5
                for k in ("relevance", "evidence_support", "clarity", "researchability", "novelty_potential")
            )
            review_decisions.append("approved" if has_score else "unreviewed")
    has_unreviewed = any(s == "unreviewed" for s in claim_statuses) or any(d == "unreviewed" for d in review_decisions)
    has_flagged = any(
        s in ("unsupported", "revision_requested", "requires_further_investigation") for s in claim_statuses
    ) or any(d in ("rejected", "needs_revision") for d in review_decisions)
    if has_flagged:
        return "revisions_required"
    if not has_unreviewed and (claim_statuses or review_decisions):
        return "approved"
    return "in_review"


@router.post("/projects/{project_id}/verify-evidence")
async def verify_project_evidence(
    project_id: str,
    payload: EvidenceVerificationRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])

    output3 = payload.output3Payload or project.get("output3_json")
    output2 = payload.output2Payload or project.get("output2_json")

    if not output3 or not output2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both Output 2 and Output 3 are required before running Evidence Verification.",
        )

    files = list(db[UPLOADED_FILES_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
    files_map: Dict[str, Any] = {
        f["paper_id"]: {
            "extractionStatus": f["extraction_status"],
            "pages": f.get("pages_json") or [],
            "fullText": f.get("extracted_text"),
        }
        for f in files
    }

    agent = EvidenceVerificationAgent()
    try:
        result = await agent.run(
            output3_payload=output3,
            output2_payload=output2,
            uploaded_files_map=files_map,
            db=db,
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    verification_out = result.output
    fingerprint = compute_output3_fingerprint(output3)
    now = utcnow()

    # Sync latest ValidationDecision record with Verification Agent output (never auto-approves)
    val_row = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid_proj, "output3_fingerprint": fingerprint},
        {"_id": 0},
    )
    audit_entry = {
        "timestamp": now.isoformat(),
        "actor": "Evidence Verification Agent",
        "action": result.notes,
    }
    if not val_row:
        val_row = new_validation_decision_doc(
            project_id=pid_proj,
            user_id=uid,
            output3_fingerprint=fingerprint,
            report_version_number=1,
            verification_agent_result_json=verification_out,
            audit_trail_json=[audit_entry],
            overall_status="pending_review",
        )
        db[VALIDATION_DECISIONS_COLLECTION].insert_one(dict(val_row))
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

    # Update EvidenceRecord statuses for flagged items
    flagged_papers = {
        (iss.get("paper_id"), iss.get("issue_type"))
        for iss in (verification_out.get("issues") or [])
        if iss.get("severity") in ("high", "medium")
    }
    for ev_rec in db[EVIDENCE_RECORDS_COLLECTION].find({"project_id": pid_proj}, {"_id": 0, "id": 1, "paper_id": 1}):
        matching_issues = [
            iss["description"]
            for iss in (verification_out.get("issues") or [])
            if iss.get("paper_id") == ev_rec["paper_id"] and iss.get("severity") in ("high", "medium")
        ]
        if matching_issues:
            db[EVIDENCE_RECORDS_COLLECTION].update_one(
                {"id": ev_rec["id"]},
                {
                    "$set": {
                        "verification_status": "flagged_for_review",
                        "verification_notes": " | ".join(matching_issues[:2]),
                    }
                },
            )
        elif flagged_papers:
            db[EVIDENCE_RECORDS_COLLECTION].update_one(
                {"id": ev_rec["id"]},
                {"$set": {"verification_status": "checked_awaiting_human"}},
            )

    append_project_agent_log(db, project, result.to_log_entry())
    get_agent_coordinator().record_execution(
        db=db,
        user_id=uid,
        result=result,
        stage="verification",
        project_id=pid_proj,
    )
    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action="Ran Evidence Verification Agent audit",
        stage="validation",
        details=result.notes,
    )

    return {
        "success": True,
        "agent": result.to_log_entry(),
        "verification": verification_out,
    }


@router.get("/projects/{project_id}/validation")
def get_project_validation(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    val_row = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid_proj},
        {"_id": 0},
        sort=[("updated_at", DESCENDING)],
    )
    if not val_row:
        fingerprint = compute_output3_fingerprint(project["output3_json"]) if project.get("output3_json") else ""
        return {
            "exists": False,
            "validation": {
                "project_id": pid_proj,
                "output3_fingerprint": fingerprint,
                "report_version_number": 1,
                "claim_verifications": {},
                "gap_reviews": {},
                "rq_alignments": {},
                "completeness_checklist": {},
                "verification_agent_result": None,
                "report_validation_result": None,
                "audit_trail": [],
                "reviewer_notes": "",
                "reviewer_name": "",
                "edited_claims": {},
                "removed_claim_ids": [],
                "overall_status": "pending_review",
            },
        }

    return {
        "exists": True,
        "validation": serialize_validation_row(db, val_row, pid_proj),
    }


@router.put("/projects/{project_id}/validation")
def save_project_validation(
    project_id: str,
    payload: ValidationSaveRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])

    fp = str(
        payload.output3_fingerprint
        or (compute_output3_fingerprint(project["output3_json"]) if project.get("output3_json") else "default")
    )
    now = utcnow()
    overall_status = _compute_overall_validation_status(payload)
    packed_checklist = pack_validation_checklist(
        payload.completeness_checklist,
        reviewer_name=payload.reviewer_name,
        edited_claims=payload.edited_claims,
        removed_claim_ids=payload.removed_claim_ids,
    )

    val_row = db[VALIDATION_DECISIONS_COLLECTION].find_one(
        {"project_id": pid_proj, "output3_fingerprint": fp},
        {"_id": 0},
    )
    audit_entry = payload.audit_entry or {
        "timestamp": now.isoformat(),
        "actor": (payload.reviewer_name or "").strip() or current_user.get("full_name", "Researcher"),
        "action": f"Saved validation review ({overall_status})",
    }

    if not val_row:
        existing_count = db[VALIDATION_DECISIONS_COLLECTION].count_documents({"project_id": pid_proj})
        val_row = new_validation_decision_doc(
            project_id=pid_proj,
            user_id=uid,
            output3_fingerprint=fp,
            report_version_number=existing_count + 1,
            claim_verifications_json=payload.claim_verifications,
            gap_reviews_json=payload.gap_reviews,
            rq_alignments_json=payload.rq_alignments,
            completeness_checklist_json=packed_checklist,
            audit_trail_json=[audit_entry],
            reviewer_notes=payload.reviewer_notes,
            overall_status=overall_status,
        )
        db[VALIDATION_DECISIONS_COLLECTION].insert_one(dict(val_row))
    else:
        audit = list(val_row.get("audit_trail_json") or [])
        audit.append(audit_entry)
        updates = {
            "claim_verifications_json": payload.claim_verifications,
            "gap_reviews_json": payload.gap_reviews,
            "rq_alignments_json": payload.rq_alignments,
            "completeness_checklist_json": packed_checklist,
            "reviewer_notes": payload.reviewer_notes,
            "overall_status": overall_status,
            "audit_trail_json": audit[-100:],
            "updated_at": now,
        }
        db[VALIDATION_DECISIONS_COLLECTION].update_one({"id": val_row["id"]}, {"$set": updates})
        val_row.update(updates)

    if val_row["overall_status"] == "approved" and project.get("current_stage") == "validation":
        db[RESEARCH_PROJECTS_COLLECTION].update_one(
            {"id": pid_proj},
            {"$set": {"current_stage": "report", "updated_at": now}},
        )

    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action="Updated research validation decisions",
        stage="validation",
        details=f"Overall status: {val_row['overall_status']}",
    )

    return {
        "success": True,
        "validation": serialize_validation_row(db, val_row, pid_proj),
    }
