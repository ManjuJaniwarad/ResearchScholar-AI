"""Unified Python 6-Agent Pipeline API routes (start, continue, cancel, retry, status, SSE stream)."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.api.helpers import get_owned_project
from backend.app.core.database import get_db
from backend.app.core.security import get_current_user
from backend.app.models.report import ORCHESTRATION_RUNS_COLLECTION
from backend.app.orchestration.pipeline_runner import (
    cancel_pipeline_run,
    continue_pipeline_run,
    retry_pipeline_run,
    serialize_pipeline_run,
    start_pipeline_run,
)

router = APIRouter(prefix="/api", tags=["Unified 6-Agent Pipeline"])


class PipelineStartRequest(BaseModel):
    topic: Optional[str] = None
    researchQuestion: Optional[str] = None
    domain: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    preferredSources: Optional[List[str]] = None
    paperCount: Optional[int] = Field(default=None, ge=3, le=50)
    customInstructions: Optional[str] = None
    skipDiscoveryIfPopulated: bool = True
    preferences: Dict[str, Any] = Field(default_factory=dict)


class PipelineContinueRequest(BaseModel):
    targetVenue: str = "IEEE / Academic Review"


def _get_owned_pipeline_run(
    db: Database,
    project_id: str,
    execution_id: str,
    user: Dict[str, Any],
) -> Dict[str, Any]:
    project = get_owned_project(db, project_id, user)
    row = db[ORCHESTRATION_RUNS_COLLECTION].find_one(
        {"execution_id": str(execution_id), "project_id": str(project["id"])},
        {"_id": 0},
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline execution not found for this project.")
    if row.get("user_id") != str(user["id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this pipeline run.")
    return row


@router.post("/projects/{project_id}/pipeline/start", status_code=status.HTTP_202_ACCEPTED)
async def start_project_pipeline(
    project_id: str,
    payload: PipelineStartRequest = PipelineStartRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    run = start_pipeline_run(
        db=db,
        project=project,
        user=current_user,
        options=payload.model_dump(exclude_none=True),
    )
    return {"success": True, "run": run}


@router.post("/projects/{project_id}/pipeline/{execution_id}/continue", status_code=status.HTTP_202_ACCEPTED)
async def continue_project_pipeline(
    project_id: str,
    execution_id: str,
    payload: PipelineContinueRequest = PipelineContinueRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    row = _get_owned_pipeline_run(db, project_id, execution_id, current_user)
    status_now = row.get("execution_status")
    if status_now == "COMPLETED":
        return {"success": True, "run": serialize_pipeline_run(row)}
    if status_now != "AWAITING_HUMAN_VALIDATION":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Pipeline can only be continued from AWAITING_HUMAN_VALIDATION (current: {status_now}).",
        )
    run = continue_pipeline_run(
        db=db,
        run_doc=row,
        user=current_user,
        target_venue=payload.targetVenue,
    )
    return {"success": True, "run": run}


@router.post("/projects/{project_id}/pipeline/{execution_id}/cancel")
async def cancel_project_pipeline(
    project_id: str,
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _get_owned_pipeline_run(db, project_id, execution_id, current_user)
    run = cancel_pipeline_run(db, str(execution_id))
    return {"success": True, "run": run}


@router.post("/projects/{project_id}/pipeline/{execution_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_project_pipeline(
    project_id: str,
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    row = _get_owned_pipeline_run(db, project_id, execution_id, current_user)
    if row.get("execution_status") not in ("FAILED", "CANCELLED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Retry requires a FAILED or CANCELLED pipeline (current: {row.get('execution_status')}).",
        )
    run = retry_pipeline_run(db=db, run_doc=row, user=current_user)
    return {"success": True, "run": run}


@router.get("/projects/{project_id}/pipeline/latest")
def get_latest_project_pipeline(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    row = db[ORCHESTRATION_RUNS_COLLECTION].find_one(
        {
            "project_id": str(project["id"]),
            "user_id": str(current_user["id"]),
            "execution_id": {"$regex": "^py-pipe-"},
        },
        {"_id": 0},
        sort=[("created_at", DESCENDING)],
    )
    if not row:
        return {"success": True, "exists": False, "run": None}
    return {"success": True, "exists": True, "run": serialize_pipeline_run(row)}


@router.get("/projects/{project_id}/pipeline/{execution_id}")
def get_project_pipeline_status(
    project_id: str,
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    row = _get_owned_pipeline_run(db, project_id, execution_id, current_user)
    return {"success": True, "run": serialize_pipeline_run(row)}


@router.get("/projects/{project_id}/pipeline/{execution_id}/stream")
async def stream_project_pipeline(
    project_id: str,
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _get_owned_pipeline_run(db, project_id, execution_id, current_user)

    async def event_generator():
        last_signature = None
        for _ in range(600):
            row = db[ORCHESTRATION_RUNS_COLLECTION].find_one(
                {"execution_id": str(execution_id)},
                {"_id": 0},
            )
            if not row:
                break
            run_data = serialize_pipeline_run(row)
            sig = json.dumps(
                {
                    "status": run_data["execution_status"],
                    "stage": run_data["current_stage"],
                    "logs_len": len(run_data["logs"]),
                    "stages": run_data["stages"],
                },
                sort_keys=True,
            )
            if sig != last_signature:
                last_signature = sig
                yield f"event: pipeline_update\ndata: {json.dumps(run_data)}\n\n"

            if run_data["execution_status"] in (
                "AWAITING_HUMAN_VALIDATION",
                "COMPLETED",
                "FAILED",
                "CANCELLED",
            ):
                break
            await asyncio.sleep(0.35)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
