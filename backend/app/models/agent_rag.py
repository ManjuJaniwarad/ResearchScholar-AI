"""MongoDB document schemas, factories, validators, and indexes for RAG chunks and multi-agent execution logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING

from backend.app.core.database import ensure_utc, utcnow

DOCUMENT_CHUNKS_COLLECTION = "document_chunks"
AGENT_MESSAGES_COLLECTION = "agent_messages"
AGENT_EXECUTIONS_COLLECTION = "agent_executions"


def _uuid() -> str:
    return str(uuid.uuid4())


def new_document_chunk_doc(
    *,
    project_id: str,
    user_id: str,
    paper_id: str,
    chunk_id: str,
    document_id: str,
    title: str,
    chunk_text: str,
    uploaded_file_id: Optional[str] = None,
    authors_json: Optional[List[str]] = None,
    year: Optional[int] = None,
    doi: Optional[str] = None,
    source: Optional[str] = None,
    page: Optional[int] = None,
    section: str = "Body",
    chunk_index: int = 1,
    content_scope: str = "abstract_only",
    original_document_ref: Optional[str] = None,
    word_count: int = 0,
    embedding_model: str = "nomic-embed-text",
    embedding_dim: int = 0,
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "paper_id": paper_id,
        "uploaded_file_id": uploaded_file_id,
        "chunk_id": chunk_id,
        "document_id": document_id,
        "title": title,
        "authors_json": list(authors_json or []),
        "year": int(year) if isinstance(year, int) else None,
        "doi": doi,
        "source": source,
        "page": int(page) if isinstance(page, int) else None,
        "section": section or "Body",
        "chunk_index": int(chunk_index),
        "content_scope": content_scope or "abstract_only",
        "original_document_ref": original_document_ref,
        "chunk_text": chunk_text,
        "word_count": int(word_count or 0),
        "embedding_model": embedding_model or "nomic-embed-text",
        "embedding_dim": int(embedding_dim or 0),
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_agent_message_doc(
    *,
    project_id: str,
    user_id: str,
    sender_agent: str,
    recipient_agent: str,
    message_type: str = "evidence_request",
    payload_json: Optional[Dict[str, Any]] = None,
    execution_id: Optional[str] = None,
    status: str = "delivered",
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "execution_id": execution_id,
        "sender_agent": sender_agent,
        "recipient_agent": recipient_agent,
        "message_type": message_type or "evidence_request",
        "payload_json": dict(payload_json or {}),
        "status": status or "delivered",
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_agent_execution_doc(
    *,
    user_id: str,
    agent_name: str,
    project_id: Optional[str] = None,
    stage: str = "analysis",
    model_used: str = "qwen2.5:7b-instruct",
    status: str = "completed",
    duration_ms: int = 0,
    token_usage_json: Optional[Dict[str, Any]] = None,
    task_plan_json: Optional[List[str]] = None,
    reasoning_trace_json: Optional[List[Dict[str, Any]]] = None,
    tools_used_json: Optional[List[str]] = None,
    warnings_json: Optional[List[str]] = None,
    notes: str = "",
    error_detail: Optional[str] = None,
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "agent_name": agent_name,
        "stage": stage or "analysis",
        "model_used": model_used or "qwen2.5:7b-instruct",
        "status": status or "completed",
        "duration_ms": int(duration_ms or 0),
        "token_usage_json": dict(token_usage_json or {}),
        "task_plan_json": list(task_plan_json or []),
        "reasoning_trace_json": list(reasoning_trace_json or []),
        "tools_used_json": list(tools_used_json or []),
        "warnings_json": list(warnings_json or []),
        "notes": notes or "",
        "error_detail": error_detail,
        "created_at": ensure_utc(created_at) or utcnow(),
    }


DOCUMENT_CHUNKS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "id",
        "project_id",
        "user_id",
        "paper_id",
        "chunk_id",
        "document_id",
        "title",
        "chunk_index",
        "content_scope",
        "chunk_text",
        "created_at",
    ],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "paper_id": {"bsonType": "string"},
        "uploaded_file_id": {"bsonType": ["string", "null"]},
        "chunk_id": {"bsonType": "string"},
        "document_id": {"bsonType": "string"},
        "title": {"bsonType": "string"},
        "authors_json": {"bsonType": "array"},
        "year": {"bsonType": ["int", "null"]},
        "doi": {"bsonType": ["string", "null"]},
        "source": {"bsonType": ["string", "null"]},
        "page": {"bsonType": ["int", "null"]},
        "section": {"bsonType": "string"},
        "chunk_index": {"bsonType": "int"},
        "content_scope": {"bsonType": "string"},
        "original_document_ref": {"bsonType": ["string", "null"]},
        "chunk_text": {"bsonType": "string"},
        "word_count": {"bsonType": "int"},
        "embedding_model": {"bsonType": "string"},
        "embedding_dim": {"bsonType": "int"},
        "created_at": {"bsonType": "date"},
    },
}

AGENT_MESSAGES_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "id",
        "project_id",
        "user_id",
        "sender_agent",
        "recipient_agent",
        "message_type",
        "payload_json",
        "status",
        "created_at",
    ],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "execution_id": {"bsonType": ["string", "null"]},
        "sender_agent": {"bsonType": "string"},
        "recipient_agent": {"bsonType": "string"},
        "message_type": {"bsonType": "string"},
        "payload_json": {"bsonType": "object"},
        "status": {"bsonType": "string"},
        "created_at": {"bsonType": "date"},
    },
}

AGENT_EXECUTIONS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "user_id", "agent_name", "stage", "model_used", "status", "duration_ms", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": ["string", "null"]},
        "user_id": {"bsonType": "string"},
        "agent_name": {"bsonType": "string"},
        "stage": {"bsonType": "string"},
        "model_used": {"bsonType": "string"},
        "status": {"bsonType": "string"},
        "duration_ms": {"bsonType": "int"},
        "token_usage_json": {"bsonType": "object"},
        "task_plan_json": {"bsonType": "array"},
        "reasoning_trace_json": {"bsonType": "array"},
        "tools_used_json": {"bsonType": "array"},
        "warnings_json": {"bsonType": "array"},
        "notes": {"bsonType": "string"},
        "error_detail": {"bsonType": ["string", "null"]},
        "created_at": {"bsonType": "date"},
    },
}

AGENT_RAG_COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    DOCUMENT_CHUNKS_COLLECTION: {
        "validator": DOCUMENT_CHUNKS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_document_chunks_id"}),
            ([("chunk_id", ASCENDING)], {"unique": True, "name": "ux_document_chunks_chunk_id"}),
            ([("project_id", ASCENDING), ("paper_id", ASCENDING), ("chunk_index", ASCENDING)], {"name": "ix_document_chunks_proj_paper_idx"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING)], {"name": "ix_document_chunks_user_proj"}),
        ],
    },
    AGENT_MESSAGES_COLLECTION: {
        "validator": AGENT_MESSAGES_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_agent_messages_id"}),
            ([("project_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_agent_messages_proj_created"}),
            ([("user_id", ASCENDING)], {"name": "ix_agent_messages_user"}),
            ([("execution_id", ASCENDING)], {"name": "ix_agent_messages_exec"}),
        ],
    },
    AGENT_EXECUTIONS_COLLECTION: {
        "validator": AGENT_EXECUTIONS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_agent_executions_id"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_agent_executions_user_proj_created"}),
            ([("agent_name", ASCENDING)], {"name": "ix_agent_executions_agent"}),
        ],
    },
}
