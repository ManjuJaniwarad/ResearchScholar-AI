# ResearchScholar AI — 6-Agent Local Academic Research & RAG Platform

**ResearchScholar AI** is a full-stack academic research workspace built with **React 19 + Vite (port 3000)**, **Python FastAPI + MongoDB (PyMongo)**, **PyMuPDF**, **FAISS Vector RAG**, and **local Ollama LLM & embeddings** (`qwen2.5:7b-instruct` + `nomic-embed-text`). It preserves the **Output 1 (`v1.0.0`) → Output 2 (`v2.0.0`) → Output 3 (`v3.0.0`)** schema contracts, human-in-the-loop evidence validation, and **13-section formal report generation & exports** (PDF, DOCX, Markdown, JSON, BibTeX).

---

## Architecture Overview

- **Frontend (`src/`)**: React 19 + Tailwind CSS v4 application (`http://localhost:3000`) with public overview (`/`), JWT authentication (`/login`, `/register`, `/forgot-password`, `/reset-password`), persistent sidebar `AppShell`, Dashboard, Project CRUD & Creation Wizard, Paper Discovery, Paper Analysis & PDF Upload Center, Research Gap Analysis, Evidence Verification & Vector RAG Explorer, Human Validation Workspace, Generated Reports Archive, 13-Section Report Viewer, Research History, and Profile Settings.
- **Primary Backend (`backend/app/`)**: FastAPI ASGI server (`http://127.0.0.1:8001` in dev, serving `/api/*`, `/docs`, and built `dist/` in production) backed by **MongoDB** (PyMongo connection pooling, `$jsonSchema` collection validators, unique & compound indexes across 16 collections), JWT access + rotating refresh tokens, strict user ownership isolation, `%PDF-` + PyMuPDF page-level parsing, ReportLab PDF export, python-docx DOCX export, and BibTeX generation.
- **6 Specialized Local Agents (`backend/app/agents/`)**:
  1. `AcademicDiscoveryAgent` — Local Ollama query expansion + local PDF/bibliographic corpus search (and optional external scholarly registries when explicitly enabled), deduplication, and relevance scoring (`Output 1 v1.0.0`).
  2. `ResearchPaperAnalysisAgent` — Page-aware PyMuPDF + Ollama RAG extraction grounded strictly in verified excerpts (`Output 2 v2.0.0`).
  3. `ResearchGapAnalysisAgent` — Cross-paper comparative synthesis, empirical tension detection, and evidence-graded research gaps (`Output 3 v3.0.0`).
  4. `EvidenceVerificationAgent` — Deterministic substring/page check + Ollama overstatement audit (`auto_approved: false` strictly enforced; never auto-approves human sign-off).
  5. `AcademicReportGenerationAgent` — Formal 13-section document model and PDF, DOCX, Markdown, JSON, and BibTeX exports.
  6. `ReportValidationAgent` — 13-section completeness, RQ–RO–Gap linkage, and human sign-off readiness validation.
- **Protected Deterministic Orchestrator (`src/orchestration/`, `backend/orchestrator.py`)**: Preserved intact and bridged into FastAPI via `backend/adapters/orchestrator_node_adapter.mjs` and `/api/orchestrator/*`.

---

## Local Prerequisites

- **Node.js** 18+ (20+ recommended) and `npm`
- **Python** 3.10+
- **MongoDB Community Server** installed locally (`https://www.mongodb.com/try/download/community`) listening on `127.0.0.1:27017` (or a MongoDB Atlas `mongodb+srv://...` URI)
  - On Windows: start the MongoDB service with `net start MongoDB` (elevated PowerShell) or Services (`MongoDB Server`)
  - On Linux / macOS: start `mongod` / `brew services start mongodb-community`
- **Ollama** installed locally (`https://ollama.com`) for running Agents 1–4, Agent 6, and FAISS embeddings:
  ```bash
  ollama serve
  ollama pull qwen2.5:7b-instruct
  ollama pull nomic-embed-text
  ```

---

## Quick Start (Linux, macOS, and Windows)

### 1. Configure Environment Variables
Copy `.env.example` to `.env`:

```bash
cp .env.example .env        # Linux/macOS
```
```powershell
Copy-Item .env.example .env # Windows PowerShell
```

Key `.env` variables:
- **Runtime & Ports**: `PORT=3000`, `FASTAPI_PORT=8001`, `ORCHESTRATOR_ADAPTER_PORT=8011`, `CORS_ORIGINS="http://localhost:3000,http://127.0.0.1:3000"`
- **Local LLM & Embeddings (Ollama)**: `LLM_PROVIDER="ollama"`, `OLLAMA_BASE_URL="http://127.0.0.1:11434"`, `OLLAMA_MODEL="qwen2.5:7b-instruct"`, `EMBEDDING_PROVIDER="ollama"`, `EMBEDDING_MODEL="nomic-embed-text"`
- **Vector Store (FAISS)**: `VECTOR_STORE="faiss"`, `VECTOR_STORE_DIR=".data/vectorstore"`, `RAG_CHUNK_SIZE_WORDS=260`, `RAG_CHUNK_OVERLAP_WORDS=45`, `RAG_TOP_K=6`
- **MongoDB & Storage**: `DATABASE_URL="mongodb://127.0.0.1:27017/researchscholar_ai"`, `MONGODB_URI=""`, `MONGODB_DB_NAME="researchscholar_ai"`, `MONGODB_MAX_POOL_SIZE=50`, `MONGODB_MIN_POOL_SIZE=5`, `STORAGE_BACKEND="local"`, `UPLOAD_DIRECTORY=".data/uploads"`, `MAX_UPLOAD_SIZE=36700160`
- **JWT Auth**: `JWT_SECRET_KEY` — Generate a random `>=32` character secret before deploying.
- **Local-First vs. External Academic API Configuration**:
  - `LOCAL_CORPUS_ONLY=true` & `ENABLE_EXTERNAL_ACADEMIC_APIS=false` (defaults): Discovery searches your local uploaded PDFs, FAISS RAG chunks, project libraries, and imported JSON/BibTeX/RIS records without outbound network calls.
  - Set `LOCAL_CORPUS_ONLY=false` and `ENABLE_EXTERNAL_ACADEMIC_APIS=true` to opt into live federated scholarly retrieval across OpenAlex, arXiv, Semantic Scholar (`SEMANTIC_SCHOLAR_API_KEY` optional), and Crossref.
  - **IEEE Compliance**: Paywalled IEEE Xplore full text is never scraped. Optional metadata/institutional links require `ENABLE_IEEE_DISCOVERY=true` plus `IEEE_API_KEY` and/or `IEEE_INSTITUTIONAL_URL`.

### 2. Install Dependencies & Initialize MongoDB Collections
FastAPI automatically provisions all 16 MongoDB collections, `$jsonSchema` validators, and indexes on startup.

**Linux / macOS:**
```bash
npm install
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
```

**Windows (PowerShell):**
```powershell
npm install
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.txt
```

### 2b. Optional: Migrate Existing SQLite Data to MongoDB
If upgrading from a previous SQLite database (`.data/researchscholar.db`), run the non-destructive, idempotent migration tool (reads SQLite read-only and preserves `.data/researchscholar.db`, `.data/uploads/`, `.data/vectorstore/`, and `.data/orchestrations/`):

**Linux / macOS:**
```bash
PYTHONPATH=. .venv/bin/python backend/scripts/migrate_sqlite_to_mongodb.py --sqlite-path .data/researchscholar.db
```

**Windows (PowerShell):**
```powershell
$env:PYTHONPATH="."; .\.venv\Scripts\python backend\scripts\migrate_sqlite_to_mongodb.py --sqlite-path .data\researchscholar.db
```
Add `--dry-run` first to inspect row counts, referential checks, uploaded PDFs, and FAISS metadata before writing to MongoDB.

### 3. Start Development Server (Port 3000)
```bash
npm run dev
```
Runs `scripts/dev.mjs` (automatically bootstrapping `.venv` with PyMongo if needed and checking MongoDB reachability), starts FastAPI on `127.0.0.1:8001`, and starts Vite on `http://localhost:3000`.

### 4. Production Build & Start
```bash
npm run build
npm start
```
Checks MongoDB readiness and serves both `/api/*` and the compiled `dist/` frontend on `PORT` (default `3000`).

---

## Core API Endpoints (FastAPI `/api/*` & `/docs`)

| Domain | Key Endpoints |
|---|---|
| **System & Ollama Health** | `GET /api/health`, `GET /api/models/status`, `GET /api/llm/health`, `GET /api/agents/status` |
| **Authentication & Profile** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`, `GET/PUT/PATCH /api/users/me` |
| **Dashboard & Projects** | `GET /api/dashboard`, `GET /api/history`, `GET/POST /api/projects`, `GET/PATCH/DELETE /api/projects/{id}` |
| **Module 1 (Discovery & Imports)** | `POST /api/projects/{id}/discover`, `POST /api/projects/{id}/papers/selection`, `POST /api/projects/{id}/papers/save`, `GET /api/saved-papers`, `POST /api/projects/{id}/papers/import` |
| **Files & FAISS Vector RAG** | `POST /api/files/upload`, `GET /api/projects/{id}/files`, `GET /api/files/{id}/view`, `GET /api/files/{id}/pages`, `DELETE /api/files/{file_id}`, `POST /api/projects/{id}/rag/ingest`, `POST /api/projects/{id}/rag/query`, `GET /api/projects/{id}/rag/stats` |
| **Modules 2 & 3 + Agents 4 & 6** | `POST /api/projects/{id}/analyze`, `POST /api/projects/{id}/gap-analysis`, `POST /api/projects/{id}/verify-evidence`, `POST /api/projects/{id}/validate-report`, `GET/PUT /api/projects/{id}/validation` |
| **Unified 6-Agent Python Pipeline** | `POST /api/projects/{id}/pipeline/start`, `POST /api/projects/{id}/pipeline/{runId}/continue`, `POST /api/projects/{id}/pipeline/{runId}/cancel`, `POST /api/projects/{id}/pipeline/{runId}/retry`, `GET /api/projects/{id}/pipeline/latest`, `GET /api/projects/{id}/pipeline/{runId}/stream` |
| **Reports & Exports (5 Formats)** | `POST /api/projects/{id}/reports/generate`, `GET /api/reports`, `GET /api/reports/{id}`, `GET /api/reports/{id}/export?format=pdf|docx|markdown|json|bibtex` |
| **Protected Orchestrator Bridge** | `POST /api/orchestrator/start`, `GET /api/orchestrator/executions`, `GET /api/orchestrator/{id}/status`, `GET /api/orchestrator/{id}/logs`, `GET /api/orchestrator/{id}/stream`, `GET /api/orchestrator/{id}/result`, `POST /api/orchestrator/{id}/cancel`, `POST /api/orchestrator/{id}/resume`, `POST /api/orchestrator/{id}/retry` |

### Backup & Restore (MongoDB + PDFs + FAISS)
Create a SHA-256 verified archive containing all 16 MongoDB collections, uploaded PDFs, and FAISS vector indexes:
```bash
PYTHONPATH=. .venv/bin/python backend/scripts/backup_restore.py backup --output .data/backups/latest.zip
PYTHONPATH=. .venv/bin/python backend/scripts/backup_restore.py restore --input .data/backups/latest.zip --drop-existing
```

---

## Verification & Testing Commands

**Linux / macOS:**
```bash
npm test
npm run test:backend
PYTHONPATH=. .venv/bin/python -m unittest backend/tests/test_orchestrator.py
npm run build && npm run lint
```

**Windows (PowerShell):**
```powershell
npm test
npm run test:backend
$env:PYTHONPATH="."; .\.venv\Scripts\python -m unittest backend\tests\test_orchestrator.py
npm run build; npm run lint
```
