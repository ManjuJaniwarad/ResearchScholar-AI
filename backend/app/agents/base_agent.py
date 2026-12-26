"""Shared agent base metadata and execution telemetry structure."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List
from pydantic import BaseModel, Field


class AgentExecutionResult(BaseModel):
    agent_name: str
    agent_role: str = "Specialist Research Agent"
    objective: str = ""
    model_used: str
    status: str = "completed"
    duration_ms: int = 0
    token_usage: Dict[str, Any] = Field(default_factory=dict)
    task_plan: List[str] = Field(default_factory=list)
    tools_used: List[str] = Field(default_factory=list)
    reasoning_trace: List[Dict[str, Any]] = Field(default_factory=list)
    messages_emitted: List[Dict[str, Any]] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    notes: str = ""
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    output: Dict[str, Any] = Field(default_factory=dict)

    def to_log_entry(self) -> Dict[str, Any]:
        return {
            "agent_name": self.agent_name,
            "agent_role": self.agent_role,
            "objective": self.objective,
            "model_used": self.model_used,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "token_usage": self.token_usage,
            "task_plan": self.task_plan,
            "tools_used": self.tools_used,
            "reasoning_trace": self.reasoning_trace,
            "messages_emitted": self.messages_emitted,
            "warnings": self.warnings,
            "notes": self.notes,
            "timestamp": self.timestamp,
        }
