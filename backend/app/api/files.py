"""Secure PDF Upload, Extraction, Download, and Deletion routes."""

from __future__ import annotations

import base64
import hashlib
import re
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pymongo import ASCENDING
from pymongo.database import Database

from backend.app.api.helpers import get_owned_project, log_activity
from backend.app.core.config import get_settings
from backend.app.core.database import get_db, to_iso
from backend.app.core.logging import logger
from backend.app.core.security import get_current_user
from backend.app.models.agent_rag import DOCUMENT_CHUNKS_COLLECTION
from backend.app.models.paper import (
    DISCOVERED_PAPERS_COLLECTION,
    PAPER_ANALYSES_COLLECTION,
    UPLOADED_FILES_COLLECTION,
    new_uploaded_file_doc,
)
from backend.app.rag.rag_service import get_rag_service
from backend.app.schemas.analysis import PdfBase64ParseRequest
from backend.app.services.pdf_service import extract_pdf_from_bytes, validate_pdf_bytes
from backend.app.services.storage_service import get_storage_backend, sanitize_filename

router = APIRouter(prefix="/api", tags=["Files & PDF Parsing"])


@router.post("/files/upload", status_code=status.HTTP_201_CREATED)
async def upload_pdf_file(
    project_id: str = Form(...),
    paper_id: str = Form(...),
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    pid_proj = str(project["id"])
    uid = str(current_user["id"])
    paper_id_str = str(paper_id)

    filename = sanitize_filename(file.filename or "paper.pdf")
    raw_bytes = await file.read()

    ok, err = validate_pdf_bytes(raw_bytes, filename, max_size=get_settings().MAX_UPLOAD_SIZE)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)

    parsed = extract_pdf_from_bytes(raw_bytes, filename)
    if not parsed.get("success"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=parsed.get("error") or "Failed to extract text from PDF.",
        )

    storage = get_storage_backend()
    storage_key = storage.save_bytes(uid, pid_proj, filename, raw_bytes)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    # Replace any previous uploaded PDF for the same (project_id, paper_id)
    prev = list(
        db[UPLOADED_FILES_COLLECTION].find(
            {"project_id": pid_proj, "paper_id": paper_id_str},
            {"_id": 0, "id": 1, "sha256": 1, "storage_key": 1},
        )
    )
    prev_same_sha = any(old_f.get("sha256") == sha256_hex for old_f in prev)
    old_ids = [old_f["id"] for old_f in prev]
    for old_f in prev:
        try:
            storage.delete(old_f["storage_key"])
        except Exception:
            pass
    if old_ids:
        db[UPLOADED_FILES_COLLECTION].delete_many({"id": {"$in": old_ids}})
        db[PAPER_ANALYSES_COLLECTION].update_many(
            {"uploaded_file_id": {"$in": old_ids}},
            {"$set": {"uploaded_file_id": None}},
        )

    record = new_uploaded_file_doc(
        user_id=uid,
        project_id=pid_proj,
        paper_id=paper_id_str,
        original_filename=filename,
        storage_backend=storage.backend_name,
        storage_key=storage_key,
        content_type="application/pdf",
        file_size=len(raw_bytes),
        sha256=sha256_hex,
        extraction_status=parsed["extractionStatus"],
        is_scanned=bool(parsed.get("isScanned")),
        warning=parsed.get("warning"),
        page_count=int(parsed.get("pageCount") or 0),
        section_count=len(parsed.get("sections") or []),
        sections_json=parsed.get("sections") or [],
        pages_json=parsed.get("pages") or [],
        extracted_text=parsed.get("fullText") or "",
    )
    db[UPLOADED_FILES_COLLECTION].insert_one(dict(record))
    log_activity(
        db,
        user_id=uid,
        project_id=pid_proj,
        action=f"Uploaded PDF \"{filename}\" for {paper_id_str}",
        stage="analysis",
        status_str="warning" if parsed.get("isScanned") else "success",
        details=parsed.get("warning") or f"{record['page_count']} page(s) extracted",
    )

    # Automatic, idempotent RAG indexing (never loses uploaded file if embeddings fail)
    rag = get_rag_service()
    rag_indexing: Dict[str, Any]
    if record["is_scanned"] or record["extraction_status"] != "full_text":
        try:
            db[DOCUMENT_CHUNKS_COLLECTION].delete_many({"project_id": pid_proj, "paper_id": paper_id_str})
            rag.store.remove_paper(pid_proj, paper_id_str)
        except Exception:
            pass
        rag_indexing = {
            "indexed": False,
            "status": "skipped_scanned",
            "chunks_indexed": 0,
            "content_scope": record["extraction_status"],
            "message": record.get("warning") or "Scanned PDF without embedded text layer; OCR required before indexing.",
        }
    else:
        existing_chunks = list(
            db[DOCUMENT_CHUNKS_COLLECTION].find(
                {"project_id": pid_proj, "paper_id": paper_id_str},
                {"_id": 0, "id": 1, "content_scope": 1, "embedding_model": 1, "embedding_dim": 1},
            )
        )
        store_stats = rag.store.get_stats(pid_proj)
        already_in_faiss = paper_id_str in (store_stats.get("indexed_paper_ids") or [])
        if prev_same_sha and existing_chunks and already_in_faiss:
            db[DOCUMENT_CHUNKS_COLLECTION].update_many(
                {"project_id": pid_proj, "paper_id": paper_id_str},
                {"$set": {"uploaded_file_id": record["id"]}},
            )
            rag_indexing = {
                "indexed": True,
                "status": "already_indexed",
                "chunks_indexed": len(existing_chunks),
                "content_scope": existing_chunks[0].get("content_scope"),
                "embedding_model": existing_chunks[0].get("embedding_model"),
                "embedding_dim": existing_chunks[0].get("embedding_dim"),
            }
        else:
            paper_row = db[DISCOVERED_PAPERS_COLLECTION].find_one(
                {"project_id": pid_proj, "paper_id": paper_id_str},
                {"_id": 0},
            )
            if paper_row:
                paper_meta = dict(paper_row.get("raw_record_json") or {})
                paper_meta.update(
                    {
                        "paper_id": paper_row["paper_id"],
                        "title": paper_row["title"],
                        "authors": paper_row.get("authors_json") or [],
                        "year": paper_row.get("year"),
                        "doi": paper_row.get("doi"),
                        "source": paper_row.get("source"),
                        "verified_source_url": paper_row.get("verified_source_url") or f"local://files/{record['id']}",
                    }
                )
            else:
                first_line = ""
                for ln in (record.get("extracted_text") or "").splitlines():
                    clean_ln = " ".join(ln.split()).strip()
                    if len(clean_ln) >= 8 and not clean_ln.lower().startswith(("abstract", "introduction")):
                        first_line = clean_ln[:180]
                        break
                derived_title = first_line or re.sub(
                    r"\.pdf$", "", filename or paper_id_str, flags=re.IGNORECASE
                ).replace("_", " ").strip()
                paper_meta = {
                    "paper_id": paper_id_str,
                    "title": derived_title,
                    "authors": [],
                    "year": None,
                    "doi": None,
                    "source": "Uploaded PDF (Local)",
                    "verified_source_url": f"local://files/{record['id']}",
                }

            try:
                rag_res = await rag.ingest_paper(
                    db=db,
                    project_id=pid_proj,
                    user_id=uid,
                    paper=paper_meta,
                    uploaded_file={
                        "original_filename": record["original_filename"],
                        "extractionStatus": record["extraction_status"],
                        "isScanned": record["is_scanned"],
                        "pages": record["pages_json"],
                        "fullText": record["extracted_text"],
                    },
                    uploaded_file_id=record["id"],
                    force_reindex=True,
                )
                rag_indexing = {
                    "indexed": rag_res.get("status") in ("indexed", "already_indexed"),
                    "status": rag_res.get("status", "indexed"),
                    "chunks_indexed": int(rag_res.get("chunks_indexed") or 0),
                    "content_scope": rag_res.get("content_scope"),
                    "embedding_model": rag_res.get("embedding_model"),
                    "embedding_dim": rag_res.get("embedding_dim"),
                }
            except Exception as exc:
                logger.warning("Auto-indexing failed for uploaded PDF %s (file preserved): %s", paper_id_str, exc)
                rag_indexing = {
                    "indexed": False,
                    "status": "failed",
                    "chunks_indexed": 0,
                    "content_scope": record["extraction_status"],
                    "error": str(exc),
                }

    return {
        "success": True,
        "file": {
            "id": record["id"],
            "paper_id": record["paper_id"],
            "project_id": record["project_id"],
            "original_filename": record["original_filename"],
            "file_size": record["file_size"],
            "sha256": record["sha256"],
            "extractionStatus": record["extraction_status"],
            "isScanned": record["is_scanned"],
            "ocrApplied": bool(parsed.get("ocrApplied", False)),
            "warning": record.get("warning"),
            "pageCount": record["page_count"],
            "sectionCount": record["section_count"],
            "sections": record["sections_json"],
            "pages": record["pages_json"],
            "fullText": record.get("extracted_text"),
        },
        "ragIndexing": rag_indexing,
    }


@router.get("/projects/{project_id}/files")
def list_project_files(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    project = get_owned_project(db, project_id, current_user)
    files = list(
        db[UPLOADED_FILES_COLLECTION]
        .find({"project_id": str(project["id"])}, {"_id": 0})
        .sort("created_at", ASCENDING)
    )
    return {
        "success": True,
        "files": [
            {
                "id": f["id"],
                "paper_id": f["paper_id"],
                "original_filename": f["original_filename"],
                "file_size": f["file_size"],
                "extractionStatus": f["extraction_status"],
                "isScanned": bool(f.get("is_scanned", False)),
                "warning": f.get("warning"),
                "pageCount": f.get("page_count", 0),
                "sectionCount": f.get("section_count", 0),
                "sections": f.get("sections_json") or [],
                "created_at": to_iso(f.get("created_at")),
            }
            for f in files
        ],
    }


@router.get("/files/{file_id}/download")
def download_uploaded_file(
    file_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    fid = str(file_id)
    uid = str(current_user["id"])
    record = db[UPLOADED_FILES_COLLECTION].find_one({"id": fid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file not found.")
    if record.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this file.")

    storage = get_storage_backend()
    try:
        raw_bytes = storage.read_bytes(record["storage_key"])
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF binary missing.")

    safe_download_name = sanitize_filename(record["original_filename"])
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_download_name}"'},
    )


@router.get("/files/{file_id}/view")
def view_uploaded_file_inline(
    file_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    fid = str(file_id)
    uid = str(current_user["id"])
    record = db[UPLOADED_FILES_COLLECTION].find_one({"id": fid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file not found.")
    if record.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this file.")

    storage = get_storage_backend()
    try:
        raw_bytes = storage.read_bytes(record["storage_key"])
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF binary missing.")

    safe_name = sanitize_filename(record["original_filename"])
    return Response(
        content=raw_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/files/{file_id}/pages")
def get_uploaded_file_pages(
    file_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    fid = str(file_id)
    uid = str(current_user["id"])
    record = db[UPLOADED_FILES_COLLECTION].find_one({"id": fid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file not found.")
    if record.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this file.")

    return {
        "success": True,
        "file": {
            "id": record["id"],
            "paper_id": record["paper_id"],
            "project_id": record["project_id"],
            "original_filename": record["original_filename"],
            "extractionStatus": record["extraction_status"],
            "isScanned": bool(record.get("is_scanned", False)),
            "warning": record.get("warning"),
            "pageCount": record.get("page_count", 0),
            "sections": record.get("sections_json") or [],
            "pages": record.get("pages_json") or [],
        },
    }


@router.delete("/files/{file_id}")
def delete_uploaded_file(
    file_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    fid = str(file_id)
    uid = str(current_user["id"])
    record = db[UPLOADED_FILES_COLLECTION].find_one({"id": fid}, {"_id": 0})
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file not found.")
    if record.get("user_id") != uid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this file.")

    storage = get_storage_backend()
    try:
        storage.delete(record["storage_key"])
    except Exception:
        pass
    db[PAPER_ANALYSES_COLLECTION].update_many(
        {"uploaded_file_id": fid},
        {"$set": {"uploaded_file_id": None}},
    )
    db[DOCUMENT_CHUNKS_COLLECTION].delete_many(
        {"project_id": record["project_id"], "paper_id": record["paper_id"]}
    )
    try:
        get_rag_service().store.remove_paper(record["project_id"], record["paper_id"])
    except Exception:
        pass
    db[UPLOADED_FILES_COLLECTION].delete_one({"id": fid})
    return {"success": True, "deleted_file_id": fid}


@router.post("/pdf/parse")
def parse_pdf_base64_compat(
    payload: PdfBase64ParseRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    b64 = payload.base64Data
    if "," in b64:
        b64 = b64.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(b64, validate=True)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid base64 PDF payload.")

    parsed = extract_pdf_from_bytes(raw_bytes, sanitize_filename(payload.filename))
    if not parsed.get("success"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=parsed.get("error"))
    return parsed
