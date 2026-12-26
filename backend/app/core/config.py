"""Application configuration loaded cleanly from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "ResearchScholar AI API"
    APP_VERSION: str = "5.0.0"
    ENVIRONMENT: str = "development"
    APP_URL: str = "http://localhost:3000"

    # Database (MongoDB Community Server local default; Atlas mongodb+srv:// also supported)
    DATABASE_URL: str = "mongodb://127.0.0.1:27017/researchscholar_ai"
    MONGODB_URI: str = ""
    MONGODB_DB_NAME: str = "researchscholar_ai"
    MONGODB_MAX_POOL_SIZE: int = 50
    MONGODB_MIN_POOL_SIZE: int = 5
    MONGODB_MAX_IDLE_TIME_MS: int = 60000
    MONGODB_SERVER_SELECTION_TIMEOUT_MS: int = 5000
    MONGODB_CONNECT_TIMEOUT_MS: int = 5000
    MONGODB_SOCKET_TIMEOUT_MS: int = 30000
    MONGODB_LOCAL_FALLBACK: bool = True
    MONGODB_LOCAL_FALLBACK_DIR: str = ".data/mongomock"

    # Local LLM Configuration (Ollama)
    LLM_PROVIDER: str = "ollama"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b-instruct"
    OLLAMA_TEMPERATURE: float = 0.1
    OLLAMA_NUM_CTX: int = 16384
    OLLAMA_MAX_TOKENS: int = 4096
    OLLAMA_TIMEOUT_SECONDS: float = 120.0
    OLLAMA_MAX_RETRIES: int = 2

    # Local Embeddings & Vector Store (RAG)
    EMBEDDING_PROVIDER: str = "ollama"
    EMBEDDING_MODEL: str = "nomic-embed-text"
    VECTOR_STORE: str = "faiss"
    VECTOR_STORE_DIR: str = ".data/vectorstore"
    RAG_CHUNK_SIZE_WORDS: int = 260
    RAG_CHUNK_OVERLAP_WORDS: int = 45
    RAG_TOP_K: int = 6

    # Security / JWT Auth
    JWT_SECRET_KEY: str = "dev-insecure-change-me-in-production-researchscholar"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Storage & PDF Uploads
    STORAGE_BACKEND: str = "local"  # "local" | "s3"
    UPLOAD_DIRECTORY: str = ".data/uploads"
    MAX_UPLOAD_SIZE: int = 36700160  # 35 MB

    # Optional S3-compatible object storage (used when STORAGE_BACKEND=s3)
    S3_BUCKET: str = ""
    S3_REGION: str = "us-east-1"
    S3_ENDPOINT_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""

    # Local-First Discovery & External Academic API Controls
    LOCAL_CORPUS_ONLY: bool = True
    ENABLE_EXTERNAL_ACADEMIC_APIS: bool = False
    ENABLE_IEEE_DISCOVERY: bool = False

    # Optional external academic metadata & institutional access
    IEEE_API_KEY: str = ""
    IEEE_INSTITUTIONAL_URL: str = ""
    SEMANTIC_SCHOLAR_API_KEY: str = ""

    # Auth rate limiting
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = 30
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        if self.APP_URL and self.APP_URL.startswith("http") and self.APP_URL not in origins:
            origins.append(self.APP_URL)
        return origins

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIRECTORY)
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    @property
    def vector_store_path(self) -> Path:
        p = Path(self.VECTOR_STORE_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    @property
    def local_mongomock_path(self) -> Path:
        p = Path(self.MONGODB_LOCAL_FALLBACK_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    @property
    def ollama_url(self) -> str:
        return (self.OLLAMA_BASE_URL or "http://127.0.0.1:11434").rstrip("/")

    @property
    def external_academic_apis_enabled(self) -> bool:
        return (not self.LOCAL_CORPUS_ONLY) and bool(self.ENABLE_EXTERNAL_ACADEMIC_APIS)

    @property
    def ieee_discovery_enabled(self) -> bool:
        return bool(self.ENABLE_IEEE_DISCOVERY)

    @property
    def resolved_mongodb_uri(self) -> str:
        uri = (self.MONGODB_URI or "").strip() or (self.DATABASE_URL or "").strip()
        return uri or "mongodb://127.0.0.1:27017/researchscholar_ai"

    @property
    def resolved_mongodb_db_name(self) -> str:
        from urllib.parse import urlparse

        uri = self.resolved_mongodb_uri
        parsed = urlparse(uri)
        path_db = (parsed.path or "").lstrip("/").split("/")[0].strip()
        if path_db:
            return path_db
        return (self.MONGODB_DB_NAME or "researchscholar_ai").strip()


@lru_cache()
def get_settings() -> Settings:
    return Settings()
