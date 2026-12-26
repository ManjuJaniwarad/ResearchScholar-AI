"""Tests for PDF upload validation, scanned PDF detection, Ollama 503 enforcement, and 6-agent E2E pipeline."""

from __future__ import annotations

import hashlib
from typing import Any, List, Optional, Type

import fitz
from fastapi.testclient import TestClient

from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.schemas.analysis import GroundedEvidenceExtraction, LocalPaperAnalysisOutput
from backend.app.schemas.discovery import (
    DiscoveryQueryPlan,
    DiscoveryRelevanceBatch,
    PaperRelevanceAssessment,
)
from backend.app.schemas.gap_analysis import (
    GapSupportingQuoteRef,
    LocalClusterTheme,
    LocalGapCandidate,
    LocalGapSynthesisOutput,
    LocalGapTension,
    LocalSemanticAuditItem,
    LocalSemanticAuditOutput,
    ReportValidationAuditOutput,
)
from backend.app.tests.conftest import make_real_pdf_bytes, register_user


def _deterministic_embedding(text: str, dim: int = 32) -> List[float]:
    digest = hashlib.sha256((text or "").encode("utf-8")).digest()
    return [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(dim)]


def test_pdf_upload_validation_and_scanned_detection(client: TestClient):
    auth = register_user(client, email="pdf@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "PDF Validation Project", "research_topic": "Medical NLP"},
    ).json()
    pid = proj["id"]

    # Reject disguised non-PDF file (missing %PDF- magic header)
    fake_pdf = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-fake"},
        files={"file": ("malware.pdf", b"<html><body>not a pdf</body></html>", "application/pdf")},
    )
    assert fake_pdf.status_code == 400
    assert "%PDF-" in fake_pdf.json()["detail"]

    # Scanned/blank PDF detected cleanly without fabricating text
    doc = fitz.open()
    doc.new_page()
    blank_pdf_bytes = doc.tobytes()
    doc.close()

    scanned_resp = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-scan"},
        files={"file": ("scanned.pdf", blank_pdf_bytes, "application/pdf")},
    )
    assert scanned_resp.status_code == 201
    fmeta = scanned_resp.json()["file"]
    assert fmeta["isScanned"] is True
    assert fmeta["extractionStatus"] == "scanned_pdf"


def test_offline_ollama_returns_explicit_503(client: TestClient):
    auth = register_user(client, email="offline@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Offline LLM Project", "research_topic": "Graph Neural Networks"},
    ).json()

    resp = client.post(
        f"/api/projects/{proj['id']}/discover",
        headers=hdr,
        json={"topic": "Graph Neural Networks", "papersRequired": 5},
    )
    assert resp.status_code == 503
    detail = resp.json()["detail"]
    assert detail["code"] == "LLM_UNAVAILABLE"
    assert isinstance(detail.get("instructions"), list) and len(detail["instructions"]) >= 1


def test_full_6_agent_e2e_pipeline_rag_and_exports(client: TestClient, monkeypatch):
    auth = register_user(client, email="e2e@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}

    # 1. Create Project
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={
            "title": "Clinical Edge AI Review",
            "research_topic": "Clinical Edge AI Inference",
            "research_question": "Why do clinical edge neural networks fail under hardware memory limits?",
            "objectives": ["Assess quantization bottlenecks", "Evaluate multi-site generalization"],
            "year_min": 2020,
            "year_max": 2026,
            "paper_count_pref": 5,
        },
    ).json()
    project_id = proj["id"]

    # Mock live academic search to guarantee deterministic offline test execution
    sample_retrieved_papers = [
        {
            "paper_id": "openalex-w1001",
            "title": "Quantized Clinical Transformers on Low-Memory Edge Devices",
            "authors": ["A. Patel", "L. Chen"],
            "year": 2024,
            "doi": "10.1000/clinical.edge.2024",
            "abstract": (
                "We evaluate 4-bit quantized clinical transformers on ARM Cortex edge hardware. "
                "Accuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache."
            ),
            "source": "OpenAlex",
            "source_database": "OpenAlex",
            "verified_source_url": "https://doi.org/10.1000/clinical.edge.2024",
            "url": "https://doi.org/10.1000/clinical.edge.2024",
            "open_access_status": "gold",
            "full_text_status": "restricted",
            "pdf_url": None,
            "citation_count": 42,
            "venue": "Journal of Biomedical Informatics",
            "keywords": ["Edge AI", "Quantization", "Clinical NLP"],
            "content_availability": "abstract_only",
            "has_abstract": True,
            "has_open_pdf": False,
            "metadata_warnings": [],
        },
        {
            "paper_id": "arxiv-2405.00912",
            "title": "Federated ICU Triage Models Across Heterogeneous Hospitals",
            "authors": ["M. Gomez", "R. Nair"],
            "year": 2025,
            "doi": None,
            "abstract": (
                "Evaluated federated ICU triage across 3 hospitals using F1-score. "
                "Memory footprint exceeded 512MB Raspberry Pi limits during local calibration."
            ),
            "source": "arXiv",
            "source_database": "arXiv",
            "verified_source_url": "https://arxiv.org/abs/2405.00912",
            "url": "https://arxiv.org/abs/2405.00912",
            "open_access_status": "green",
            "full_text_status": "restricted",
            "pdf_url": None,
            "citation_count": 19,
            "venue": "arXiv Preprint",
            "keywords": ["Federated Learning", "ICU Triage"],
            "content_availability": "abstract_only",
            "has_abstract": True,
            "has_open_pdf": False,
            "metadata_warnings": ["DOI identifier missing"],
        },
    ]

    async def fake_federated_search(*args, **kwargs):
        return (
            list(sample_retrieved_papers),
            {"OpenAlex": {"status": "success", "count": 1}, "arXiv": {"status": "success", "count": 1}},
            ["OpenAlex", "arXiv"],
        )

    from backend.app.core.config import get_settings

    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "false")
    monkeypatch.setenv("ENABLE_EXTERNAL_ACADEMIC_APIS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "backend.app.agents.discovery_agent.execute_federated_search",
        fake_federated_search,
    )

    async def fake_generate_embeddings(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_deterministic_embedding(t) for t in texts]

    async def fake_generate_structured(
        self,
        prompt: str,
        response_schema: Type[Any],
        system_instruction: str = "",
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs: Any,
    ):
        usage = {
            "provider": "ollama",
            "model": "qwen2.5:7b-instruct",
            "latency_ms": 110,
            "prompt_tokens": 200,
            "output_tokens": 120,
            "total_tokens": 320,
        }
        name = response_schema.__name__
        if name == "DiscoveryQueryPlan":
            return (
                DiscoveryQueryPlan(
                    classified_domain="Clinical Edge AI",
                    research_concepts=["quantization", "edge hardware", "clinical inference"],
                    synonyms=["low-power neural networks"],
                    search_queries=["clinical edge AI inference quantization", "federated ICU edge hardware"],
                    recommended_sources=["OpenAlex", "arXiv"],
                    reasoning_summary="Planned targeted clinical edge hardware and quantization queries.",
                ),
                usage,
            )
        if name == "DiscoveryRelevanceBatch":
            return (
                DiscoveryRelevanceBatch(
                    assessments=[
                        PaperRelevanceAssessment(
                            paper_id="openalex-w1001",
                            relevance_score=0.94,
                            relevance_label="highly_relevant",
                            relevance_explanation="Directly evaluates 4-bit quantized clinical transformers under edge SRAM constraints.",
                            recommend_select=True,
                        ),
                        PaperRelevanceAssessment(
                            paper_id="arxiv-2405.00912",
                            relevance_score=0.89,
                            relevance_label="highly_relevant",
                            relevance_explanation="Directly measures ICU triage model memory exhaustion on edge hardware.",
                            recommend_select=True,
                        ),
                    ],
                    corpus_observations="Retrieved papers align closely with clinical edge hardware limits.",
                ),
                usage,
            )
        if name in ("LocalPaperAnalysisOutput", "GeminiPaperAnalysisOutput"):
            if "openalex-w1001" in prompt:
                return (
                    LocalPaperAnalysisOutput(
                        objective="Evaluate 4-bit quantized clinical transformers on ARM Cortex edge devices.",
                        problem_statement="High memory consumption blocks edge deployment.",
                        methodology="Post-training 4-bit integer quantization benchmarked on ARM Cortex.",
                        algorithms=["4-bit Quantized Transformer"],
                        dataset_name="MIMIC-IV Multi-Site",
                        dataset_size="Not reported",
                        dataset_domain="Clinical Critical Care",
                        datasets=["MIMIC-IV Multi-Site"],
                        metrics=["Accuracy"],
                        reported_results=["Accuracy dropped 6.2% under ICU multi-site shift"],
                        reported_performance="Accuracy dropped 6.2% under shift",
                        limitations=["Accuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache."],
                        future_work=["Explore mixed-precision adapter calibration."],
                        conclusion="Low-bit edge quantization trades robustness under multi-site shift.",
                        structure_sections_detected=["Abstract", "Methodology", "Limitations"],
                        evidence=[
                            GroundedEvidenceExtraction(
                                finding="Limitations",
                                page=2,
                                section="Limitations",
                                excerpt="Accuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache.",
                            )
                        ],
                    ),
                    usage,
                )
            return (
                LocalPaperAnalysisOutput(
                    objective="Evaluate federated ICU triage models on embedded hardware.",
                    problem_statement="Hospital memory bottlenecks block edge calibration.",
                    methodology="Federated averaging across 3 hospitals evaluated by F1-score.",
                    algorithms=["FedAvg"],
                    dataset_name="3-Hospital ICU Cohort",
                    dataset_size="3 hospitals",
                    dataset_domain="Clinical Critical Care",
                    datasets=["3-Hospital ICU Cohort"],
                    metrics=["F1-score"],
                    reported_results=["Memory footprint exceeded 512MB Raspberry Pi limits during local calibration."],
                    reported_performance="Exceeds 512MB RAM on local calibration",
                    limitations=["Memory footprint exceeded 512MB Raspberry Pi limits during local calibration."],
                    future_work=["Investigate gradient checkpointing."],
                    conclusion="Edge calibration requires sub-512MB optimization.",
                    structure_sections_detected=["Abstract"],
                    evidence=[
                        GroundedEvidenceExtraction(
                            finding="Limitations",
                            page=None,
                            section="Abstract",
                            excerpt="Memory footprint exceeded 512MB Raspberry Pi limits during local calibration.",
                        )
                    ],
                ),
                usage,
            )
        if name in ("LocalGapSynthesisOutput", "GeminiGapSynthesisOutput"):
            return (
                LocalGapSynthesisOutput(
                    is_evidence_sufficient=True,
                    sufficiency_level="sufficient",
                    sufficiency_message="Corpus contains 2 substantive papers with verified hardware memory limitations.",
                    sufficiency_recommendation="Proceed to verification and researcher review.",
                    themes=[
                        LocalClusterTheme(
                            cluster_id="cl-001",
                            theme="Edge SRAM & Memory Ceiling",
                            name="Embedded Memory Constraints",
                            description="Both studies experience hardware memory degradation on edge nodes.",
                            affected_paper_ids=["openalex-w1001", "arxiv-2405.00912"],
                        )
                    ],
                    tensions=[
                        LocalGapTension(
                            conflict_type="Performance vs Practicality Trade-off",
                            topic="Quantization vs Federated Calibration",
                            paper_ids=["openalex-w1001", "arxiv-2405.00912"],
                            observation_a="4-bit quantization fits SRAM but drops 6.2% accuracy under multi-site shift.",
                            observation_b="Unquantized federated calibration preserves adaptation but exceeds 512MB RAM.",
                            comparability_basis="Clinical edge ICU setting",
                            implication="Neither approach simultaneously solves multi-site accuracy and sub-512MB SRAM constraints.",
                        )
                    ],
                    gaps=[
                        LocalGapCandidate(
                            gap_id="gap-001",
                            title="Joint Multi-Site Calibration Under Sub-512MB Edge Memory Ceilings",
                            gap_type="Hardware-Accuracy Trade-off Gap",
                            is_speculative=False,
                            gap_category="Evidence-Supported Gap",
                            description="Quantization harms cross-hospital accuracy while unquantized local calibration exceeds 512MB RAM.",
                            why_gap_exists="Current methods isolate compression from federated site adaptation.",
                            research_significance="Essential for bedside clinical deployment.",
                            scope_relevance="directly_relevant",
                            scope_relevance_explanation="Directly answers why clinical edge networks fail under memory limits.",
                            affected_paper_ids=["openalex-w1001", "arxiv-2405.00912"],
                            relevant_limitations=["Accuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache."],
                            supporting_evidence=[
                                GapSupportingQuoteRef(
                                    paper_id="openalex-w1001",
                                    finding="Limitations",
                                    excerpt="Accuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache.",
                                    page=2,
                                    section="Limitations",
                                    relevance="Demonstrates robustness degradation under SRAM quantization.",
                                ),
                                GapSupportingQuoteRef(
                                    paper_id="arxiv-2405.00912",
                                    finding="Limitations",
                                    excerpt="Memory footprint exceeded 512MB Raspberry Pi limits during local calibration.",
                                    page=None,
                                    section="Abstract",
                                    relevance="Demonstrates RAM ceiling during local calibration.",
                                ),
                            ],
                            evidence_strength="strong",
                            evidence_strength_rationale="Supported by two directly grounded corpus excerpts.",
                            potential_methodology="Memory-bounded mixed-precision LoRA adaptation benchmarked across ICU sites.",
                            future_directions=["Profile peak SRAM during adapter calibration."],
                            proposed_research_questions=[
                                "Can mixed-precision LoRA keep calibration under 512MB without losing >2% cross-site accuracy?"
                            ],
                            proposed_objectives=[
                                "Benchmark memory-bounded clinical adapter calibration on embedded ARM targets."
                            ],
                        )
                    ],
                    objectives_summary="Studies target quantized clinical transformers and federated ICU triage.",
                    methodologies_summary="4-bit quantization and FedAvg compared.",
                    datasets_summary="MIMIC-IV and 3-Hospital ICU Cohort.",
                    metrics_summary="Accuracy and F1-score.",
                    results_summary="6.2% accuracy drop vs 512MB memory overflow.",
                    consensus_findings="Hardware memory ceilings strictly constrain clinical edge adaptation.",
                    executive_summary="Clinical edge AI struggles between SRAM ceilings and multi-site robustness.",
                    overall_conclusion="Grounded evidence supports memory-bounded adaptive clinical inference.",
                ),
                usage,
            )
        if name in ("LocalSemanticAuditOutput", "GeminiSemanticAuditOutput"):
            return (
                LocalSemanticAuditOutput(
                    audited_claims=[
                        LocalSemanticAuditItem(
                            claim_id="gap-001",
                            overstates_source=False,
                            rq_beyond_evidence=False,
                            unrelated_evidence=False,
                            rationale="Claim accurately reflects both cited limitations.",
                        )
                    ]
                ),
                usage,
            )
        if name == "ReportValidationAuditOutput":
            return (
                ReportValidationAuditOutput(
                    overall_assessment="All 13 sections, citations, and RQ/RO traceability links verified cleanly.",
                    section_alignment_ok=True,
                    citation_integrity_ok=True,
                    rq_ro_traceability_ok=True,
                    issues=[],
                ),
                usage,
            )
        raise AssertionError(f"Unexpected schema {name}")

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_generate_structured)
    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_generate_embeddings)

    # 2. Run Agent 1 Discovery
    disc_resp = client.post(
        f"/api/projects/{project_id}/discover",
        headers=hdr,
        json={
            "topic": "Clinical Edge AI Inference",
            "papersRequired": 5,
            "preferredSources": ["OpenAlex", "arXiv"],
        },
    )
    assert disc_resp.status_code == 200, disc_resp.text
    disc_data = disc_resp.json()
    assert len(disc_data["papers"]) == 2
    assert disc_data["output1"]["schema_version"] == "1.0.0"

    # Toggle selection persisted in DB
    sel_resp = client.post(
        f"/api/projects/{project_id}/papers/selection",
        headers=hdr,
        json={"selections": [{"paper_id": "openalex-w1001", "is_selected": True}, {"paper_id": "arxiv-2405.00912", "is_selected": True}]},
    )
    assert sel_resp.status_code == 200
    assert sel_resp.json()["selected_count"] == 2

    # Save/bookmark toggle
    save_resp = client.post(
        f"/api/projects/{project_id}/papers/save",
        headers=hdr,
        json={"paper_id": "openalex-w1001", "is_saved": True, "tags": ["Edge"]},
    )
    assert save_resp.status_code == 200 and save_resp.json()["is_saved"] is True
    assert len(client.get("/api/saved-papers", headers=hdr).json()["papers"]) == 1

    # 3. Upload Real Multi-Page PDF for Paper 1
    pdf_bytes = make_real_pdf_bytes(
        [
            "Abstract\nWe evaluate 4-bit quantized clinical transformers on ARM Cortex edge hardware.",
            "3. Limitations\nAccuracy dropped 6.2% under ICU multi-site shift due to limited SRAM cache.",
        ]
    )
    up_resp = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": project_id, "paper_id": "openalex-w1001"},
        files={"file": ("clinical_edge.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_resp.status_code == 201
    assert up_resp.json()["file"]["pageCount"] == 2

    # 4. Run Agent 2 Paper Analysis (auto-indexes into FAISS RAG)
    ana_resp = client.post(
        f"/api/projects/{project_id}/analyze",
        headers=hdr,
        json={"customInstructions": "Focus on edge memory limits"},
    )
    assert ana_resp.status_code == 200, ana_resp.text
    ana_data = ana_resp.json()
    assert ana_data["output2"]["schema_version"] == "2.0.0"
    assert len(ana_data["analyses"]) == 2
    p1 = next(a for a in ana_data["analyses"] if a["paper_id"] == "openalex-w1001")
    assert p1["document_status"] == "full_text"
    assert p1["evidence"][0]["page"] == 2

    # Confirm RAG chunks persisted & FAISS store populated
    chunks_resp = client.get(f"/api/projects/{project_id}/rag/chunks", headers=hdr)
    assert chunks_resp.status_code == 200
    assert len(chunks_resp.json()["chunks"]) >= 2
    assert chunks_resp.json()["store_stats"]["total_vectors"] >= 2

    # 5. Run Agent 3 Research Gap Analysis
    gap_resp = client.post(
        f"/api/projects/{project_id}/gap-analysis",
        headers=hdr,
        json={},
    )
    assert gap_resp.status_code == 200, gap_resp.text
    gap_data = gap_resp.json()
    assert gap_data["output3"]["schema_version"] == "3.0.0"
    assert len(gap_data["candidateGaps"]) == 1

    # 6. Run Agent 4 Evidence Verification
    ver_resp = client.post(
        f"/api/projects/{project_id}/verify-evidence",
        headers=hdr,
        json={},
    )
    assert ver_resp.status_code == 200, ver_resp.text
    ver_data = ver_resp.json()
    assert ver_data["verification"]["auto_approved"] is False
    assert ver_data["verification"]["summary"]["high_severity_count"] == 0

    # 7. Run Agent 6 Report Validation Agent
    val6_resp = client.post(
        f"/api/projects/{project_id}/validate-report",
        headers=hdr,
        json={},
    )
    assert val6_resp.status_code == 200, val6_resp.text
    val6_data = val6_resp.json()
    assert val6_data["reportValidation"]["summary"]["sections_verified"] == 13
    assert val6_data["reportValidation"]["checklist"]["all_13_sections_present"] is True
    assert val6_data["reportValidation"]["auto_approved"] is False

    # 8. Save Human Research Validation Decisions
    save_val = client.put(
        f"/api/projects/{project_id}/validation",
        headers=hdr,
        json={
            "output3_fingerprint": "testfp1234",
            "claim_verifications": {"gap-001": {"status": "supported", "note": "Verified on page 2."}},
            "gap_reviews": {"gap-001": {"decision": "approved", "note": "Strong synthesis"}},
            "rq_alignments": {"gap-001": {"alignment": "strong"}},
            "completeness_checklist": {"scope_checked": True},
            "reviewer_notes": "Approved after manual inspection.",
        },
    )
    assert save_val.status_code == 200
    assert save_val.json()["validation"]["overall_status"] == "approved"

    # 9. Generate 13-Section Academic Report (Agent 5) + Export PDF/DOCX/MD/JSON
    rep_resp = client.post(
        f"/api/projects/{project_id}/reports/generate",
        headers=hdr,
        json={"targetVenue": "JAMIA"},
    )
    assert rep_resp.status_code == 201, rep_resp.text
    report = rep_resp.json()["report"]
    assert len(report["document_model"]["tableOfContents"]) == 13

    report_id = report["id"]
    md_exp = client.get(f"/api/reports/{report_id}/export?format=markdown", headers=hdr)
    assert md_exp.status_code == 200 and "## 13. References" in md_exp.text

    json_exp = client.get(f"/api/reports/{report_id}/export?format=json", headers=hdr)
    assert json_exp.status_code == 200 and json_exp.json()["schema_version"] == "3.0.0"

    docx_exp = client.get(f"/api/reports/{report_id}/export?format=docx", headers=hdr)
    assert docx_exp.status_code == 200 and docx_exp.content[:2] == b"PK"

    pdf_exp = client.get(f"/api/reports/{report_id}/export?format=pdf", headers=hdr)
    assert pdf_exp.status_code == 200 and pdf_exp.content[:5] == b"%PDF-"

    # 10. Verify Full Project Hydration + Multi-Agent History Preserves Everything
    detail = client.get(f"/api/projects/{project_id}", headers=hdr).json()
    assert detail["project"]["status"] == "completed"
    assert len(detail["papers"]) == 2
    assert len(detail["analyses"]) == 2
    assert len(detail["reports"]) == 1
    assert detail["validation"]["overall_status"] == "approved"

    hist = client.get("/api/history", headers=hdr, params={"project_id": project_id})
    assert hist.status_code == 200
    assert hist.json()["summary"]["total_agent_executions"] >= 5


def test_phase2_pdf_boilerplate_cleaning_and_no_metadata_fabrication(monkeypatch):
    import asyncio
    from backend.app.agents.paper_analysis_agent import ResearchPaperAnalysisAgent
    from backend.app.services.pdf_service import clean_page_text, _strip_repeated_running_headers_footers

    raw = "\n".join(
        [
            "The template is designed for, but not limited to, six authors.",
            "No use, distribution or reproduction is permitted which does not comply with these terms.",
            "Author to whom correspondence should be addressed.",
            "Our model achieved 94.1% accuracy on the held-out validation cohort.",
        ]
    )
    cleaned = clean_page_text(raw)
    assert "template is designed" not in cleaned.lower()
    assert "no use, distribution" not in cleaned.lower()
    assert "correspondence should be addressed" not in cleaned.lower()
    assert "94.1% accuracy" in cleaned

    pages = _strip_repeated_running_headers_footers(
        [
            {"pageNumber": 1, "text": "Journal of AI Research Vol 12\nIntroduction text page 1."},
            {"pageNumber": 2, "text": "Journal of AI Research Vol 12\nExperimental setup text page 2."},
        ]
    )
    assert "Journal of AI Research" not in pages[0]["text"]
    assert "Introduction text page 1." in pages[0]["text"]

    async def fake_llm(self, prompt: str, response_schema, **kwargs):
        return (
            LocalPaperAnalysisOutput(
                objective="Test objective from abstract.",
                problem_statement="Test problem.",
                methodology="Test methodology.",
                algorithms=["Transformer"],
                dataset_name="Not reported",
                dataset_size="Not reported",
                dataset_domain="Not reported",
                datasets=[],
                metrics=["threshold", "Accuracy"],
                reported_results=["80% of data for training and 20% for testing"],
                reported_performance="80% of data for training and 20% for testing",
                limitations=["Copyright © 2025 All rights reserved"],
                future_work=[],
                conclusion="Test conclusion.",
                structure_sections_detected=["Abstract"],
                evidence=[
                    GroundedEvidenceExtraction(
                        finding="Research Objective",
                        page=None,
                        section="Abstract",
                        excerpt="Completely fabricated quote not present anywhere in source text at all.",
                    )
                ],
            ),
            {"prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_llm)
    agent = ResearchPaperAnalysisAgent()
    res = asyncio.run(
        agent.run(
            output1_payload={
                "project_id": "proj-phase2-test",
                "research_topic": "Clinical NLP",
                "papers": [
                    {
                        "paper_id": "p-nometa",
                        "title": "Clinical Entity Normalization Study",
                        "abstract": "We evaluate clinical entity normalization across hospital triage notes without reported splits.",
                        "authors": [],
                        "year": None,
                        "source": None,
                        "venue": None,
                    }
                ],
            },
            index_rag=False,
        )
    )
    rec = res.output["analyses"][0]
    assert rec["authors"] == []
    assert rec["year"] is None
    assert rec["source"] is None
    assert rec["venue"] is None
    assert rec["evidence"] == []  # No synthetic objective fallback when verification fails
    assert rec["reported_performance"] == "Not reported"
    assert rec["reported_results"] == []
    assert "threshold" not in [m.lower() for m in rec["metrics"]]
    assert rec["limitations"] == []


def test_phase2_report_service_nd_year_and_unverified_candidate_alignment():
    from backend.app.services.report_service import (
        build_academic_report_document_model,
        generate_docx_bytes,
        generate_markdown_report,
        generate_pdf_bytes,
    )

    sample_output3 = {
        "schema_version": "3.0.0",
        "project_id": "rs-py-g4",
        "research_topic": "Quantum Error Correction",
        "research_question": "What limits surface-code decoder latency?",
        "evidence_sufficiency": {
            "is_sufficient": False,
            "can_generate_preliminary_report": True,
            "sufficiency_level": "limited",
            "message": "0 full-text PDFs analyzed; abstract-only preliminary evidence.",
        },
        "corpus_coverage": {
            "totalPapers": 1,
            "fullTextCount": 0,
            "abstractOnlyCount": 1,
            "totalEvidenceClaims": 0,
            "publicationYearSpan": "n.d.",
            "domainsRepresented": ["Quantum Computing"],
        },
        "papers_analysed": [
            {
                "paper_id": "q-nd-1",
                "title": "Surface Code Latency Study",
                "authors": [],
                "year": None,
                "document_status": "abstract_only",
                "objective": "Measure surface-code decoder latency.",
                "key_algorithms": ["MWPM"],
                "primary_dataset": "Sycamore Simulation",
                "evaluation_metrics": ["Decoder Latency"],
                "reported_performance": "Not reported",
                "reported_limitations_count": 1,
            }
        ],
        "candidate_research_gaps": [
            {
                "gap_id": "gap-001",
                "title": "Unverified Decoder Scaling Gap",
                "gap_type": "Latency",
                "gap_category": "Unverified Candidate (Requires Review)",
                "is_speculative": False,
                "description": "Surface-code decoding latency remains unverified without full-text confirmation.",
                "why_gap_exists": "Abstract-only limitation statement without verified full-text excerpt.",
                "affected_paper_ids": ["q-nd-1"],
                "supporting_evidence": [],
                "evidence_strength": "weak",
                "evidence_strength_label": "Limited evidence",
                "evidence_strength_rationale": "Zero verified supporting quotes confirmed.",
                "proposed_research_questions": ["RQ1: How does decoder latency scale on large code distances?"],
                "proposed_objectives": ["RO1: Benchmark MWPM latency on full-text protocols."],
            }
        ],
        "references": [
            {
                "index": 1,
                "paper_id": "q-nd-1",
                "citation_text": "[1] Author(s) not listed, \"Surface Code Latency Study,\" n.d.",
                "document_status": "abstract_only",
                "verified_evidence_citations": 0,
            }
        ],
    }

    model = build_academic_report_document_model(sample_output3)
    assert "Preliminary Synthesis:" in model["executiveSummary"]["mainFindings"]
    assert len(model["identifiedResearchGaps"]) == 1
    assert len(model["evidenceSupportedGaps"]) == 0
    assert len(model["unverifiedCandidates"]) == 1
    assert len(model["futureResearchDirections"]["speculativeOpportunities"]) == 0
    assert model["evidenceTables"][0]["gapCategory"] == "Unverified Candidate (Requires Review)"
    assert model["evidenceTables"][0]["evidenceStrengthLabel"] == "Limited evidence"
    assert model["comparativeAnalysis"]["paperRows"][0]["year_display"] == "n.d."

    md = generate_markdown_report(sample_output3)
    assert "Surface Code Latency Study (n.d.)" in md
    assert "Preliminary Synthesis:" in md
    assert "Unknown Author" not in md

    docx_bytes = generate_docx_bytes(sample_output3)
    assert len(docx_bytes) > 1000
    pdf_bytes = generate_pdf_bytes(sample_output3)
    assert len(pdf_bytes) > 1000


