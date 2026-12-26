"""Local Academic RAG Pipeline: Ingestion, FAISS Vector Indexing, and Provenance Retrieval."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pymongo.database import Database

from backend.app.core.config import get_settings
from backend.app.core.logging import logger
from backend.app.embeddings.embedding_service import LocalEmbeddingService, get_embedding_service
from backend.app.models.agent_rag import DOCUMENT_CHUNKS_COLLECTION, new_document_chunk_doc
from backend.app.rag.chunker import chunk_paper_content
from backend.app.services.academic_search_service import is_genuine_abstract
from backend.app.vectorstore.faiss_store import LocalFaissVectorStore, get_vector_store


class RAGService:
    """Orchestrates chunking, local Ollama embedding generation, and FAISS vector search."""

    def __init__(
        self,
        embedding_service: Optional[LocalEmbeddingService] = None,
        vector_store: Optional[LocalFaissVectorStore] = None,
    ) -> None:
        self.embeddings = embedding_service or get_embedding_service()
        self.store = vector_store or get_vector_store()

    @staticmethod
    def classify_paper_ingest_scope(
        paper: Dict[str, Any],
        uploaded_file: Optional[Dict[str, Any]] = None,
    ) -> tuple[str, List[Dict[str, Any]], Optional[str], Optional[str]]:
        """Enforce strict IEEE/paywall policy and resolve what content is legally indexable."""
        if uploaded_file and uploaded_file.get("extractionStatus") == "full_text" and (
            uploaded_file.get("pages") or uploaded_file.get("fullText")
        ):
            pages = uploaded_file.get("pages") or [{"pageNumber": 1, "text": uploaded_file.get("fullText", "")}]
            ref = uploaded_file.get("original_filename") or paper.get("verified_source_url") or paper.get("paper_id")
            return "full_text", pages, None, ref

        source_name = str(paper.get("source") or paper.get("source_database") or "").lower()
        is_ieee_restricted = "ieee" in source_name and paper.get("full_text_status") != "available"
        if is_ieee_restricted:
            if is_genuine_abstract(paper.get("abstract")):
                return (
                    "abstract_only",
                    [],
                    paper.get("abstract"),
                    paper.get("verified_source_url") or paper.get("url"),
                )
            return "metadata_only", [], None, paper.get("verified_source_url") or paper.get("url")

        # Open-access pre-fetched pages passed inside paper dict (from OA PyMuPDF download)
        if paper.get("oa_pages"):
            return (
                "full_text",
                paper["oa_pages"],
                None,
                paper.get("pdf_url") or paper.get("verified_source_url"),
            )

        if is_genuine_abstract(paper.get("abstract")):
            return (
                "abstract_only",
                [],
                paper.get("abstract"),
                paper.get("verified_source_url") or paper.get("url"),
            )

        return "metadata_only", [], None, paper.get("verified_source_url") or paper.get("url")

    async def ingest_paper(
        self,
        db: Database,
        project_id: str,
        user_id: str,
        paper: Dict[str, Any],
        uploaded_file: Optional[Dict[str, Any]] = None,
        uploaded_file_id: Optional[str] = None,
        force_reindex: bool = True,
    ) -> Dict[str, Any]:
        pid_proj = str(project_id)
        uid = str(user_id)
        paper_id = str(paper.get("paper_id") or "paper")
        scope, pages, abstract_text, doc_ref = self.classify_paper_ingest_scope(paper, uploaded_file)

        if scope == "metadata_only":
            return {
                "paper_id": paper_id,
                "status": "skipped_metadata_only",
                "content_scope": "metadata_only",
                "chunks_indexed": 0,
                "message": (
                    "Only bibliographic metadata is available (no genuine abstract or user-uploaded/open-access PDF). "
                    "Paywalled content is never scraped."
                ),
            }

        if not force_reindex:
            existing_chunks = list(
                db[DOCUMENT_CHUNKS_COLLECTION].find(
                    {"project_id": pid_proj, "paper_id": paper_id},
                    {"_id": 0, "content_scope": 1},
                )
            )
            if existing_chunks and existing_chunks[0].get("content_scope") == scope:
                return {
                    "paper_id": paper_id,
                    "status": "already_indexed",
                    "content_scope": scope,
                    "chunks_indexed": len(existing_chunks),
                }

        chunks = chunk_paper_content(
            project_id=pid_proj,
            paper=paper,
            pages=pages if scope == "full_text" else None,
            abstract_text=abstract_text,
            content_scope=scope,
            original_document_ref=doc_ref,
        )
        if not chunks:
            return {
                "paper_id": paper_id,
                "status": "skipped_empty",
                "content_scope": scope,
                "chunks_indexed": 0,
            }

        texts = [c["text"] for c in chunks]
        vectors = await self.embeddings.embed_texts(texts)
        dim = int(vectors.shape[1]) if vectors.ndim == 2 and vectors.shape[0] > 0 else 0

        # Replace DB chunk metadata for this (project_id, paper_id)
        db[DOCUMENT_CHUNKS_COLLECTION].delete_many({"project_id": pid_proj, "paper_id": paper_id})

        chunk_docs = [
            new_document_chunk_doc(
                project_id=pid_proj,
                user_id=uid,
                paper_id=paper_id,
                uploaded_file_id=uploaded_file_id,
                chunk_id=c["chunk_id"],
                document_id=c["document_id"],
                title=c["title"],
                authors_json=c["authors"],
                year=c["year"] if isinstance(c["year"], int) else None,
                doi=c["doi"],
                source=c["source"],
                page=c["page"],
                section=c["section"],
                chunk_index=c["chunk_index"],
                content_scope=scope,
                original_document_ref=c["original_document_ref"],
                chunk_text=c["text"],
                word_count=c["word_count"],
                embedding_model=self.embeddings.model_name,
                embedding_dim=dim,
            )
            for c in chunks
        ]
        if chunk_docs:
            db[DOCUMENT_CHUNKS_COLLECTION].insert_many([dict(d) for d in chunk_docs])

        # Persist vectors to local FAISS store (kept separate from MongoDB)
        self.store.upsert_chunks(project_id=pid_proj, vectors=vectors, metadata_list=chunks)
        logger.info(
            "RAG indexed paper=%s project=%s scope=%s chunks=%s dim=%s",
            paper_id,
            pid_proj,
            scope,
            len(chunks),
            dim,
        )
        return {
            "paper_id": paper_id,
            "status": "indexed",
            "content_scope": scope,
            "chunks_indexed": len(chunks),
            "embedding_dim": dim,
            "embedding_model": self.embeddings.model_name,
        }

    async def ingest_corpus(
        self,
        db: Database,
        project_id: str,
        user_id: str,
        papers: List[Dict[str, Any]],
        uploaded_files_map: Optional[Dict[str, Dict[str, Any]]] = None,
        uploaded_file_ids: Optional[Dict[str, str]] = None,
        force_reindex: bool = False,
    ) -> Dict[str, Any]:
        files_map = uploaded_files_map or {}
        file_id_map = uploaded_file_ids or {}
        summaries: List[Dict[str, Any]] = []
        total_chunks = 0

        for paper in papers:
            pid = str(paper.get("paper_id") or "")
            res = await self.ingest_paper(
                db=db,
                project_id=project_id,
                user_id=user_id,
                paper=paper,
                uploaded_file=files_map.get(pid),
                uploaded_file_id=file_id_map.get(pid),
                force_reindex=force_reindex,
            )
            summaries.append(res)
            total_chunks += int(res.get("chunks_indexed") or 0)

        return {
            "project_id": project_id,
            "papers_processed": len(papers),
            "total_chunks_indexed": total_chunks,
            "results": summaries,
            "store_stats": self.store.get_stats(project_id),
        }

    async def retrieve(
        self,
        db: Optional[Database],
        project_id: str,
        query: str,
        top_k: Optional[int] = None,
        paper_ids: Optional[List[str]] = None,
        min_score: float = 0.12,
    ) -> List[Dict[str, Any]]:
        settings = get_settings()
        k = top_k or settings.RAG_TOP_K
        if not query or not query.strip():
            return []

        stats = self.store.get_stats(project_id)
        if stats.get("total_vectors", 0) == 0:
            return []

        query_vec = await self.embeddings.embed_query(query.strip())
        hits = self.store.search(
            project_id=project_id,
            query_vector=query_vec,
            top_k=k,
            paper_ids=paper_ids,
            min_score=min_score,
        )

        # Enrich with exact citation strings for agents & UI
        enriched: List[Dict[str, Any]] = []
        for h in hits:
            page_label = f"Page {h['page']}" if h.get("page") else "Unpaginated"
            citation_ref = f"[{h.get('paper_id')} | {page_label} | {h.get('section', 'Body')}]"
            enriched.append({**h, "citation_ref": citation_ref})
        return enriched


_default_rag_service: Optional[RAGService] = None


def get_rag_service() -> RAGService:
    global _default_rag_service
    if _default_rag_service is None:
        _default_rag_service = RAGService()
    return _default_rag_service
