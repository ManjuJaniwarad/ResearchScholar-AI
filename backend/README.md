# ResearchScholar AI – Python Backend (`backend/app/` & `backend/`)

The `backend/` directory contains two complementary components:

1. **`backend/app/` — FastAPI SaaS & Local Multi-Agent RAG Backend (Active)**
- **API Server (`backend/app/main.py`)**: Auth (`/api/auth/*`), Profile (`/api/users/me`), Dashboard & Projects CRUD (`/api/dashboard`, `/api/projects/*`), Discovery & Paper Selection (`/api/projects/{id}/discover`), Multipart PDF Upload, Inline View & Page Text (`/api/files/*`), Local FAISS RAG Ingestion & Retrieval (`/api/projects/{id}/rag/*`), Ollama Paper Analysis (`/api/projects/{id}/analyze`), Ollama Gap Analysis (`/api/projects/{id}/gap-analysis`), Agent 4 & Agent 6 Verification/Validation (`/api/projects/{id}/verify-evidence`, `/api/projects/{id}/validate-report`, `/api/projects/{id}/validation`), Unified 6-Agent Pipeline (`/api/projects/{id}/pipeline/*`), 13-Section Reports & PDF/DOCX/MD/JSON/BibTeX Exports (`/api/reports/*`), History (`/api/history`), and Orchestrator Bridge (`/api/orchestrator/*`).
   - **6 Local Ollama + FAISS Agents (`backend/app/agents/`)**:
     - `discovery_agent.py` — Ollama query expansion + local-first / optional federated scholarly search + deduplication (`Output 1 v1.0.0`)
     - `paper_analysis_agent.py` — Page-aware PyMuPDF + Ollama RAG extraction (`Output 2 v2.0.0`)
     - `gap_analysis_agent.py` — Cross-paper comparative synthesis & evidence-graded gaps (`Output 3 v3.0.0`)
     - `evidence_verification_agent.py` — Deterministic substring/page verification + Ollama claim audit (`auto_approved=False`)
     - `report_generation_agent.py` — Formal 13-section document model, Markdown, ReportLab PDF, python-docx DOCX, and BibTeX builder
     - `report_validation_agent.py` — Schema completeness, RQ–RO–Gap traceability, and human sign-off readiness checks
   - **Database & Schema (`backend/app/models/`, `backend/app/core/database.py`)**: MongoDB via **PyMongo** (`MongoDatabaseManager` connection pooling, `$jsonSchema` validators, and unique/compound indexes across 16 collections). FAISS remains dedicated to local vector indexing under `.data/vectorstore/`.

2. **`backend/orchestrator.py`, `backend/agents/`, `backend/schemas.py` — Protected Companion LangGraph Engine**
   - Preserved intact alongside `src/orchestration/` and bridged into FastAPI by `backend/adapters/orchestrator_node_adapter.mjs`.

---

## Environment, Ollama, MongoDB & Discovery Configuration

The FastAPI backend loads `.env` from the repository root (see `.env.example`):

- **Ollama Models**: `OLLAMA_BASE_URL="http://127.0.0.1:11434"`, `OLLAMA_MODEL="qwen2.5:7b-instruct"`, `EMBEDDING_MODEL="nomic-embed-text"`. Run `ollama serve` and pull both models before triggering Agents 1–4, Agent 6, or FAISS indexing.
- **MongoDB & Vector Store**: `DATABASE_URL="mongodb://127.0.0.1:27017/researchscholar_ai"` (or `MONGODB_URI`), `MONGODB_DB_NAME="researchscholar_ai"`, `VECTOR_STORE="faiss"`, `VECTOR_STORE_DIR=".data/vectorstore"`, `UPLOAD_DIRECTORY=".data/uploads"`.
- **SQLite Migration Tool**: Upgrade legacy `.data/researchscholar.db` records non-destructively via `backend/scripts/migrate_sqlite_to_mongodb.py`:
  ```bash
  PYTHONPATH=. .venv/bin/python backend/scripts/migrate_sqlite_to_mongodb.py --sqlite-path .data/researchscholar.db
  ```
- **Backup & Restore Tool**: Export or restore all 16 MongoDB collections, PDF uploads, and FAISS indexes via `backend/scripts/backup_restore.py`:
  ```bash
  PYTHONPATH=. .venv/bin/python backend/scripts/backup_restore.py backup --output .data/backups/latest.zip
  PYTHONPATH=. .venv/bin/python backend/scripts/backup_restore.py restore --input .data/backups/latest.zip --drop-existing
  ```
- **Local-First vs. External Academic APIs**: `LOCAL_CORPUS_ONLY=true` and `ENABLE_EXTERNAL_ACADEMIC_APIS=false` keep discovery restricted to uploaded PDFs, FAISS chunks, project libraries, and imported bibliographic files. Set `LOCAL_CORPUS_ONLY=false` and `ENABLE_EXTERNAL_ACADEMIC_APIS=true` for OpenAlex/arXiv/Semantic Scholar/Crossref retrieval, and configure `ENABLE_IEEE_DISCOVERY=true`, `IEEE_API_KEY`, and `IEEE_INSTITUTIONAL_URL` for permitted IEEE metadata (full text is never scraped).

---

## Running Backend Tests

```bash
# FastAPI SaaS backend suite (cross-platform via npm)
npm run test:backend

# Immutable Python LangGraph orchestrator suite
PYTHONPATH=. .venv/bin/python -m unittest backend/tests/test_orchestrator.py
```

On Windows PowerShell, set `$env:PYTHONPATH="."` and invoke `.\.venv\Scripts\python -m unittest backend\tests\test_orchestrator.py` (or use `npm run test:backend` directly).

## Running Standalone FastAPI Server

```bash
# Linux / macOS
PYTHONPATH=. .venv/bin/uvicorn backend.app.main:app --host 0.0.0.0 --port 8001 --reload

# Windows (PowerShell)
$env:PYTHONPATH="."; .\.venv\Scripts\uvicorn backend.app.main:app --host 0.0.0.0 --port 8001 --reload
```
OpenAPI documentation is served at `/docs` and `/openapi.json`.
