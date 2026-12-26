"""Authenticated Orchestration Proxy delegating to the Immutable ResearchOrchestrator via isolated Node adapter."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pymongo.database import Database

from backend.app.api.helpers import get_owned_project
from backend.app.core.database import get_db, utcnow
from backend.app.core.logging import logger
from backend.app.core.security import get_current_user
from backend.app.models.report import ORCHESTRATION_RUNS_COLLECTION, new_orchestration_run_doc

load_dotenv()

router = APIRouter(prefix="/api/orchestrator", tags=["Orchestrator"])

ADAPTER_PORT = int(os.getenv("ORCHESTRATOR_ADAPTER_PORT", "8011"))
ADAPTER_BASE = f"http://127.0.0.1:{ADAPTER_PORT}"
_adapter_proc: Optional[subprocess.Popen] = None
_adapter_lock = asyncio.Lock()


async def ensure_adapter_running() -> None:
    global _adapter_proc
    async with _adapter_lock:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                r = await client.get(f"{ADAPTER_BASE}/health")
                if r.status_code == 200:
                    return
        except Exception:
            pass

        adapter_script = (
            Path(__file__).resolve().parents[2] / "adapters" / "orchestrator_node_adapter.mjs"
        ).resolve()
        if not adapter_script.exists():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Orchestrator Node adapter missing.",
            )

        node_bin = shutil.which("node")
        if not node_bin:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Node.js runtime not found for ResearchOrchestrator adapter.",
            )

        env = dict(os.environ)
        env["ORCHESTRATOR_ADAPTER_PORT"] = str(ADAPTER_PORT)
        _adapter_proc = subprocess.Popen(
            [node_bin, str(adapter_script)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        for _ in range(25):
            await asyncio.sleep(0.15)
            try:
                async with httpx.AsyncClient(timeout=1.0) as client:
                    r = await client.get(f"{ADAPTER_BASE}/health")
                    if r.status_code == 200:
                        logger.info("Started isolated Node orchestrator adapter on port %s", ADAPTER_PORT)
                        return
            except Exception:
                continue
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to start isolated ResearchOrchestrator adapter.",
        )


def shutdown_adapter() -> None:
    global _adapter_proc
    if _adapter_proc and _adapter_proc.poll() is None:
        _adapter_proc.terminate()
        try:
            _adapter_proc.wait(timeout=3)
        except Exception:
            _adapter_proc.kill()
        _adapter_proc = None


def _require_owned_execution(db: Database, execution_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    eid = str(execution_id)
    uid = str(user["id"])
    run = db[ORCHESTRATION_RUNS_COLLECTION].find_one({"execution_id": eid}, {"_id": 0})
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Execution '{eid}' not found.")
    if run.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this orchestration run.")
    return run


@router.get("/health")
async def orchestrator_health(current_user: Dict[str, Any] = Depends(get_current_user)):
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(f"{ADAPTER_BASE}/health")
        return r.json()


@router.get("/executions")
async def list_orchestrator_executions(
    projectId: Optional[str] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=50),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    await ensure_adapter_running()
    owned_ids = set(
        db[ORCHESTRATION_RUNS_COLLECTION].distinct("execution_id", {"user_id": str(current_user["id"])})
    )

    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(f"{ADAPTER_BASE}/executions", params={"projectId": projectId or "", "limit": 50})
        data = r.json()

    filtered = [ex for ex in (data.get("executions") or []) if ex.get("executionId") in owned_ids]
    return {"success": True, "executions": filtered[:limit]}


@router.post("/start", status_code=status.HTTP_202_ACCEPTED)
async def start_orchestrator_execution(
    payload: Dict[str, Any],
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    forwarded = dict(payload or {})
    project_id = forwarded.get("projectId") or forwarded.get("project_id")
    project = get_owned_project(db, str(project_id), current_user) if project_id else None

    raw_topic = forwarded.get("researchTopic")
    if raw_topic is None and project is not None:
        raw_topic = project.get("research_topic")
    resolved_topic = str(raw_topic or "").strip()
    if len(resolved_topic) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="researchTopic must be a non-empty string of at least 2 characters.",
        )

    forwarded["researchTopic"] = resolved_topic
    if project is not None:
        forwarded["projectId"] = project["id"]
        if forwarded.get("researchQuestion") is None and project.get("research_question"):
            forwarded["researchQuestion"] = project["research_question"]
        prefs = dict(forwarded.get("preferences") or {})
        prefs.setdefault("yearRange", [project["year_min"], project["year_max"]])
        if project.get("preferred_sources_json"):
            prefs.setdefault("preferredSources", project["preferred_sources_json"])
        if project.get("paper_count_pref"):
            prefs.setdefault("papersRequired", min(25, max(1, int(project["paper_count_pref"]))))
        if project.get("inclusion_terms_json"):
            prefs.setdefault("inclusionTerms", project["inclusion_terms_json"])
        if project.get("exclusion_terms_json"):
            prefs.setdefault("exclusionTerms", project["exclusion_terms_json"])
        if project.get("domain"):
            prefs.setdefault("domain", project["domain"])
        if project.get("keywords_json"):
            prefs.setdefault("keywords", project["keywords_json"])
        if project.get("custom_instructions"):
            prefs.setdefault("customInstructions", project["custom_instructions"])
        forwarded["preferences"] = prefs

    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.post(f"{ADAPTER_BASE}/start", json=forwarded)
        data = r.json()
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=data.get("error") or data)

    exec_id = data["executionId"]
    state = data.get("state") or {}
    run_doc = new_orchestration_run_doc(
        execution_id=exec_id,
        user_id=str(current_user["id"]),
        project_id=project["id"] if project else forwarded.get("projectId"),
        research_topic=resolved_topic,
        execution_status=state.get("executionStatus", "INITIALIZING"),
        snapshot_json=state,
    )
    db[ORCHESTRATION_RUNS_COLLECTION].insert_one(dict(run_doc))
    return data


@router.get("/{execution_id}/status")
async def get_orchestrator_status(
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    run = _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(f"{ADAPTER_BASE}/executions/{execution_id}/status")
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        data = r.json()
    new_status = (data.get("state") or {}).get("executionStatus", run["execution_status"])
    db[ORCHESTRATION_RUNS_COLLECTION].update_one(
        {"id": run["id"]},
        {
            "$set": {
                "execution_status": new_status,
                "snapshot_json": data.get("state"),
                "updated_at": utcnow(),
            }
        },
    )
    return data


@router.get("/{execution_id}/logs")
async def get_orchestrator_logs(
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(f"{ADAPTER_BASE}/executions/{execution_id}/logs")
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        return r.json()


@router.get("/{execution_id}/result")
async def get_orchestrator_result(
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(f"{ADAPTER_BASE}/executions/{execution_id}/result")
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        return r.json()


@router.post("/{execution_id}/cancel")
async def cancel_orchestrator(
    execution_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.post(f"{ADAPTER_BASE}/executions/{execution_id}/cancel")
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        return r.json()


@router.post("/{execution_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_orchestrator(
    execution_id: str,
    payload: Dict[str, Any] | None = None,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.post(f"{ADAPTER_BASE}/executions/{execution_id}/retry", json=payload or {})
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        return r.json()


@router.post("/{execution_id}/resume", status_code=status.HTTP_202_ACCEPTED)
async def resume_orchestrator(
    execution_id: str,
    payload: Dict[str, Any] | None = None,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.post(f"{ADAPTER_BASE}/executions/{execution_id}/resume", json=payload or {})
        if r.status_code >= 400:
            raise HTTPException(status_code=r.status_code, detail=r.json().get("error"))
        return r.json()


@router.get("/{execution_id}/stream")
async def stream_orchestrator(
    execution_id: str,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    _require_owned_execution(db, execution_id, current_user)
    await ensure_adapter_running()

    async def event_generator():
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("GET", f"{ADAPTER_BASE}/executions/{execution_id}/stream") as resp:
                async for chunk in resp.aiter_bytes():
                    if await request.is_disconnected():
                        break
                    yield chunk

    return StreamingResponse(event_generator(), media_type="text/event-stream")
