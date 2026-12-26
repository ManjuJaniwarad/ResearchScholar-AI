"""Focused regression tests for end-to-end workflow integrations across modules 1-3, validation, and reports."""

from __future__ import annotations

import hashlib
from typing import Any, List, Optional, Type

from fastapi.testclient import TestClient

from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.schemas.analysis import GroundedEvidenceExtraction, LocalPaperAnalysisOutput
from backend.app.tests.conftest import register_user


def _fake_embedding(text: str, dim: int = 32) -> List[float]:
    digest = hashlib.sha256((text or "").encode("utf-8")).digest()
    return [((digest[i % len(digest)] / 255.0) * 2.0 - 1.0) for i in range(dim)]


def _sample_papers() -> list[dict]:
    return [
        {
            "paper_id": "p-alpha",
            "title": "Calibrated Clinical Vision Transformers Under Shift",
            "authors": ["A. Patel", "S. Kim"],
            "year": 2024,
            "doi": "10.1000/alpha.2024",
            "abstract": "Evaluated Vision Transformer calibration on chest radiographs across two hospitals. Expected calibration error rose under domain shift.",
            "source": "OpenAlex",
            "source_database": "OpenAlex",
            "verified_source_url": "https://doi.org/10.1000/alpha.2024",
            "pdf_url": "https://example.org/alpha.pdf",
            "open_access_status": "gold",
            "full_text_status": "open_access",
            "citation_count": 30,
            "venue": "Journal of Clinical AI",
            "keywords": ["ViT", "Calibration"],
            "has_abstract": True,
        },
        {
            "paper_id": "p-beta",
            "title": "Edge Quantization for Intensive Care Waveform Classification",
            "authors": ["L. Chen"],
            "year": 2025,
            "doi": None,
            "abstract": "Post-training 4-bit quantization reduced RAM usage on ARM devices, though minority arrhythmia F1 dropped by 5.1%.",
            "source": "arXiv",
            "source_database": "arXiv",
            "verified_source_url": "https://arxiv.org/abs/2501.00001",
            "pdf_url": None,
            "open_access_status": "green",
            "full_text_status": "restricted",
            "citation_count": 12,
            "venue": "arXiv Preprint",
            "keywords": ["Quantization", "ICU"],
            "has_abstract": True,
        },
    ]


def test_project_settings_and_repeated_selection_toggles_preserve_all_papers(client: TestClient, monkeypatch):
    from backend.app.core.config import get_settings
    from backend.app.schemas.discovery import (
        DiscoveryQueryPlan,
        DiscoveryRelevanceBatch,
        PaperRelevanceAssessment,
    )

    auth = register_user(client, email="wf1@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}

    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={
            "title": "Clinical Edge & Calibration",
            "research_topic": "Clinical Edge AI",
            "research_question": "What robustness gaps remain?",
            "inclusion_terms": ["clinical", "calibration"],
            "exclusion_terms": ["survey only"],
        },
    ).json()
    pid = proj["id"]
    assert proj["inclusion_terms_json"] == ["clinical", "calibration"]
    assert proj["exclusion_terms_json"] == ["survey only"]

    # Update project preferences & criteria cleanly
    upd = client.patch(
        f"/api/projects/{pid}",
        headers=hdr,
        json={
            "domain": "Computer Science / Artificial Intelligence",
            "inclusion_terms": ["clinical", "calibration", "edge"],
            "exclusion_terms": ["animal study"],
        },
    )
    assert upd.status_code == 200
    assert upd.json()["domain"] == "Computer Science / Artificial Intelligence"
    assert upd.json()["inclusion_terms_json"] == ["clinical", "calibration", "edge"]
    assert upd.json()["exclusion_terms_json"] == ["animal study"]

    async def fake_federated_search(*args, **kwargs):
        return (
            _sample_papers(),
            {"OpenAlex": {"status": "success", "count": 1}, "arXiv": {"status": "success", "count": 1}},
            ["OpenAlex", "arXiv"],
        )

    async def fake_struct(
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
            "latency_ms": 40,
            "prompt_tokens": 80,
            "output_tokens": 60,
            "total_tokens": 140,
        }
        if response_schema.__name__ == "DiscoveryQueryPlan":
            return (
                DiscoveryQueryPlan(
                    classified_domain="Computer Science / Artificial Intelligence",
                    research_concepts=["clinical", "calibration", "edge"],
                    synonyms=["uncertainty calibration"],
                    search_queries=["clinical vision transformer calibration"],
                    recommended_sources=["OpenAlex", "arXiv"],
                    reasoning_summary="Planned clinical edge calibration queries.",
                ),
                usage,
            )
        if response_schema.__name__ == "DiscoveryRelevanceBatch":
            return (
                DiscoveryRelevanceBatch(
                    assessments=[
                        PaperRelevanceAssessment(
                            paper_id="p-alpha",
                            relevance_score=0.92,
                            relevance_label="highly_relevant",
                            relevance_explanation="Measures ViT calibration under hospital shift.",
                            recommend_select=True,
                        ),
                        PaperRelevanceAssessment(
                            paper_id="p-beta",
                            relevance_score=0.88,
                            relevance_label="relevant",
                            relevance_explanation="Evaluates edge quantization trade-offs on ICU waveforms.",
                            recommend_select=True,
                        ),
                    ],
                    corpus_observations="Two aligned clinical edge papers.",
                ),
                usage,
            )
        raise AssertionError(f"Unexpected schema {response_schema.__name__}")

    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "false")
    monkeypatch.setenv("ENABLE_EXTERNAL_ACADEMIC_APIS", "true")
    get_settings.cache_clear()
    monkeypatch.setattr("backend.app.agents.discovery_agent.execute_federated_search", fake_federated_search)
    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)

    disc = client.post(
        f"/api/projects/{pid}/discover",
        headers=hdr,
        json={"topic": "Clinical Edge AI", "preferredSources": ["OpenAlex", "arXiv"], "papersRequired": 5},
    )
    assert disc.status_code == 200, disc.text
    assert len(disc.json()["papers"]) == 2

    # First toggle: select only p-alpha (deselect p-beta)
    sel1 = client.post(
        f"/api/projects/{pid}/papers/selection",
        headers=hdr,
        json={
            "selections": [
                {"paper_id": "p-alpha", "is_selected": True},
                {"paper_id": "p-beta", "is_selected": False},
            ]
        },
    )
    assert sel1.status_code == 200
    assert sel1.json()["selected_count"] == 1

    # Second toggle: re-select p-beta — all_papers must still retain both papers
    sel2 = client.post(
        f"/api/projects/{pid}/papers/selection",
        headers=hdr,
        json={
            "selections": [
                {"paper_id": "p-alpha", "is_selected": True},
                {"paper_id": "p-beta", "is_selected": True},
            ]
        },
    )
    assert sel2.status_code == 200
    assert sel2.json()["selected_count"] == 2

    detail = client.get(f"/api/projects/{pid}", headers=hdr).json()
    assert len(detail["output1"]["all_papers"]) == 2
    assert len(detail["output1"]["papers"]) == 2


def test_single_paper_retry_merge_existing_and_oa_warning_preservation(client: TestClient, monkeypatch):
    auth = register_user(client, email="wf2@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Merge Retry Study", "research_topic": "Clinical Calibration"},
    ).json()["id"]

    imp = client.post(
        f"/api/projects/{pid}/papers/import",
        headers=hdr,
        json={"format": "json", "records": _sample_papers()},
    )
    assert imp.status_code == 201, imp.text

    monkeypatch.setenv("LOCAL_CORPUS_ONLY", "false")
    monkeypatch.setenv("ENABLE_EXTERNAL_ACADEMIC_APIS", "true")
    from backend.app.core.config import get_settings

    get_settings.cache_clear()

    async def fake_oa_fetch(paper: dict) -> dict:
        return {"retrieved": False, "reason": "Open-access PDF URL returned HTTP 403."}

    monkeypatch.setattr("backend.app.agents.paper_analysis_agent.fetch_open_access_pdf", fake_oa_fetch)

    async def fake_embed(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        return [_fake_embedding(t) for t in texts]

    call_log: list[str] = []

    async def fake_struct(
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
            "latency_ms": 50,
            "prompt_tokens": 100,
            "output_tokens": 80,
            "total_tokens": 180,
        }
        if response_schema.__name__ in ("LocalPaperAnalysisOutput", "GeminiPaperAnalysisOutput"):
            if "p-alpha" in prompt:
                call_log.append("p-alpha")
                return (
                    LocalPaperAnalysisOutput(
                        objective="Evaluate ViT calibration across hospital shifts.",
                        problem_statement="ECE rises under shift.",
                        methodology="Multi-site calibration benchmark.",
                        algorithms=["Vision Transformer"],
                        dataset_name="ChestXray Multi-Site",
                        dataset_size="12000",
                        dataset_domain="Radiology",
                        datasets=["ChestXray Multi-Site"],
                        metrics=["ECE"],
                        reported_results=["Expected calibration error rose under domain shift."],
                        reported_performance="ECE rose under shift",
                        limitations=["Expected calibration error rose under domain shift."],
                        future_work=["Test conformal recalibration."],
                        conclusion="Calibration degrades across clinical sites.",
                        structure_sections_detected=["Abstract"],
                        evidence=[
                            GroundedEvidenceExtraction(
                                finding="Limitations",
                                section="Abstract",
                                page=None,
                                excerpt="Expected calibration error rose under domain shift.",
                            )
                        ],
                        uncertainties=[],
                    ),
                    usage,
                )
            call_log.append("p-beta")
            return (
                LocalPaperAnalysisOutput(
                    objective="Measure 4-bit quantization on ICU waveforms.",
                    problem_statement="Minority arrhythmia class degrades.",
                    methodology="PTQ on ARM edge hardware.",
                    algorithms=["4-bit PTQ"],
                    dataset_name="PhysioNet ICU",
                    dataset_size="Not reported",
                    dataset_domain="Critical Care",
                    datasets=["PhysioNet ICU"],
                    metrics=["F1"],
                    reported_results=["Minority arrhythmia F1 dropped by 5.1%."],
                    reported_performance="Minority F1 dropped 5.1%",
                    limitations=["Minority arrhythmia F1 dropped by 5.1%."],
                    future_work=["Mixed-precision quantization."],
                    conclusion="Uniform 4-bit PTQ harms rare arrhythmia recall.",
                    structure_sections_detected=["Abstract"],
                    evidence=[
                        GroundedEvidenceExtraction(
                            finding="Limitations",
                            section="Abstract",
                            page=None,
                            excerpt="Post-training 4-bit quantization reduced RAM usage on ARM devices, though minority arrhythmia F1 dropped by 5.1%.",
                        )
                    ],
                    uncertainties=[],
                ),
                usage,
            )
        raise AssertionError(f"Unexpected schema {response_schema.__name__}")

    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_embed)
    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_struct)

    # Run full analysis for both papers
    full_res = client.post(
        f"/api/projects/{pid}/analyze",
        headers=hdr,
        json={"selectedPaperIds": ["p-alpha", "p-beta"]},
    )
    assert full_res.status_code == 200, full_res.text
    full_analyses = full_res.json()["analyses"]
    assert len(full_analyses) == 2
    alpha_rec = next(a for a in full_analyses if a["paper_id"] == "p-alpha")
    assert alpha_rec["extraction_warning"] == "Open-access PDF URL returned HTTP 403."

    # Single-paper retry with mergeExisting=True must analyze ONLY p-alpha and keep p-beta
    call_log.clear()
    retry_res = client.post(
        f"/api/projects/{pid}/analyze",
        headers=hdr,
        json={"selectedPaperIds": ["p-alpha"], "mergeExisting": True},
    )
    assert retry_res.status_code == 200, retry_res.text
    assert call_log == ["p-alpha"]
    merged = retry_res.json()["analyses"]
    assert [a["paper_id"] for a in merged] == ["p-alpha", "p-beta"]
    assert retry_res.json()["output2"]["analysis_metadata"]["total_papers"] == 2


def test_validation_score_approval_live_vs_snapshot_reports_and_bibtex_export(client: TestClient):
    auth = register_user(client, email="wf3@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Validation & Report Sync", "research_topic": "Clinical Calibration"},
    ).json()["id"]

    output3 = {
        "schema_version": "1.0.0",
        "project_id": pid,
        "research_topic": "Clinical Calibration",
        "research_question": "Why does calibration fail?",
        "papers_analysed": _sample_papers(),
        "candidate_research_gaps": [
            {
                "gap_id": "gap-1",
                "title": "Cross-site calibration drift",
                "description": "ECE degrades across hospital shifts.",
                "gap_type": "Empirical Evaluation Gap",
                "gap_category": "Evidence-Supported Gap",
                "evidence_strength": "strong",
                "evidence_strength_label": "Strong evidence",
                "affected_paper_ids": ["p-alpha"],
                "supporting_papers": [{"paper_id": "p-alpha", "title": "Calibrated Clinical Vision Transformers Under Shift"}],
                "supporting_evidence": [
                    {
                        "paper_id": "p-alpha",
                        "finding": "Calibration drift",
                        "page": 1,
                        "section": "Abstract",
                        "excerpt": "Expected calibration error rose under domain shift.",
                        "evidence_status": "abstract_only",
                        "verification_status": "verified",
                    }
                ],
                "proposed_research_questions": ["How can conformal shift bounds stabilize ECE?"],
                "proposed_objectives": ["Benchmark adaptive conformal scaling."],
            }
        ],
        "identified_research_gaps": [],
        "cross_paper_tensions": [],
        "evidence_sufficiency": {"is_sufficient": True, "sufficiency_level": "adequate", "message": "Sufficient evidence."},
    }
    output3["identified_research_gaps"] = output3["candidate_research_gaps"]

    # 1. Generate report BEFORE validation sign-off -> snapshot is unreviewed
    gen = client.post(
        f"/api/projects/{pid}/reports/generate",
        headers=hdr,
        json={"output3Payload": output3},
    )
    assert gen.status_code == 201, gen.text
    rid = gen.json()["report"]["id"]
    assert gen.json()["report"]["review_status"] == "unreviewed"

    # 2. Save validation with score-based gap_reviews + supported claims + reviewer metadata
    val_put = client.put(
        f"/api/projects/{pid}/validation",
        headers=hdr,
        json={
            "output3_fingerprint": "fp-test-1",
            "reviewer_name": "Dr. Ada Reviewer",
            "claim_verifications": {"claim-gap-1": {"status": "supported", "notes": "Confirmed excerpt."}},
            "edited_claims": {"claim-gap-1": {"claim_text": "Edited wording", "edited_at": "2026-12-04T00:00:00Z"}},
            "removed_claim_ids": ["claim-removed-9"],
            "gap_reviews": {
                "gap-1": {
                    "relevance": 5,
                    "evidence_support": 4,
                    "clarity": 5,
                    "researchability": 4,
                    "novelty_potential": 4,
                    "notes": "Score-only approval works cleanly.",
                }
            },
            "rq_alignments": {},
            "completeness_checklist": {"evidence_linked": True},
            "reviewer_notes": "Approved after audit.",
        },
    )
    assert val_put.status_code == 200, val_put.text
    val_data = val_put.json()["validation"]
    assert val_data["overall_status"] == "approved"
    assert val_data["reviewer_name"] == "Dr. Ada Reviewer"
    assert val_data["edited_claims"]["claim-gap-1"]["claim_text"] == "Edited wording"
    assert val_data["removed_claim_ids"] == ["claim-removed-9"]

    val_get = client.get(f"/api/projects/{pid}/validation", headers=hdr).json()["validation"]
    assert val_get["reviewer_name"] == "Dr. Ada Reviewer"
    assert val_get["removed_claim_ids"] == ["claim-removed-9"]

    # 3. Saved report endpoints show live approved status alongside historical snapshot status
    reports_list = client.get("/api/reports", headers=hdr).json()["reports"]
    assert reports_list[0]["review_status"] == "approved"
    assert reports_list[0]["snapshot_review_status"] == "unreviewed"
    assert reports_list[0]["is_validated_export"] is True

    live_detail = client.get(f"/api/reports/{rid}", headers=hdr).json()["report"]
    assert live_detail["review_status"] == "approved"
    assert live_detail["snapshot_review_status"] == "unreviewed"

    snap_detail = client.get(f"/api/reports/{rid}?snapshot=true", headers=hdr).json()["report"]
    assert snap_detail["review_status"] == "unreviewed"

    # 4. BibTeX export succeeds and returns genuine entries
    bib_resp = client.get(f"/api/reports/{rid}/export?format=bibtex", headers=hdr)
    assert bib_resp.status_code == 200
    assert "application/x-bibtex" in bib_resp.headers["content-type"]
    bib_text = bib_resp.text
    assert "@article{" in bib_text
    assert "Calibrated Clinical Vision Transformers Under Shift" in bib_text
    assert "10.1000/alpha.2024" in bib_text
