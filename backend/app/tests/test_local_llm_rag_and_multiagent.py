"""Comprehensive tests for Local Ollama LLM client, FAISS Vector RAG, IEEE non-scraping compliance, Agent 6, and AgentCoordinator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from backend.app.agents.report_validation_agent import ReportValidationAgent
from backend.app.embeddings.embedding_service import LocalEmbeddingService
from backend.app.llm.exceptions import LLMTimeoutError, LLMUnavailableError
from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.rag.chunker import chunk_paper_content
from backend.app.rag.rag_service import RAGService
from backend.app.services.academic_search_service import build_ieee_institutional_link
from backend.app.tests.conftest import register_user
from backend.app.vectorstore.faiss_store import LocalFaissVectorStore


class _MiniSchema(BaseModel):
    topic: str
    score: int


@pytest.mark.asyncio
async def test_ollama_client_structured_validation_and_repair_retry(monkeypatch):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.url.path == "/api/chat":
            if calls["n"] == 1:
                # First response intentionally omits required field to trigger repair retry
                return httpx.Response(
                    200,
                    json={
                        "message": {"content": json.dumps({"topic": "RAG"})},
                        "prompt_eval_count": 20,
                        "eval_count": 10,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "message": {"content": json.dumps({"topic": "RAG", "score": 95})},
                    "prompt_eval_count": 30,
                    "eval_count": 15,
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("backend.app.llm.ollama_client.httpx.AsyncClient", patched_client)
    client = OllamaLLMClient(base_url="http://127.0.0.1:11434", max_retries=0)
    parsed, usage = await client.generate_structured("Summarize", _MiniSchema)
    assert parsed.topic == "RAG" and parsed.score == 95
    assert calls["n"] == 2
    assert usage["provider"] == "ollama"


@pytest.mark.asyncio
async def test_ollama_client_embeddings_fallback_and_timeout(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/embed":
            return httpx.Response(404)
        if request.url.path == "/api/embeddings":
            return httpx.Response(200, json={"embedding": [0.3, 0.4, 0.0]})
        raise AssertionError(f"Unexpected path {request.url.path}")

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("backend.app.llm.ollama_client.httpx.AsyncClient", patched_client)
    client = OllamaLLMClient(base_url="http://127.0.0.1:11434", max_retries=0)
    vecs = await client.generate_embeddings(["hello world"])
    assert len(vecs) == 1 and len(vecs[0]) == 3

    # Timeout path raises LLMTimeoutError cleanly
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    timeout_transport = httpx.MockTransport(timeout_handler)
    monkeypatch.setattr(
        "backend.app.llm.ollama_client.httpx.AsyncClient",
        lambda *a, **kw: real_async_client(*a, **{**kw, "transport": timeout_transport}),
    )
    with pytest.raises(LLMTimeoutError):
        await client.generate_embeddings(["slow input"])


@pytest.mark.asyncio
async def test_ollama_client_health_and_offline_error():
    client = OllamaLLMClient(base_url="http://127.0.0.1:11499", max_retries=0, timeout_seconds=1.0)
    health = await client.health_check()
    assert health["status"] == "offline"
    assert health["ollama_reachable"] is False
    assert len(health["instructions"]) >= 3

    with pytest.raises(LLMUnavailableError):
        await client.generate_structured("Test", _MiniSchema)


def test_chunker_and_faiss_store_isolation(tmp_path: Path):
    pages = [
        {"pageNumber": 1, "text": "Abstract\n" + " ".join(["quantization"] * 120)},
        {"pageNumber": 2, "text": "3. Limitations\n" + " ".join(["latency"] * 90)},
    ]
    chunks = chunk_paper_content(
        project_id="proj-A",
        paper={"paper_id": "p-chunk-1", "title": "Edge AI", "source": "OpenAlex", "year": 2025},
        pages=pages,
        content_scope="full_text",
        chunk_size_words=80,
        overlap_words=15,
    )
    assert len(chunks) >= 3
    assert any(c["page"] == 2 and "Limitations" in c["section"] for c in chunks)

    store = LocalFaissVectorStore(base_dir=tmp_path)
    v1 = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]], dtype=np.float32)
    m1 = [
        {"chunk_id": "c1", "paper_id": "p1", "page": 1, "section": "Abstract", "text": "quantization latency", "content_scope": "full_text"},
        {"chunk_id": "c2", "paper_id": "p2", "page": 2, "section": "Methods", "text": "graph attention", "content_scope": "abstract_only"},
    ]
    store.upsert_chunks("proj-A", v1, m1)
    assert store.get_stats("proj-A")["total_vectors"] == 2
    assert store.get_stats("proj-B")["total_vectors"] == 0

    hits = store.search("proj-A", np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), top_k=2)
    assert hits[0]["paper_id"] == "p1"
    assert hits[0]["score"] > 0.9

    remaining = store.remove_paper("proj-A", "p1")
    assert remaining == 1


@pytest.mark.asyncio
async def test_rag_ieee_non_scraping_policy_and_semantic_query(client: TestClient, monkeypatch, tmp_path: Path):
    auth = register_user(client, email="rag@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "IEEE Non-Scraping & RAG", "research_topic": "Power Electronics"},
    ).json()
    pid = proj["id"]

    # Save IEEE institutional template in user settings
    upd = client.patch(
        "/api/users/me",
        headers=hdr,
        json={"ieee_institutional_url": "https://ezproxy.mit.edu/login?url={url}"},
    )
    assert upd.status_code == 200
    assert upd.json()["ieee_institutional_url"] == "https://ezproxy.mit.edu/login?url={url}"

    inst_url = build_ieee_institutional_link(
        "https://ieeexplore.ieee.org/document/9999999",
        "10.1109/TPEL.2025.9999999",
        upd.json()["ieee_institutional_url"],
    )
    assert inst_url == "https://ezproxy.mit.edu/login?url=https://ieeexplore.ieee.org/document/9999999"

    # IEEE paywalled record MUST classify as abstract_only or metadata_only, NEVER full_text
    ieee_with_abstract = {
        "paper_id": "ieee-9999999",
        "title": "High-Frequency SiC Inverter Control",
        "source": "IEEE Xplore",
        "full_text_status": "restricted",
        "abstract": "Evaluated thermal derating of SiC MOSFET inverters under 120kHz switching conditions.",
        "verified_source_url": "https://ieeexplore.ieee.org/document/9999999",
        "oa_pages": [{"pageNumber": 1, "text": "Should never be ingested for paywalled IEEE"}],
    }
    scope, pages, abstract_txt, _ = RAGService.classify_paper_ingest_scope(ieee_with_abstract, uploaded_file=None)
    assert scope == "abstract_only"
    assert pages == []
    assert "SiC MOSFET" in (abstract_txt or "")

    ieee_metadata_only = {
        "paper_id": "ieee-8888888",
        "title": "Paywalled Record Without Abstract",
        "source": "IEEE Xplore",
        "full_text_status": "restricted",
        "abstract": "",
        "verified_source_url": "https://ieeexplore.ieee.org/document/8888888",
    }
    scope2, _, _, _ = RAGService.classify_paper_ingest_scope(ieee_metadata_only, uploaded_file=None)
    assert scope2 == "metadata_only"

    # Test API /api/rag/ingest & /api/rag/query with deterministic embeddings
    async def fake_embed(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        out = []
        for t in texts:
            low = t.lower()
            v = [
                1.0 if "sic" in low or "mosfet" in low else 0.1,
                1.0 if "thermal" in low or "switching" in low else 0.1,
                0.2,
                0.2,
            ]
            out.append(v)
        return out

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_embed)

    # Seed Output 1 with an IEEE paper so /rag/ingest finds it
    client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "SiC MOSFET"},
    )
    # Directly attach paper via discover mock or project update isn't needed — let's mock search cleanly
    async def fake_search(*args, **kwargs):
        return ([ieee_with_abstract], {"IEEE Xplore": {"status": "success", "count": 1}}, ["IEEE Xplore"])

    async def fake_disc_llm(self, prompt, response_schema, **kwargs):
        from backend.app.schemas.discovery import DiscoveryQueryPlan, DiscoveryRelevanceBatch, PaperRelevanceAssessment
        u = {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 10, "prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20}
        if response_schema.__name__ == "DiscoveryQueryPlan":
            return DiscoveryQueryPlan(classified_domain="Power Electronics", research_concepts=["SiC"], synonyms=[], search_queries=["SiC inverter"], recommended_sources=["OpenAlex"], reasoning_summary="ok"), u
        return DiscoveryRelevanceBatch(assessments=[PaperRelevanceAssessment(paper_id="ieee-9999999", relevance_score=0.92, relevance_label="highly_relevant", relevance_explanation="Matches query", recommend_select=True)], corpus_observations="ok"), u

    from backend.app.core.config import get_settings

    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "false")
    monkeypatch.setenv("ENABLE_EXTERNAL_ACADEMIC_APIS", "true")
    monkeypatch.setenv("ENABLE_IEEE_DISCOVERY", "true")
    get_settings.cache_clear()
    monkeypatch.setattr("backend.app.agents.discovery_agent.execute_federated_search", fake_search)
    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_disc_llm)

    disc = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "SiC MOSFET Inverter", "preferredSources": ["IEEE Xplore"]},
    )
    assert disc.status_code == 200

    ingest = client.post(f"/api/projects/{pid}/rag/ingest", headers=hdr, json={"force_reindex": True})
    assert ingest.status_code == 200, ingest.text
    assert ingest.json()["total_chunks_indexed"] >= 1

    query_res = client.post(
        f"/api/projects/{pid}/rag/query",
        headers=hdr,
        json={"query": "thermal derating in SiC MOSFET switching", "top_k": 3},
    )
    assert query_res.status_code == 200, query_res.text
    hits = query_res.json()["chunks"]
    assert len(hits) >= 1
    assert hits[0]["paper_id"] == "ieee-9999999"
    assert hits[0]["content_scope"] == "abstract_only"


def test_agent_coordinator_messaging_llm_health_and_agents_status(client: TestClient):
    auth = register_user(client, email="coord@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post("/api/projects", headers=hdr, json={"title": "Coord Test", "research_topic": "AI Agents"}).json()
    pid = proj["id"]

    llm_h = client.get("/api/llm/health")
    assert llm_h.status_code == 200
    assert llm_h.json()["status"] == "offline"
    assert llm_h.json()["vector_store"] == "faiss"

    ag_st = client.get("/api/agents/status", headers=hdr)
    assert ag_st.status_code == 200
    assert len(ag_st.json()["agents"]) == 6

    post_msg = client.post(
        f"/api/projects/{pid}/agents/messages",
        headers=hdr,
        json={
            "sender_agent": "Researcher Coordinator",
            "recipient_agent": "Evidence Verification Agent",
            "message_type": "audit_directive",
            "payload": {"note": "Double check page 2 table quotes"},
        },
    )
    assert post_msg.status_code == 201
    msgs = client.get(f"/api/projects/{pid}/agents/messages", headers=hdr).json()["messages"]
    assert len(msgs) == 1
    assert msgs[0]["recipient_agent"] == "Evidence Verification Agent"


@pytest.mark.asyncio
async def test_agent6_report_validation_catches_missing_sections_deterministically(monkeypatch):
    from backend.app.schemas.gap_analysis import ReportValidationAuditOutput

    async def fake_struct(self, prompt, response_schema, **kwargs):
        return (
            ReportValidationAuditOutput(
                overall_assessment="Narrative coherent, awaiting human review.",
                section_alignment_ok=True,
                citation_integrity_ok=True,
                rq_ro_traceability_ok=True,
                issues=[],
            ),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 15, "prompt_tokens": 50, "output_tokens": 25, "total_tokens": 75},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)
    agent = ReportValidationAgent()
    incomplete_doc = {
        "tableOfContents": [
            {"sectionNumber": 1, "title": "1. Title Page"},
            {"sectionNumber": 3, "title": "3. Executive Summary"},
        ],
        "identifiedResearchGaps": [
            {
                "gap_id": "gap-1",
                "affected_paper_ids": ["missing-paper-99"],
                "proposed_research_questions": [],
                "proposed_objectives": ["Measure SRAM"],
            }
        ],
        "evidenceTables": [],
        "references": [],
    }
    output3 = {
        "research_topic": "TinyML",
        "identified_research_gaps": incomplete_doc["identifiedResearchGaps"],
    }
    res = await agent.run(
        output3_payload=output3,
        output2_payload={"papers": [{"paper_id": "known-paper-1"}]},
        document_model=incomplete_doc,
    )
    assert res.output["auto_approved"] is False
    assert res.output["validation_status"] == "warnings_found"
    assert res.output["checklist"]["all_13_sections_present"] is False
    assert res.output["checklist"]["citations_match_corpus"] is False
    issue_types = {i["issue_type"] for i in res.output["issues"]}
    assert "missing_section" in issue_types
    assert "citation_mismatch" in issue_types
    assert "rq_traceability_gap" in issue_types
