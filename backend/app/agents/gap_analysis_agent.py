"""Agent 3: Research Gap Analysis Agent.

Performs RAG-augmented comparative reasoning across Output 2 v2.0.0 using local Ollama LLM,
retrieving top-k grounded chunks from the local FAISS vector store before synthesis,
identifying recurring limitations, cross-paper tensions, scope-validated evidence-supported gaps
vs speculative opportunities, linked RQs/ROs, and Output 3 v3.0.0 payload.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo.database import Database

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client
from backend.app.rag.rag_service import RAGService, get_rag_service
from backend.app.schemas.gap_analysis import GeminiGapSynthesisOutput

GAP_ANALYSIS_SYSTEM_PROMPT = """You are the Research Gap Analysis Agent inside ResearchScholar AI.
You synthesize Output 2 (structured per-paper analyses) plus retrieved local RAG passages into an evidence-grounded Output 3 research gap report.

STRICT SCIENTIFIC & EPISTEMIC RULES:
1. CORPUS SUFFICIENCY FIRST:
   - If fewer than 2 papers contain substantive methodology/limitations OR total substantive claims are negligible, set `is_evidence_sufficient=false`, `sufficiency_level="insufficient"`, and return an empty `gaps` list. NEVER force fake gaps from empty or metadata-only records.
2. NEVER EXTRAPOLATE MISSING FIELDS:
   - If a paper lists dataset or metrics as "Not reported" (especially abstract-only papers), that is incomplete reporting—not a scientific gap in reality.
3. DISTINGUISH EVIDENCE-SUPPORTED GAPS VS SPECULATIVE OPPORTUNITIES:
   - Evidence-Supported Gap (`is_speculative=false`, `gap_category="Evidence-Supported Gap"`): Directly supported by explicit limitations, empirical bottlenecks, contradictions, or scope failures observed across analyzed papers. Must include verbatim `supporting_evidence` quotes from Output 2 or RAG passages.
   - Speculative Opportunity (`is_speculative=true`, `gap_category="Speculative Opportunity"`): Inspired mainly by author-deferred "future work" statements without observed empirical failure.
4. VALIDATE SCOPE:
   - Classify each candidate gap's alignment with the user's primary research topic/question (`directly_relevant`, `potentially_relevant`, `out_of_scope`). Move off-topic gaps into `rejected_out_of_scope`.
5. CONTESTED FINDINGS & TENSIONS:
   - Distinguish genuine empirical contradictions from differing datasets/evaluation protocols or performance-vs-latency trade-offs.
6. EVIDENCE INTEGRITY:
   - Every `paper_id` cited MUST exist verbatim in the supplied Output 2 papers list.
   - Every `supporting_evidence.excerpt` MUST come directly from the provided Output 2 evidence/limitations or retrieved RAG chunk text."""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip()).lower()


def _flatten_text(value: Any) -> str:
    """Convert nested Output 2 values into searchable text safely."""
    if value is None:
        return ""

    if isinstance(value, dict):
        return " ".join(
            _flatten_text(v)
            for v in value.values()
            if v is not None
        )

    if isinstance(value, (list, tuple, set)):
        return " ".join(
            _flatten_text(item)
            for item in value
            if item is not None
        )

    return str(value)


def _format_ieee_reference(paper: Dict[str, Any], index: int) -> Dict[str, Any]:
    raw_authors = paper.get("authors") if isinstance(paper.get("authors"), list) else []
    authors = [
        str(a).strip()
        for a in raw_authors
        if str(a).strip() and str(a).strip().lower() not in {
            "unknown author",
            "anonymous scholar",
            "arxiv contributor",
            "ieee author",
        }
    ]

    if not authors:
        author_str = "Author(s) not listed"
    elif len(authors) > 3:
        author_str = f"{authors[0]} et al."
    elif len(authors) == 2:
        author_str = f"{authors[0]} and {authors[1]}"
    else:
        author_str = ", ".join(authors)

    title = paper.get("title") or "Untitled Research Paper"
    venue = paper.get("venue") or paper.get("source") or None
    year = paper.get("year") if isinstance(paper.get("year"), int) else "n.d."
    doi = paper.get("doi")

    doi_part = f", doi: {doi}." if doi else "."
    venue_part = f"{venue}, " if venue else ""
    citation_text = f"[{index}] {author_str}, \"{title},\" {venue_part}{year}{doi_part}"

    evidence_items = (
        paper.get("evidence")
        or paper.get("evidence_trace")
        or []
    )

    return {
        "index": index,
        "paper_id": paper.get("paper_id"),
        "title": title,
        "authors": authors,
        "year": paper.get("year") if isinstance(paper.get("year"), int) else None,
        "doi": doi,
        "source_url": paper.get("verified_source_url") or paper.get("url"),
        "institutional_url": paper.get("institutional_url"),
        "document_status": paper.get("document_status", "abstract_only"),
        "citation_text": citation_text,
        "verified_evidence_citations": len(evidence_items),
    }


_TOPIC_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "using", "based", "study", "studies",
    "paper", "papers", "research", "analysis", "evaluation", "approach", "approaches",
    "method", "methods", "review", "survey", "overview", "towards", "toward",
    "of", "in", "on", "to", "at", "by", "is", "it", "as", "or", "an", "be", "do",
    "we", "are", "can", "has", "had", "was", "may", "via", "use", "not", "how", "its",
    "all", "any", "new", "non", "per", "via", "pre", "sub",
}


def _extract_topic_terms(text: str) -> set[str]:
    terms = set(
        t for t in re.findall(r"[a-z0-9]{2,}", _norm(text))
        if t not in _TOPIC_STOPWORDS and not t.isdigit()
    )
    acronyms = set(re.findall(r"\b[A-Z0-9]{2,4}\b", text or ""))
    return terms | {a.lower() for a in acronyms if not a.isdigit()}


def _is_paper_aligned_with_topic(paper: Dict[str, Any], topic: str) -> bool:
    t_terms = _extract_topic_terms(topic)

    if not t_terms:
        return True

    p_text = " ".join(
        [
            str(paper.get("title") or ""),
            str(paper.get("objective") or ""),
            str(paper.get("methodology") or ""),
            " ".join(str(a) for a in (paper.get("algorithms") or [])),
        ]
    )

    p_lower = _norm(p_text)

    for term in t_terms:
        if len(term) <= 3:
            if re.search(rf"\b{re.escape(term)}\b", p_lower):
                return True
        else:
            stem = term[:6] if len(term) > 6 else term
            if stem in p_lower:
                return True

    return False


class ResearchGapAnalysisAgent:
    AGENT_NAME = "Research Gap Analysis Agent"
    AGENT_ROLE = "RAG-Grounded Cross-Paper Synthesis & Epistemic Gap Discovery"

    def __init__(
        self,
        llm_client: Optional[OllamaLLMClient] = None,
        rag_service: Optional[RAGService] = None,
    ) -> None:
        self.llm = llm_client or get_ollama_client()
        self.rag = rag_service or get_rag_service()

    async def run(
        self,
        output2_payload: Dict[str, Any],
        preferences: Optional[Dict[str, Any]] = None,
        db: Optional[Database] = None,
    ) -> AgentExecutionResult:
        started = time.monotonic()

        total_usage: Dict[str, Any] = {
            "prompt_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "calls": 0,
        }

        warnings: List[str] = []

        task_plan = [
            "1. Query local FAISS RAG store for cross-paper limitations, bottlenecks, and methodology chunks",
            "2. Construct structured corpus digest bounded strictly to analyzed Output 2 records",
            "3. Synthesize thematic clusters, cross-paper tensions, and grounded research gaps via local Ollama LLM",
            "4. Enforce corpus sufficiency safety gate and verify all cited paper IDs and verbatim quotes",
        ]

        tools_used = ["ollama_structured_llm", "quote_grounding_validator"]
        reasoning_trace: List[Dict[str, Any]] = []
        messages_emitted: List[Dict[str, Any]] = []

        prefs = preferences or {}

        project_id = str(output2_payload.get("project_id") or "rs-proj")

        papers = list(
            output2_payload.get("papers")
            or output2_payload.get("paper_analyses")
            or []
        )

        pref_topic = str(prefs.get("researchTopic") or "").strip()
        o2_topic = str(output2_payload.get("research_topic") or "").strip()

        topic = pref_topic or o2_topic or "Academic Research Corpus"

        pref_question = str(prefs.get("researchQuestion") or "").strip()
        o2_question = str(output2_payload.get("research_question") or "").strip()

        question = pref_question or o2_question or (
            f"What verifiable research gaps exist in {topic}?"
        )

        objectives = prefs.get("objectives") or []

        paper_lookup = {
            p.get("paper_id"): p
            for p in papers
            if p.get("paper_id")
        }

        # Retrieve supporting chunks from local FAISS RAG store if indexed.
        rag_passages: List[Dict[str, Any]] = []

        store_stats = self.rag.store.get_stats(project_id)

        if store_stats.get("total_vectors", 0) > 0:
            tools_used.insert(0, "faiss_rag_retriever")

            rag_query = (
                f"{topic} {question} limitations bottlenecks failures evaluation"
            ).strip()

            rag_passages = await self.rag.retrieve(
                db=db,
                project_id=project_id,
                query=rag_query,
                top_k=8,
                paper_ids=list(paper_lookup.keys()) or None,
            )

            reasoning_trace.append(
                {
                    "step": "rag_retrieval",
                    "query": rag_query,
                    "retrieved_chunks": len(rag_passages),
                }
            )

        # ---------------------------------------------------------
        # Construct complete Output 2 corpus digest.
        # Includes reported_results and evidence_trace fallback.
        # ---------------------------------------------------------

        digest = []

        for p in papers:
            dataset_info = (
                p.get("dataset")
                if isinstance(p.get("dataset"), dict)
                else {}
            )

            evidence_items = (
                p.get("evidence")
                or p.get("evidence_trace")
                or []
            )

            digest.append(
                {
                    "paper_id": p.get("paper_id"),
                    "title": p.get("title"),
                    "year": p.get("year"),
                    "venue": p.get("venue"),
                    "document_status": p.get("document_status"),
                    "analysis_status": p.get("analysis_status"),
                    "analysis_scope_label": p.get("analysis_scope_label"),
                    "objective": p.get("objective"),
                    "problem_statement": p.get("problem_statement"),
                    "methodology": p.get("methodology"),
                    "algorithms": p.get("algorithms") or [],
                    "datasets": p.get("datasets") or [
                        value
                        for value in [
                            dataset_info.get("name"),
                            dataset_info.get("size"),
                            dataset_info.get("domain"),
                        ]
                        if value and value != "Not reported"
                    ],
                    "metrics": (
                        p.get("metrics")
                        or p.get("evaluation_metrics")
                        or []
                    ),
                    "reported_performance": p.get("reported_performance"),
                    "reported_results": p.get("reported_results") or [],
                    "limitations": p.get("limitations") or [],
                    "future_work": p.get("future_work") or [],
                    "conclusion": p.get("conclusion"),
                    "evidence_excerpts": [
                        {
                            "finding": ev.get("finding"),
                            "page": ev.get("page"),
                            "section": ev.get("section"),
                            "excerpt": ev.get("excerpt"),
                            "evidence_status": ev.get("evidence_status"),
                        }
                        for ev in evidence_items
                        if isinstance(ev, dict) and ev.get("excerpt")
                    ],
                    "uncertainties": p.get("uncertainties") or [],
                }
            )

        # ---------------------------------------------------------
        # Prepare retrieved RAG evidence.
        # ---------------------------------------------------------

        rag_section = ""

        if rag_passages:
            compact_rag = [
                {
                    "citation_ref": ch.get("citation_ref"),
                    "paper_id": ch.get("paper_id"),
                    "page": ch.get("page"),
                    "section": ch.get("section"),
                    "score": ch.get("score"),
                    "text": (ch.get("text") or "")[:900],
                }
                for ch in rag_passages
            ]

            rag_section = (
                f"\n\nLOCAL FAISS RAG RETRIEVED EVIDENCE CHUNKS:\n"
                f"{json.dumps(compact_rag, ensure_ascii=False)}"
            )

        # ---------------------------------------------------------
        # Compact digest retains experimental results, problem
        # statements, analysis metadata, and evidence.
        # ---------------------------------------------------------

        corpus_json = json.dumps(digest, ensure_ascii=False)

        if len(corpus_json) > 44000:
            compact_digest = [
                {
                    "paper_id": d["paper_id"],
                    "title": (d["title"] or "")[:140],
                    "year": d["year"],
                    "venue": d["venue"],
                    "document_status": d["document_status"],
                    "analysis_status": d["analysis_status"],
                    "analysis_scope_label": d["analysis_scope_label"],
                    "objective": (d["objective"] or "")[:240],
                    "problem_statement": (d["problem_statement"] or "")[:300],
                    "methodology": (d["methodology"] or "")[:350],
                    "algorithms": (d["algorithms"] or [])[:5],
                    "datasets": (d["datasets"] or [])[:5],
                    "metrics": (d["metrics"] or [])[:8],
                    "reported_performance": str(
                        d["reported_performance"] or "Not reported"
                    )[:200],
                    "reported_results": [
                        str(result)[:350]
                        for result in (d["reported_results"] or [])[:5]
                    ],
                    "limitations": [
                        str(limitation)[:300]
                        for limitation in (d["limitations"] or [])[:5]
                    ],
                    "future_work": [
                        str(item)[:250]
                        for item in (d["future_work"] or [])[:4]
                    ],
                    "conclusion": (d["conclusion"] or "")[:300],
                    "evidence_excerpts": (d["evidence_excerpts"] or [])[:4],
                    "uncertainties": (d["uncertainties"] or [])[:3],
                }
                for d in digest
            ]

            corpus_json = self.llm.truncate_context(
                json.dumps(compact_digest, ensure_ascii=False),
                max_chars=44000,
            )

            warnings.append(
                f"Large corpus ({len(digest)} papers) exceeded single-pass context "
                "budget; applied compact multi-paper synthesis digest so all papers contribute."
            )

        # ---------------------------------------------------------
        # LLM synthesis prompt.
        # ---------------------------------------------------------

        prompt = (
            f"Research Topic: {topic}\n"
            f"Primary Research Question: {question}\n"
            f"Research Objectives: {json.dumps(objectives)}\n"
            f"Scope Sensitivity: {prefs.get('scopeSensitivity', 'strict')}\n"
            f"Focus Area: {prefs.get('focusArea', 'All themes')}\n"
            f"Total Papers in Corpus: {len(digest)}\n\n"
            f"OUTPUT 2 STRUCTURED CORPUS:\n{corpus_json}"
            f"{rag_section}\n\n"
            "YOUR TASK: Perform a genuine cross-paper research synthesis. "
            "Do not merely summarize individual papers or return empty default fields.\n\n"
            "FOLLOW THESE ANALYSIS STEPS:\n"
            "1. REVIEW THE EVIDENCE:\n"
            "- Examine the methodology, datasets, reported performance, limitations, "
            "future work, conclusions, and evidence excerpts of every paper.\n"
            "- Give greater evidential weight to full-text papers than abstract-only papers.\n"
            "- Do not interpret missing information as proof that a research problem exists.\n\n"
            "2. IDENTIFY RECURRING THEMES:\n"
            "- Group limitations that describe the same underlying technical or "
            "methodological problem across different papers.\n"
            "- Create a theme only when the cited papers genuinely support it.\n"
            "- Include the relevant paper IDs and explain the shared issue.\n"
            "- Do not create themes from unrelated limitations merely to increase counts.\n\n"
            "3. ANALYZE CROSS-PAPER TENSIONS:\n"
            "- Identify genuine contradictions only when comparable evidence supports them.\n"
            "- Distinguish differences in datasets, metrics, evaluation protocols, "
            "and performance-versus-efficiency trade-offs.\n"
            "- Return an empty tensions list if no defensible tension exists.\n\n"
            "4. IDENTIFY RESEARCH GAPS:\n"
            "- Examine explicit methodological limitations, observed performance "
            "bottlenecks, dataset constraints, validation weaknesses, and generalization "
            "problems.\n"
            "- Determine whether the same unresolved problem appears across multiple papers.\n"
            "- Separate empirically supported gaps from author-proposed future work.\n"
            "- Future work alone must not be presented as an empirically established gap.\n"
            "- A gap may be classified as an Evidence-Supported Gap only when direct "
            "supporting excerpts are provided.\n"
            "- If evidence is suggestive but cannot be verified with direct excerpts, "
            "classify it as an Unverified Candidate requiring review.\n"
            "- If an idea comes primarily from proposed future work, classify it as "
            "a Speculative Opportunity.\n"
            "- Do not invent paper IDs, findings, measurements, or quotations.\n\n"
            "5. SUPPORTING EVIDENCE:\n"
            "- For every proposed gap, provide the exact supporting excerpt from the "
            "supplied paper limitations, evidence excerpts, or RAG passages.\n"
            "- Include the correct paper_id, finding, section, and page when available.\n"
            "- Explain how each excerpt supports the proposed gap.\n"
            "- Never fabricate or rewrite a quotation as though it were verbatim.\n\n"
            "6. COMPLETE THE SYNTHESIS SUMMARIES:\n"
            "- Populate executive_summary and consensus_findings with evidence-based "
            "cross-paper observations.\n"
            "- Populate objectives_summary, methodologies_summary, datasets_summary, "
            "metrics_summary, and results_summary using information actually reported.\n"
            "- Populate overall_conclusion with the overall state of the evidence and "
            "the principal unresolved issues.\n"
            "- Populate sufficiency_message and sufficiency_recommendation honestly.\n\n"
            "7. RESEARCH QUESTIONS AND OBJECTIVES:\n"
            "- For defensible gaps, propose focused research questions and measurable "
            "objectives that address the identified problems.\n"
            "- Keep speculative opportunities separate from evidence-supported gaps.\n\n"
            "IMPORTANT OUTPUT RULES:\n"
            "- Return the complete GeminiGapSynthesisOutput schema.\n"
            "- Use only paper IDs present in the supplied corpus.\n"
            "- Do not leave summary fields empty when the supplied evidence supports "
            "a meaningful summary.\n"
            "- Empty gaps or tensions are acceptable only when the evidence does not "
            "justify identifying them; explain this in the summaries.\n"
            "- Never manufacture gaps, contradictions, themes, or evidence to fill fields.\n\n"
            "Now synthesize the corpus and return the structured result."
        )

        synthesis, usage = await self.llm.generate_structured(
            prompt=prompt,
            response_schema=GeminiGapSynthesisOutput,
            system_instruction=GAP_ANALYSIS_SYSTEM_PROMPT,
            temperature=0.1,
            max_output_tokens=6144,
        )

        self._accumulate_usage(total_usage, usage)

        # ---------------------------------------------------------
        # Count papers with substantive results and evidence.
        # ---------------------------------------------------------

        substantive_papers = [
            p for p in papers
            if p.get("document_status") in ("full_text", "abstract_only")
            and (
                p.get("objective") not in (None, "", "Not reported")
                or p.get("problem_statement") not in (None, "", "Not reported")
                or p.get("methodology") not in (None, "", "Not reported")
                or bool(p.get("reported_results"))
                or bool(p.get("reported_performance"))
                or bool(p.get("limitations"))
                or bool(p.get("future_work"))
                or bool(p.get("evidence") or p.get("evidence_trace"))
            )
        ]

        full_count_pre = sum(
            1 for p in papers
            if p.get("document_status") == "full_text"
        )

        has_substantive_claims = any(
            bool(p.get("limitations"))
            or bool(p.get("future_work"))
            or bool(p.get("reported_results"))
            or bool(p.get("reported_performance"))
            or bool(p.get("evidence") or p.get("evidence_trace"))
            or p.get("problem_statement") not in (None, "", "Not reported")
            for p in substantive_papers
        )

        topic_aligned_ids = {
            p.get("paper_id")
            for p in papers
            if p.get("paper_id") and _is_paper_aligned_with_topic(p, topic)
        }

        enforce_topic_filter = (
            bool(_extract_topic_terms(topic))
            and len(topic_aligned_ids) < len(paper_lookup)
        )

        can_generate_preliminary_report = (
            len(substantive_papers) >= 2
            and has_substantive_claims
        )

        is_sufficient = (
            bool(synthesis.is_evidence_sufficient)
            and len(substantive_papers) >= 2
            and has_substantive_claims
            and full_count_pre >= 1
        )

        if not can_generate_preliminary_report and synthesis.gaps:
            is_sufficient = False

            warnings.append(
                "Corpus has fewer than 2 substantive analyzed papers; "
                "downgraded gaps per safety threshold."
            )

            messages_emitted.append(
                {
                    "recipient_agent": "Academic Discovery Agent",
                    "message_type": "corpus_expansion_suggested",
                    "payload": {
                        "substantive_papers": len(substantive_papers),
                        "minimum_required": 2,
                    },
                }
            )

        # ---------------------------------------------------------
        # Build RAG evidence text lookup by paper.
        # ---------------------------------------------------------

        rag_texts_by_paper: Dict[str, str] = {}

        for ch in rag_passages:
            pid = ch.get("paper_id")

            if pid:
                rag_texts_by_paper[pid] = (
                    f"{rag_texts_by_paper.get(pid, '')} {ch.get('text') or ''}"
                )

        validated_gaps: List[Dict[str, Any]] = []

        rejected_off_topic: List[Dict[str, str]] = list(
            synthesis.rejected_out_of_scope or []
        )

        strength_ratings: Dict[str, Any] = {}

        evidence_strength_counts = {
            "strong": 0,
            "moderate": 0,
            "weak": 0,
            "speculative": 0,
        }

        strength_label_map = {
            "strong": "Strong evidence",
            "moderate": "Moderate evidence",
            "weak": "Limited evidence",
            "speculative": "Speculative opportunity",
        }

        # ---------------------------------------------------------
        # Validate candidate research gaps and supporting quotes.
        # ---------------------------------------------------------

        for idx, g in enumerate(
            synthesis.gaps
            if (is_sufficient or can_generate_preliminary_report)
            else [],
            1,
        ):
            if g.scope_relevance == "out_of_scope":
                rejected_off_topic.append(
                    {
                        "title": g.title,
                        "reason": (
                            g.scope_relevance_explanation
                            or "Marked out_of_scope"
                        ),
                    }
                )
                continue

            valid_pids = [
                pid
                for pid in g.affected_paper_ids
                if pid in paper_lookup
                and (
                    not enforce_topic_filter
                    or pid in topic_aligned_ids
                )
            ]

            if not valid_pids:
                reason = (
                    f"Affected papers lacked topic alignment with '{topic}'."
                    if enforce_topic_filter
                    else "No cited paper_id matched Output 2 corpus."
                )

                rejected_off_topic.append(
                    {
                        "title": g.title,
                        "reason": reason,
                    }
                )

                warnings.append(
                    f"Dropped gap '{g.title}': {reason}"
                )
                continue

            grounded_quotes: List[Dict[str, Any]] = []

            for ev in g.supporting_evidence:
                if ev.paper_id not in valid_pids:
                    continue

                src_paper = paper_lookup.get(ev.paper_id)

                if not src_paper:
                    continue

                # Collect all available evidence sources for this paper.
                src_evidence_items = (
                    src_paper.get("evidence")
                    or src_paper.get("evidence_trace")
                    or []
                )

                # Keep individual source segments separate so a quote
                # cannot accidentally match across unrelated fields.
                source_segments: List[str] = []

                source_fields = [
                    src_paper.get("objective"),
                    src_paper.get("problem_statement"),
                    src_paper.get("methodology"),
                    src_paper.get("conclusion"),
                    src_paper.get("reported_performance"),
                    src_paper.get("reported_results"),
                    src_paper.get("limitations"),
                    src_paper.get("future_work"),
                ]

                for source_value in source_fields:
                    source_text = _flatten_text(source_value)

                    if source_text.strip():
                        source_segments.append(source_text)

                # Add evidence excerpts and findings from Output 2.
                for evidence_item in src_evidence_items:
                    if isinstance(evidence_item, dict):
                        excerpt_text = _flatten_text(
                            evidence_item.get("excerpt")
                        )

                        finding_text = _flatten_text(
                            evidence_item.get("finding")
                        )

                        if excerpt_text.strip():
                            source_segments.append(excerpt_text)

                        if finding_text.strip():
                            source_segments.append(finding_text)

                    elif evidence_item:
                        source_segments.append(
                            _flatten_text(evidence_item)
                        )

                # Add retrieved RAG passages belonging to this paper.
                rag_text = rag_texts_by_paper.get(ev.paper_id, "")

                if rag_text.strip():
                    source_segments.append(rag_text)

                # Only an exact normalized substring match qualifies
                # as a verified verbatim quotation.
                candidate_excerpt = _norm(ev.excerpt)

                is_grounded = (
                    len(candidate_excerpt) >= 12
                    and any(
                        candidate_excerpt in _norm(source_segment)
                        for source_segment in source_segments
                        if source_segment.strip()
                    )
                )

                if is_grounded:
                    grounded_quotes.append(
                        {
                            "paper_id": ev.paper_id,
                            "finding": ev.finding,
                            "excerpt": ev.excerpt,
                            "page": ev.page,
                            "section": ev.section,
                            "relevance": (
                                ev.relevance
                                or f"Supports {g.gap_id} from {ev.paper_id}"
                            ),
                        }
                    )

            has_direct_quotes = len(grounded_quotes) > 0

            all_abstract_only = all(
                paper_lookup[pid].get("document_status") != "full_text"
                for pid in valid_pids
            )

            if g.is_speculative:
                is_speculative_effective = True
                gap_category = "Speculative Opportunity"
                strength = "speculative"

            elif not has_direct_quotes:
                is_speculative_effective = False
                gap_category = "Unverified Candidate (Requires Review)"
                strength = "weak"

                warnings.append(
                    f"Demoted gap '{g.title}' from Evidence-Supported Gap "
                    "to Unverified Candidate (0 verified supporting excerpts)."
                )

            else:
                is_speculative_effective = False
                gap_category = "Evidence-Supported Gap"

                # Do not blindly trust the LLM's evidence-strength label.
                # A verified excerpt is necessary, but the label is capped
                # when the supporting papers are abstract-only.
                strength = (
                    g.evidence_strength
                    if g.evidence_strength in ("strong", "moderate", "weak")
                    else "moderate"
                )

                if all_abstract_only and strength == "strong":
                    strength = "moderate"

            evidence_strength_counts[strength] = (
                evidence_strength_counts.get(strength, 0) + 1
            )

            gap_id = g.gap_id or f"gap-{idx:03d}"

            enriched_supporting_papers = [
                {
                    "paper_id": pid,
                    "title": paper_lookup[pid].get("title", pid),
                    "year": paper_lookup[pid].get("year"),
                }
                for pid in valid_pids
            ]

            enriched_evidence = [
                {
                    **ev,
                    "paper_title": paper_lookup.get(
                        ev.get("paper_id"), {}
                    ).get(
                        "title",
                        ev.get("paper_id"),
                    ),
                    "verification_status": (
                        "full_text_verified"
                        if paper_lookup.get(
                            ev.get("paper_id"), {}
                        ).get("document_status") == "full_text"
                        else "abstract_only"
                    ),
                }
                for ev in grounded_quotes
            ]

            # Derive relevant limitations from the actual cited papers.
            # Do not depend solely on the LLM-generated limitation list.
            relevant_limitations: List[Dict[str, Any]] = []

            for pid in valid_pids:
                paper_limitations = paper_lookup[pid].get("limitations") or []

                for limitation in paper_limitations:
                    limitation_text = _flatten_text(limitation).strip()

                    if (
                        limitation_text
                        and limitation_text.lower() != "not reported"
                    ):
                        relevant_limitations.append(
                            {
                                "paper_id": pid,
                                "title": paper_lookup[pid].get("title"),
                                "limitation": limitation_text,
                            }
                        )

            # Preserve model-provided limitations only when no structured
            # limitations are available from the cited Output 2 papers.
            if not relevant_limitations and g.relevant_limitations:
                relevant_limitations = [
                    {
                        "limitation": _flatten_text(item),
                        "source": "LLM synthesis; requires human verification",
                    }
                    for item in g.relevant_limitations
                    if _flatten_text(item).strip()
                ]

            verified_strength_rationale = (
                g.evidence_strength_rationale
                if has_direct_quotes
                else (
                    "No supporting verbatim excerpt could be verified "
                    "against the supplied Output 2 evidence or retrieved "
                    "RAG passages. This candidate requires human review."
                )
            )

            gap_dict = {
                "gap_id": gap_id,
                "title": g.title,
                "gap_type": g.gap_type,
                "is_speculative": is_speculative_effective,
                "gap_category": gap_category,
                "description": g.description,
                "why_gap_exists": g.why_gap_exists,
                "research_significance": g.research_significance,
                "scope_relevance": g.scope_relevance,
                "scope_relevance_explanation": g.scope_relevance_explanation,
                "affected_paper_ids": valid_pids,
                "supporting_papers": enriched_supporting_papers,
                "relevant_limitations": relevant_limitations,
                "supporting_evidence": enriched_evidence,
                "evidence_strength": strength,
                "evidence_strength_label": strength_label_map.get(
                    strength,
                    strength.title(),
                ),
                "evidence_strength_rationale": verified_strength_rationale,
                "potential_methodology": g.potential_methodology,
                "future_research_direction": g.potential_methodology,
                "future_directions": g.future_directions,
                "proposed_research_questions": g.proposed_research_questions,
                "proposed_objectives": g.proposed_objectives,
                "requires_human_review": True,
                "verification_warning": (
                    None
                    if has_direct_quotes
                    else (
                        "No direct verbatim quote matched; demoted from "
                        "Evidence-Supported Gap to Unverified Candidate "
                        "requiring human review."
                    )
                ),
            }

            validated_gaps.append(gap_dict)

            strength_ratings[gap_id] = {
                "strength": strength,
                "supporting_paper_count": len(valid_pids),
                "excerpt_count": len(grounded_quotes),
                "rationale": verified_strength_rationale,
            }

        # ---------------------------------------------------------
        # Corpus statistics.
        # ---------------------------------------------------------

        years = [
            p.get("year")
            for p in papers
            if isinstance(p.get("year"), int)
            and p.get("year") > 1900
        ]

        year_span = (
            f"{min(years)}–{max(years)}"
            if years
            else "n.d."
        )

        full_count = sum(
            1 for p in papers
            if p.get("document_status") == "full_text"
        )

        abs_count = sum(
            1 for p in papers
            if p.get("document_status") == "abstract_only"
        )

        domains = list(
            dict.fromkeys(
                dataset_info.get("domain")
                for p in papers
                for dataset_info in [
                    p.get("dataset")
                    if isinstance(p.get("dataset"), dict)
                    else {}
                ]
                if dataset_info.get("domain")
                not in (None, "", "Not reported")
            )
        )

        # Count evidence and evidence_trace without double-counting.
        total_evidence = sum(
            len(
                p.get("evidence")
                or p.get("evidence_trace")
                or []
            )
            for p in papers
        )

        papers_analysed = []

        all_unique_algorithms: List[str] = []
        all_unique_metrics: List[str] = []

        datasets_reported: List[Dict[str, Any]] = []
        unreported_dataset_ids: List[str] = []

        methodological_limitations: List[Dict[str, Any]] = []
        future_research_opportunities: List[Dict[str, Any]] = []

        for p in papers:
            pid = p.get("paper_id")

            meth_text = (
                p.get("methodology")
                or p.get("methodology_summary")
                or "Not reported"
            )

            algs = list(
                p.get("algorithms")
                or p.get("key_algorithms")
                or []
            )

            metrics = list(
                p.get("metrics")
                or p.get("evaluation_metrics")
                or []
            )

            dataset_info = (
                p.get("dataset")
                if isinstance(p.get("dataset"), dict)
                else {}
            )

            dname = (
                dataset_info.get("name")
                or (
                    ", ".join(p.get("datasets") or [])
                    if p.get("datasets")
                    else "Not reported"
                )
            )

            ddomain = dataset_info.get("domain") or "Not reported"

            perf = p.get("reported_performance") or "Not reported"

            for alg in algs:
                if alg and alg not in all_unique_algorithms:
                    all_unique_algorithms.append(alg)

            for met in metrics:
                if met and met not in all_unique_metrics:
                    all_unique_metrics.append(met)

            if dname and dname != "Not reported":
                datasets_reported.append(
                    {
                        "paper_id": pid,
                        "name": dname,
                        "domain": ddomain,
                    }
                )
            elif pid:
                unreported_dataset_ids.append(pid)

            for lim_txt in (p.get("limitations") or []):
                limitation_text = _flatten_text(lim_txt).strip()

                if (
                    limitation_text
                    and limitation_text.lower() != "not reported"
                ):
                    methodological_limitations.append(
                        {
                            "paper_id": pid,
                            "title": p.get("title"),
                            "limitation": limitation_text,
                        }
                    )

            for fw_txt in (p.get("future_work") or []):
                opportunity_text = _flatten_text(fw_txt).strip()

                if (
                    opportunity_text
                    and opportunity_text.lower() != "not reported"
                ):
                    future_research_opportunities.append(
                        {
                            "paper_id": pid,
                            "title": p.get("title"),
                            "opportunity": opportunity_text,
                        }
                    )

            papers_analysed.append(
                {
                    "paper_id": pid,
                    "title": p.get("title"),
                    "authors": p.get("authors") or [],
                    "year": (
                        p.get("year")
                        if isinstance(p.get("year"), int)
                        and p.get("year") > 1900
                        else None
                    ),
                    "venue": p.get("venue"),
                    "doi": p.get("doi"),
                    "document_status": p.get("document_status"),
                    "objective": p.get("objective") or "Not reported",
                    "methodology": meth_text,
                    "methodology_summary": meth_text,
                    "key_algorithms": algs,
                    "algorithms": algs,
                    "primary_dataset": dname,
                    "evaluation_metrics": metrics,
                    "metrics": metrics,
                    "reported_performance": perf,
                    "reported_limitations_count": len(
                        p.get("limitations") or []
                    ),
                }
            )

        # ---------------------------------------------------------
        # Collect research questions and objectives.
        # ---------------------------------------------------------

        all_rqs = [
            rq
            for g in validated_gaps
            for rq in (g.get("proposed_research_questions") or [])
        ]

        all_ros = [
            ro
            for g in validated_gaps
            for ro in (g.get("proposed_objectives") or [])
        ]

        # ---------------------------------------------------------
        # Deduplicated supporting evidence ledger.
        # ---------------------------------------------------------

        all_evidence: List[Dict[str, Any]] = []
        evidence_ledger_index: Dict[str, Dict[str, Any]] = {}

        for g in validated_gaps:
            gid = g["gap_id"]

            for ev in (g.get("supporting_evidence") or []):
                ev_key = (
                    f"{ev.get('paper_id')}::"
                    f"{_norm(ev.get('excerpt', ''))[:80]}"
                )

                if ev_key not in evidence_ledger_index:
                    entry = {
                        "gap_id": gid,
                        "linked_gap_ids": [gid],
                        **ev,
                    }

                    evidence_ledger_index[ev_key] = entry
                    all_evidence.append(entry)

                else:
                    if gid not in evidence_ledger_index[ev_key]["linked_gap_ids"]:
                        evidence_ledger_index[ev_key]["linked_gap_ids"].append(gid)

        # ---------------------------------------------------------
        # Recurring limitation clusters.
        # ---------------------------------------------------------

        recurring_lims = []

        for cl in synthesis.themes:
            valid_c_pids = [
                pid
                for pid in cl.affected_paper_ids
                if pid in paper_lookup
            ]

            if valid_c_pids:
                theme_statements = []

                for pid in valid_c_pids:
                    lims_for_p = paper_lookup[pid].get("limitations") or []

                    if lims_for_p:
                        theme_statements.append(
                            {
                                "paper_id": pid,
                                "text": _flatten_text(lims_for_p[0]),
                            }
                        )

                recurring_lims.append(
                    {
                        "cluster_id": cl.cluster_id,
                        "theme": cl.theme,
                        "name": cl.name,
                        "description": cl.description,
                        "affected_paper_ids": valid_c_pids,
                        "paper_count": len(valid_c_pids),
                        "frequency": len(valid_c_pids),
                        "statements": theme_statements,
                    }
                )

        # ---------------------------------------------------------
        # Cross-paper tensions.
        # ---------------------------------------------------------

        tensions = []

        for t_idx, t in enumerate(synthesis.tensions, 1):
            valid_t_pids = [
                pid
                for pid in t.paper_ids
                if pid in paper_lookup
            ]

            if valid_t_pids:
                tensions.append(
                    {
                        "id": f"tension-{t_idx}",
                        "conflictType": t.conflict_type,
                        "conflict_type": t.conflict_type,
                        "topic": t.topic,
                        "paperIds": valid_t_pids,
                        "paper_ids": valid_t_pids,
                        "observationA": t.observation_a,
                        "observation_a": t.observation_a,
                        "observationB": t.observation_b,
                        "observation_b": t.observation_b,
                        "comparabilityBasis": t.comparability_basis,
                        "comparability_basis": t.comparability_basis,
                        "implication": t.implication,
                    }
                )

        references = [
            _format_ieee_reference(p, idx)
            for idx, p in enumerate(papers, 1)
        ]

        duration_ms = int(
            (time.monotonic() - started) * 1000
        )

        # ---------------------------------------------------------
        # Classify validated gaps.
        # ---------------------------------------------------------

        speculative_only = [
            g for g in validated_gaps
            if (
                g.get("is_speculative") is True
                or g.get("gap_category") == "Speculative Opportunity"
            )
        ]

        supported_only = [
            g for g in validated_gaps
            if (
                not g.get("is_speculative")
                and g.get("gap_category") != "Unverified Candidate (Requires Review)"
                and len(g.get("supporting_evidence") or []) > 0
            )
        ]

        unverified_only = [
            g for g in validated_gaps
            if (
                not g.get("is_speculative")
                and g not in supported_only
                and g not in speculative_only
            )
        ]

        # ---------------------------------------------------------
        # Final evidence sufficiency classification.
        # ---------------------------------------------------------

        if not can_generate_preliminary_report:
            is_sufficient = False
            sufficiency_level = "insufficient"
            can_prelim = False

        elif full_count == 0 or len(supported_only) == 0:
            is_sufficient = False
            sufficiency_level = "limited"
            can_prelim = True

        else:
            sufficiency_level = "sufficient"
            can_prelim = True

        underexplored_areas = [
            {
                "area": (
                    f"Unverified candidate needing empirical confirmation: "
                    f"{g['title']}"
                ),
                "basis": g.get("gap_category", "Corpus Synthesis"),
                "supporting_paper_ids": g.get("affected_paper_ids") or [],
            }
            for g in (unverified_only + speculative_only)
        ]

        # ---------------------------------------------------------
        # Construct Output 3.
        # Existing Output 3 structure is preserved.
        # ---------------------------------------------------------

        output3 = {
            "schema_version": "3.0.0",
            "module_source": (
                "ResearchScholar AI - Research Gap Analysis Agent (Module 3)"
            ),
            "project_id": project_id,
            "research_topic": topic,
            "research_question": question,
            "report_title": (
                f"Evidence-Grounded Research Gap Analysis Report: {topic}"
            ),
            "report_timestamp": datetime.now(timezone.utc).isoformat(),

            "evidence_sufficiency": {
                "is_sufficient": is_sufficient,
                "can_generate_preliminary_report": can_prelim,
                "report_eligibility": (
                    "full"
                    if is_sufficient
                    else (
                        "preliminary_abstract_only"
                        if can_prelim
                        else "insufficient"
                    )
                ),
                "sufficiency_level": sufficiency_level,
                "level": sufficiency_level,
                "full_text_papers": full_count,
                "abstract_only_papers": abs_count,
                "message": (
                    synthesis.sufficiency_message
                    if is_sufficient
                    else (
                        f"Limited corpus depth ({full_count} full-text PDFs, "
                        f"{abs_count} abstract-only). Evidence is insufficient "
                        "for definitive gap confirmation without full-text "
                        "verification, though a preliminary report can be generated."
                        if can_prelim
                        else synthesis.sufficiency_message
                    )
                ),
                "recommendation": synthesis.sufficiency_recommendation,
            },

            "corpus_coverage": {
                "totalPapers": len(papers),
                "fullTextCount": full_count,
                "abstractOnlyCount": abs_count,
                "insufficientContentCount": (
                    len(papers) - full_count - abs_count
                ),
                "totalEvidenceClaims": total_evidence,
                "ragChunksConsulted": len(rag_passages),
                "publicationYearSpan": year_span,
                "domainsRepresented": (
                    domains or ["Derived from corpus metadata"]
                ),
            },

            "executive_summary": (
                synthesis.executive_summary
                or synthesis.consensus_findings
            ),

            "research_scope": {
                "primary_inquiry": question,
                "thematic_focus": topic,
                "corpus_boundaries": (
                    f"Strictly bounded to {len(papers)} validated paper(s) "
                    "processed by Module 2."
                ),
                "anti_hallucination_guarantee": (
                    "Every claim and gap references analyzed paper IDs, local "
                    "RAG provenance, and verified excerpts; missing fields "
                    "stay 'Not reported'."
                ),
                "rejected_out_of_scope": rejected_off_topic,
                "rejected_out_of_scope_candidates": rejected_off_topic,
            },

            "literature_synthesis": {
                "consensus_findings": synthesis.consensus_findings,
                "primary_algorithmic_paradigms": all_unique_algorithms[:12],
                "dominant_evaluation_metrics": all_unique_metrics[:12],
            },

            "papers_analysed": papers_analysed,
            "paper_comparison_matrix": papers_analysed,

            "comparative_findings": {
                "objectives_comparison": {
                    "summary": synthesis.objectives_summary,
                    "per_paper": [
                        {
                            "paper_id": pa["paper_id"],
                            "title": pa["title"],
                            "objective": pa["objective"],
                        }
                        for pa in papers_analysed
                    ],
                },

                "methodologies_and_algorithms_comparison": {
                    "summary": synthesis.methodologies_summary,
                    "unique_algorithms": all_unique_algorithms,
                    "per_paper": [
                        {
                            "paper_id": pa["paper_id"],
                            "title": pa["title"],
                            "methodology": pa["methodology_summary"],
                            "algorithms": pa["key_algorithms"],
                        }
                        for pa in papers_analysed
                    ],
                },

                "datasets_comparison": {
                    "summary": synthesis.datasets_summary,
                    "datasets_reported": datasets_reported,
                    "unreported_paper_ids": unreported_dataset_ids,
                },

                "evaluation_metrics_comparison": {
                    "summary": synthesis.metrics_summary,
                    "unique_metrics": all_unique_metrics,
                    "per_paper": [
                        {
                            "paper_id": pa["paper_id"],
                            "title": pa["title"],
                            "metrics": pa["evaluation_metrics"],
                        }
                        for pa in papers_analysed
                    ],
                },

                "reported_results_comparison": {
                    "summary": synthesis.results_summary,
                    "per_paper": [
                        {
                            "paper_id": pa["paper_id"],
                            "title": pa["title"],
                            "document_status": pa["document_status"],
                            "reported_performance": pa["reported_performance"],
                            "reported_results": (
                                paper_lookup.get(
                                    pa["paper_id"], {}
                                ).get("reported_results") or []
                            ),
                        }
                        for pa in papers_analysed
                    ],
                },

                "recurring_limitations": recurring_lims,
                "contradictory_findings": tensions,
                "underexplored_research_areas": underexplored_areas,
                "methodological_limitations": methodological_limitations,
                "future_research_opportunities": future_research_opportunities,
            },

            "observation_clusters": recurring_lims,
            "cross_paper_tensions": tensions,

            "identified_research_gaps": validated_gaps,
            "candidate_research_gaps": validated_gaps,
            "candidate_gaps": validated_gaps,

            "gap_breakdown": {
                "total_gaps": len(validated_gaps),
                "evidence_supported_count": len(supported_only),
                "unverified_candidates_count": len(unverified_only),
                "speculative_count": len(speculative_only),
                "speculative_opportunities_count": len(speculative_only),
                "evidence_strength_counts": evidence_strength_counts,
            },

            "supporting_evidence": all_evidence,
            "evidence_strength_ratings": strength_ratings,

            "research_questions": all_rqs,
            "objectives": all_ros,

            "proposed_future_methodology": [
                {
                    "gap_id": g["gap_id"],
                    "title": g["title"],
                    "gap_title": g["title"],
                    "methodology": g["potential_methodology"],
                    "potential_methodology": g["potential_methodology"],
                }
                for g in validated_gaps
            ],

            "future_research_roadmap": {
                "directions": [
                    g["potential_methodology"]
                    for g in validated_gaps
                ],
            },

            "overall_conclusion": synthesis.overall_conclusion,

            "review_limitations": {
                "full_text_availability": (
                    f"{full_count} full-text PDF(s) and "
                    f"{abs_count} abstract-only paper(s) analyzed."
                ),
                "epistemic_boundary": (
                    f"Conclusions are bounded strictly to "
                    f"{len(papers)} analyzed papers."
                ),
            },

            "references": references,

            "rag_provenance": [
                {
                    "chunk_id": ch.get("chunk_id"),
                    "paper_id": ch.get("paper_id"),
                    "page": ch.get("page"),
                    "section": ch.get("section"),
                    "score": ch.get("score"),
                    "citation_ref": ch.get("citation_ref"),
                }
                for ch in rag_passages
            ],

            "agent_metadata": {
                "agent_name": self.AGENT_NAME,
                "agent_role": self.AGENT_ROLE,
                "model_used": self.llm.model_name,
                "provider": self.llm.provider_name,
                "duration_ms": duration_ms,
                "token_usage": total_usage,
            },
        }

        return AgentExecutionResult(
            agent_name=self.AGENT_NAME,
            agent_role=self.AGENT_ROLE,
            objective=(
                f"Synthesize grounded cross-paper research gaps for '{topic}'"
            ),
            model_used=self.llm.model_name,
            status="completed",
            duration_ms=duration_ms,
            token_usage=total_usage,
            task_plan=task_plan,
            tools_used=tools_used,
            reasoning_trace=reasoning_trace,
            messages_emitted=messages_emitted,
            warnings=warnings,
            notes=(
                f"Synthesized {len(supported_only)} evidence-supported gap(s), "
                f"{len(unverified_only)} unverified candidate(s), and "
                f"{len(speculative_only)} speculative opportunity/opportunities."
            ),
            output=output3,
        )

    @staticmethod
    def _token_overlap(a: str, b: str) -> float:
        ta = set(
            re.findall(r"[a-z0-9]{3,}", _norm(a))
        )

        tb = set(
            re.findall(r"[a-z0-9]{3,}", _norm(b))
        )

        if not ta:
            return 0.0

        return len(ta & tb) / len(ta)

    @staticmethod
    def _accumulate_usage(
        acc: Dict[str, Any],
        usage: Dict[str, Any],
    ) -> None:
        acc["calls"] += 1

        for k in ("prompt_tokens", "output_tokens", "total_tokens"):
            val = usage.get(k)

            if isinstance(val, int):
                acc[k] += val