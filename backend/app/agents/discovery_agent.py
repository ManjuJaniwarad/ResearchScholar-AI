"""Agent 1: Academic Discovery Agent.

Local-first scholarly discovery powered by local Ollama LLM reasoning and local corpus
retrieval (uploaded PDFs, indexed FAISS RAG chunks, project collections, and imported
bibliographic metadata). Optional external scholarly APIs and IEEE institutional discovery
remain strictly gated by configuration and never fabricate metadata.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

from pymongo.database import Database

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.core.config import get_settings
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client
from backend.app.rag.rag_service import RAGService, get_rag_service
from backend.app.schemas.discovery import (
    DiscoveryQueryPlan,
    DiscoveryRelevanceBatch,
    DiscoverySearchRequest,
)
from backend.app.services.academic_search_service import (
    build_output1_payload,
    deduplicate_papers,
    execute_federated_search,
    filter_papers,
    search_local_corpus,
)

DISCOVERY_PLANNER_SYSTEM = """You are the Academic Discovery Agent inside ResearchScholar AI.
Your job is to understand the research topic/question and generate structured concepts, academic synonyms, and search queries for searching the local document corpus (uploaded PDFs, FAISS RAG chunks, imported bibliographic metadata, and saved project libraries) as well as optional configured scholarly repositories.
Rules:
1. Classify the academic domain accurately.
2. Identify key technical concepts and legitimate academic synonyms.
3. Produce 2 to 5 concise, clean search queries (3 to 8 words each) without noisy punctuation.
4. Recommend suitable local or configured repositories (include "Local Corpus" first when working offline/local-first).
5. Never invent citations, papers, DOIs, or authors."""

DISCOVERY_RANKER_SYSTEM = """You are the Academic Discovery Relevance Evaluator inside ResearchScholar AI.
You will receive a research topic/question and a JSON list of REAL papers retrieved from the user's local corpus (uploaded PDFs, RAG excerpts, imported bibliographic metadata) and/or permitted scholarly sources.
Rules:
1. Evaluate EVERY paper strictly by its provided paper_id, title, abstract, matched_excerpts, extracted_text_preview, keywords, venue, and year.
2. Perform semantic, contextual evaluation — do NOT accept a paper solely because a single isolated keyword overlaps when its methodology, domain, or study subject is clearly unrelated.
3. Score relevance_score between 0.0 and 1.0 accurately:
   - 0.80-1.00: highly_relevant (directly studies the target topic/question)
   - 0.60-0.79: relevant (strongly connected methodology, system, or domain)
   - 0.35-0.59: adjacent (tangential background only; set recommend_select=false)
   - 0.00-0.34: off_topic (unrelated domain/topic; set recommend_select=false)
4. Provide a clear, honest 1-2 sentence relevance_explanation grounded in the actual title, abstract, or PDF excerpts. If abstract and PDF text are missing, explicitly note that relevance is inferred from title/metadata only.
5. Set recommend_select=true ONLY for papers scoring >= 0.55 that genuinely contribute to the research topic. Never recommend selecting off_topic papers.
6. Never invent or alter paper metadata."""


class AcademicDiscoveryAgent:
    AGENT_NAME = "Academic Discovery Agent"
    AGENT_ROLE = "Local-First Semantic Query Planning, Corpus Retrieval & LLM Relevance Scoring"

    def __init__(
        self,
        llm_client: Optional[OllamaLLMClient] = None,
        rag_service: Optional[RAGService] = None,
    ) -> None:
        self.llm = llm_client or get_ollama_client()
        self.rag = rag_service or get_rag_service()

    async def run(
        self,
        request: DiscoverySearchRequest,
        project_id: Optional[str] = None,
        ieee_institutional_url: Optional[str] = None,
        db: Optional[Database] = None,
        user_id: Optional[str] = None,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        clean_topic = (request.topic or "").strip()
        if len(clean_topic) < 2:
            raise ValueError("Research topic is required and must be at least 2 characters.")
        settings = get_settings()
        total_usage: Dict[str, Any] = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}
        warnings: List[str] = []
        task_plan = [
            "1. Plan structured research concepts & queries via local Ollama LLM",
            "2. Search local corpus (uploaded PDFs, FAISS RAG chunks, project libraries & imported metadata)",
            "3. Deduplicate DOIs/titles and apply year/inclusion/exclusion filters",
            "4. Evaluate contextual relevance via local Ollama LLM and reject off-topic/insufficient matches",
        ]
        tools_used = ["ollama_structured_llm", "local_corpus_retriever", "doi_title_deduplicator"]
        reasoning_trace: List[Dict[str, Any]] = []

        resolved_project_id = project_id or request.project_id or "rs-proj-ad-hoc"

        # Step 1: Local Ollama Structured Query Planning
        planner_prompt = (
            f"Research Topic: {request.topic}\n"
            f"Research Question: {request.question or 'Not specified'}\n"
            f"Objectives: {json.dumps(request.objectives)}\n"
            f"Preferred Domain: {request.domain or 'Auto-detect'}\n"
            f"User Keywords: {json.dumps(request.keywords)}\n"
            f"Inclusion Terms: {json.dumps(request.inclusionTerms)}\n"
            f"Exclusion Terms: {json.dumps(request.exclusionTerms)}\n"
            "Produce a DiscoveryQueryPlan for local corpus and scholarly discovery."
        )

        query_plan, plan_usage = await self.llm.generate_structured(
            prompt=planner_prompt,
            response_schema=DiscoveryQueryPlan,
            system_instruction=DISCOVERY_PLANNER_SYSTEM,
            temperature=0.1,
            max_output_tokens=2048,
        )
        self._accumulate_usage(total_usage, plan_usage)
        reasoning_trace.append(
            {
                "step": "query_planning",
                "domain": query_plan.classified_domain,
                "queries": query_plan.search_queries,
            }
        )

        queries = [q.strip() for q in query_plan.search_queries if q and q.strip()]
        if request.topic.strip() not in queries:
            queries.insert(0, request.topic.strip())
        if request.keywords:
            kw_query = f"{request.topic.strip()} {' '.join(request.keywords[:3])}".strip()
            if kw_query not in queries:
                queries.append(kw_query)

        # Step 2: Local-First Corpus Retrieval + Configuration-Gated Optional External Search
        raw_papers: List[Dict[str, Any]] = []
        source_attribution: Dict[str, Dict[str, Any]] = {}
        sources_succeeded: List[str] = []
        requested_sources = list(request.preferredSources or ["Local Corpus"])
        sources_queried = list(requested_sources)

        local_stats: Dict[str, Any] = {}
        if request.includeLocalCorpus and db is not None and user_id is not None:
            if "Local Corpus" not in sources_queried:
                sources_queried.insert(0, "Local Corpus")
            local_papers, local_stats = await search_local_corpus(
                db=db,
                user_id=user_id,
                project_id=project_id,
                queries=queries[:4],
                search_scope=request.searchScope,
                ieee_institutional_url=ieee_institutional_url,
                rag_service=self.rag,
            )
            raw_papers.extend(local_papers)
            if local_stats.get("faiss_semantic_hits", 0) > 0 and "faiss_vector_retriever" not in tools_used:
                tools_used.append("faiss_vector_retriever")
            source_attribution["Local Corpus"] = {
                "status": "success" if local_papers else "empty",
                "count": len(local_papers),
                "message": None if local_papers else "No local PDFs, indexed chunks, or imported records found yet.",
                "stats": local_stats,
            }
            if local_papers:
                sources_succeeded.append("Local Corpus")
        elif "Local Corpus" in sources_queried:
            source_attribution["Local Corpus"] = {
                "status": "empty",
                "count": 0,
                "message": "No persisted user corpus session provided.",
            }

        external_requested = [s for s in requested_sources if s != "Local Corpus"]
        per_source_limit = min(40, max(request.papersRequired + 5, 15))

        run_external = settings.external_academic_apis_enabled or (
            settings.ieee_discovery_enabled and "IEEE Xplore" in external_requested
        )
        if external_requested:
            if run_external:
                tools_used.append("federated_scholarly_search")
                ext_papers, ext_attr, ext_ok = await execute_federated_search(
                    queries=queries[:4],
                    preferred_sources=external_requested,
                    limit_per_source=per_source_limit,
                    ieee_api_key=request.ieeeApiKey,
                    ieee_institutional_url=ieee_institutional_url,
                )
                raw_papers.extend(ext_papers)
                source_attribution.update(ext_attr)
                for s in ext_ok:
                    if s not in sources_succeeded:
                        sources_succeeded.append(s)
            else:
                for src in external_requested:
                    source_attribution[src] = {
                        "status": "disabled_by_local_policy",
                        "count": 0,
                        "message": (
                            "External academic APIs are disabled in local-first mode "
                            "(LOCAL_CORPUS_ONLY=true / ENABLE_EXTERNAL_ACADEMIC_APIS=false)."
                        ),
                    }

        # Step 3: Deduplication & Filtering
        deduped = deduplicate_papers(raw_papers)
        filtered = filter_papers(
            deduped,
            year_range=request.yearRange,
            inclusion_terms=request.inclusionTerms,
            exclusion_terms=request.exclusionTerms,
        )
        reasoning_trace.append(
            {
                "step": "corpus_retrieval_and_filter",
                "local_corpus_only": settings.LOCAL_CORPUS_ONLY,
                "raw_count": len(raw_papers),
                "deduplicated": len(deduped),
                "filtered": len(filtered),
                "sources_succeeded": sources_succeeded,
            }
        )

        # Step 4: Local Ollama Contextual Relevance Scoring over Retrieved Candidates
        candidate_pool = filtered[: min(35, max(request.papersRequired * 2, 20))]
        accepted_papers: List[Dict[str, Any]] = []
        rejected_candidates: List[Dict[str, Any]] = []
        insufficient_local_corpus = False
        corpus_guidance: List[str] = []

        if candidate_pool:
            compact_candidates = [
                {
                    "paper_id": p["paper_id"],
                    "title": p["title"],
                    "year": p.get("year"),
                    "source": p.get("source"),
                    "venue": p.get("venue"),
                    "keywords": p.get("keywords") or [],
                    "has_abstract": p.get("has_abstract", False),
                    "has_uploaded_pdf": bool(p.get("has_uploaded_pdf")),
                    "abstract": (p.get("abstract") or "")[:900],
                    "matched_excerpts": p.get("matched_excerpts") or [],
                    "extracted_text_preview": (p.get("extracted_text_preview") or "")[:900],
                }
                for p in candidate_pool
            ]
            all_assessments = []
            corpus_observation_parts = []

            batch_size = 5
            for batch_start in range(0, len(compact_candidates), batch_size):
                candidate_batch = compact_candidates[
                    batch_start:batch_start + batch_size
                ]

                ranker_prompt = (
                    f"Research Topic: {request.topic}\n"
                    f"Research Question: {request.question or 'Not specified'}\n"
                    f"Classified Domain: {query_plan.classified_domain}\n"
                    f"Candidate Papers JSON:\n"
                    f"{json.dumps(candidate_batch, ensure_ascii=False)}\n\n"
                    f"Evaluate EVERY paper_id in this batch "
                    f"({len(candidate_batch)} papers) contextually and "
                    "return DiscoveryRelevanceBatch."
                )

                relevance_batch, rank_usage = await self.llm.generate_structured(
                    prompt=ranker_prompt,
                    response_schema=DiscoveryRelevanceBatch,
                    system_instruction=DISCOVERY_RANKER_SYSTEM,
                    temperature=0.1,
                    max_output_tokens=1536,
                )

                self._accumulate_usage(total_usage, rank_usage)
                all_assessments.extend(relevance_batch.assessments)

                if relevance_batch.corpus_observations:
                    corpus_observation_parts.append(
                        relevance_batch.corpus_observations
                    )

            assessment_map = {
                assessment.paper_id: assessment
                for assessment in all_assessments
            }
            corpus_observations = " ".join(corpus_observation_parts)

            for paper in candidate_pool:
                pid = paper["paper_id"]
                assessment = assessment_map.get(pid)
                if assessment:
                    score = round(float(assessment.relevance_score), 3)
                    label = assessment.relevance_label
                    paper["relevance_score"] = score
                    paper["relevance_label"] = label
                    paper["relevance_explanation"] = assessment.relevance_explanation
                    paper["is_selected"] = bool(assessment.recommend_select) and label != "off_topic"
                    combined_warnings = list(paper.get("metadata_warnings") or [])
                    for w in assessment.metadata_warnings:
                        if w and w not in combined_warnings:
                            combined_warnings.append(w)
                    paper["metadata_warnings"] = combined_warnings
                else:
                    paper["relevance_score"] = None
                    paper["relevance_label"] = "off_topic"
                    paper["relevance_explanation"] = "Relevance score unavailable because the local LLM did not return an assessment for this candidate."
                    paper["is_selected"] = False
                    combined_warnings = list(paper.get("metadata_warnings") or [])
                    omit_warning = "Relevance score unavailable: candidate omitted from LLM evaluation."
                    if omit_warning not in combined_warnings:
                        combined_warnings.append(omit_warning)
                    paper["metadata_warnings"] = combined_warnings

                score_val = paper.get("relevance_score")
                is_tangential_reject = (
                    paper["relevance_label"] == "off_topic"
                    or not isinstance(score_val, (int, float))
                    or score_val < 0.50
                    or (paper["relevance_label"] == "adjacent" and not paper["is_selected"])
                )
                if is_tangential_reject:
                    paper["is_selected"] = False
                    rejected_candidates.append(
                        {
                            "paper_id": pid,
                            "title": paper.get("title"),
                            "relevance_score": paper["relevance_score"],
                            "relevance_label": paper["relevance_label"],
                            "relevance_explanation": paper["relevance_explanation"],
                            "is_selected": False,
                        }
                    )
                else:
                    accepted_papers.append(paper)

            accepted_papers.sort(
                key=lambda x: (
                    x.get("relevance_score") if isinstance(x.get("relevance_score"), (int, float)) else -1.0,
                    x.get("faiss_similarity") or 0.0,
                    x.get("citation_count") or 0,
                ),
                reverse=True,
            )
    
            if not accepted_papers:
                insufficient_local_corpus = True
                corpus_guidance = [
                    "Upload relevant research PDFs in Module 2 (they are automatically indexed into the local corpus).",
                    "Or import bibliographic records (JSON, BibTeX, RIS) for your research topic.",
                ]
                corpus_observations = (
                    f"Insufficient local corpus: evaluated {len(rejected_candidates)} local record(s), "
                    f"and all were rejected as off-topic for '{request.topic}'. {corpus_observations}"
                ).strip()
                warnings.append(corpus_observations)
        else:
            insufficient_local_corpus = True
            corpus_guidance = [
                "Upload research PDFs to this project so they are automatically extracted and indexed locally.",
                "Or import bibliographic metadata records (JSON, BibTeX, or RIS) into your local library.",
            ]
            corpus_observations = (
                "No matching local papers or indexed PDFs were found in your corpus. "
                "Upload PDF documents or import bibliographic metadata (JSON/BibTeX/RIS) to begin local-first discovery."
            )
            warnings.append(corpus_observations)

        final_papers = accepted_papers[: request.papersRequired]
        duration_ms = int((time.monotonic() - started) * 1000)

        for src, meta in source_attribution.items():
            st = meta.get("status")
            if st not in ("success", "disabled_by_local_policy"):
                warnings.append(f"{src}: {meta.get('message') or st}")

        query_expansion = {
            "classifiedDomain": query_plan.classified_domain,
            "researchConcepts": query_plan.research_concepts,
            "synonyms": query_plan.synonyms,
            "searchQueries": queries,
            "recommendedSources": query_plan.recommended_sources,
            "reasoningSummary": query_plan.reasoning_summary,
            "corpusObservations": corpus_observations,
        }

        agent_meta = {
            "agent_name": self.AGENT_NAME,
            "agent_role": self.AGENT_ROLE,
            "model_used": self.llm.model_name,
            "provider": self.llm.provider_name,
            "duration_ms": duration_ms,
            "token_usage": total_usage,
            "local_corpus_only": settings.LOCAL_CORPUS_ONLY,
            "external_apis_enabled": settings.external_academic_apis_enabled,
            "ieee_discovery_enabled": settings.ieee_discovery_enabled,
        }

        output1 = build_output1_payload(
            project_id=resolved_project_id,
            research_topic=request.topic,
            research_question=request.question or "",
            domain=request.domain or query_plan.classified_domain,
            papers=final_papers,
            query_expansion=query_expansion,
            sources_queried=sources_queried,
            sources_succeeded=sources_succeeded,
            source_attribution=source_attribution,
            filters_applied={
                "yearRange": request.yearRange,
                "inclusionTerms": request.inclusionTerms,
                "exclusionTerms": request.exclusionTerms,
                "papersRequired": request.papersRequired,
                "searchScope": request.searchScope,
            },
            total_retrieved=len(raw_papers),
            deduplicated_count=len(deduped),
            execution_time_ms=duration_ms,
            agent_metadata=agent_meta,
            extra_metadata={
                "local_corpus_only": settings.LOCAL_CORPUS_ONLY,
                "insufficient_local_corpus": insufficient_local_corpus,
                "corpus_guidance": corpus_guidance,
                "rejected_candidates": rejected_candidates,
                "local_corpus_stats": local_stats,
            },
        )

        return AgentExecutionResult(
            agent_name=self.AGENT_NAME,
            agent_role=self.AGENT_ROLE,
            objective=f"Discover and contextually evaluate local and permitted scholarly sources for '{request.topic}'",
            model_used=self.llm.model_name,
            status="completed" if final_papers else "completed_empty",
            duration_ms=duration_ms,
            token_usage=total_usage,
            task_plan=task_plan,
            tools_used=tools_used,
            reasoning_trace=reasoning_trace,
            warnings=warnings,
            notes=query_plan.reasoning_summary,
            output=output1,
        )

    @staticmethod
    def _accumulate_usage(acc: Dict[str, Any], usage: Dict[str, Any]) -> None:
        acc["calls"] += 1
        for k in ("prompt_tokens", "output_tokens", "total_tokens"):
            val = usage.get(k)
            if isinstance(val, int):
                acc[k] += val
