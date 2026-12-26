"""Phase 1 Regression Suite: Local-First Discovery, Bibliographic Import, Auto-Indexing, IEEE Compliance & Agent 2 Local-Only PDF Access."""

from __future__ import annotations

import hashlib
import json
from typing import Any, List, Optional, Type

import fitz
import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.llm.exceptions import LLMUnavailableError
from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.rag.rag_service import RAGService
from backend.app.schemas.analysis import GroundedEvidenceExtraction, LocalPaperAnalysisOutput
from backend.app.schemas.discovery import (
    DiscoveryQueryPlan,
    DiscoveryRelevanceBatch,
    PaperRelevanceAssessment,
)
from backend.app.services.academic_search_service import (
    build_ieee_institutional_link,
    parse_bibliographic_records,
)
from backend.app.tests.conftest import make_real_pdf_bytes, register_user


def _det_emb(text: str, dim: int = 16) -> List[float]:
    low = (text or "").lower()
    # Topic-aware + deterministic fallback hash
    v = [
        1.0 if ("quantization" in low or "edge" in low or "sram" in low or "clinical" in low) else 0.05,
        1.0 if ("exoplanet" in low or "astrophysics" in low or "spectroscopy" in low) else 0.05,
        1.0 if ("battery" in low or "lithium" in low or "electrolyte" in low) else 0.05,
    ]
    digest = hashlib.sha256(low.encode("utf-8")).digest()
    while len(v) < dim:
        idx = len(v)
        v.append(((digest[idx % len(digest)] / 255.0) * 0.2) + 0.01)
    return v


def _make_project(client: TestClient, hdr: dict, title: str = "Local Corpus Study", topic: str = "Edge AI Quantization") -> str:
    resp = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": title, "research_topic": topic, "year_min": 2018, "year_max": 2026},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _usage():
    return {
        "provider": "ollama",
        "model": "qwen2.5:7b-instruct",
        "latency_ms": 12,
        "prompt_tokens": 50,
        "output_tokens": 40,
        "total_tokens": 90,
    }


def _mock_relevant_discovery_llm(monkeypatch, relevant_ids: set[str], off_topic_ids: Optional[set[str]] = None):
    off_ids = off_topic_ids or set()

    async def fake_structured(
        self,
        prompt: str,
        response_schema: Type[Any],
        system_instruction: str = "",
        **kwargs: Any,
    ):
        name = response_schema.__name__
        if name == "DiscoveryQueryPlan":
            return (
                DiscoveryQueryPlan(
                    classified_domain="Computer Science / Edge AI",
                    research_concepts=["quantization", "edge SRAM", "clinical inference"],
                    synonyms=["low-bit inference"],
                    search_queries=["edge quantization SRAM", "clinical edge neural networks"],
                    recommended_sources=["Local Corpus"],
                    reasoning_summary="Planned local-first semantic concepts and queries.",
                ),
                _usage(),
            )
        if name == "DiscoveryRelevanceBatch":
            # Parse candidate JSON block from prompt to return assessments per candidate
            marker = "Candidate Papers JSON:\n"
            idx = prompt.find(marker)
            raw_json = prompt[idx + len(marker) :].split("\n\nEvaluate")[0]
            candidates = json.loads(raw_json)
            assessments = []
            for c in candidates:
                pid = c["paper_id"]
                if pid in relevant_ids:
                    assessments.append(
                        PaperRelevanceAssessment(
                            paper_id=pid,
                            relevance_score=0.91,
                            relevance_label="highly_relevant",
                            relevance_explanation=f"Grounded in abstract/PDF content for {c['title']}.",
                            recommend_select=True,
                        )
                    )
                elif pid in off_ids or not relevant_ids:
                    assessments.append(
                        PaperRelevanceAssessment(
                            paper_id=pid,
                            relevance_score=0.14,
                            relevance_label="off_topic",
                            relevance_explanation=f"Paper '{c['title']}' belongs to an unrelated domain.",
                            recommend_select=False,
                        )
                    )
                else:
                    assessments.append(
                        PaperRelevanceAssessment(
                            paper_id=pid,
                            relevance_score=0.45,
                            relevance_label="adjacent",
                            relevance_explanation="Tangential background context.",
                            recommend_select=False,
                        )
                    )
            return (
                DiscoveryRelevanceBatch(
                    assessments=assessments,
                    corpus_observations="Evaluated candidate pool using local LLM semantic reasoning.",
                ),
                _usage(),
            )
        raise AssertionError(f"Unexpected schema: {name}")

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_structured)


def test_1_to_5_local_discovery_relevant_irrelevant_empty_and_zero_outbound(client: TestClient, monkeypatch):
    # Test 5: External academic APIs are disabled by default via config flags
    settings = get_settings()
    assert settings.LOCAL_CORPUS_ONLY is True
    assert settings.ENABLE_EXTERNAL_ACADEMIC_APIS is False
    assert settings.ENABLE_IEEE_DISCOVERY is False
    assert settings.external_academic_apis_enabled is False
    assert settings.ieee_discovery_enabled is False

    # Test 4: Ensure zero outbound HTTP calls can happen to external academic APIs
    async def forbid_http(*args, **kwargs):
        raise AssertionError(f"Outbound HTTP request attempted in local-only mode: {args} {kwargs}")

    monkeypatch.setattr(httpx.AsyncClient, "get", forbid_http)

    async def fake_emb(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_det_emb(t) for t in texts]

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_emb)

    auth = register_user(client, email="local1@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = _make_project(client, hdr, topic="Edge AI Quantization")

    # Test 3: Empty local corpus returns honest insufficient local corpus state with guidance
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids=set())
    empty_resp = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={
            "topic": "Edge AI Quantization",
            "preferredSources": ["Local Corpus", "OpenAlex", "arXiv", "Crossref", "Semantic Scholar", "IEEE Xplore"],
        },
    )
    assert empty_resp.status_code == 200, empty_resp.text
    o1_empty = empty_resp.json()["output1"]
    assert o1_empty["schema_version"] == "1.0.0"
    assert o1_empty["papers"] == []
    sm = o1_empty["search_metadata"]
    assert sm["insufficient_local_corpus"] is True
    assert len(sm["corpus_guidance"]) >= 1
    for ext_src in ("OpenAlex", "arXiv", "Crossref", "Semantic Scholar", "IEEE Xplore"):
        assert sm["source_attribution"][ext_src]["status"] == "disabled_by_local_policy"

    # Import 1 relevant paper + 1 completely off-topic paper
    imp_resp = client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={
            "format": "json",
            "records": [
                {
                    "paper_id": "local-edge-1",
                    "title": "4-Bit Quantization on Edge SRAM Accelerators",
                    "authors": ["S. Lin"],
                    "year": 2025,
                    "doi": "10.1000/edge.sram.2025",
                    "abstract": "We benchmark integer quantization under strict embedded SRAM budgets for clinical edge AI.",
                },
                {
                    "paper_id": "local-astro-1",
                    "title": "Exoplanet Atmospheric Spectroscopy Using Infrared Arrays",
                    "authors": ["J. Vega"],
                    "year": 2024,
                    "abstract": "Measured methane absorption spectra across distant hot Jupiter exoplanets.",
                },
            ],
        },
    )
    assert imp_resp.status_code == 201, imp_resp.text

    # Test 1 & Test 2: Relevant paper returned with grounded explanation; irrelevant paper rejected
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids={"local-edge-1"}, off_topic_ids={"local-astro-1"})
    disc_resp = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "Edge AI Quantization"},
    )
    assert disc_resp.status_code == 200, disc_resp.text
    data = disc_resp.json()
    assert len(data["papers"]) == 1
    assert data["papers"][0]["paper_id"] == "local-edge-1"
    assert data["papers"][0]["is_selected"] is True
    assert "Grounded in abstract/PDF content" in data["papers"][0]["relevance_explanation"]
    rejected = data["searchMetadata"]["rejected_candidates"]
    assert len(rejected) == 1
    assert rejected[0]["paper_id"] == "local-astro-1"
    assert rejected[0]["relevance_label"] == "off_topic"
    assert rejected[0]["is_selected"] is False

    # Test 2 (all irrelevant corpus): Searching an unrelated topic rejects all local papers honestly
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids=set(), off_topic_ids={"local-edge-1", "local-astro-1"})
    all_off_resp = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "Quantum Cryogenic Dilution Refrigerators"},
    )
    assert all_off_resp.status_code == 200
    all_off_data = all_off_resp.json()
    assert all_off_data["papers"] == []
    assert all_off_data["searchMetadata"]["insufficient_local_corpus"] is True
    assert len(all_off_data["searchMetadata"]["rejected_candidates"]) == 2


def test_6_to_10_ieee_optional_config_placeholders_fallback_and_non_scraping(client: TestClient, monkeypatch):
    # Test 7: {url} placeholder support
    url_link = build_ieee_institutional_link(
        "https://ieeexplore.ieee.org/document/9999999",
        doi="10.1109/TPEL.2025.9999999",
        institutional_url="https://ezproxy.mit.edu/login?url={url}",
    )
    assert url_link == "https://ezproxy.mit.edu/login?url=https://ieeexplore.ieee.org/document/9999999"

    # Test 8: {doi} placeholder support (both with and without target_url, and combined {url}&{doi})
    doi_only_link = build_ieee_institutional_link(
        None,
        doi="https://doi.org/10.1109/ACCESS.2025.1234",
        institutional_url="https://lib.uni.edu/resolve?doi={doi}",
    )
    assert doi_only_link == "https://lib.uni.edu/resolve?doi=10.1109/access.2025.1234"
    both_link = build_ieee_institutional_link(
        "https://ieeexplore.ieee.org/document/555",
        doi="10.1109/ACCESS.2025.555",
        institutional_url="https://proxy.uni.edu/go?url={url}&doi={doi}",
    )
    assert both_link == "https://proxy.uni.edu/go?url=https://ieeexplore.ieee.org/document/555&doi=10.1109/access.2025.555"
    assert build_ieee_institutional_link(None, doi=None, institutional_url="https://lib.uni.edu/resolve?doi={doi}") is None

    # Test 10: Restricted IEEE records stay abstract_only / metadata_only and never ingest paywalled full text
    ieee_restricted = {
        "paper_id": "ieee-777",
        "title": "Solid State Breaker Fault Limiting",
        "source": "IEEE Xplore",
        "full_text_status": "restricted",
        "abstract": "Evaluates solid-state DC circuit breaker response times under short-circuit microgrid faults.",
        "oa_pages": [{"pageNumber": 1, "text": "PAYWALLED FULL TEXT THAT MUST NOT BE INGESTED"}],
    }
    scope, pages, abs_txt, _ = RAGService.classify_paper_ingest_scope(ieee_restricted, uploaded_file=None)
    assert scope == "abstract_only"
    assert pages == []
    assert "microgrid" in (abs_txt or "")

    # Test 9 & Test 6: Explicit IEEE config enabled without IEEE_API_KEY falls back cleanly to institutional link without crashing
    auth = register_user(client, email="ieee@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    client.patch(
        "/api/users/me",
        headers=hdr,
        json={"ieee_institutional_url": "https://ezproxy.uni.edu/login?url={url}"},
    )
    pid = _make_project(client, hdr, topic="Solid State Breakers")
    monkeypatch.setenv("ENABLE_IEEE_DISCOVERY", "true")
    monkeypatch.setenv("IEEE_API_KEY", "")
    get_settings.cache_clear()
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids=set())

    resp_no_key = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "Solid State Breakers", "preferredSources": ["Local Corpus", "IEEE Xplore"]},
    )
    assert resp_no_key.status_code == 200, resp_no_key.text
    ieee_attr = resp_no_key.json()["sourceAttribution"]["IEEE Xplore"]
    assert ieee_attr["status"] == "institutional_link_only"
    assert "ezproxy.uni.edu" in (ieee_attr.get("institutional_search_url") or "")

    # Test 6: Explicit IEEE config with permitted search_ieee mock returns metadata record safely
    async def fake_ieee_search(query: str, limit: int = 15, api_key=None, institutional_url=None):
        return [
            {
                "paper_id": "ieee-777",
                "title": "Solid State Breaker Fault Limiting",
                "authors": ["K. Rao"],
                "year": 2025,
                "doi": "10.1109/TPEL.2025.777",
                "abstract": "Evaluates solid-state DC circuit breaker response times under short-circuit microgrid faults.",
                "source": "IEEE Xplore",
                "source_database": "IEEE Xplore",
                "verified_source_url": "https://ieeexplore.ieee.org/document/777",
                "url": "https://ieeexplore.ieee.org/document/777",
                "institutional_url": build_ieee_institutional_link(
                    "https://ieeexplore.ieee.org/document/777",
                    doi="10.1109/TPEL.2025.777",
                    institutional_url=institutional_url,
                ),
                "open_access_status": "closed",
                "full_text_status": "restricted",
                "pdf_url": None,
                "citation_count": 5,
                "venue": "IEEE TPEL",
                "keywords": ["DC Breaker"],
            }
        ]

    monkeypatch.setattr("backend.app.services.academic_search_service.search_ieee", fake_ieee_search)
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids={"ieee-777"})
    resp_ok = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "Solid State Breakers", "preferredSources": ["Local Corpus", "IEEE Xplore"], "ieeeApiKey": "demo-key"},
    )
    assert resp_ok.status_code == 200, resp_ok.text
    assert resp_ok.json()["papers"][0]["paper_id"] == "ieee-777"
    assert resp_ok.json()["papers"][0]["full_text_status"] == "restricted"


def test_11_bibliographic_import_json_bibtex_ris_and_discoverability(client: TestClient, monkeypatch):
    bibtex_payload = """
    @inproceedings{patel2025edge,
      title = {Sparse Quantized Transformers for Edge Clinics},
      author = {A. Patel and R. Gomez},
      booktitle = {Proceedings of EdgeML},
      year = {2025},
      doi = {10.1145/12345.67890},
      keywords = {Quantization, Edge AI, Clinical},
      abstract = {Evaluates sparse 4-bit transformer kernels on Cortex-A72 clinical edge gateways.}
    }
    """
    ris_payload = """TY  - JOUR
ID  - chen2024battery
TI  - Solid-State Lithium Electrolyte Degradation Review
AU  - Chen, Mei
AU  - Park, Minho
PY  - 2024
DO  - 10.1016/j.jpowsour.2024.001
JO  - Journal of Power Sources
KW  - Lithium Battery
KW  - Solid Electrolyte
AB  - Comprehensive review of dendrite suppression mechanisms in solid-state lithium electrolytes.
ER  -
"""
    bib_parsed = parse_bibliographic_records(content=bibtex_payload, fmt="bibtex")
    assert len(bib_parsed) == 1
    assert bib_parsed[0]["authors"] == ["A. Patel", "R. Gomez"]
    assert bib_parsed[0]["full_text_status"] == "restricted"
    assert bib_parsed[0]["pdf_url"] is None
    assert bib_parsed[0]["content_availability"] == "abstract_only"

    ris_parsed = parse_bibliographic_records(content=ris_payload, fmt="ris")
    assert len(ris_parsed) == 1
    assert ris_parsed[0]["year"] == 2024
    assert ris_parsed[0]["full_text_status"] == "restricted"

    auth = register_user(client, email="bib@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = _make_project(client, hdr, topic="Sparse Quantized Edge Transformers")

    r_bib = client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={"format": "bibtex", "content": bibtex_payload},
    )
    assert r_bib.status_code == 201
    assert r_bib.json()["imported_count"] == 1

    r_ris = client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={"format": "ris", "content": ris_payload},
    )
    assert r_ris.status_code == 201
    assert r_ris.json()["imported_count"] == 1

    # Re-importing same BibTeX deduplicates cleanly
    r_dup = client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={"format": "auto", "content": bibtex_payload},
    )
    assert r_dup.status_code == 201
    assert r_dup.json()["imported_count"] == 0
    assert r_dup.json()["skipped_duplicates"] == 1

    # Discoverability via local corpus
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids={"bib-patel2025edge"}, off_topic_ids={"ris-chen2024battery"})
    disc = client.post(f"/api/projects/{pid}/discover", headers=hdr, json={"topic": "Sparse Quantized Edge Transformers"})
    assert disc.status_code == 200
    assert [p["paper_id"] for p in disc.json()["papers"]] == ["bib-patel2025edge"]


def test_12_to_17_automatic_pdf_indexing_idempotency_errors_and_embedding_failure(client: TestClient, monkeypatch):
    async def fake_emb(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_det_emb(t) for t in texts]

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_emb)

    auth = register_user(client, email="pdfidx@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = _make_project(client, hdr, topic="Clinical Edge Quantization")

    # Test 12, 13, 14: Automatic PDF extraction, DocumentChunk persistence, FAISS indexing, page preservation
    pdf_bytes = make_real_pdf_bytes(
        [
            "Abstract\nThis paper investigates clinical edge quantization latency on ARM Cortex-A72 hardware.",
            "3. Methodology\nWe quantize attention weights to INT4 using calibration histograms.",
            "5. Limitations\nSRAM overflow occurred above 4096 context tokens on embedded clinical nodes.",
        ]
    )
    up1 = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "local-pdf-1"},
        files={"file": ("edge_quant.pdf", pdf_bytes, "application/pdf")},
    )
    assert up1.status_code == 201, up1.text
    up1_json = up1.json()
    assert up1_json["ragIndexing"]["indexed"] is True
    assert up1_json["ragIndexing"]["status"] == "indexed"
    first_chunk_count = up1_json["ragIndexing"]["chunks_indexed"]
    assert first_chunk_count >= 3

    chunks_resp = client.get(f"/api/projects/{pid}/rag/chunks", headers=hdr, params={"paper_id": "local-pdf-1"})
    assert chunks_resp.status_code == 200
    chunks_data = chunks_resp.json()
    assert len(chunks_data["chunks"]) == first_chunk_count
    assert chunks_data["store_stats"]["total_vectors"] == first_chunk_count
    pages_seen = {c["page"] for c in chunks_data["chunks"]}
    assert {1, 2, 3}.issubset(pages_seen)

    # Test 14 continued: Retrieval preserves exact page citations
    rag_q = client.post(
        f"/api/projects/{pid}/rag/query",
        headers=hdr,
        json={"query": "SRAM overflow context tokens quantization", "top_k": 5},
    )
    assert rag_q.status_code == 200
    assert any(h.get("page") == 3 and "Limitations" in (h.get("section") or "") for h in rag_q.json()["chunks"])

    # Test 15: Re-uploading the exact same PDF is idempotent with zero duplicate chunks
    up_dup = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "local-pdf-1"},
        files={"file": ("edge_quant.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_dup.status_code == 201
    assert up_dup.json()["ragIndexing"]["status"] == "already_indexed"
    assert up_dup.json()["ragIndexing"]["chunks_indexed"] == first_chunk_count
    chunks_after_dup = client.get(f"/api/projects/{pid}/rag/chunks", headers=hdr, params={"paper_id": "local-pdf-1"}).json()
    assert len(chunks_after_dup["chunks"]) == first_chunk_count
    assert chunks_after_dup["store_stats"]["total_vectors"] == first_chunk_count

    # Uploaded PDF is immediately discoverable in local corpus discovery without separate import
    _mock_relevant_discovery_llm(monkeypatch, relevant_ids={"local-pdf-1"})
    disc = client.post(f"/api/projects/{pid}/discover", headers=hdr, json={"topic": "Clinical Edge Quantization"})
    assert disc.status_code == 200
    assert len(disc.json()["papers"]) == 1
    assert disc.json()["papers"][0]["paper_id"] == "local-pdf-1"
    assert disc.json()["papers"][0]["has_uploaded_pdf"] is True

    # Test 16: Empty, non-PDF, corrupted, and scanned PDFs handled safely
    empty_up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-empty"},
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty_up.status_code == 400

    non_pdf_up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-txt"},
        files={"file": ("notes.txt", b"plain text", "text/plain")},
    )
    assert non_pdf_up.status_code == 400

    corrupt_up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-corrupt"},
        files={"file": ("corrupt.pdf", b"%PDF-1.7\ngarbage-corrupted-xref", "application/pdf")},
    )
    assert corrupt_up.status_code == 422

    blank_doc = fitz.open()
    blank_doc.new_page()
    blank_bytes = blank_doc.tobytes()
    blank_doc.close()
    scan_up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-scanned"},
        files={"file": ("scanned.pdf", blank_bytes, "application/pdf")},
    )
    assert scan_up.status_code == 201
    assert scan_up.json()["file"]["isScanned"] is True
    assert scan_up.json()["ragIndexing"]["indexed"] is False
    assert scan_up.json()["ragIndexing"]["status"] == "skipped_scanned"

    # Test 17: Embedding-service failure preserves uploaded file & does NOT mark indexed
    async def fail_emb(self, texts: List[str], model: Optional[str] = None):
        raise LLMUnavailableError("Ollama embeddings offline")

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fail_emb)
    fail_up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-emb-fail"},
        files={"file": ("preserved.pdf", pdf_bytes, "application/pdf")},
    )
    assert fail_up.status_code == 201, fail_up.text
    fail_json = fail_up.json()
    assert fail_json["file"]["original_filename"] == "preserved.pdf"
    assert fail_json["ragIndexing"]["indexed"] is False
    assert fail_json["ragIndexing"]["status"] == "failed"

    files_list = client.get(f"/api/projects/{pid}/files", headers=hdr).json()["files"]
    assert any(f["paper_id"] == "p-emb-fail" for f in files_list)
    fail_chunks = client.get(f"/api/projects/{pid}/rag/chunks", headers=hdr, params={"paper_id": "p-emb-fail"}).json()["chunks"]
    assert fail_chunks == []


def test_18_user_ownership_and_project_isolation(client: TestClient, monkeypatch):
    async def fake_emb(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_det_emb(t) for t in texts]

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_emb)

    # User A uploads private PDF in Project A1 and Project A2
    u_a = register_user(client, email="usera@uni.edu")
    hdr_a = {"Authorization": f"Bearer {u_a['access_token']}"}
    pa1 = _make_project(client, hdr_a, title="User A Proj 1", topic="Edge Quantization")
    pa2 = _make_project(client, hdr_a, title="User A Proj 2", topic="Edge Quantization")

    pdf_a = make_real_pdf_bytes(["Abstract\nUser A private quantized clinical transformer dataset study."])
    assert client.post(
        "/api/files/upload",
        headers=hdr_a,
        data={"project_id": pa1, "paper_id": "ua-secret-pdf"},
        files={"file": ("ua_secret.pdf", pdf_a, "application/pdf")},
    ).status_code == 201

    # User B creates their own project and runs discovery
    u_b = register_user(client, email="userb@uni.edu")
    hdr_b = {"Authorization": f"Bearer {u_b['access_token']}"}
    pb1 = _make_project(client, hdr_b, title="User B Proj 1", topic="Edge Quantization")

    _mock_relevant_discovery_llm(monkeypatch, relevant_ids={"ua-secret-pdf"})
    disc_b = client.post(
        f"/api/projects/{pb1}/discover",
        headers=hdr_b,
        json={"topic": "Edge Quantization", "searchScope": "all"},
    )
    assert disc_b.status_code == 200
    assert disc_b.json()["papers"] == []  # Zero leakage from User A!

    # Project-scoped discovery for User A in pa2 does NOT see pa1 when searchScope="project"
    disc_a2_proj = client.post(
        f"/api/projects/{pa2}/discover",
        headers=hdr_a,
        json={"topic": "Edge Quantization", "searchScope": "project"},
    )
    assert disc_a2_proj.status_code == 200
    assert disc_a2_proj.json()["papers"] == []

    # User B vector query on User A project returns 403
    assert client.post(
        f"/api/projects/{pa1}/rag/query",
        headers=hdr_b,
        json={"query": "private quantized"},
    ).status_code == 403


def test_19_and_20_agent2_local_only_no_oa_download_and_schema_compat(client: TestClient, monkeypatch):
    # Ensure fetch_open_access_pdf is NEVER called when LOCAL_CORPUS_ONLY=True
    async def forbid_oa_fetch(*args, **kwargs):
        raise AssertionError("fetch_open_access_pdf must NOT be called in local-only mode!")

    monkeypatch.setattr("backend.app.agents.paper_analysis_agent.fetch_open_access_pdf", forbid_oa_fetch)

    async def fake_emb(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_det_emb(t) for t in texts]

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_emb)

    async def fake_llm(self, prompt: str, response_schema: Type[Any], **kwargs: Any):
        name = response_schema.__name__
        if name == "DiscoveryQueryPlan":
            return (
                DiscoveryQueryPlan(
                    classified_domain="Edge AI",
                    research_concepts=["quantization"],
                    synonyms=[],
                    search_queries=["edge quantization"],
                    recommended_sources=["Local Corpus"],
                    reasoning_summary="Local corpus discovery",
                ),
                _usage(),
            )
        if name == "DiscoveryRelevanceBatch":
            return (
                DiscoveryRelevanceBatch(
                    assessments=[
                        PaperRelevanceAssessment(
                            paper_id="local-with-pdf",
                            relevance_score=0.95,
                            relevance_label="highly_relevant",
                            relevance_explanation="Uploaded full-text local PDF matches edge quantization.",
                            recommend_select=True,
                        ),
                        PaperRelevanceAssessment(
                            paper_id="json-abs-only",
                            relevance_score=0.84,
                            relevance_label="relevant",
                            relevance_explanation="Imported abstract studies edge calibration.",
                            recommend_select=True,
                        ),
                    ],
                    corpus_observations="Found 2 local corpus items.",
                ),
                _usage(),
            )
        if name in ("LocalPaperAnalysisOutput", "GeminiPaperAnalysisOutput"):
            if "local-with-pdf" in prompt:
                return (
                    LocalPaperAnalysisOutput(
                        objective="Benchmark INT4 quantization on edge controllers.",
                        problem_statement="High activation memory.",
                        methodology="Per-channel INT4 quantization.",
                        algorithms=["INT4 Quantizer"],
                        dataset_name="Clinical Edge Suite",
                        dataset_size="Not reported",
                        dataset_domain="Clinical Edge",
                        datasets=["Clinical Edge Suite"],
                        metrics=["Latency"],
                        reported_results=["Latency improved 2.1x on Cortex-A72"],
                        reported_performance="2.1x latency speedup",
                        limitations=["Calibration sensitivity at 3-bit"],
                        future_work=["Mixed precision"],
                        conclusion="INT4 meets real-time clinical constraints.",
                        structure_sections_detected=["Abstract", "Results"],
                        evidence=[
                            GroundedEvidenceExtraction(
                                finding="Experimental Results",
                                page=2,
                                section="Results",
                                excerpt="Latency improved 2.1x on Cortex-A72 controllers with INT4 quantization.",
                            )
                        ],
                    ),
                    _usage(),
                )
            return (
                LocalPaperAnalysisOutput(
                    objective="Assess calibration drift on embedded sensors.",
                    problem_statement="Sensor drift.",
                    methodology="Abstract-only report.",
                    algorithms=[],
                    dataset_name="Not reported",
                    dataset_size="Not reported",
                    dataset_domain="Not reported",
                    datasets=[],
                    metrics=[],
                    reported_results=[],
                    reported_performance="Not reported",
                    limitations=["Calibration drift over 24 hours"],
                    future_work=[],
                    conclusion="Requires periodic recalibration.",
                    structure_sections_detected=["Abstract"],
                    evidence=[
                        GroundedEvidenceExtraction(
                            finding="Limitations",
                            page=None,
                            section="Abstract",
                            excerpt="Embedded clinical sensors exhibit calibration drift over 24 hours of deployment.",
                        )
                    ],
                    extraction_limitations="Abstract Only: full-text experimental details unavailable.",
                ),
                _usage(),
            )
        raise AssertionError(f"Unexpected schema: {name}")

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_llm)

    auth = register_user(client, email="agent2local@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = _make_project(client, hdr, topic="Edge Quantization")

    # Import metadata-with-pdf_url record (Agent 2 must NOT attempt OA download in local-only mode!)
    # plus an uploaded local PDF
    client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={
            "format": "json",
            "records": [
                {
                    "paper_id": "json-abs-only",
                    "title": "Embedded Clinical Sensor Calibration Study",
                    "authors": ["D. Lee"],
                    "year": 2025,
                    "url": "https://arxiv.org/abs/2501.99999",
                    "abstract": "Embedded clinical sensors exhibit calibration drift over 24 hours of deployment.",
                }
            ],
        },
    )
    pdf_bytes = make_real_pdf_bytes(
        [
            "Abstract\nWe investigate clinical edge quantization across hospital controllers.",
            "2. Results\nLatency improved 2.1x on Cortex-A72 controllers with INT4 quantization.",
        ]
    )
    client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "local-with-pdf"},
        files={"file": ("local_edge.pdf", pdf_bytes, "application/pdf")},
    )

    disc = client.post(f"/api/projects/{pid}/discover", headers=hdr, json={"topic": "Edge Quantization"})
    assert disc.status_code == 200
    o1 = disc.json()["output1"]
    assert o1["schema_version"] == "1.0.0"
    assert len(o1["papers"]) == 2

    ana = client.post(f"/api/projects/{pid}/analyze", headers=hdr, json={})
    assert ana.status_code == 200, ana.text
    o2 = ana.json()["output2"]
    assert o2["schema_version"] == "2.0.0"
    assert len(o2["papers"]) == 2
    by_id = {p["paper_id"]: p for p in o2["papers"]}
    assert by_id["local-with-pdf"]["document_status"] == "full_text"
    assert by_id["local-with-pdf"]["evidence"][0]["page"] == 2
    assert by_id["json-abs-only"]["document_status"] == "abstract_only"
    assert "External PDF Downloads Disabled" in by_id["json-abs-only"]["extraction_method"]
