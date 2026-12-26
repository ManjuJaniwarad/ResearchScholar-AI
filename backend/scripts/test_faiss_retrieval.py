import asyncio
from pathlib import Path

from backend.app.embeddings.embedding_service import LocalEmbeddingService
from backend.app.vectorstore.faiss_store import LocalFaissVectorStore

async def main():
    project_id = "rs-proj-ad1e36ef07"
    store = LocalFaissVectorStore(
        base_dir=Path(r"C:\ResearchScholarAI_VectorStore")
    )
    service = LocalEmbeddingService(model="nomic-embed-text")

    query = "What are the main research methods and findings discussed in these papers?"
    vector = await service.embed_query(query)

    results = store.search(
        project_id=project_id,
        query_vector=vector,
        top_k=5
    )

    print("Query embedding shape:", vector.shape)
    print("Retrieved results:", len(results))

    for i, result in enumerate(results, 1):
        print(f"\nResult {i}")
        print("Paper:", result.get("paper_id"))
        print("Title:", result.get("title"))
        print("Chunk:", result.get("chunk_id"))
        print("Score:", result.get("score"))
        print("Text available:", bool(result.get("text")))

asyncio.run(main())
