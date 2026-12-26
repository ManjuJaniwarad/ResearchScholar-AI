"""MongoDB document schemas, factories, validators, and indexes for papers, files, and analyses."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING

from backend.app.core.database import ensure_utc, utcnow

DISCOVERED_PAPERS_COLLECTION = "discovered_papers"
UPLOADED_FILES_COLLECTION = "uploaded_files"
PAPER_ANALYSES_COLLECTION = "paper_analyses"


def _uuid() -> str:
    return str(uuid.uuid4())


def new_discovered_paper_doc(
    *,
    project_id: str,
    user_id: str,
    paper_id: str,
    title: str,
    authors_json: Optional[List[str]] = None,
    year: Optional[int] = None,
    doi: Optional[str] = None,
    abstract: Optional[str] = None,
    source: Optional[str] = None,
    verified_source_url: Optional[str] = None,
    pdf_url: Optional[str] = None,
    open_access_status: str = "closed",
    full_text_status: str = "restricted",
    citation_count: int = 0,
    venue: Optional[str] = None,
    keywords_json: Optional[List[str]] = None,
    relevance_score: Optional[float] = None,
    relevance_explanation: Optional[str] = None,
    is_selected: bool = True,
    is_saved: bool = False,
    tags_json: Optional[List[str]] = None,
    notes: Optional[str] = None,
    metadata_warnings_json: Optional[List[str]] = None,
    raw_record_json: Optional[Dict[str, Any]] = None,
    doc_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": doc_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "paper_id": paper_id,
        "title": title,
        "authors_json": list(authors_json or []),
        "year": int(year) if isinstance(year, int) else None,
        "doi": doi,
        "abstract": abstract,
        "source": source,
        "verified_source_url": verified_source_url,
        "pdf_url": pdf_url,
        "open_access_status": open_access_status or "closed",
        "full_text_status": full_text_status or "restricted",
        "citation_count": int(citation_count or 0),
        "venue": venue,
        "keywords_json": list(keywords_json or []),
        "relevance_score": float(relevance_score) if isinstance(relevance_score, (int, float)) else None,
        "relevance_explanation": relevance_explanation,
        "is_selected": bool(is_selected),
        "is_saved": bool(is_saved),
        "tags_json": list(tags_json or []),
        "notes": notes,
        "metadata_warnings_json": list(metadata_warnings_json or []),
        "raw_record_json": raw_record_json,
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


def new_uploaded_file_doc(
    *,
    user_id: str,
    project_id: str,
    paper_id: str,
    original_filename: str,
    storage_backend: str = "local",
    storage_key: str,
    content_type: str = "application/pdf",
    file_size: int,
    sha256: str,
    extraction_status: str = "full_text",
    is_scanned: bool = False,
    warning: Optional[str] = None,
    page_count: int = 0,
    section_count: int = 0,
    sections_json: Optional[List[Dict[str, Any]]] = None,
    pages_json: Optional[List[Dict[str, Any]]] = None,
    extracted_text: Optional[str] = None,
    file_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": file_id or _uuid(),
        "user_id": user_id,
        "project_id": project_id,
        "paper_id": paper_id,
        "original_filename": original_filename,
        "storage_backend": storage_backend or "local",
        "storage_key": storage_key,
        "content_type": content_type or "application/pdf",
        "file_size": int(file_size),
        "sha256": sha256,
        "extraction_status": extraction_status or "full_text",
        "is_scanned": bool(is_scanned),
        "warning": warning,
        "page_count": int(page_count or 0),
        "section_count": int(section_count or 0),
        "sections_json": list(sections_json or []),
        "pages_json": list(pages_json or []),
        "extracted_text": extracted_text,
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_paper_analysis_doc(
    *,
    project_id: str,
    user_id: str,
    paper_id: str,
    title: str,
    analysis_json: Dict[str, Any],
    uploaded_file_id: Optional[str] = None,
    document_status: str = "abstract_only",
    analysis_status: str = "complete",
    analysis_engine: str = "Ollama Local Research Paper Analysis Agent",
    analysis_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": analysis_id or _uuid(),
        "project_id": project_id,
        "user_id": user_id,
        "paper_id": paper_id,
        "uploaded_file_id": uploaded_file_id,
        "title": title,
        "document_status": document_status or "abstract_only",
        "analysis_status": analysis_status or "complete",
        "analysis_engine": analysis_engine,
        "analysis_json": analysis_json,
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
    }


DISCOVERED_PAPERS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "project_id", "user_id", "paper_id", "title", "is_selected", "is_saved", "created_at", "updated_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "paper_id": {"bsonType": "string"},
        "title": {"bsonType": "string"},
        "authors_json": {"bsonType": "array"},
        "year": {"bsonType": ["int", "null"]},
        "doi": {"bsonType": ["string", "null"]},
        "abstract": {"bsonType": ["string", "null"]},
        "source": {"bsonType": ["string", "null"]},
        "verified_source_url": {"bsonType": ["string", "null"]},
        "pdf_url": {"bsonType": ["string", "null"]},
        "open_access_status": {"bsonType": "string"},
        "full_text_status": {"bsonType": "string"},
        "citation_count": {"bsonType": "int"},
        "venue": {"bsonType": ["string", "null"]},
        "keywords_json": {"bsonType": "array"},
        "relevance_score": {"bsonType": ["double", "int", "null"]},
        "relevance_explanation": {"bsonType": ["string", "null"]},
        "is_selected": {"bsonType": "bool"},
        "is_saved": {"bsonType": "bool"},
        "tags_json": {"bsonType": "array"},
        "notes": {"bsonType": ["string", "null"]},
        "metadata_warnings_json": {"bsonType": "array"},
        "raw_record_json": {"bsonType": ["object", "null"]},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

UPLOADED_FILES_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": [
        "id",
        "user_id",
        "project_id",
        "paper_id",
        "original_filename",
        "storage_backend",
        "storage_key",
        "file_size",
        "sha256",
        "created_at",
    ],
    "properties": {
        "id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "paper_id": {"bsonType": "string"},
        "original_filename": {"bsonType": "string"},
        "storage_backend": {"bsonType": "string"},
        "storage_key": {"bsonType": "string"},
        "content_type": {"bsonType": "string"},
        "file_size": {"bsonType": "int"},
        "sha256": {"bsonType": "string"},
        "extraction_status": {"bsonType": "string"},
        "is_scanned": {"bsonType": "bool"},
        "warning": {"bsonType": ["string", "null"]},
        "page_count": {"bsonType": "int"},
        "section_count": {"bsonType": "int"},
        "sections_json": {"bsonType": "array"},
        "pages_json": {"bsonType": "array"},
        "extracted_text": {"bsonType": ["string", "null"]},
        "created_at": {"bsonType": "date"},
    },
}

PAPER_ANALYSES_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "project_id", "user_id", "paper_id", "title", "analysis_json", "created_at", "updated_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "project_id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "paper_id": {"bsonType": "string"},
        "uploaded_file_id": {"bsonType": ["string", "null"]},
        "title": {"bsonType": "string"},
        "document_status": {"bsonType": "string"},
        "analysis_status": {"bsonType": "string"},
        "analysis_engine": {"bsonType": "string"},
        "analysis_json": {"bsonType": "object"},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
    },
}

PAPER_COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    DISCOVERED_PAPERS_COLLECTION: {
        "validator": DISCOVERED_PAPERS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_discovered_papers_id"}),
            ([("project_id", ASCENDING), ("paper_id", ASCENDING)], {"unique": True, "name": "ux_discovered_papers_proj_paper"}),
            ([("user_id", ASCENDING), ("is_saved", ASCENDING), ("updated_at", DESCENDING)], {"name": "ix_discovered_papers_user_saved"}),
            ([("project_id", ASCENDING), ("is_selected", ASCENDING)], {"name": "ix_discovered_papers_proj_selected"}),
        ],
    },
    UPLOADED_FILES_COLLECTION: {
        "validator": UPLOADED_FILES_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_uploaded_files_id"}),
            ([("project_id", ASCENDING), ("paper_id", ASCENDING)], {"name": "ix_uploaded_files_proj_paper"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING)], {"name": "ix_uploaded_files_user_proj"}),
        ],
    },
    PAPER_ANALYSES_COLLECTION: {
        "validator": PAPER_ANALYSES_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_paper_analyses_id"}),
            ([("project_id", ASCENDING), ("paper_id", ASCENDING)], {"name": "ix_paper_analyses_proj_paper"}),
            ([("user_id", ASCENDING), ("project_id", ASCENDING)], {"name": "ix_paper_analyses_user_proj"}),
        ],
    },
}
