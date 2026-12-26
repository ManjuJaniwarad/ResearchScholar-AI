import asyncio
import json
import shutil
from pathlib import Path

import numpy as np
from pymongo import MongoClient

from backend.app.embeddings.embedding_service import LocalEmbeddingService
from backend.app.vectorstore.faiss_store import LocalFaissVectorStore

PROJECT_ID = "rs-proj-ad1e36ef07"
MONGO_URI = "mongodb://127.0.0.1:27017"
DB_NAME = "researchscholar_ai"

TARGET = Path(r"C:\ResearchScholarAI_VectorStore")
STAGING = Path(r"C:\FAISS_Recovery_Staging")

index_name = f"{PROJECT_ID}.faiss"
meta_name = f"{PROJECT_ID}.meta.json"

TARGET.mkdir(parents=True, exist_ok=True)
STAGING.mkdir(parents=True, exist_ok=True)

if (TARGET / index_name).exists() or (TARGET / meta_name).exists():
    raise RuntimeError("Target index files already exist. Refusing to overwrite.")

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
client.admin.command("ping")
db = client[DB_NAME]

docs = list(
    db.document_chunks.find({"project_id": PROJECT_ID}).sort(
        [("paper_id", 1), ("chunk_index", 1)]
    )
)

if len(docs) != 26:
    raise RuntimeError(f"Expected 26 chunks; found {len(docs)}.")

texts = [doc.get("chunk_text", "") for doc in docs]

if any(not isinstance(t, str) or not t.strip() for t in texts):
    raise RuntimeError("Missing or empty chunk text detected.")

if any(doc.get("embedding_model") != "nomic-embed-text" for doc in docs):
    raise RuntimeError("Unexpected embedding model in MongoDB records.")

if any(doc.get("embedding_dim") != 768 for doc in docs):
    raise RuntimeError("Unexpected embedding dimension in MongoDB records.")

metadata = []
for doc in docs:
    authors = doc.get("authors_json", [])
    if isinstance(authors, str):
        try:
            authors = json.loads(authors)
        except json.JSONDecodeError:
            authors = [authors] if authors else []

    metadata.append({
        "chunk_id": doc["chunk_id"],
        "document_id": doc.get("document_id"),
        "paper_id": doc["paper_id"],
        "project_id": doc["project_id"],
        "title": doc.get("title"),
        "authors": authors,
        "year": doc.get("year"),
        "doi": doc.get("doi"),
        "source": doc.get("source"),
        "page": doc.get("page"),
        "section": doc.get("section"),
        "chunk_index": doc.get("chunk_index"),
        "content_scope": doc.get("content_scope"),
        "original_document_ref": doc.get("original_document_ref"),
        "text": doc["chunk_text"],
        "word_count": doc.get("word_count"),
    })

async def rebuild():
    service = LocalEmbeddingService(model="nomic-embed-text")
    vectors = await service.embed_texts(texts, batch_size=8)

    print("Generated embedding shape:", vectors.shape)
    print("Embedding dtype:", vectors.dtype)

    if vectors.shape != (26, 768):
        raise RuntimeError(f"Unexpected embedding shape: {vectors.shape}")

    if not np.isfinite(vectors).all():
        raise RuntimeError("Embeddings contain invalid numeric values.")

    store = LocalFaissVectorStore(base_dir=STAGING)
    total = store.upsert_chunks(PROJECT_ID, vectors, metadata)

    if total != 26:
        raise RuntimeError(f"Expected 26 indexed vectors; got {total}")

    stats = store.get_stats(PROJECT_ID)
    print("Staging verification:", stats)

    if stats["total_vectors"] != 26 or stats["embedding_dim"] != 768:
        raise RuntimeError("Staging index verification failed.")

    staged_index = STAGING / index_name
    staged_meta = STAGING / meta_name

    if not staged_index.is_file() or not staged_meta.is_file():
        raise RuntimeError("Staging index or metadata file is missing.")

    with staged_meta.open("r", encoding="utf-8") as f:
        saved_metadata = json.load(f)

    if len(saved_metadata) != 26:
        raise RuntimeError("Staged metadata count does not match.")

    shutil.copy2(staged_index, TARGET / index_name)
    shutil.copy2(staged_meta, TARGET / meta_name)

    final_store = LocalFaissVectorStore(base_dir=TARGET)
    final_stats = final_store.get_stats(PROJECT_ID)
    print("Final index verification:", final_stats)

    if final_stats["total_vectors"] != 26:
        raise RuntimeError("Final index failed to load all 26 vectors.")

    if final_stats["embedding_dim"] != 768:
        raise RuntimeError("Final index dimension mismatch.")

    print("FAISS REBUILD SUCCESSFUL")

asyncio.run(rebuild())
client.close()
