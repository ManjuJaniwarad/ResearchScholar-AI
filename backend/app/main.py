"""ResearchScholar AI — Local Multi-Agent & RAG FastAPI Backend Application."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from backend.app.api import (
    agents,
    analysis,
    auth,
    discovery,
    files,
    gap_analysis,
    orchestration,
    pipeline,
    projects,
    rag,
    reports,
    users,
    validation,
)
from backend.app.core.config import get_settings
from backend.app.core.database import get_mongo_manager
from backend.app.core.logging import logger
from backend.app.llm.ollama_client import get_ollama_client
from backend.app.orchestration.pipeline_runner import shutdown_pipeline_tasks


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.upload_path
    settings.vector_store_path
    mongo_mgr = get_mongo_manager()
    try:
        mongo_mgr.ensure_ready()
        db_state = "connected"
    except PyMongoError as exc:
        db_state = f"offline ({exc.__class__.__name__})"
        logger.warning(
            "MongoDB was not reachable at startup (%s). API remains online and will retry per request.",
            exc.__class__.__name__,
        )

    logger.info(
        "ResearchScholar AI API started (env=%s, db=%s, provider=%s, model=%s, embedding=%s)",
        settings.ENVIRONMENT,
        db_state,
        settings.LLM_PROVIDER,
        settings.OLLAMA_MODEL,
        settings.EMBEDDING_MODEL,
    )
    yield
    shutdown_pipeline_tasks()
    orchestration.shutdown_adapter()
    mongo_mgr.close()


settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Autonomous 6-Agent Local Academic Research Platform powered by Ollama Local LLM, "
        "Local Embeddings & FAISS Vector RAG, MongoDB, PyMuPDF, and strict evidence validation."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(PyMongoError)
async def pymongo_exception_handler(_request: Request, exc: PyMongoError):
    logger.error("MongoDB database operation failed: %s", exc.__class__.__name__)
    return JSONResponse(
        status_code=503,
        content={
            "detail": {
                "code": "DB_UNAVAILABLE",
                "message": "Primary MongoDB database is unavailable. Ensure MongoDB Community Server is running and try again.",
            }
        },
    )


# Register modular routers
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(projects.router)
app.include_router(discovery.router)
app.include_router(files.router)
app.include_router(analysis.router)
app.include_router(gap_analysis.router)
app.include_router(validation.router)
app.include_router(reports.router)
app.include_router(orchestration.router)
app.include_router(pipeline.router)
app.include_router(rag.router)
app.include_router(agents.router)


@app.get("/api/health", tags=["System"])
async def health_check():
    ollama = get_ollama_client()
    llm_health = await ollama.health_check()
    db_health = get_mongo_manager().ping()
    overall_status = "ok" if db_health.get("connected") else "degraded"
    return {
        "status": overall_status,
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "db_backend": db_health.get("backend"),
        "db_status": db_health.get("status"),
        "mongodb_reachable": db_health.get("connected"),
        "database_name": db_health.get("database"),
        "llm_provider": settings.LLM_PROVIDER,
        "llm_status": llm_health.get("status"),
        "ollama_reachable": llm_health.get("ollama_reachable"),
        "llm_model": settings.OLLAMA_MODEL,
        "embedding_model": settings.EMBEDDING_MODEL,
        "vector_store": settings.VECTOR_STORE,
        "storage_backend": settings.STORAGE_BACKEND,
    }


@app.get("/api/models/status", tags=["System"])
async def models_status():
    ollama = get_ollama_client()
    llm_health = await ollama.health_check()
    return {
        "status": llm_health.get("status"),
        "provider": llm_health.get("provider"),
        "base_url": llm_health.get("base_url"),
        "model": ollama.model_name,
        "embedding_model": ollama.embedding_model_name,
        "ollama_reachable": llm_health.get("ollama_reachable"),
        "llm_model_present": llm_health.get("llm_model_present"),
        "embedding_model_present": llm_health.get("embedding_model_present"),
        "available_models": llm_health.get("available_models"),
        "message": llm_health.get("message"),
        "instructions": llm_health.get("instructions"),
        "vector_store": settings.VECTOR_STORE,
        "agents": [
            "Academic Discovery Agent",
            "Research Paper Analysis Agent",
            "Research Gap Analysis Agent",
            "Evidence Verification Agent",
            "Academic Report Generation Agent",
            "Report Validation Agent",
        ],
    }


# Serve built React SPA when dist/ exists (production deployments)
DIST_DIR = (Path(__file__).resolve().parents[2] / "dist").resolve()
if DIST_DIR.exists() and (DIST_DIR / "index.html").exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (DIST_DIR / full_path).resolve()
        if full_path and DIST_DIR in candidate.parents and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(DIST_DIR / "index.html"))
