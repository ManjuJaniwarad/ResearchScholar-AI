"""Local Academic RAG Ingestion, Semantic Vector Search, and Chunk Inspection Routes."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from pymongo import ASCENDING
from pymongo.database import Database

from backend.app.api.helpers import get_owned_project, log_activity, raise_for_llm_error
from backend.app.core.config import get_settings
from backend.app.core.database import get_db, to_iso
from backend.app.core.security import get_current_user
from backend.app.llm.exceptions import LLMExecutionError
from backend.app.models.agent_rag import DOCUMENT_CHUNKS_COLLECTION
from backend.app.models.paper import DISCOVERED_PAPERS_COLLECTION, UPLOADED_FILES_COLLECTION
from backend.app.rag.rag_service import get_rag_service

router = APIRouter(prefix="/api", tags=["Local RAG & Vector Store"])


class RAGIngestRequest(BaseModel):
    paper_ids: Optional[List[str]] = None
    force_reindex: bool = True


class RAGQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1500)
    top_k: int = Field(default=6, ge=1, le=20)
    paper_ids: Optional[List[str]] = None
    min_score: float = Field(default=0.10, ge=-1.0, le=1.0)


@router.get("/rag/health")
async def rag_health(current_user: Dict[str, Any] = Depends(get_current_user)):
    rag = get_rag_service()
    emb_health = await rag.embeddings.health_check()
    settings = get_settings()
    return {
        "status": emb_health.get("status", "offline"),
        "vector_store": settings.VECTOR_STORE,
        "vector_store_dir": str(settings.vector_store_path),
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "embedding_model": settings.EMBEDDING_MODEL,
        "chunk_size_words": settings.RAG_CHUNK_SIZE_WORDS,
        "chunk_overlap_words": settings.RAG_CHUNK_OVERLAP_WORDS,
        "top_k_default": settings.RAG_TOP_K,
        "details": emb_health,
    }


@router.post("/projects/{project_id}/rag/ingest")
async def ingest_project_rag(
    project_id: str,
    payload: RAGIngestRequest = RAGIngestRequest(),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])

    papers_rows = list(db[DISCOVERED_PAPERS_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))
    files_rows = list(db[UPLOADED_FILES_COLLECTION].find({"project_id": pid_proj}, {"_id": 0}))

    papers_dicts: List[Dict[str, Any]] = []
    allowed_ids = set(payload.paper_ids) if payload.paper_ids else None
    for row in papers_rows:
        if allowed_ids and row["paper_id"] not in allowed_ids:
            continue
        if not allowed_ids and not row.get("is_selected") and len(papers_rows) > 0:
            continue
        rec = dict(row.get("raw_record_json") or {})
        rec.update(
            {
                "paper_id": row["paper_id"],
                "title": row["title"],
                "authors": row.get("authors_json") or [],
                "year": row.get("year"),
                "doi": row.get("doi"),
                "abstract": row.get("abstract"),
                "source": row.get("source"),
                "verified_source_url": row.get("verified_source_url"),
                "pdf_url": row.get("pdf_url"),
                "full_text_status": row.get("full_text_status"),
            }
        )
        papers_dicts.append(rec)

    if not papers_dicts and project.get("output1_json"):
        for rec in (project["output1_json"].get("papers") or []):
            if allowed_ids and rec.get("paper_id") not in allowed_ids:
                continue
            papers_dicts.append(rec)

    if not papers_dicts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No selected papers found to index into local RAG for this project.",
        )

    files_map: Dict[str, Dict[str, Any]] = {}
    file_ids_map: Dict[str, str] = {}
    for f in files_rows:
        file_ids_map[f["paper_id"]] = f["id"]
        files_map[f["paper_id"]] = {
            "original_filename": f["original_filename"],
            "extractionStatus": f["extraction_status"],
            "isScanned": bool(f.get("is_scanned", False)),
            "pages": f.get("pages_json") or [],
            "fullText": f.get("extracted_text"),
        }

    rag = get_rag_service()
    try:
        summary = await rag.ingest_corpus(
            db=db,
            project_id=pid_proj,
            user_id=uid,
            papers=papers_dicts,
            uploaded_files_map=files_map,
            uploaded_file_ids=file_ids_map,
            force_reindex=payload.force_reindex,
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action=f"Indexed {summary['total_chunks_indexed']} RAG chunk(s) into local FAISS store",
        stage="rag",
    )
    return {"success": True, **summary}


@router.post("/projects/{project_id}/rag/query")
async def query_project_rag(
    project_id: str,
    payload: RAGQueryRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    rag = get_rag_service()
    try:
        hits = await rag.retrieve(
            db=db,
            project_id=pid_proj,
            query=payload.query,
            top_k=payload.top_k,
            paper_ids=payload.paper_ids,
            min_score=payload.min_score,
        )
    except LLMExecutionError as exc:
        raise_for_llm_error(exc)

    return {
        "success": True,
        "project_id": pid_proj,
        "query": payload.query,
        "count": len(hits),
        "chunks": hits,
        "store_stats": rag.store.get_stats(pid_proj),
    }


@router.get("/projects/{project_id}/rag/chunks")
def list_project_rag_chunks(
    project_id: str,
    paper_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    filt: Dict[str, Any] = {"project_id": pid_proj}
    if paper_id:
        filt["paper_id"] = str(paper_id)
    rows = list(
        db[DOCUMENT_CHUNKS_COLLECTION]
        .find(filt, {"_id": 0})
        .sort([("paper_id", ASCENDING), ("chunk_index", ASCENDING)])
        .limit(int(limit))
    )
    rag = get_rag_service()
    return {
        "success": True,
        "project_id": pid_proj,
        "store_stats": rag.store.get_stats(pid_proj),
        "chunks": [
            {
                "id": r["id"],
                "chunk_id": r["chunk_id"],
                "paper_id": r["paper_id"],
                "title": r["title"],
                "authors": r.get("authors_json") or [],
                "year": r.get("year"),
                "doi": r.get("doi"),
                "source": r.get("source"),
                "page": r.get("page"),
                "section": r.get("section"),
                "chunk_index": r.get("chunk_index"),
                "content_scope": r.get("content_scope"),
                "original_document_ref": r.get("original_document_ref"),
                "word_count": r.get("word_count"),
                "embedding_model": r.get("embedding_model"),
                "text": r.get("chunk_text"),
                "created_at": to_iso(r.get("created_at")),
            }
            for r in rows
        ],
    }
