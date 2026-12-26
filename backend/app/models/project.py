"""MongoDB document schemas, factories, validators, and indexes for projects and activity logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING

from backend.app.core.database import ensure_utc, utcnow

RESEARCH_PROJECTS_COLLECTION = "research_projects"
ACTIVITY_LOGS_COLLECTION = "activity_logs"


def _project_id() -> str:
    return f"rs-proj-{uuid.uuid4().hex[:10]}"


def new_project_doc(
    *,
    user_id: str,
    title: str,
    research_topic: str,
    research_question: Optional[str] = None,
    objectives_json: Optional[List[str]] = None,
    domain: Optional[str] = None,
    keywords_json: Optional[List[str]] = None,
    year_min: int = 2018,
    year_max: int = 2026,
    paper_count_pref: int = 15,
    preferred_sources_json: Optional[List[str]] = None,
    inclusion_terms_json: Optional[List[str]] = None,
    exclusion_terms_json: Optional[List[str]] = None,
    current_stage: str = "created",
    status: str = "in_progress",
    custom_instructions: Optional[str] = None,
    discovery_metadata_json: Optional[Dict[str, Any]] = None,
    output1_json: Optional[Dict[str, Any]] = None,
    output2_json: Optional[Dict[str, Any]] = None,
    output3_json: Optional[Dict[str, Any]] = None,
    agent_execution_log_json: Optional[List[Dict[str, Any]]] = None,
    project_id: Optional[str] = None,
    last_opened_at: Optional[datetime] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": project_id or _project_id(),
        "user_id": user_id,
        "title": title,
        "research_topic": research_topic,
        "research_question": research_question,
        "objectives_json": list(objectives_json or []),
        "domain": domain,
        "keywords_json": list(keywords_json or []),
        "year_min": int(year_min),
        "year_max": int(year_max),
        "paper_count_pref": int(paper_count_pref),
        "preferred_sources_json": list(
            preferred_sources_json
            if preferred_sources_json is not None
            else ["OpenAlex", "arXiv", "Semantic Scholar", "Crossref"]
        ),
        "inclusion_terms_json": list(inclusion_terms_json or []),
        "exclusion_terms_json": list(exclusion_terms_json or []),
        "current_stage": current_stage or "created",
        "status": status or "in_progress",
        "custom_instructions": custom_instructions,
        "discovery_metadata_json": discovery_metadata_json,
        "output1_json": output1_json,
        "output2_json": output2_json,
        "output3_json": output3_json,
        "agent_execution_log_json": list(agent_execution_log_json or []),
        "last_opened_at": ensure_utc(last_opened_at) or now,
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


def new_activity_log_doc(
    *,
    user_id: str,
    action: str,
    project_id: Optional[str] = None,
    stage: Optional[str] = None,
    status: str = "success",
    details: Optional[str] = None,
    metadata_json: Optional[Dict[str, Any]] = None,
    activity_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": activity_id or str(uuid.uuid4()),
        "user_id": user_id,
        "project_id": project_id,
        "action": action,
        "stage": stage,
        "status": status or "success",
        "details": details,
        "metadata_json": metadata_json,
        "created_at": ensure_utc(created_at) or utcnow(),
    }


RESEARCH_PROJECTS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "id",
        "user_id",
        "title",
        "research_topic",
        "year_min",
        "year_max",
        "paper_count_pref",
        "current_stage",
        "status",
        "last_opened_at",
        "created_at",
        "updated_at",
    ],
    "properties": {
        "id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "title": {"bsonType": "string"},
        "research_topic": {"bsonType": "string"},
        "research_question": {"bsonType": ["string", "null"]},
        "objectives_json": {"bsonType": "array"},
        "domain": {"bsonType": ["string", "null"]},
        "keywords_json": {"bsonType": "array"},
        "year_min": {"bsonType": "int"},
        "year_max": {"bsonType": "int"},
        "paper_count_pref": {"bsonType": "int"},
        "preferred_sources_json": {"bsonType": "array"},
        "inclusion_terms_json": {"bsonType": "array"},
        "exclusion_terms_json": {"bsonType": "array"},
        "current_stage": {"bsonType": "string"},
        "status": {"bsonType": "string", "enum": ["in_progress", "completed"]},
        "custom_instructions": {"bsonType": ["string", "null"]},
        "discovery_metadata_json": {"bsonType": ["object", "null"]},
        "output1_json": {"bsonType": ["object", "null"]},
        "output2_json": {"bsonType": ["object", "null"]},
        "output3_json": {"bsonType": ["object", "null"]},
        "agent_execution_log_json": {"bsonType": "array"},
        "last_opened_at": {"bsonType": "date"},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

ACTIVITY_LOGS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "user_id", "action", "status", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "project_id": {"bsonType": ["string", "null"]},
        "action": {"bsonType": "string"},
        "stage": {"bsonType": ["string", "null"]},
        "status": {"bsonType": "string"},
        "details": {"bsonType": ["string", "null"]},
        "metadata_json": {"bsonType": ["object", "null"]},
        "created_at": {"bsonType": "date"},
    },
}

PROJECT_COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    RESEARCH_PROJECTS_COLLECTION: {
        "validator": RESEARCH_PROJECTS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_research_projects_id"}),
            ([("user_id", ASCENDING), ("last_opened_at", DESCENDING)], {"name": "ix_research_projects_user_last_opened"}),
            ([("user_id", ASCENDING), ("updated_at", DESCENDING)], {"name": "ix_research_projects_user_updated"}),
        ],
    },
    ACTIVITY_LOGS_COLLECTION: {
        "validator": ACTIVITY_LOGS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_activity_logs_id"}),
            ([("user_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_activity_logs_user_created"}),
            ([("project_id", ASCENDING), ("created_at", DESCENDING)], {"name": "ix_activity_logs_project_created"}),
        ],
    },
}
