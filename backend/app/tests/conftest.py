"""Pytest configuration and isolated MongoDB (mongomock) test fixtures for ResearchScholar AI FastAPI backend."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

import fitz
import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.core.database import ensure_schema_and_indexes, get_mongo_manager
from backend.app.core.security import auth_rate_limiter
from backend.app.embeddings import embedding_service
from backend.app.llm import ollama_client
from backend.app.main import app
from backend.app.rag import rag_service
from backend.app.vectorstore import faiss_store


def _reset_local_ai_singletons() -> None:
    ollama_client._default_ollama_client = None
    faiss_store._default_vector_store = None
    embedding_service._default_embedding_service = None
    rag_service._default_rag_service = None


@pytest.fixture(scope="function")
def isolated_env(tmp_path: Path, monkeypatch) -> Generator[Path, None, None]:
    upload_dir = tmp_path / "uploads"
    vector_dir = tmp_path / "vectorstore"
    upload_dir.mkdir(parents=True, exist_ok=True)
    vector_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", "mongomock://localhost/researchscholar_test")
    monkeypatch.setenv("MONGODB_URI", "mongomock://localhost/researchscholar_test")
    monkeypatch.setenv("MONGODB_DB_NAME", "researchscholar_test")
    monkeypatch.setenv("UPLOAD_DIRECTORY", str(upload_dir))
    monkeypatch.setenv("VECTOR_STORE_DIR", str(vector_dir))
    monkeypatch.setenv("JWT_SECRET_KEY", "pytest-secure-secret-key-at-least-32-chars")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11499")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("OLLAMA_MAX_RETRIES", "0")
    monkeypatch.setenv("OLLAMA_TIMEOUT_SECONDS", "3")
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX_ATTEMPTS", "25")
    get_settings.cache_clear()
    _reset_local_ai_singletons()
    auth_rate_limiter.reset()

    mock_client = mongomock.MongoClient(tz_aware=True)
    test_db = mock_client["researchscholar_test"]
    ensure_schema_and_indexes(test_db)

    mongo_mgr = get_mongo_manager()
    mongo_mgr.reset()
    mongo_mgr.set_override_database(test_db)

    yield tmp_path

    app.dependency_overrides.clear()
    mongo_mgr.reset()
    mock_client.close()
    get_settings.cache_clear()
    _reset_local_ai_singletons()
    auth_rate_limiter.reset()


@pytest.fixture(scope="function")
def client(isolated_env: Path) -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


def make_real_pdf_bytes(pages_text: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((50, 72), text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def register_user(
    client: TestClient,
    email: str = "researcher@university.edu",
    password: str = "ScholarPass2026!",
    full_name: str = "Dr. Elena Vance",
) -> dict:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "terms_accepted": True,
            "institution": "MIT Academic Lab",
            "research_field": "Artificial Intelligence",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
