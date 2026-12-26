"""Page-aware & Section-aware Chunking for Academic Papers with Full Provenance."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional

from backend.app.core.config import get_settings
from backend.app.services.pdf_service import SECTION_PATTERNS


def _detect_heading_in_line(line: str) -> Optional[str]:
    stripped = (line or "").strip()
    if not stripped or len(stripped) > 95:
        return None
    for label, pat in SECTION_PATTERNS:
        if pat.match(stripped):
            return label
    return None


def _build_chunk_id(project_id: str, paper_id: str, chunk_index: int, page: Optional[int]) -> str:
    seed = f"{project_id}:{paper_id}:{page or 0}:{chunk_index}"
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:10]
    return f"{paper_id}-c{chunk_index:03d}-{digest}"


def chunk_paper_content(
    project_id: str,
    paper: Dict[str, Any],
    pages: Optional[List[Dict[str, Any]]] = None,
    abstract_text: Optional[str] = None,
    content_scope: str = "abstract_only",
    original_document_ref: Optional[str] = None,
    chunk_size_words: Optional[int] = None,
    overlap_words: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Split a paper into overlapping word chunks while preserving exact page & section provenance."""
    settings = get_settings()
    max_words = max(80, chunk_size_words or settings.RAG_CHUNK_SIZE_WORDS)
    overlap = max(0, min(max_words // 2, overlap_words if overlap_words is not None else settings.RAG_CHUNK_OVERLAP_WORDS))

    paper_id = str(paper.get("paper_id") or "paper")
    title = str(paper.get("title") or "Untitled Research Paper")
    authors = paper.get("authors") or paper.get("authors_json") or []
    year = paper.get("year")
    doi = paper.get("doi")
    source_val = paper.get("source") or paper.get("source_database")
    source = str(source_val).strip() if source_val else None
    doc_ref = original_document_ref or paper.get("verified_source_url") or paper.get("url") or doi or paper_id

    segments: List[tuple[Optional[int], str, str]] = []
    if pages:
        active_section = "Body"
        for p in pages:
            page_num = p.get("pageNumber")
            raw_text = (p.get("text") or "").strip()
            if not raw_text:
                continue
            current_lines: List[str] = []
            page_section = active_section
            for line in raw_text.splitlines():
                detected = _detect_heading_in_line(line)
                if detected:
                    if current_lines:
                        segments.append((page_num, page_section, "\n".join(current_lines).strip()))
                        current_lines = []
                    active_section = detected
                    page_section = detected
                current_lines.append(line)
            if current_lines:
                segments.append((page_num, page_section, "\n".join(current_lines).strip()))
    elif abstract_text and abstract_text.strip():
        segments.append((None, "Abstract", abstract_text.strip()))

    chunks: List[Dict[str, Any]] = []
    chunk_index = 0

    for page_num, section_name, seg_text in segments:
        words = re.findall(r"\S+", seg_text)
        if not words:
            continue
        start = 0
        step = max(1, max_words - overlap)
        while start < len(words):
            window = words[start : start + max_words]
            text = " ".join(window).strip()
            if len(text) >= 20:
                chunk_index += 1
                chunks.append(
                    {
                        "chunk_id": _build_chunk_id(project_id, paper_id, chunk_index, page_num),
                        "document_id": paper_id,
                        "paper_id": paper_id,
                        "project_id": project_id,
                        "title": title,
                        "authors": authors,
                        "year": year,
                        "doi": doi,
                        "source": source,
                        "page": page_num,
                        "section": section_name,
                        "chunk_index": chunk_index,
                        "content_scope": content_scope,
                        "original_document_ref": doc_ref,
                        "text": text,
                        "word_count": len(window),
                    }
                )
            if start + max_words >= len(words):
                break
            start += step

    return chunks
