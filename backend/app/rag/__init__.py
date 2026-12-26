"""Local Academic RAG Chunker and Vector Retrieval Pipeline."""

from backend.app.rag.chunker import chunk_paper_content
from backend.app.rag.rag_service import RAGService, get_rag_service

__all__ = ["chunk_paper_content", "RAGService", "get_rag_service"]
