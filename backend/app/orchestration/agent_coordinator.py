"""Multi-Agent Coordinator managing inter-agent messaging, shared memory, and execution logs.

Works cleanly alongside the immutable ResearchOrchestrator adapter without altering any
immutable orchestration logic, task queue, retry, cancellation, or recovery contracts.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pymongo import DESCENDING
from pymongo.database import Database

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.core.database import to_iso
from backend.app.models.agent_rag import (
    AGENT_EXECUTIONS_COLLECTION,
    AGENT_MESSAGES_COLLECTION,
    new_agent_execution_doc,
    new_agent_message_doc,
)


class AgentCoordinator:
    """Persists specialist agent runs and structured inter-agent messages in MongoDB."""

    def record_execution(
        self,
        db: Database,
        user_id: str,
        result: AgentExecutionResult,
        stage: str,
        project_id: Optional[str] = None,
        execution_id: Optional[str] = None,
        error_detail: Optional[str] = None,
    ) -> Dict[str, Any]:
        doc = new_agent_execution_doc(
            project_id=str(project_id) if project_id is not None else None,
            user_id=str(user_id),
            agent_name=result.agent_name,
            stage=stage,
            model_used=result.model_used,
            status=result.status,
            duration_ms=int(result.duration_ms or 0),
            token_usage_json=result.token_usage or {},
            task_plan_json=result.task_plan or [],
            reasoning_trace_json=result.reasoning_trace or [],
            tools_used_json=result.tools_used or [],
            warnings_json=result.warnings or [],
            notes=result.notes or "",
            error_detail=error_detail,
        )
        db[AGENT_EXECUTIONS_COLLECTION].insert_one(dict(doc))

        msg_docs: List[Dict[str, Any]] = []
        for msg in result.messages_emitted or []:
            if project_id:
                msg_docs.append(
                    new_agent_message_doc(
                        project_id=str(project_id),
                        user_id=str(user_id),
                        execution_id=execution_id,
                        sender_agent=result.agent_name,
                        recipient_agent=str(msg.get("recipient_agent") or "Agent Coordinator"),
                        message_type=str(msg.get("message_type") or "coordination_event"),
                        payload_json=dict(msg.get("payload") or {}),
                        status="delivered",
                    )
                )
        if msg_docs:
            db[AGENT_MESSAGES_COLLECTION].insert_many([dict(m) for m in msg_docs])

        return doc

    def send_message(
        self,
        db: Database,
        project_id: str,
        user_id: str,
        sender_agent: str,
        recipient_agent: str,
        message_type: str,
        payload: Dict[str, Any],
        execution_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        doc = new_agent_message_doc(
            project_id=str(project_id),
            user_id=str(user_id),
            execution_id=execution_id,
            sender_agent=sender_agent,
            recipient_agent=recipient_agent,
            message_type=message_type,
            payload_json=payload,
            status="delivered",
        )
        db[AGENT_MESSAGES_COLLECTION].insert_one(dict(doc))
        return doc

    def list_project_messages(
        self,
        db: Database,
        project_id: str,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        rows = list(
            db[AGENT_MESSAGES_COLLECTION]
            .find({"project_id": str(project_id)}, {"_id": 0})
            .sort("created_at", DESCENDING)
            .limit(int(limit))
        )
        return [
            {
                "id": r["id"],
                "project_id": r["project_id"],
                "execution_id": r.get("execution_id"),
                "sender_agent": r["sender_agent"],
                "recipient_agent": r["recipient_agent"],
                "message_type": r["message_type"],
                "payload": r.get("payload_json") or {},
                "status": r.get("status", "delivered"),
                "created_at": to_iso(r.get("created_at")),
            }
            for r in rows
        ]

    def list_user_executions(
        self,
        db: Database,
        user_id: str,
        project_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        filt: Dict[str, Any] = {"user_id": str(user_id)}
        if project_id:
            filt["project_id"] = str(project_id)
        rows = list(
            db[AGENT_EXECUTIONS_COLLECTION]
            .find(filt, {"_id": 0})
            .sort("created_at", DESCENDING)
            .limit(int(limit))
        )
        return [
            {
                "id": r["id"],
                "project_id": r.get("project_id"),
                "agent_name": r["agent_name"],
                "stage": r["stage"],
                "model_used": r["model_used"],
                "status": r["status"],
                "duration_ms": r.get("duration_ms", 0),
                "token_usage": r.get("token_usage_json") or {},
                "task_plan": r.get("task_plan_json") or [],
                "reasoning_trace": r.get("reasoning_trace_json") or [],
                "tools_used": r.get("tools_used_json") or [],
                "warnings": r.get("warnings_json") or [],
                "notes": r.get("notes", ""),
                "error_detail": r.get("error_detail"),
                "created_at": to_iso(r.get("created_at")),
            }
            for r in rows
        ]


_default_coordinator: Optional[AgentCoordinator] = None


def get_agent_coordinator() -> AgentCoordinator:
    global _default_coordinator
    if _default_coordinator is None:
        _default_coordinator = AgentCoordinator()
    return _default_coordinator
