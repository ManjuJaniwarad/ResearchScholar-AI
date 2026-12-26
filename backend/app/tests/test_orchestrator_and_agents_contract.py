"""Tests for orchestrator user isolation and Output 2 / Output 3 cross-compatibility contracts."""

from __future__ import annotations

import hashlib
from typing import Any, List, Optional, Type

from fastapi.testclient import TestClient

from backend.app.llm.ollama_client import OllamaLLMClient
from backend.app.schemas.analysis import GroundedEvidenceExtraction, LocalPaperAnalysisOutput
from backend.app.schemas.gap_analysis import (
    GapSupportingQuoteRef,
    LocalClusterTheme,
    LocalGapCandidate,
    LocalGapSynthesisOutput,
)
from backend.app.tests.conftest import register_user


def test_orchestrator_routes_require_auth_and_enforce_user_isolation(client: TestClient):
    # Unauthenticated calls rejected
    assert client.get("/api/orchestrator/health").status_code == 401
    assert client.get("/api/orchestrator/executions").status_code == 401

    user_a = register_user(client, email="orcha@uni.edu")
    user_b = register_user(client, email="orchb@uni.edu")
    hdr_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    hdr_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    health = client.get("/api/orchestrator/health", headers=hdr_a)
    assert health.status_code == 200
    assert "Orchestrator" in (health.json().get("engine") or "")

    start_resp = client.post(
        "/api/orchestrator/start",
        headers=hdr_a,
        json={"researchTopic": "Sparse Attention Transformers", "preferences": {"papersRequired": 3}},
    )
    assert start_resp.status_code == 202, start_resp.text
    exec_id = start_resp.json()["executionId"]

    # Owner can check status and logs
    assert client.get(f"/api/orchestrator/{exec_id}/status", headers=hdr_a).status_code == 200
    assert client.get(f"/api/orchestrator/{exec_id}/logs", headers=hdr_a).status_code == 200

    # Different user receives 403 Forbidden and sees empty execution list
    assert client.get(f"/api/orchestrator/{exec_id}/status", headers=hdr_b).status_code == 403
    assert client.get(f"/api/orchestrator/{exec_id}/result", headers=hdr_b).status_code == 403
    list_b = client.get("/api/orchestrator/executions", headers=hdr_b).json()
    assert all(ex.get("executionId") != exec_id for ex in (list_b.get("executions") or []))

    # Blank researchTopic rejected cleanly
    blank_resp = client.post(
        "/api/orchestrator/start",
        headers=hdr_a,
        json={"researchTopic": "   ", "preferences": {"papersRequired": 3}},
    )
    assert blank_resp.status_code == 400

    # Project topic/question propagated when projectId is provided
    proj_resp = client.post(
        "/api/projects",
        headers=hdr_a,
        json={
            "title": "Orch Prop Project",
            "research_topic": "Solid-State Lithium Electrolytes",
            "research_question": "What limits ionic conductivity at room temperature?",
            "paper_count_pref": 4,
        },
    ).json()
    proj_start = client.post(
        "/api/orchestrator/start",
        headers=hdr_a,
        json={"projectId": proj_resp["id"]},
    )
    assert proj_start.status_code == 202, proj_start.text
    proj_state = proj_start.json()["state"]
    assert proj_state["researchTopic"] == "Solid-State Lithium Electrolytes"
    assert proj_state["researchQuestion"] == "What limits ionic conductivity at room temperature?"
    assert proj_state["preferences"]["papersRequired"] == 4
    client.post(f"/api/orchestrator/{proj_start.json()['executionId']}/cancel", headers=hdr_a)

    # Cancel cleanup
    client.post(f"/api/orchestrator/{exec_id}/cancel", headers=hdr_a)


def test_output2_and_output3_js_frontend_compatibility_keys(client: TestClient, monkeypatch):
    auth = register_user(client, email="compat@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={
            "title": "Schema Compat Review",
            "research_topic": "Graph Neural Networks",
            "research_question": "How do GNNs generalize across graphs?",
        },
    ).json()
    project_id = proj["id"]

    async def fake_generate_embeddings(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        out = []
        for t in texts:
            d = hashlib.sha256((t or "").encode("utf-8")).digest()
            out.append([((d[i % len(d)] / 255.0) * 2.0 - 1.0) for i in range(16)])
        return out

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
            "latency_ms": 50,
            "prompt_tokens": 100,
            "output_tokens": 80,
            "total_tokens": 180,
        }
        name = response_schema.__name__
        if name in ("LocalPaperAnalysisOutput", "GeminiPaperAnalysisOutput"):
            return (
                LocalPaperAnalysisOutput(
                    objective="Assess over-smoothing in deep GNNs.",
                    problem_statement="Accuracy degrades beyond 8 message-passing layers.",
                    methodology="Benchmark 16-layer GCN and GAT on OGBN benchmarks.",
                    algorithms=["GCN", "GAT"],
                    dataset_name="OGBN-Arxiv",
                    dataset_size="169,343 nodes",
                    dataset_domain="Citation Networks",
                    datasets=["OGBN-Arxiv"],
                    metrics=["Accuracy"],
                    reported_results=["16-layer GCN drops accuracy by 11%."],
                    reported_performance="Drops 11% at depth 16",
                    limitations=["16-layer GCN drops accuracy by 11% due to feature homogenization."],
                    future_work=["Evaluate residual skip routing."],
                    conclusion="Deep GNNs suffer over-smoothing without normalization.",
                    structure_sections_detected=["Abstract"],
                    evidence=[
                        GroundedEvidenceExtraction(
                            finding="Limitations",
                            page=None,
                            section="Abstract",
                            excerpt="16-layer GCN drops accuracy by 11% due to feature homogenization.",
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
                    sufficiency_message="Sufficient corpus evidence.",
                    sufficiency_recommendation="Inspect findings.",
                    themes=[
                        LocalClusterTheme(
                            cluster_id="cl-gnn",
                            theme="Over-Smoothing",
                            name="Message-Passing Depth Degradation",
                            description="Deep GNN feature collapse.",
                            affected_paper_ids=["p-gnn-1"],
                        )
                    ],
                    tensions=[],
                    gaps=[
                        LocalGapCandidate(
                            gap_id="gap-gnn-1",
                            title="Depth-Invariant Graph Normalization",
                            gap_type="Methodological Gap",
                            is_speculative=False,
                            gap_category="Evidence-Supported Gap",
                            description="Deep GNN accuracy drops beyond 8 layers.",
                            why_gap_exists="Uniform neighborhood aggregation collapses features.",
                            research_significance="Enables deep relational reasoning.",
                            scope_relevance="directly_relevant",
                            scope_relevance_explanation="Matches GNN generalization RQ.",
                            affected_paper_ids=["p-gnn-1"],
                            relevant_limitations=["16-layer GCN drops accuracy by 11% due to feature homogenization."],
                            supporting_evidence=[
                                GapSupportingQuoteRef(
                                    paper_id="p-gnn-1",
                                    finding="Limitations",
                                    excerpt="16-layer GCN drops accuracy by 11% due to feature homogenization.",
                                    page=None,
                                    section="Abstract",
                                    relevance="Direct empirical drop reported.",
                                )
                            ],
                            evidence_strength="moderate",
                            evidence_strength_rationale="Backed by empirical benchmark limitation.",
                            potential_methodology="Adaptive residual normalization",
                            future_directions=["Evaluate at depth 32"],
                            proposed_research_questions=["Does adaptive normalization prevent accuracy collapse at depth 32?"],
                            proposed_objectives=["Quantify feature variance across layers."],
                        )
                    ],
                    objectives_summary="Deep GNN evaluation.",
                    methodologies_summary="OGBN benchmark comparison.",
                    datasets_summary="OGBN-Arxiv.",
                    metrics_summary="Accuracy.",
                    results_summary="11% accuracy degradation.",
                    consensus_findings="Deep GNNs degrade without skip/normalization controls.",
                    executive_summary="Depth degradation remains open in GNNs.",
                    overall_conclusion="Grounded limitation confirms normalization gap.",
                ),
                usage,
            )
        raise AssertionError(f"Unexpected schema: {name}")

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_generate_structured)
    monkeypatch.setattr(OllamaLLMClient, "generate_embeddings", fake_generate_embeddings)

    output1_payload = {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "research_topic": "Graph Neural Networks",
        "research_question": "How do GNNs generalize across graphs?",
        "papers": [
            {
                "paper_id": "p-gnn-1",
                "title": "Over-Smoothing in Deep Graph Convolutional Networks",
                "authors": ["J. Lee"],
                "year": 2024,
                "abstract": "16-layer GCN drops accuracy by 11% due to feature homogenization.",
                "source": "OpenAlex",
                "verified_source_url": "https://openalex.org/W1",
            },
            {
                "paper_id": "p-gnn-2",
                "title": "Residual Graph Attention Under Large Depth",
                "authors": ["S. Park"],
                "year": 2025,
                "abstract": "16-layer GCN drops accuracy by 11% due to feature homogenization across citation graphs.",
                "source": "arXiv",
                "verified_source_url": "https://arxiv.org/abs/2501.00001",
            },
        ],
    }

    ana_resp = client.post(
        f"/api/projects/{project_id}/analyze",
        headers=hdr,
        json={"output1Payload": output1_payload},
    )
    assert ana_resp.status_code == 200, ana_resp.text
    output2 = ana_resp.json()["output2"]
    assert "analyses" in output2 and len(output2["analyses"]) == 2
    assert "papers" in output2 and "paper_analyses" in output2

    gap_resp = client.post(
        f"/api/projects/{project_id}/gap-analysis",
        headers=hdr,
        json={"output2Payload": output2},
    )
    assert gap_resp.status_code == 200, gap_resp.text
    output3 = gap_resp.json()["output3"]
    assert "candidate_research_gaps" in output3
    gap_item = output3["identified_research_gaps"][0]
    assert isinstance(gap_item["supporting_papers"][0], dict)
    assert gap_item["supporting_papers"][0]["paper_id"] == "p-gnn-1"
    assert gap_item["supporting_papers"][0]["title"] == "Over-Smoothing in Deep Graph Convolutional Networks"
    assert gap_item["supporting_evidence"][0]["paper_title"] == "Over-Smoothing in Deep Graph Convolutional Networks"
    assert gap_item["supporting_evidence"][0]["verification_status"] in ("abstract_only", "verbatim_abstract")
    assert output3["evidence_sufficiency"]["is_sufficient"] is False
    assert output3["evidence_sufficiency"]["can_generate_preliminary_report"] is True
    assert output3["evidence_sufficiency"]["sufficiency_level"] == "limited"


def test_phase2_gap_demotion_without_arbitrary_evidence_fallback(monkeypatch):
    import asyncio
    from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent
    from backend.app.llm.ollama_client import OllamaLLMClient
    from backend.app.schemas.gap_analysis import (
        GapSupportingQuoteRef,
        LocalClusterTheme,
        LocalGapCandidate,
        LocalGapSynthesisOutput,
    )

    async def fake_llm(self, prompt: str, response_schema, **kwargs):
        return (
            LocalGapSynthesisOutput(
                is_evidence_sufficient=True,
                sufficiency_level="sufficient",
                sufficiency_message="Mock synthesis.",
                sufficiency_recommendation="Review.",
                themes=[
                    LocalClusterTheme(
                        cluster_id="cl-1",
                        theme="Generalization",
                        name="Cross-Site Generalization",
                        description="Multi-site variance",
                        affected_paper_ids=["p-on1", "p-on2"],
                    )
                ],
                tensions=[],
                gaps=[
                    LocalGapCandidate(
                        gap_id="gap-unverified",
                        title="Unverified Hypothesis Without Matching Excerpt",
                        gap_type="Generalization",
                        is_speculative=False,
                        gap_category="Evidence-Supported Gap",
                        description="Claim lacking matching quote.",
                        why_gap_exists="Test unverified demotion.",
                        research_significance="High.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="On topic.",
                        affected_paper_ids=["p-on1", "p-on2"],
                        relevant_limitations=[],
                        supporting_evidence=[
                            GapSupportingQuoteRef(
                                paper_id="p-on1",
                                finding="Limitations",
                                excerpt="Non-existent fabricated excerpt that does not appear in source text.",
                                page=None,
                                section="Abstract",
                                relevance="Fake quote",
                            )
                        ],
                        evidence_strength="moderate",
                        evidence_strength_rationale="LLM claimed moderate.",
                        potential_methodology="Test.",
                        future_directions=[],
                        proposed_research_questions=["RQ1?"],
                        proposed_objectives=["RO1."],
                    ),
                    LocalGapCandidate(
                        gap_id="gap-offtopic",
                        title="Quadrotor Wind Drift",
                        gap_type="Control",
                        is_speculative=False,
                        gap_category="Evidence-Supported Gap",
                        description="Unrelated drone paper.",
                        why_gap_exists="Off topic.",
                        research_significance="Low.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="Mock off-topic leak.",
                        affected_paper_ids=["p-off"],
                        relevant_limitations=["Wind gusts destabilize hover."],
                        supporting_evidence=[],
                        evidence_strength="weak",
                        evidence_strength_rationale="Off topic.",
                        potential_methodology="Test.",
                        future_directions=[],
                        proposed_research_questions=[],
                        proposed_objectives=[],
                    ),
                ],
            ),
            {"prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_llm)
    agent = ResearchGapAnalysisAgent()
    res = asyncio.run(
        agent.run(
            output2_payload={
                "project_id": "proj-gap-demote",
                "research_topic": "Graphene Supercapacitors",
                "papers": [
                    {
                        "paper_id": "p-on1",
                        "title": "Porous Graphene Supercapacitors",
                        "authors": [],
                        "year": None,
                        "document_status": "abstract_only",
                        "objective": "Study graphene electrodes.",
                        "methodology": "Electrochemical cycling.",
                        "limitations": ["Electrode restacking degrades rate capability."],
                        "evidence": [
                            {
                                "paper_id": "p-on1",
                                "finding": "Experimental Results",
                                "page": None,
                                "section": "Abstract",
                                "excerpt": "Achieved specific capacitance of 240 F/g in symmetric coin cells.",
                            }
                        ],
                    },
                    {
                        "paper_id": "p-on2",
                        "title": "Doped Graphene Supercapacitor Cycling",
                        "authors": ["L. Chen"],
                        "year": 2024,
                        "document_status": "abstract_only",
                        "objective": "Measure graphene stability.",
                        "methodology": "CV and GCD testing.",
                        "limitations": ["Sheet aggregation restricts ion diffusion."],
                        "evidence": [],
                    },
                    {
                        "paper_id": "p-off",
                        "title": "Quadrotor Wind Gust Compensation",
                        "authors": ["A. Pilot"],
                        "year": 2024,
                        "document_status": "full_text",
                        "objective": "Control drone trajectory.",
                        "methodology": "MPC flight controller.",
                        "limitations": ["Wind gusts destabilize hover."],
                        "evidence": [],
                    },
                ],
            }
        )
    )
    out3 = res.output
    # Off-topic gap dropped completely; unverified gap has EMPTY evidence (no evs[-1] fallback!) and is demoted
    gaps = out3["identified_research_gaps"]
    assert len(gaps) == 1
    g0 = gaps[0]
    assert g0["gap_id"] == "gap-unverified"
    assert g0["supporting_evidence"] == []
    assert g0["is_speculative"] is False
    assert g0["gap_category"] == "Unverified Candidate (Requires Review)"
    assert g0["evidence_strength"] == "weak"
    assert out3["gap_breakdown"]["evidence_supported_count"] == 0
    assert out3["gap_breakdown"]["unverified_candidates_count"] == 1
    assert out3["evidence_sufficiency"]["is_sufficient"] is False
    assert out3["evidence_sufficiency"]["can_generate_preliminary_report"] is True
    assert out3["evidence_sufficiency"]["sufficiency_level"] == "limited"


def test_short_lowercase_topic_gap_breakdown_comparative_10_dims_and_nd(monkeypatch):
    import asyncio
    from backend.app.agents.gap_analysis_agent import ResearchGapAnalysisAgent

    async def fake_llm(self, prompt: str, response_schema, **kwargs):
        return (
            LocalGapSynthesisOutput(
                is_evidence_sufficient=True,
                sufficiency_level="sufficient",
                sufficiency_message="Mock synthesis.",
                sufficiency_recommendation="Proceed with review.",
                executive_summary="Evaluated llm retrieval systems without fabricated metrics.",
                overall_conclusion="Short-topic matching retained llm paper and dropped off-topic paper.",
                themes=[
                    LocalClusterTheme(
                        cluster_id="cluster-1",
                        name="LLM Hallucination Mitigation",
                        theme="Hallucination",
                        description="Grounded generation limits in llm QA.",
                        affected_paper_ids=["llm-1"],
                    )
                ],
                tensions=[],
                gaps=[
                    LocalGapCandidate(
                        gap_id="gap-supported",
                        title="Citation Drift in LLM Context Windows",
                        gap_type="Reliability",
                        is_speculative=False,
                        gap_category="Evidence-Supported Gap",
                        description="Context overflow causes citation drift in llm responses.",
                        why_gap_exists="Verified excerpt notes citation drop beyond 8k tokens.",
                        research_significance="Improves faithfulness in long-context LLM deployments.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="Directly concerns llm context citation reliability.",
                        affected_paper_ids=["llm-1"],
                        relevant_limitations=["Citation accuracy degrades beyond 8k context tokens in llm QA."],
                        supporting_evidence=[
                            GapSupportingQuoteRef(
                                paper_id="llm-1",
                                finding="Limitations",
                                excerpt="Citation accuracy degrades beyond 8k context tokens in llm QA.",
                                page=3,
                                section="Results",
                            )
                        ],
                        evidence_strength="moderate",
                        evidence_strength_rationale="Verified full-text quote.",
                        potential_methodology="Benchmark sliding-window citation attention.",
                        future_directions=["Test retrieval-aware attention heads."],
                        proposed_research_questions=["How can attention localization preserve llm citations past 8k tokens?"],
                        proposed_objectives=["Measure citation recall across 8k-32k llm contexts."],
                    ),
                    LocalGapCandidate(
                        gap_id="gap-spec",
                        title="Speculative Formal Verifier for LLM Outputs",
                        gap_type="Future Work",
                        is_speculative=True,
                        gap_category="Speculative Opportunity",
                        description="Author future work suggests formal verifier integration.",
                        why_gap_exists="Deferred to future work by authors.",
                        research_significance="Exploratory verification direction.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="Directly targets llm output verification.",
                        affected_paper_ids=["llm-1"],
                        relevant_limitations=[],
                        supporting_evidence=[],
                        evidence_strength="speculative",
                        evidence_strength_rationale="Future work trajectory.",
                        potential_methodology="Integrate theorem checker over llm claims.",
                        future_directions=["Explore symbolic post-verification."],
                        proposed_research_questions=["Can symbolic verification filter unsupported llm assertions?"],
                        proposed_objectives=["Prototype lightweight symbolic post-verification."],
                    ),
                    LocalGapCandidate(
                        gap_id="gap-off-soil",
                        title="Soil Evaporation Noise",
                        gap_type="Measurement",
                        is_speculative=False,
                        gap_category="Evidence-Supported Gap",
                        description="Soil clay sensor evaporation noise.",
                        why_gap_exists="Off-topic check.",
                        research_significance="Low.",
                        scope_relevance="directly_relevant",
                        scope_relevance_explanation="Mock off-topic leak.",
                        affected_paper_ids=["soil-1"],
                        relevant_limitations=["Evaporation noise affects clay sensor readings."],
                        supporting_evidence=[],
                        evidence_strength="weak",
                        evidence_strength_rationale="Off topic.",
                        potential_methodology="Test soil sensors.",
                        future_directions=[],
                        proposed_research_questions=[],
                        proposed_objectives=[],
                    ),
                ],
            ),
            {"prompt_tokens": 10, "output_tokens": 10, "total_tokens": 20},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_llm)
    agent = ResearchGapAnalysisAgent()
    res = asyncio.run(
        agent.run(
            output2_payload={
                "project_id": "proj-short-llm",
                "research_topic": "llm",
                "research_question": "What limits llm citation faithfulness?",
                "papers": [
                    {
                        "paper_id": "llm-1",
                        "title": "Long-Context LLM Citation Audit",
                        "authors": [],
                        "year": None,
                        "document_status": "full_text",
                        "objective": "Audit llm citations over long contexts.",
                        "methodology": "Evaluated 3 open-weight llm models on multi-doc QA.",
                        "algorithms": ["Llama-3-8B"],
                        "dataset_name": "CiteBench",
                        "metrics": ["Citation Recall"],
                        "reported_performance": "74% recall at 8k tokens",
                        "limitations": ["Citation accuracy degrades beyond 8k context tokens in llm QA."],
                        "future_work": ["Explore symbolic post-verification."],
                        "evidence": [
                            {
                                "paper_id": "llm-1",
                                "finding": "Limitations",
                                "page": 3,
                                "section": "Results",
                                "excerpt": "Citation accuracy degrades beyond 8k context tokens in llm QA.",
                            }
                        ],
                    },
                    {
                        "paper_id": "soil-1",
                        "title": "Clay Loam Moisture Retention",
                        "authors": [],
                        "year": None,
                        "document_status": "full_text",
                        "objective": "Measure soil moisture.",
                        "methodology": "Field lysimeter measurements.",
                        "limitations": ["Evaporation noise affects clay sensor readings."],
                        "evidence": [],
                    },
                ],
            }
        )
    )
    out3 = res.output
    assert out3["corpus_coverage"]["publicationYearSpan"] == "n.d."
    assert out3["gap_breakdown"]["evidence_supported_count"] == 1
    assert out3["gap_breakdown"]["unverified_candidates_count"] == 0
    assert out3["gap_breakdown"]["speculative_opportunities_count"] == 1
    assert "llm-1" in [p["paper_id"] for p in out3["papers_analysed"]]
    gap_paper_ids = [pid for g in out3["candidate_research_gaps"] for pid in (g.get("affected_paper_ids") or [])]
    assert "llm-1" in gap_paper_ids
    assert "soil-1" not in gap_paper_ids
    assert all(g["gap_id"] != "gap-off-soil" for g in out3["candidate_research_gaps"])
    cf = out3["comparative_findings"]
    for key in (
        "objectives_comparison",
        "methodologies_and_algorithms_comparison",
        "datasets_comparison",
        "evaluation_metrics_comparison",
        "reported_results_comparison",
        "recurring_limitations",
        "contradictory_findings",
        "underexplored_research_areas",
        "methodological_limitations",
        "future_research_opportunities",
    ):
        assert key in cf, f"Missing comparative_findings dimension: {key}"


def test_agent6_validation_contract_flags_sentinels_and_syncs_dynamic_report_endpoints(client: TestClient, monkeypatch):
    import asyncio
    from backend.app.agents.report_validation_agent import ReportValidationAgent
    from backend.app.schemas.gap_analysis import ReportValidationAuditOutput

    async def fake_val_llm(self, prompt: str, response_schema, **kwargs):
        return (
            ReportValidationAuditOutput(
                section_alignment_ok=True,
                rq_ro_traceability_ok=True,
                overall_assessment="Detected metadata sentinel and placeholder topic issues.",
                issues=[],
            ),
            {"prompt_tokens": 5, "output_tokens": 5, "total_tokens": 10},
        )

    monkeypatch.setattr(OllamaLLMClient, "generate_structured", fake_val_llm)
    val_agent = ReportValidationAgent()
    bad_out3 = {
        "schema_version": "3.0.0",
        "project_id": "proj-bad-val",
        "research_topic": "Autonomous Pipeline Run",
        "research_question": "Test question?",
        "corpus_coverage": {
            "totalPapers": 1,
            "fullTextCount": 0,
            "abstractOnlyCount": 1,
            "totalEvidenceClaims": 0,
            "publicationYearSpan": "n.d.",
            "domainsRepresented": [],
        },
        "papers_analysed": [
            {
                "paper_id": "p1",
                "title": "Sample Study",
                "authors": ["Unknown Author"],
                "year": None,
                "document_status": "abstract_only",
            }
        ],
        "candidate_research_gaps": [
            {
                "gap_id": "gap-legacy-bad",
                "title": "Legacy Conflated Unverified Gap",
                "gap_category": "Unverified Candidate (Requires Review)",
                "is_speculative": True,
                "affected_paper_ids": ["p1", "missing-paper-id"],
                "supporting_evidence": [],
                "proposed_research_questions": ["RQ1?"],
                "proposed_objectives": ["RO1."],
            }
        ],
        "references": [],
    }
    val_res = asyncio.run(val_agent.run(output3_payload=bad_out3))
    v_out = val_res.output
    for k in (
        "overall_status",
        "overall_score",
        "executive_verdict",
        "sections_present_count",
        "unmatched_citations",
        "rq_ro_traceable",
    ):
        assert k in v_out, f"Missing validation key: {k}"
    assert v_out["sections_present_count"] == 13
    assert "missing-paper-id" in v_out["unmatched_citations"]
    issue_descs = " | ".join(i["description"] for i in v_out["issues"])
    assert "Autonomous Pipeline Run" in issue_descs
    assert "Unknown Author" in issue_descs
    assert "is_speculative=true" in issue_descs
    assert all("category" in i for i in v_out["issues"])

    # Test dynamic GET /api/reports/{id} & /export validation sync vs ?snapshot=true
    auth = register_user(client, email="valsync@uni.edu", full_name="Dr. Sync Reviewer")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Sync Test", "research_topic": "rag", "research_question": "Does rag calibration work?"},
    ).json()
    pid = proj["id"]

    clean_out3 = {
        "schema_version": "3.0.0",
        "project_id": pid,
        "research_topic": "rag",
        "research_question": "Does rag calibration work?",
        "corpus_coverage": {
            "totalPapers": 1,
            "fullTextCount": 1,
            "abstractOnlyCount": 0,
            "totalEvidenceClaims": 1,
            "publicationYearSpan": "n.d.",
            "domainsRepresented": ["NLP"],
        },
        "papers_analysed": [
            {
                "paper_id": "rag-1",
                "title": "Calibrated RAG Retrieval",
                "authors": ["A. Researcher"],
                "year": None,
                "document_status": "full_text",
                "objective": "Calibrate RAG retrieval confidence.",
                "methodology": "Temperature scaling on dense retriever.",
                "key_algorithms": ["DenseRAG"],
                "primary_dataset": "NaturalQuestions",
                "evaluation_metrics": ["ECE"],
                "reported_performance": "0.04 ECE",
                "reported_limitations_count": 1,
            }
        ],
        "candidate_research_gaps": [
            {
                "gap_id": "gap-001",
                "title": "Domain Shift Calibration Gap",
                "gap_category": "Evidence-Supported Gap",
                "is_speculative": False,
                "description": "Retriever calibration degrades out-of-domain.",
                "affected_paper_ids": ["rag-1"],
                "supporting_evidence": [
                    {"paper_id": "rag-1", "page": 2, "section": "Results", "excerpt": "Out-of-domain calibration ECE doubles."}
                ],
                "evidence_strength": "moderate",
                "evidence_strength_label": "Moderate evidence",
                "proposed_research_questions": ["How can RAG calibrators adapt under domain shift?"],
                "proposed_objectives": ["Evaluate OOD calibration on NaturalQuestions."],
            }
        ],
        "references": [
            {
                "index": 1,
                "paper_id": "rag-1",
                "citation_text": '[1] A. Researcher, "Calibrated RAG Retrieval," n.d.',
                "document_status": "full_text",
                "verified_evidence_citations": 1,
            }
        ],
    }

    gen = client.post(
        f"/api/projects/{pid}/reports/generate",
        headers=hdr,
        json={"output3Payload": clean_out3},
    )
    assert gen.status_code == 201, gen.text
    rep_id = gen.json()["report"]["id"]
    assert gen.json()["report"]["review_status"] == "unreviewed"

    # Submit validation approval AFTER report generation
    val_save = client.put(
        f"/api/projects/{pid}/validation",
        headers=hdr,
        json={
            "output3_fingerprint": gen.json()["report"]["output3_fingerprint"],
            "overall_status": "approved",
            "reviewer_name": "Dr. Sync Reviewer",
            "claim_verifications": {
                "claim-gap-001": {"status": "supported", "notes": "Verified page 2."}
            },
            "reviewer_notes": "Approved after human inspection.",
        },
    )
    assert val_save.status_code in (200, 201), val_save.text

    # Dynamic report reflects latest validation
    live = client.get(f"/api/reports/{rep_id}", headers=hdr).json()["report"]
    assert live["review_status"] == "approved"
    assert live["is_validated_export"] is True
    assert "Dr. Sync Reviewer" in live["markdown"]

    # Snapshot preserves pre-validation state
    snap = client.get(f"/api/reports/{rep_id}?snapshot=true", headers=hdr).json()["report"]
    assert snap["review_status"] == "unreviewed"
    assert snap["is_validated_export"] is False

    # Dynamic markdown/docx/pdf exports work cleanly
    md_dyn = client.get(f"/api/reports/{rep_id}/export?format=markdown", headers=hdr)
    assert md_dyn.status_code == 200 and "Dr. Sync Reviewer" in md_dyn.text
    docx_dyn = client.get(f"/api/reports/{rep_id}/export?format=docx", headers=hdr)
    assert docx_dyn.status_code == 200 and docx_dyn.content[:2] == b"PK"
    pdf_dyn = client.get(f"/api/reports/{rep_id}/export?format=pdf", headers=hdr)
    assert pdf_dyn.status_code == 200 and pdf_dyn.content[:5] == b"%PDF-"


