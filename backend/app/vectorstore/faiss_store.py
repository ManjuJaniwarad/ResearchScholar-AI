"""Persistent Local FAISS Vector Store partitioned per research project.

Uses FAISS IndexFlatIP over L2-normalized dense embeddings (cosine similarity)
with companion JSON metadata for full scholarly provenance filtering.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import faiss
import numpy as np

from backend.app.core.config import get_settings


def _safe_project_key(project_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", (project_id or "default").strip())


class LocalFaissVectorStore:
    """Thread-safe local disk-backed FAISS store scoped per project_id."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        settings = get_settings()
        self._dir = Path(base_dir) if base_dir else settings.vector_store_path
        self._dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _index_path(self, project_id: str) -> Path:
        return self._dir / f"{_safe_project_key(project_id)}.faiss"

    def _meta_path(self, project_id: str) -> Path:
        return self._dir / f"{_safe_project_key(project_id)}.meta.json"

    def _load(self, project_id: str) -> tuple[Optional[faiss.IndexFlatIP], List[Dict[str, Any]]]:
        idx_path = self._index_path(project_id)
        meta_path = self._meta_path(project_id)
        if not idx_path.exists() or not meta_path.exists():
            return None, []
        try:
            index = faiss.read_index(str(idx_path))
            metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(metadata, list):
                metadata = []
            return index, metadata
        except Exception:
            return None, []

    def _save(self, project_id: str, index: faiss.IndexFlatIP, metadata: List[Dict[str, Any]]) -> None:
        idx_path = self._index_path(project_id)
        meta_path = self._meta_path(project_id)
        faiss.write_index(index, str(idx_path))
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    def upsert_chunks(
        self,
        project_id: str,
        vectors: np.ndarray,
        metadata_list: List[Dict[str, Any]],
    ) -> int:
        """Replace any prior vectors matching the incoming paper_ids or chunk_ids and append new ones."""
        if vectors.size == 0 or not metadata_list:
            return 0
        if vectors.ndim != 2 or vectors.shape[0] != len(metadata_list):
            raise ValueError("Vectors row count must match metadata_list length.")

        vectors_f32 = np.ascontiguousarray(vectors, dtype=np.float32)
        dim = vectors_f32.shape[1]
        incoming_papers = {m.get("paper_id") for m in metadata_list if m.get("paper_id")}
        incoming_chunks = {m.get("chunk_id") for m in metadata_list if m.get("chunk_id")}

        with self._lock:
            existing_index, existing_meta = self._load(project_id)
            kept_vectors: List[np.ndarray] = []
            kept_meta: List[Dict[str, Any]] = []

            if existing_index is not None and existing_index.ntotal == len(existing_meta) and existing_index.d == dim:
                for i, meta in enumerate(existing_meta):
                    if meta.get("paper_id") in incoming_papers or meta.get("chunk_id") in incoming_chunks:
                        continue
                    kept_vectors.append(existing_index.reconstruct(i))
                    kept_meta.append(meta)

            new_index = faiss.IndexFlatIP(dim)
            if kept_vectors:
                kept_mat = np.ascontiguousarray(np.vstack(kept_vectors), dtype=np.float32)
                new_index.add(kept_mat)
            new_index.add(vectors_f32)
            combined_meta = kept_meta + metadata_list
            self._save(project_id, new_index, combined_meta)
            return new_index.ntotal

    def remove_paper(self, project_id: str, paper_id: str) -> int:
        with self._lock:
            existing_index, existing_meta = self._load(project_id)
            if existing_index is None or not existing_meta:
                return 0
            dim = existing_index.d
            kept_vectors: List[np.ndarray] = []
            kept_meta: List[Dict[str, Any]] = []
            for i, meta in enumerate(existing_meta):
                if meta.get("paper_id") == paper_id:
                    continue
                kept_vectors.append(existing_index.reconstruct(i))
                kept_meta.append(meta)
            if not kept_meta:
                self.delete_project(project_id)
                return 0
            new_index = faiss.IndexFlatIP(dim)
            new_index.add(np.ascontiguousarray(np.vstack(kept_vectors), dtype=np.float32))
            self._save(project_id, new_index, kept_meta)
            return new_index.ntotal

    def delete_project(self, project_id: str) -> None:
        idx_path = self._index_path(project_id)
        meta_path = self._meta_path(project_id)
        if idx_path.exists():
            idx_path.unlink()
        if meta_path.exists():
            meta_path.unlink()

    def search(
        self,
        project_id: str,
        query_vector: np.ndarray,
        top_k: int = 6,
        paper_ids: Optional[List[str]] = None,
        min_score: float = 0.15,
    ) -> List[Dict[str, Any]]:
        if query_vector.size == 0:
            return []
        with self._lock:
            index, metadata = self._load(project_id)
        if index is None or index.ntotal == 0 or not metadata:
            return []

        q = np.ascontiguousarray(query_vector.reshape(1, -1), dtype=np.float32)
        if q.shape[1] != index.d:
            return []

        allowed_papers = set(paper_ids) if paper_ids else None
        fetch_k = index.ntotal if allowed_papers else min(index.ntotal, max(top_k * 3, top_k))
        scores, indices = index.search(q, fetch_k)

        results: List[Dict[str, Any]] = []
        for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
            if idx < 0 or idx >= len(metadata):
                continue
            if float(score) < min_score:
                continue
            meta = dict(metadata[idx])
            if allowed_papers and meta.get("paper_id") not in allowed_papers:
                continue
            meta["score"] = round(float(score), 4)
            results.append(meta)
            if len(results) >= top_k:
                break
        return results

    def get_stats(self, project_id: str) -> Dict[str, Any]:
        with self._lock:
            index, metadata = self._load(project_id)
        papers = sorted({m.get("paper_id") for m in metadata if m.get("paper_id")})
        return {
            "project_id": project_id,
            "vector_store": "faiss",
            "total_vectors": int(index.ntotal) if index is not None else 0,
            "embedding_dim": int(index.d) if index is not None else 0,
            "indexed_paper_count": len(papers),
            "indexed_paper_ids": papers,
            "index_exists": self._index_path(project_id).exists(),
        }


_default_vector_store: Optional[LocalFaissVectorStore] = None


def get_vector_store() -> LocalFaissVectorStore:
    global _default_vector_store
    if _default_vector_store is None:
        _default_vector_store = LocalFaissVectorStore()
    return _default_vector_store
