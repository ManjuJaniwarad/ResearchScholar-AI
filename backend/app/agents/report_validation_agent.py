"""Agent 6: Report Validation Agent.

Validates the generated 13-section academic report & Output 3 synthesis for:
- Structural completeness across all 13 sections
- Section-to-evidence alignment and citation matching against analyzed papers
- Research Question <- Gap and Research Objective <- RQ traceability
- Contradictions, duplication, overclaiming, or unsupported assertions via local Ollama LLM
- Honest formatting & epistemic disclosure checks (never auto-approves human sign-off)
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client
from backend.app.schemas.gap_analysis import ReportValidationAuditOutput
from backend.app.services.report_service import REPORT_SECTIONS_13, build_academic_report_document_model

REPORT_VALIDATION_SYSTEM_PROMPT = """You are Agent 6 (Report Validation Agent) inside ResearchScholar AI.
Your role is final scholarly quality assurance over the 13-section synthesized academic report.
Audit the supplied report sections, gaps, evidence tables, RQs/ROs, and references for:
1. `evidence_gap_mismatch`: Gaps claiming support not present in evidence tables.
2. `rq_traceability_gap`: Proposed RQs or Objectives missing clear traceability back to gaps.
3. `contradiction_or_duplication`: Duplicate gaps, conflicting summaries, or contradictory numbers across sections.
4. `overclaim_or_scope_drift`: Overly broad claims exceeding corpus boundaries.
5. `formatting_disclosure_gap`: Missing abstract-only caution or incomplete reporting disclosure.
Be precise and objective. Never fabricate issues or mark unverified work as approved."""


class ReportValidationAgent:
    AGENT_NAME = "Report Validation Agent"
    AGENT_ROLE = "13-Section Structural, Citation, Traceability & Coherence Validator"

    def __init__(self, llm_client: Optional[OllamaLLMClient] = None) -> None:
        self.llm = llm_client or get_ollama_client()

    async def run(
        self,
        output3_payload: Dict[str, Any],
        output2_payload: Optional[Dict[str, Any]] = None,
        document_model: Optional[Dict[str, Any]] = None,
        validation_record: Optional[Dict[str, Any]] = None,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        total_usage: Dict[str, Any] = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}
        warnings: List[str] = []
        task_plan = [
            "1. Verify 13-section structural completeness against canonical REPORT_SECTIONS_13 schema",
            "2. Cross-check IEEE reference entries against Output 2 analyzed papers and gap citations",
            "3. Verify RQ <- Gap and RO <- RQ traceability links across sections 7, 8, and 10",
            "4. Run local Ollama semantic coherence, contradiction, and overclaim audit",
        ]
        tools_used = [
            "13_section_schema_validator",
            "citation_reference_matcher",
            "rq_ro_traceability_checker",
            "ollama_structured_llm",
        ]
        reasoning_trace: List[Dict[str, Any]] = []

        doc_model = document_model or build_academic_report_document_model(
            output3=output3_payload,
            output2=output2_payload,
            validation_record=validation_record,
        )

        issues: List[Dict[str, Any]] = []

        # 1. Deterministic 13-section structural completeness check
        toc = doc_model.get("tableOfContents") or []
        toc_numbers = {str(item.get("sectionNumber")) for item in toc}
        missing_sections = [
            sec["title"]
            for sec in REPORT_SECTIONS_13
            if str(sec["sectionNumber"]) not in toc_numbers
        ]
        for sec_title in missing_sections:
            issues.append(
                {
                    "section": sec_title,
                    "issue_type": "missing_section",
                    "severity": "high",
                    "description": f"Required academic report section '{sec_title}' is missing from Table of Contents.",
                    "recommendation": "Re-compile the 13-section report model.",
                }
            )

        # 2. Citation & Paper ID matching against Output 2 corpus
        analyzed_papers = list(
            (output2_payload or {}).get("papers")
            or (output2_payload or {}).get("paper_analyses")
            or output3_payload.get("papers_analysed")
            or []
        )
        analyzed_ids = {p.get("paper_id") for p in analyzed_papers if p.get("paper_id")}
        refs = doc_model.get("references") or []
        ref_ids = {r.get("paper_id") for r in refs if r.get("paper_id")}

        all_gaps = list(
            output3_payload.get("candidate_research_gaps")
            or output3_payload.get("identified_research_gaps")
            or output3_payload.get("candidate_gaps")
            or []
        )
        if not all_gaps:
            all_gaps = list(doc_model.get("identifiedResearchGaps") or []) + list(
                (doc_model.get("futureResearchDirections") or {}).get("speculativeOpportunities") or []
            )

        unmatched_citations: List[str] = []
        if analyzed_ids and not analyzed_ids.issubset(ref_ids):
            missing_refs = sorted(analyzed_ids - ref_ids)
            unmatched_citations.extend(missing_refs)
            issues.append(
                {
                    "section": "13. References",
                    "issue_type": "citation_mismatch",
                    "category": "citation_mismatch",
                    "severity": "medium",
                    "description": f"Analyzed paper ID(s) missing from IEEE References list: {', '.join(missing_refs)}.",
                    "recommendation": "Synchronize References table with Output 2 paper inventory.",
                }
            )

        for g in all_gaps:
            gid = g.get("gap_id")
            for pid in g.get("affected_paper_ids") or []:
                if analyzed_ids and pid not in analyzed_ids:
                    if pid not in unmatched_citations:
                        unmatched_citations.append(pid)
                    issues.append(
                        {
                            "section": "7. Identified Research Gaps",
                            "issue_type": "citation_mismatch",
                            "category": "citation_mismatch",
                            "severity": "high",
                            "description": f"Gap {gid} cites '{pid}' which is absent from analyzed corpus.",
                            "recommendation": "Remove unverified citation or include paper in Module 2 analysis.",
                        }
                    )

            # Enforce strict 3-way gap taxonomy integrity
            if g.get("gap_category") == "Unverified Candidate (Requires Review)" and g.get("is_speculative") is True:
                issues.append(
                    {
                        "section": "7. Identified Research Gaps",
                        "issue_type": "formatting_disclosure_gap",
                        "category": "formatting_disclosure_gap",
                        "severity": "medium",
                        "description": f"Gap '{gid}' is classified as Unverified Candidate (Requires Review) but still carries is_speculative=true.",
                        "recommendation": "Set is_speculative=false for Unverified Candidates so they remain separate from Speculative Opportunities.",
                    }
                )

        # 3. Evidence table alignment & RQ/RO traceability across all gaps
        evidence_tables = doc_model.get("evidenceTables") or []
        table_gap_ids = {et.get("gapId") for et in evidence_tables}
        for g in all_gaps:
            gid = g.get("gap_id")
            if gid not in table_gap_ids:
                issues.append(
                    {
                        "section": "8. Evidence Tables for Each Gap",
                        "issue_type": "evidence_gap_mismatch",
                        "category": "evidence_gap_mismatch",
                        "severity": "medium",
                        "description": f"Gap '{gid}' does not have a corresponding Evidence Table in Section 8.",
                        "recommendation": "Regenerate report document model.",
                    }
                )
            if not (g.get("proposed_research_questions") or []) or not (g.get("proposed_objectives") or []):
                issues.append(
                    {
                        "section": "10. Proposed Research Questions and Objectives",
                        "issue_type": "rq_traceability_gap",
                        "category": "rq_traceability_gap",
                        "severity": "medium",
                        "description": f"Gap '{gid}' lacks a paired Research Question and Research Objective.",
                        "recommendation": "Attach explicit RQ and Objective linked to this gap before publication.",
                    }
                )

        # 4. Formatting / epistemic disclosure & topic/metadata sentinel audit
        topic_val = str(output3_payload.get("research_topic") or "").strip()
        if not topic_val or topic_val in ("Autonomous Pipeline Run",):
            issues.append(
                {
                    "section": "4. Research Topic and Scope",
                    "issue_type": "overclaim_or_scope_drift",
                    "category": "overclaim_or_scope_drift",
                    "severity": "high",
                    "description": f"Research topic is missing or contains a generic placeholder ('{topic_val or 'empty'}').",
                    "recommendation": "Propagate the project's explicit research_topic into Output 3.",
                }
            )

        serialized_report_blob = json.dumps(
            {"references": refs, "papers": analyzed_papers, "titlePage": doc_model.get("titlePage")},
            ensure_ascii=False,
        )
        for sentinel in ("Unknown Author", "Anonymous Scholar", "arXiv Contributor", "IEEE Author", "Academic Venue", "Scholarly Registry", "Uploaded PDF Document"):
            if sentinel in serialized_report_blob:
                issues.append(
                    {
                        "section": "13. References",
                        "issue_type": "formatting_disclosure_gap",
                        "category": "formatting_disclosure_gap",
                        "severity": "medium",
                        "description": f"Fabricated metadata fallback sentinel '{sentinel}' detected in report references or paper inventory.",
                        "recommendation": "Replace fabricated fallback metadata with [] / None / 'n.d.' / 'Author(s) not listed'.",
                    }
                )
                break

        lim = doc_model.get("limitationsOfAnalysis") or {}
        if not lim.get("humanVerificationRequirement") or not lim.get("corpusEpistemicBoundary"):
            issues.append(
                {
                    "section": "12. Limitations and Methodological Disclosures",
                    "issue_type": "formatting_disclosure_gap",
                    "category": "formatting_disclosure_gap",
                    "severity": "medium",
                    "description": "Report lacks explicit corpus epistemic boundary or human verification disclosure.",
                    "recommendation": "Include mandatory Section 12 disclosures.",
                }
            )

        # 5. Local Ollama Semantic Coherence, Contradiction & Duplication Audit
        audit_snapshot = {
            "research_topic": output3_payload.get("research_topic"),
            "research_question": output3_payload.get("research_question"),
            "executive_summary": doc_model.get("executiveSummary"),
            "corpus_overview": {
                "totalPapers": (doc_model.get("corpusOverview") or {}).get("totalPapers"),
                "fullTextCount": (doc_model.get("corpusOverview") or {}).get("fullTextCount"),
                "abstractOnlyCount": (doc_model.get("corpusOverview") or {}).get("abstractOnlyCount"),
            },
            "gaps": [
                {
                    "gap_id": g.get("gap_id"),
                    "title": g.get("title"),
                    "gap_category": g.get("gap_category"),
                    "evidence_strength": g.get("evidence_strength"),
                    "is_speculative": g.get("is_speculative"),
                    "affected_paper_ids": g.get("affected_paper_ids"),
                    "proposed_research_questions": g.get("proposed_research_questions"),
                    "proposed_objectives": g.get("proposed_objectives"),
                }
                for g in all_gaps
            ],
            "rq_ro_links": (doc_model.get("researchQuestionsAndObjectives") or {}).get("links") or [],
            "reference_count": len(refs),
        }

        audit_prompt = (
            f"13-SECTION REPORT STRUCTURAL & SEMANTIC AUDIT INPUT:\n"
            f"{self.llm.truncate_context(json.dumps(audit_snapshot, ensure_ascii=False), max_chars=36000)}\n\n"
            "Return ReportValidationAuditOutput verifying section alignment, citation integrity, RQ-RO traceability, and flagging any contradiction, duplication, or overclaim."
        )
        llm_audit, usage = await self.llm.generate_structured(
            prompt=audit_prompt,
            response_schema=ReportValidationAuditOutput,
            system_instruction=REPORT_VALIDATION_SYSTEM_PROMPT,
            temperature=0.05,
            max_output_tokens=3072,
        )
        self._accumulate_usage(total_usage, usage)

        for iss in llm_audit.issues:
            issues.append(
                {
                    "section": iss.section,
                    "issue_type": iss.issue_type,
                    "category": iss.issue_type,
                    "severity": iss.severity,
                    "description": iss.description,
                    "recommendation": iss.recommendation,
                }
            )

        high_count = sum(1 for i in issues if i["severity"] == "high")
        med_count = sum(1 for i in issues if i["severity"] == "medium")
        low_count = sum(1 for i in issues if i["severity"] == "low")
        duration_ms = int((time.monotonic() - started) * 1000)

        checklist = {
            "all_13_sections_present": len(missing_sections) == 0,
            "citations_match_corpus": not any(i["issue_type"] == "citation_mismatch" for i in issues),
            "evidence_tables_aligned": not any(i["issue_type"] == "evidence_gap_mismatch" for i in issues),
            "rq_ro_traceable": not any(i["issue_type"] == "rq_traceability_gap" for i in issues) and llm_audit.rq_ro_traceability_ok,
            "disclosures_present": not any(i["issue_type"] == "formatting_disclosure_gap" for i in issues),
        }
        passed_checks = sum(1 for ok in checklist.values() if ok)
        readiness_score = round((passed_checks / len(checklist)) * 100)
        validation_status = "warnings_found" if (high_count + med_count) > 0 else "validated_awaiting_human_signoff"
        sections_present_count = max(0, 13 - len(missing_sections))

        if high_count > 0:
            warnings.append(f"Report Validation flagged {high_count} high-severity issue(s) before final sign-off.")

        reasoning_trace.append(
            {
                "step": "report_validation_complete",
                "readiness_score": readiness_score,
                "issues_total": len(issues),
                "section_alignment_ok": llm_audit.section_alignment_ok,
            }
        )

        output = {
            "agent_name": self.AGENT_NAME,
            "agent_role": self.AGENT_ROLE,
            "model_used": self.llm.model_name,
            "provider": self.llm.provider_name,
            "validated_at": datetime.now(timezone.utc).isoformat(),
            "validation_status": validation_status,
            "overall_status": validation_status,
            "auto_approved": False,
            "readiness_score": readiness_score,
            "overall_score": readiness_score,
            "overall_assessment": llm_audit.overall_assessment,
            "executive_verdict": llm_audit.overall_assessment,
            "sections_present_count": sections_present_count,
            "unmatched_citations": unmatched_citations,
            "rq_ro_traceable": checklist["rq_ro_traceable"],
            "checklist": checklist,
            "summary": {
                "sections_verified": sections_present_count,
                "total_issues": len(issues),
                "high_severity_count": high_count,
                "medium_severity_count": med_count,
                "low_severity_count": low_count,
            },
            "issues": issues,
        }

        return AgentExecutionResult(
            agent_name=self.AGENT_NAME,
            agent_role=self.AGENT_ROLE,
            objective="Validate 13-section scholarly report completeness, citations, and RQ/RO traceability",
            model_used=self.llm.model_name,
            status="completed",
            duration_ms=duration_ms,
            token_usage=total_usage,
            task_plan=task_plan,
            tools_used=tools_used,
            reasoning_trace=reasoning_trace,
            messages_emitted=[
                {
                    "recipient_agent": "Human Researcher Reviewer",
                    "message_type": "final_report_qa_summary",
                    "payload": {"validation_status": validation_status, "readiness_score": readiness_score},
                }
            ],
            warnings=warnings,
            notes=f"Validated 13-section report (readiness={readiness_score}%, issues={len(issues)}). {llm_audit.overall_assessment}",
            output=output,
        )

    @staticmethod
    def _accumulate_usage(acc: Dict[str, Any], usage: Dict[str, Any]) -> None:
        acc["calls"] += 1
        for k in ("prompt_tokens", "output_tokens", "total_tokens"):
            val = usage.get(k)
            if isinstance(val, int):
                acc[k] += val
