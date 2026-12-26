"""Local Embedding Service backed by Ollama /api/embed with L2 normalization."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from backend.app.core.config import get_settings
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client


class LocalEmbeddingService:
    """Generates normalized float32 dense vectors via local Ollama embedding model."""

    def __init__(
        self,
        llm_client: Optional[OllamaLLMClient] = None,
        model: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self._provider = (settings.EMBEDDING_PROVIDER or "ollama").strip().lower()
        self._model = (model or settings.EMBEDDING_MODEL or "nomic-embed-text").strip()
        self._llm = llm_client or get_ollama_client()

    @property
    def provider_name(self) -> str:
        return self._provider

    @property
    def model_name(self) -> str:
        return self._model

    async def health_check(self) -> Dict[str, Any]:
        llm_health = await self._llm.health_check()
        return {
            "provider": self._provider,
            "model": self._model,
            "ollama_reachable": llm_health.get("ollama_reachable", False),
            "model_present": llm_health.get("embedding_model_present", False),
            "status": "ready" if llm_health.get("embedding_model_present") else llm_health.get("status", "offline"),
            "instructions": llm_health.get("instructions", []),
        }

    @staticmethod
    def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
        if matrix.size == 0:
            return matrix
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms = np.where(norms == 0.0, 1.0, norms)
        return (matrix / norms).astype(np.float32)

    async def embed_texts(self, texts: List[str], batch_size: int = 16) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)

        all_vectors: List[List[float]] = []
        for idx in range(0, len(texts), max(1, batch_size)):
            batch = [t if (t and t.strip()) else " " for t in texts[idx : idx + batch_size]]
            vecs = await self._llm.generate_embeddings(batch, model=self._model)
            all_vectors.extend(vecs)

        arr = np.asarray(all_vectors, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] != len(texts):
            raise RuntimeError(f"Unexpected embedding matrix shape: {arr.shape}")
        return self._normalize_rows(arr)

    async def embed_query(self, query: str) -> np.ndarray:
        mat = await self.embed_texts([query])
        if mat.shape[0] == 0:
            return np.zeros((0,), dtype=np.float32)
        return mat[0]


_default_embedding_service: Optional[LocalEmbeddingService] = None


def get_embedding_service() -> LocalEmbeddingService:
    global _default_embedding_service
    if _default_embedding_service is None:
        _default_embedding_service = LocalEmbeddingService()
    return _default_embedding_service
