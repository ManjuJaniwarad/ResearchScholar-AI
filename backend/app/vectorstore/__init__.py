"""Local FAISS Vector Store for Academic RAG."""

from backend.app.vectorstore.faiss_store import LocalFaissVectorStore, get_vector_store

__all__ = ["LocalFaissVectorStore", "get_vector_store"]
