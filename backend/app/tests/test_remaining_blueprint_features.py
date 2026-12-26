"""Comprehensive verification tests for final blueprint capabilities:
- Agent 6 report validation persistence
- Agent 4 audit_summary output
- Academic search HTTP 429 retry & exhaustion handling
- Agent 2 per-paper failure isolation, LLMUnavailableError propagation, and >46k map-reduce chunking
- Agent 3 compact multi-paper synthesis digest on >44k corpora
- Inline PDF view & extracted page reader endpoints with ownership checks
- Optional Tesseract OCR fallback & graceful scanned PDF fallback
- Unified Python 6-agent pipeline (start -> AWAITING_HUMAN_VALIDATION -> continue -> COMPLETED, cancel, retry)
- SHA-256 verified MongoDB + files backup & restore utility
"""

from __future__ import annotations

import asyncio
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.agents.discovery_agent import AcademicDiscoveryAgent
from backend.app.agents.evidence_verification_agent import EvidenceVerificationAgent
from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent
from backend.app.agents.paper_analysis_agent import ResearchPaperAnalysisAgent
from backend.app.core.database import get_mongo_manager
from backend.app.llm.exceptions import LLMExecutionError, LLMUnavailableError
from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.orchestration import pipeline_runner
from backend.app.schemas.analysis import GeminiPaperAnalysisOutput, GroundedEvidenceExtraction
from backend.app.schemas.discovery import DiscoveryQueryPlan, DiscoveryRelevanceBatch, PaperRelevanceAssessment
from backend.app.schemas.gap_analysis import (
    GeminiClusterTheme,
    GeminiGapCandidate,
    GeminiGapSynthesisOutput,
    GeminiSemanticAuditOutput,
    GapSupportingQuoteRef,
    ReportValidationAuditOutput,
)
from backend.app.services.academic_search_service import _http_get_with_retry
from backend.app.services.pdf_service import extract_pdf_from_bytes
from backend.app.tests.conftest import make_real_pdf_bytes, register_user
from backend.scripts.backup_restore import create_backup_archive, restore_backup_archive


def _minimal_output3(project_id: str) -> dict:
    gap = {
        "gap_id": "gap-001",
        "title": "Cross-hospital calibration drift",
        "description": "External hospital calibration remains uneven across scanners.",
        "gap_type": "Empirical Evaluation Gap",
        "gap_category": "Evidence-Supported Gap",
        "evidence_strength": "strong",
        "evidence_strength_label": "Strong evidence",
        "affected_paper_ids": ["p-1"],
        "supporting_papers": [{"paper_id": "p-1", "title": "Hospital Drift Study"}],
        "supporting_evidence": [
            {
                "paper_id": "p-1",
                "finding": "Experimental Results",
                "page": 1,
                "section": "Results",
                "excerpt": "Expected calibration error doubled under external hospital scanner validation cohorts.",
                "evidence_status": "verbatim_pdf",
                "verification_status": "full_text_verified",
            }
        ],
        "proposed_research_questions": ["How does test-time temperature scaling stabilize multi-site ECE?"],
        "proposed_objectives": ["Benchmark post-hoc recalibration across external clinical cohorts."],
    }
    return {
        "schema_version": "3.0.0",
        "project_id": project_id,
        "research_topic": "Clinical Calibration Drift",
        "research_question": "How do imaging models degrade across external hospitals?",
        "papers_analysed": [
            {
                "paper_id": "p-1",
                "title": "Hospital Drift Study",
                "authors": ["A. Patel"],
                "year": 2025,
                "doi": "10.1000/drift.2025",
                "abstract": "Expected calibration error doubled under external hospital scanner validation cohorts.",
                "source": "OpenAlex",
            }
        ],
        "candidate_research_gaps": [gap],
        "identified_research_gaps": [gap],
        "cross_paper_tensions": [],
        "evidence_sufficiency": {
            "is_sufficient": True,
            "sufficiency_level": "sufficient",
            "message": "Sufficient evidence.",
        },
    }


def _minimal_output2(project_id: str) -> dict:
    return {
        "schema_version": "2.0.0",
        "project_id": project_id,
        "research_topic": "Clinical Calibration Drift",
        "papers": [
            {
                "paper_id": "p-1",
                "title": "Hospital Drift Study",
                "authors": ["A. Patel"],
                "year": 2025,
                "document_status": "full_text",
                "objective": "Measure multi-site ECE stability.",
                "methodology": "Evaluated ResNet-50 across 3 hospitals.",
                "algorithms": ["ResNet-50"],
                "datasets": ["MultiSite-CXR"],
                "metrics": ["ECE"],
                "reported_performance": "ECE 0.14 external",
                "limitations": ["Expected calibration error doubled under external hospital scanner validation cohorts."],
                "future_work": ["Test adaptive recalibration."],
                "conclusion": "External validation exposes calibration shift.",
                "evidence": [
                    {
                        "finding": "Experimental Results",
                        "page": 1,
                        "section": "Results",
                        "excerpt": "Expected calibration error doubled under external hospital scanner validation cohorts.",
                    }
                ],
            }
        ],
    }


def test_agent6_report_validation_persists_across_validation_and_project_endpoints(client: TestClient, monkeypatch):
    async def fake_struct(self, prompt, response_schema, **kwargs):
        return (
            ReportValidationAuditOutput(
                overall_assessment="All 13 sections coherent; awaiting researcher approval.",
                section_alignment_ok=True,
                citation_integrity_ok=True,
                rq_ro_traceability_ok=True,
                issues=[],
            ),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 5, "prompt_tokens": 20, "output_tokens": 10, "total_tokens": 30},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)

    auth = register_user(client, email="agent6-persist@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Agent 6 Persistence", "research_topic": "Clinical Calibration Drift"},
    ).json()["id"]

    output3 = _minimal_output3(pid)
    output2 = _minimal_output2(pid)

    gen = client.post(
        f"/api/projects/{pid}/reports/generate",
        headers=hdr,
        json={"output3Payload": output3, "output2Payload": output2},
    )
    assert gen.status_code == 201, gen.text
    report_obj = gen.json()["report"]

    val_rep = client.post(
        f"/api/projects/{pid}/validate-report",
        headers=hdr,
        json={
            "reportId": report_obj["id"],
            "output3Payload": output3,
            "output2Payload": output2,
            "documentModel": report_obj["document_model"],
        },
    )
    assert val_rep.status_code == 200, val_rep.text
    payload = val_rep.json()["reportValidation"]
    assert payload["auto_approved"] is False

    saved_val = client.get(f"/api/projects/{pid}/validation", headers=hdr)
    assert saved_val.status_code == 200
    assert saved_val.json()["exists"] is True
    rep_res = saved_val.json()["validation"]["report_validation_result"]
    assert rep_res is not None
    assert rep_res["checklist"]["all_13_sections_present"] is True
    assert rep_res["auto_approved"] is False

    proj_detail = client.get(f"/api/projects/{pid}", headers=hdr)
    assert proj_detail.status_code == 200
    assert proj_detail.json()["validation"]["report_validation_result"]["validation_status"] == rep_res["validation_status"]


@pytest.mark.asyncio
async def test_agent4_emits_populated_audit_summary(monkeypatch):
    async def fake_struct(self, prompt, response_schema, **kwargs):
        return (
            GeminiSemanticAuditOutput(audited_claims=[]),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 5, "prompt_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)
    agent = EvidenceVerificationAgent()
    res = await agent.run(
        output3_payload=_minimal_output3("proj-a4"),
        output2_payload=_minimal_output2("proj-a4"),
        uploaded_files_map={
            "p-1": {
                "extractionStatus": "full_text",
                "pages": [{"pageNumber": 1, "text": "Expected calibration error doubled under external hospital scanner validation cohorts."}],
                "fullText": "Expected calibration error doubled under external hospital scanner validation cohorts.",
            }
        },
    )
    assert res.output["auto_approved"] is False
    assert isinstance(res.output["audit_summary"], str)
    assert "Audited 1 gap(s)" in res.output["audit_summary"]
    assert "Auto-approval disabled" in res.output["audit_summary"]


@pytest.mark.asyncio
async def test_http_get_with_retry_handles_429_recovery_and_exhaustion(monkeypatch):
    async def instant_sleep(_delay: float):
        return None

    monkeypatch.setattr("backend.app.services.academic_search_service.asyncio.sleep", instant_sleep)

    attempts = {"count": 0}

    def recovering_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(429, headers={"Retry-After": "0.2"}, json={"error": "rate_limited"})
        return httpx.Response(200, json={"results": [{"ok": True}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(recovering_handler)) as c1:
        resp = await _http_get_with_retry(c1, "https://api.example.org/works", provider_name="OpenAlex", max_attempts=3)
        assert resp.status_code == 200
        assert attempts["count"] == 3

    def always_429_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "0.2"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(always_429_handler)) as c2:
        with pytest.raises(RuntimeError, match="RATE_LIMITED"):
            await _http_get_with_retry(c2, "https://api.example.org/works", provider_name="Semantic Scholar", max_attempts=2)


@pytest.mark.asyncio
async def test_agent2_isolates_single_paper_failure_propagates_unavailable_and_runs_long_pdf_map_reduce(monkeypatch):
    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "true")
    from backend.app.core.config import get_settings

    get_settings.cache_clear()

    # 1) Single-paper LLMExecutionError is isolated without aborting valid papers
    async def mixed_failure_struct(self, prompt, response_schema, **kwargs):
        if "broken-paper" in prompt:
            raise LLMExecutionError("Malformed JSON returned for single paper")
        return (
            GeminiPaperAnalysisOutput(
                objective="Validate edge quantization.",
                problem_statement="INT4 accuracy drops.",
                methodology="Evaluated mixed-precision PTQ.",
                algorithms=["INT4-PTQ"],
                dataset_name="ImageNet",
                datasets=["ImageNet"],
                metrics=["Top-1 Accuracy"],
                reported_performance="74.2% Top-1",
                limitations=["Activation outliers degrade 4-bit accuracy without per-channel scaling."],
                future_work=["Investigate dynamic clipping."],
                conclusion="Mixed precision stabilizes 4-bit quantization.",
                evidence=[
                    GroundedEvidenceExtraction(
                        finding="Limitations",
                        page=1,
                        section="Limitations",
                        excerpt="Activation outliers degrade 4-bit accuracy without per-channel scaling across deployment hardware.",
                    )
                ],
            ),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 8, "prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", mixed_failure_struct)
    agent = ResearchPaperAnalysisAgent()
    res = await agent.run(
        output1_payload={
            "project_id": "p-iso",
            "research_topic": "Edge Quantization",
            "papers": [
                {
                    "paper_id": "broken-paper",
                    "title": "Broken Paper",
                    "abstract": "Activation outliers degrade 4-bit accuracy without per-channel scaling across deployment hardware.",
                },
                {
                    "paper_id": "good-paper",
                    "title": "Good Paper",
                    "abstract": "Activation outliers degrade 4-bit accuracy without per-channel scaling across deployment hardware.",
                },
            ],
        },
        index_rag=False,
    )
    recs = {r["paper_id"]: r for r in res.output["papers"]}
    assert recs["broken-paper"]["analysis_status"] == "failed"
    assert recs["good-paper"]["analysis_status"] == "partial_abstract_only"
    assert any("broken-paper" in w for w in res.warnings)

    # 2) LLMUnavailableError propagates immediately
    async def offline_struct(self, prompt, response_schema, **kwargs):
        raise LLMUnavailableError("Ollama daemon offline")

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", offline_struct)
    with pytest.raises(LLMUnavailableError):
        await agent.run(
            output1_payload={
                "project_id": "p-off",
                "research_topic": "Edge Quantization",
                "papers": [
                    {
                        "paper_id": "p-one",
                        "title": "Offline Paper",
                        "abstract": "Sufficient abstract text length exceeding twenty-five characters here.",
                    }
                ],
            },
            index_rag=False,
        )

    # 3) >46k char multi-page full text uses map-reduce extraction across multiple windows
    window_prompts: List[str] = []

    async def map_reduce_struct(self, prompt, response_schema, **kwargs):
        window_prompts.append(prompt)
        idx = len(window_prompts)
        return (
            GeminiPaperAnalysisOutput(
                objective="Benchmark long-context memory scaling." if idx == 1 else "Not reported",
                problem_statement="KV cache grows linearly.",
                methodology="Evaluated paged attention windows.",
                algorithms=[f"Algo-W{idx}"],
                datasets=[f"DS-W{idx}"],
                metrics=[f"Metric-W{idx}"],
                reported_performance=f"Window {idx} latency 12ms",
                limitations=[f"Window {idx} observed KV-cache memory fragmentation on 64k sequences."],
                future_work=[f"Explore sparse block eviction W{idx}."],
                conclusion="Paged KV blocks reduce peak VRAM.",
                structure_sections_detected=[f"Section-W{idx}"],
                evidence=[
                    GroundedEvidenceExtraction(
                        finding="Methodology",
                        page=1 if idx == 1 else 3,
                        section="Methodology",
                        excerpt="Paged attention partitions KV cache blocks dynamically to prevent contiguous VRAM fragmentation across long documents.",
                    )
                ],
            ),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 10, "prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", map_reduce_struct)
    filler_a = "Paged attention partitions KV cache blocks dynamically to prevent contiguous VRAM fragmentation across long documents. " * 240
    filler_b = "Sparse block eviction reduces memory bandwidth stalls during autoregressive long-sequence decoding loops. " * 240
    pages = [
        {"pageNumber": 1, "text": filler_a},
        {"pageNumber": 2, "text": filler_a},
        {"pageNumber": 3, "text": filler_b},
        {"pageNumber": 4, "text": filler_b},
    ]
    res_long = await agent.run(
        output1_payload={
            "project_id": "p-long",
            "research_topic": "Long Context Inference",
            "papers": [{"paper_id": "long-1", "title": "Long PDF Study"}],
        },
        pdf_uploads={
            "long-1": {
                "extractionStatus": "full_text",
                "pageCount": 4,
                "pages": pages,
                "fullText": "\n\n".join(p["text"] for p in pages),
                "sections": [],
            }
        },
        index_rag=False,
    )
    assert len(window_prompts) >= 2
    assert any("map-reduce extraction" in w for w in res_long.warnings)
    rec = res_long.output["papers"][0]
    assert "Algo-W1" in rec["algorithms"] and "Algo-W2" in rec["algorithms"]


@pytest.mark.asyncio
async def test_agent3_compacts_oversized_corpus_so_later_papers_contribute(monkeypatch):
    captured_prompt = {"text": ""}

    async def fake_gap_struct(self, prompt, response_schema, **kwargs):
        captured_prompt["text"] = prompt
        return (
            GeminiGapSynthesisOutput(
                is_evidence_sufficient=True,
                sufficiency_level="sufficient",
                sufficiency_message="All papers synthesized.",
                sufficiency_recommendation="Proceed to validation.",
                themes=[],
                tensions=[],
                gaps=[],
                consensus_findings="Consensus.",
                executive_summary="Exec summary.",
                overall_conclusion="Conclusion.",
            ),
            {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 10, "prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_gap_struct)
    big_papers = []
    for idx in range(18):
        pid = f"corp-{idx}"
        big_papers.append(
            {
                "paper_id": pid,
                "title": f"Large Corpus Study {idx}",
                "year": 2024,
                "document_status": "full_text",
                "objective": f"Objective token OBJ_{idx} " + ("x" * 1000),
                "methodology": f"Method token METH_{idx} " + ("y" * 1000),
                "limitations": [f"Limitation marker LIM_{idx} " + ("z" * 1000)],
                "future_work": ["Future direction " + ("w" * 500)],
                "evidence": [
                    {
                        "finding": "Limitations",
                        "page": 1,
                        "section": "Limitations",
                        "excerpt": f"Verbatim evidence marker EV_{idx} repeated across corpus benchmark evaluations.",
                    }
                ],
            }
        )

    agent = ResearchGapAnalysisAgent()
    res = await agent.run(
        output2_payload={
            "project_id": "proj-big-gap",
            "research_topic": "Large Corpus Compaction",
            "papers": big_papers,
        }
    )
    assert any("compact multi-paper synthesis digest" in w for w in res.warnings)
    assert "corp-0" in captured_prompt["text"]
    assert "corp-17" in captured_prompt["text"]


def test_inline_pdf_view_and_pages_endpoints_enforce_ownership(client: TestClient):
    owner = register_user(client, email="pdf-owner@uni.edu")
    other = register_user(client, email="pdf-other@uni.edu")
    hdr_owner = {"Authorization": f"Bearer {owner['access_token']}"}
    hdr_other = {"Authorization": f"Bearer {other['access_token']}"}

    pid = client.post(
        "/api/projects",
        headers=hdr_owner,
        json={"title": "PDF Preview Security", "research_topic": "Calibration"},
    ).json()["id"]

    pdf_bytes = make_real_pdf_bytes(
        [
            "Page one introduction discussing multi-hospital calibration benchmarks and datasets.",
            "Page two limitations describing calibration error degradation under CT scanner shifts.",
        ]
    )
    up = client.post(
        "/api/files/upload",
        headers=hdr_owner,
        data={"project_id": pid, "paper_id": "p-view-1"},
        files={"file": ("clinical_study.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    file_id = up.json()["file"]["id"]

    view_resp = client.get(f"/api/files/{file_id}/view", headers=hdr_owner)
    assert view_resp.status_code == 200
    assert view_resp.content.startswith(b"%PDF-")
    assert "inline;" in view_resp.headers.get("content-disposition", "")
    assert view_resp.headers.get("x-content-type-options") == "nosniff"

    pages_resp = client.get(f"/api/files/{file_id}/pages", headers=hdr_owner)
    assert pages_resp.status_code == 200
    pages_data = pages_resp.json()["file"]["pages"]
    assert len(pages_data) == 2
    assert pages_data[1]["pageNumber"] == 2
    assert "CT scanner shifts" in pages_data[1]["text"]

    assert client.get(f"/api/files/{file_id}/view", headers=hdr_other).status_code == 403
    assert client.get(f"/api/files/{file_id}/pages", headers=hdr_other).status_code == 403


def test_optional_ocr_fallback_and_missing_binary_graceful_handling(monkeypatch):
    # Blank single-page PDF simulating scanned image-only PDF
    blank_pdf = make_real_pdf_bytes([""])

    # 1) When local tesseract CLI is absent, scanned PDF degrades gracefully with warning
    monkeypatch.setattr("backend.app.services.pdf_service.shutil.which", lambda _cmd: None)
    scanned_res = extract_pdf_from_bytes(blank_pdf, "scanned.pdf")
    assert scanned_res["success"] is True
    assert scanned_res["extractionStatus"] == "scanned_pdf"
    assert scanned_res["isScanned"] is True
    assert scanned_res["ocrApplied"] is False
    assert "tesseract" in (scanned_res.get("warning") or "").lower()

    # 2) When OCR returns readable academic text, extraction upgrades to full_text with ocrApplied=True
    ocr_text = (
        "1. Introduction\n"
        "This scanned benchmark evaluates federated learning robustness under non-IID clinical hospital partitions "
        "and reports significant variance across validation cohorts."
    )
    monkeypatch.setattr(
        "backend.app.services.pdf_service._run_optional_tesseract_ocr",
        lambda _data: ([{"pageNumber": 1, "text": ocr_text}], True, None),
    )
    ocr_res = extract_pdf_from_bytes(blank_pdf, "scanned_with_ocr.pdf")
    assert ocr_res["success"] is True
    assert ocr_res["extractionStatus"] == "full_text"
    assert ocr_res["isScanned"] is False
    assert ocr_res["ocrApplied"] is True
    assert "federated learning robustness" in ocr_res["fullText"]


def _wait_for_pipeline_status(
    client: TestClient,
    hdr: dict,
    project_id: str,
    execution_id: str,
    targets: tuple[str, ...],
    timeout_s: float = 8.0,
) -> dict:
    deadline = time.monotonic() + timeout_s
    last_run: Dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = client.get(f"/api/projects/{project_id}/pipeline/{execution_id}", headers=hdr)
        assert resp.status_code == 200, resp.text
        last_run = resp.json()["run"]
        if last_run["execution_status"] in targets:
            return last_run
        time.sleep(0.05)
    raise AssertionError(f"Pipeline {execution_id} did not reach {targets}; last state={last_run.get('execution_status')} err={last_run.get('error_message')}")


def test_unified_python_pipeline_pause_continue_complete_and_retry(client: TestClient, monkeypatch):
    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "false")
    monkeypatch.setenv("ENABLE_EXTERNAL_ACADEMIC_APIS", "true")
    from backend.app.core.config import get_settings

    get_settings.cache_clear()

    async def fake_search(*args, **kwargs):
        return (
            [
                {
                    "paper_id": "pipe-p1",
                    "title": "Federated Calibration Under Shift",
                    "authors": ["M. Kim"],
                    "year": 2025,
                    "source": "OpenAlex",
                    "abstract": "Calibration degraded significantly across external clinical silos during federated evaluation.",
                    "verified_source_url": "https://openalex.org/W1",
                },
                {
                    "paper_id": "pipe-p2",
                    "title": "DP-SGD Convergence Bottlenecks",
                    "authors": ["L. Zhao"],
                    "year": 2024,
                    "source": "arXiv",
                    "abstract": "Differential privacy noise caused 8% accuracy drop on minority clinical labels.",
                    "verified_source_url": "https://arxiv.org/abs/2401.00002",
                },
            ],
            {"OpenAlex": {"status": "success", "count": 2}},
            ["OpenAlex"],
        )

    fail_gap_once = {"triggered": False}

    async def fake_struct(self, prompt, response_schema, **kwargs):
        u = {"provider": "ollama", "model": "qwen2.5:7b-instruct", "latency_ms": 5, "prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20}
        name = response_schema.__name__
        if name == "DiscoveryQueryPlan":
            return DiscoveryQueryPlan(classified_domain="Clinical AI", research_concepts=["Federated"], synonyms=[], search_queries=["federated calibration"], recommended_sources=["OpenAlex"], reasoning_summary="ok"), u
        if name == "DiscoveryRelevanceBatch":
            return DiscoveryRelevanceBatch(
                assessments=[
                    PaperRelevanceAssessment(paper_id="pipe-p1", relevance_score=0.95, relevance_label="highly_relevant", relevance_explanation="Match", recommend_select=True),
                    PaperRelevanceAssessment(paper_id="pipe-p2", relevance_score=0.91, relevance_label="highly_relevant", relevance_explanation="Match", recommend_select=True),
                ],
                corpus_observations="Relevant clinical federated learning papers.",
            ), u
        if name == "GeminiPaperAnalysisOutput":
            return GeminiPaperAnalysisOutput(
                objective="Evaluate federated robustness.",
                problem_statement="Non-IID clinical shift degrades accuracy.",
                methodology="Trained FedAvg and DP-SGD across clinical cohorts.",
                algorithms=["FedAvg", "DP-SGD"],
                dataset_name="Clinical-FL",
                datasets=["Clinical-FL"],
                metrics=["AUROC", "ECE"],
                reported_performance="AUROC 0.84",
                limitations=["Calibration degraded significantly across external clinical silos during federated evaluation."],
                future_work=["Evaluate personalized calibration layers."],
                conclusion="Federated personalization requires calibration.",
                evidence=[
                    GroundedEvidenceExtraction(
                        finding="Limitations",
                        page=None,
                        section="Abstract",
                        excerpt="Calibration degraded significantly across external clinical silos during federated evaluation.",
                    )
                ],
            ), u
        if name == "GeminiGapSynthesisOutput":
            if fail_gap_once["triggered"]:
                fail_gap_once["triggered"] = False
                raise RuntimeError("Transient gap synthesis hiccup")
            return GeminiGapSynthesisOutput(
                is_evidence_sufficient=True,
                sufficiency_level="sufficient",
                sufficiency_message="Corpus sufficient.",
                sufficiency_recommendation="Verify citations.",
                themes=[
                    GeminiClusterTheme(cluster_id="cl-1", theme="Calibration", name="Silo Shift", description="External shift", affected_paper_ids=["pipe-p1", "pipe-p2"])
                ],
                gaps=[
                    GeminiGapCandidate(
                        gap_id="gap-1",
                        title="External Silo Calibration Gap",
                        gap_type="Empirical Gap",
                        is_speculative=False,
                        gap_category="Evidence-Supported Gap",
                        description="Calibration drops across non-IID silos.",
                        why_gap_exists="Limited multi-center testing.",
                        research_significance="High clinical safety impact.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="Matches topic.",
                        affected_paper_ids=["pipe-p1", "pipe-p2"],
                        supporting_evidence=[
                            GapSupportingQuoteRef(
                                paper_id="pipe-p1",
                                finding="Limitations",
                                excerpt="Calibration degraded significantly across external clinical silos during federated evaluation.",
                                page=None,
                                section="Abstract",
                            )
                        ],
                        evidence_strength="moderate",
                        evidence_strength_rationale="Supported by corpus quotes.",
                        potential_methodology="Benchmark federated temperature scaling.",
                        proposed_research_questions=["How can personalized calibration stabilize FL?"],
                        proposed_objectives=["Measure multi-site ECE under DP-SGD."],
                    )
                ],
                consensus_findings="Consensus.",
                executive_summary="Exec summary.",
                overall_conclusion="Conclusion.",
            ), u
        if name == "GeminiSemanticAuditOutput":
            return GeminiSemanticAuditOutput(audited_claims=[]), u
        if name == "ReportValidationAuditOutput":
            return ReportValidationAuditOutput(overall_assessment="Report coherent; human review required."), u
        raise AssertionError(f"Unexpected schema {name}")

    async def fake_embed(self, texts: List[str], model: str | None = None) -> List[List[float]]:
        return [[0.5, 0.5, 0.5, 0.5] for _ in texts]

    monkeypatch.setattr("backend.app.agents.discovery_agent.execute_federated_search", fake_search)
    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)
    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_embed)

    auth = register_user(client, email="pipeline-e2e@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Unified Pipeline Project", "research_topic": "Federated Clinical Calibration"},
    ).json()["id"]

    # First run triggers a transient failure in gap_analysis so we also test /retry cleanly
    fail_gap_once["triggered"] = True
    start_resp = client.post(
        f"/api/projects/{pid}/pipeline/start",
        headers=hdr,
        json={"skipDiscoveryIfPopulated": False, "preferredSources": ["OpenAlex"]},
    )
    assert start_resp.status_code == 202, start_resp.text
    exec_id = start_resp.json()["run"]["execution_id"]
    assert exec_id.startswith("py-pipe-")

    failed_run = _wait_for_pipeline_status(client, hdr, pid, exec_id, ("FAILED",))
    assert failed_run["stages"]["discovery"]["status"] == "completed"
    assert failed_run["stages"]["analysis"]["status"] == "completed"
    assert failed_run["stages"]["gap_analysis"]["status"] == "failed"

    retry_resp = client.post(f"/api/projects/{pid}/pipeline/{exec_id}/retry", headers=hdr)
    assert retry_resp.status_code == 202, retry_resp.text

    paused_run = _wait_for_pipeline_status(client, hdr, pid, exec_id, ("AWAITING_HUMAN_VALIDATION",))
    assert paused_run["stages"]["evidence_verification"]["status"] == "completed"
    assert paused_run["stages"]["report_generation"]["status"] == "pending"

    cont_resp = client.post(
        f"/api/projects/{pid}/pipeline/{exec_id}/continue",
        headers=hdr,
        json={"targetVenue": "IEEE TMI"},
    )
    assert cont_resp.status_code == 202, cont_resp.text

    done_run = _wait_for_pipeline_status(client, hdr, pid, exec_id, ("COMPLETED",))
    assert done_run["stages"]["report_generation"]["status"] == "completed"
    assert done_run["stages"]["report_validation"]["status"] == "completed"
    assert done_run["report_id"]

    latest = client.get(f"/api/projects/{pid}/pipeline/latest", headers=hdr)
    assert latest.status_code == 200
    assert latest.json()["run"]["execution_id"] == exec_id

    # Test cancel path while discovery stage stalls
    slow_gate = asyncio.Event()

    async def slow_discovery_run(self, **kwargs):
        await slow_gate.wait()
        raise AssertionError("Should be cancelled before returning")

    monkeypatch.setattr(AcademicDiscoveryAgent, "run", slow_discovery_run)
    start_cancel = client.post(
        f"/api/projects/{pid}/pipeline/start",
        headers=hdr,
        json={"skipDiscoveryIfPopulated": False},
    )
    assert start_cancel.status_code == 202
    cancel_exec_id = start_cancel.json()["run"]["execution_id"]
    cancel_resp = client.post(f"/api/projects/{pid}/pipeline/{cancel_exec_id}/cancel", headers=hdr)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["run"]["execution_status"] == "CANCELLED"
    pipeline_runner.shutdown_pipeline_tasks()


def test_backup_restore_creates_verified_archive_detects_tamper_and_restores(client: TestClient, isolated_env: Path, tmp_path: Path):
    auth = register_user(client, email="backup@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Backup Integrity Project", "research_topic": "Disaster Recovery"},
    ).json()["id"]

    pdf_bytes = make_real_pdf_bytes(["Backup and restore verification document page one content."])
    up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "bak-p1"},
        files={"file": ("backup_doc.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201

    db = get_mongo_manager().get_database()
    upload_dir = isolated_env / "uploads"
    vector_dir = isolated_env / "vectorstore"
    (vector_dir / pid).mkdir(parents=True, exist_ok=True)
    (vector_dir / pid / "meta.json").write_text('{"indexed": true}', encoding="utf-8")

    archive_path = tmp_path / "backups" / "snapshot.zip"
    manifest = create_backup_archive(
        db=db,
        output_zip=archive_path,
        upload_dir=upload_dir,
        vector_dir=vector_dir,
    )
    assert archive_path.is_file()
    assert manifest["collection_counts"]["research_projects"] == 1
    assert manifest["file_count"] >= 2

    # Tampering with an archived file must fail SHA-256 verification before mutating target DB
    tampered_zip = tmp_path / "backups" / "tampered.zip"
    with zipfile.ZipFile(archive_path, "r") as zin, zipfile.ZipFile(tampered_zip, "w") as zout:
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename == "collections/research_projects.json":
                raw = raw.replace(b"Disaster Recovery", b"Tampered Topic!!")
            zout.writestr(item, raw)

    with pytest.raises(ValueError, match="Checksum mismatch"):
        restore_backup_archive(
            db=db,
            archive_zip=tampered_zip,
            upload_dir=tmp_path / "restored_uploads",
            vector_dir=tmp_path / "restored_vectors",
            drop_existing=False,
        )

    # Wipe DB + directories and restore from untampered snapshot
    restore_res = restore_backup_archive(
        db=db,
        archive_zip=archive_path,
        upload_dir=tmp_path / "restored_uploads",
        vector_dir=tmp_path / "restored_vectors",
        drop_existing=True,
    )
    assert restore_res["restored_collections"]["research_projects"] == 1
    assert restore_res["restored_files"] >= 2
    assert db["research_projects"].count_documents({"id": pid}) == 1
    assert (tmp_path / "restored_vectors" / pid / "meta.json").is_file()
