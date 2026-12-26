"""Agent 4: Evidence Verification Agent.

Performs independent deterministic & local Ollama semantic audits over Output 3 gaps/claims
against Output 2 analyses, uploaded PDF page buffers, and local FAISS RAG chunks:
- Verifies referenced paper IDs exist
- Checks exact/fuzzy quote grounding against source text and indexed RAG chunks
- Validates page numbers when full-text pages exist
- Detects publisher/author/copyright/download boilerplate
- Audits for source overstatement, beyond-evidence RQs, and unrelated evidence via Ollama
- Never auto-approves uncertain claims (marks unreviewed/requires_human_review)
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
from backend.app.schemas.gap_analysis import GeminiSemanticAuditOutput

VERIFICATION_SYSTEM_PROMPT = """You are the independent Evidence Verification Agent inside ResearchScholar AI.
Your job is to audit research gap claims, supporting quotes, and proposed research questions against the source papers to detect:
1. `overstates_source`: Claim or gap title exaggerates scope (e.g., claims universal failure when only 1 small study noted a constraint).
2. `rq_beyond_evidence`: Proposed research questions reach outside what the analyzed evidence justifies.
3. `unrelated_evidence`: Cited excerpt does not actually substantiate the claimed gap.
Be rigorous, conservative, and honest. Never approve uncertain claims automatically."""

BOILERPLATE_REGEX = re.compile(
    r"(?:authorized\s+licensed\s+use|downloaded\s+on\s+\w+|all\s+rights\s+reserved|copyright\s*©|@\w+\.\w+|ieee\s+xplore\s+restrictions\s+apply)",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _overlap_score(quote: str, text: str) -> float:
    q_tokens = set(re.findall(r"[a-z0-9]{3,}", _norm(quote)))
    t_tokens = set(re.findall(r"[a-z0-9]{3,}", _norm(text)))
    if not q_tokens:
        return 0.0
    return len(q_tokens & t_tokens) / len(q_tokens)


class EvidenceVerificationAgent:
    AGENT_NAME = "Evidence Verification Agent"
    AGENT_ROLE = "Independent Verbatim Quote, Page, Boilerplate & Semantic Overstatement Audit"

    def __init__(
        self,
        llm_client: Optional[OllamaLLMClient] = None,
        rag_service: Optional[RAGService] = None,
    ) -> None:
        self.llm = llm_client or get_ollama_client()
        self.rag = rag_service or get_rag_service()

    async def run(
        self,
        output3_payload: Dict[str, Any],
        output2_payload: Dict[str, Any],
        uploaded_files_map: Optional[Dict[str, Any]] = None,
        db: Optional[Database] = None,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        total_usage: Dict[str, Any] = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}
        warnings: List[str] = []
        task_plan = [
            "1. Validate every cited paper_id against Output 2 analyzed papers",
            "2. Check verbatim quote substrings, page numbers, and boilerplate contamination against PDFs and RAG chunks",
            "3. Run local Ollama semantic audit for overstatement, beyond-evidence RQs, and unrelated evidence",
            "4. Emit inter-agent review notices while preserving strict auto_approved=False invariant",
        ]
        tools_used = ["deterministic_quote_matcher", "page_provenance_checker", "ollama_structured_llm"]
        reasoning_trace: List[Dict[str, Any]] = []
        messages_emitted: List[Dict[str, Any]] = []

        project_id = str(output3_payload.get("project_id") or output2_payload.get("project_id") or "rs-proj")
        papers = list(output2_payload.get("papers") or output2_payload.get("paper_analyses") or [])
        paper_lookup = {p.get("paper_id"): p for p in papers if p.get("paper_id")}
        files_map = uploaded_files_map or {}

        gaps = list(output3_payload.get("identified_research_gaps") or output3_payload.get("candidate_gaps") or [])

        issues: List[Dict[str, Any]] = []
        audited_claim_inputs: List[Dict[str, Any]] = []
        rag_stats = self.rag.store.get_stats(project_id)
        rag_enabled = rag_stats.get("total_vectors", 0) > 0
        if rag_enabled:
            tools_used.append("faiss_rag_verifier")

        for g in gaps:
            gid = g.get("gap_id") or "gap-unknown"
            affected_pids = g.get("affected_paper_ids") or []
            supporting_evs = g.get("supporting_evidence") or []

            for pid in affected_pids:
                if pid not in paper_lookup:
                    issues.append(
                        {
                            "claim_id": gid,
                            "paper_id": pid,
                            "issue_type": "invalid_paper_id",
                            "severity": "high",
                            "description": f"Gap {gid} cites paper_id '{pid}' which is absent from Output 2 analyzed papers.",
                            "requires_human_review": True,
                        }
                    )

            if not g.get("is_speculative") and not supporting_evs:
                issues.append(
                    {
                        "claim_id": gid,
                        "paper_id": None,
                        "issue_type": "missing_evidence",
                        "severity": "high",
                        "description": f"Evidence-supported gap '{g.get('title')}' has zero supporting verbatim quotes.",
                        "requires_human_review": True,
                    }
                )

            if affected_pids and all(
                (paper_lookup.get(pid) or {}).get("document_status") != "full_text" for pid in affected_pids
            ):
                issues.append(
                    {
                        "claim_id": gid,
                        "paper_id": affected_pids[0],
                        "issue_type": "abstract_only_caution",
                        "severity": "low",
                        "description": f"Gap '{g.get('title')}' relies solely on abstract-level sources without uploaded full-text PDF verification.",
                        "requires_human_review": True,
                    }
                )

            for ev_idx, ev in enumerate(supporting_evs):
                claim_key = f"{gid}::ev-{ev_idx + 1}"
                pid = ev.get("paper_id")
                excerpt = (ev.get("excerpt") or "").strip()
                claimed_page = ev.get("page")

                if BOILERPLATE_REGEX.search(excerpt):
                    issues.append(
                        {
                            "claim_id": claim_key,
                            "paper_id": pid,
                            "issue_type": "boilerplate_detected",
                            "severity": "high",
                            "description": "Excerpt appears to contain publisher/download/email boilerplate rather than scientific text.",
                            "requires_human_review": True,
                        }
                    )

                src_paper = paper_lookup.get(pid)
                if not src_paper:
                    issues.append(
                        {
                            "claim_id": claim_key,
                            "paper_id": pid,
                            "issue_type": "invalid_paper_id",
                            "severity": "high",
                            "description": f"Supporting quote references unknown paper_id '{pid}'.",
                            "requires_human_review": True,
                        }
                    )
                    continue

                uploaded = files_map.get(pid)
                pages = (uploaded or {}).get("pages") or []
                full_text = (uploaded or {}).get("fullText") or ""
                if not full_text:
                    full_text = " ".join(
                        [
                            src_paper.get("objective") or "",
                            src_paper.get("methodology") or "",
                            src_paper.get("conclusion") or "",
                            " ".join(src_paper.get("limitations") or []),
                            " ".join(src_paper.get("future_work") or []),
                            " ".join((e.get("excerpt") or "") for e in (src_paper.get("evidence") or [])),
                        ]
                    )

                norm_excerpt = _norm(excerpt)
                norm_source = _norm(full_text)
                matched = bool(norm_excerpt) and (
                    norm_excerpt in norm_source or _overlap_score(excerpt, full_text) >= 0.72
                )

                # Cross-check against FAISS RAG index if available and local text didn't match
                if not matched and rag_enabled and excerpt:
                    rag_hits = await self.rag.retrieve(
                        db=db,
                        project_id=project_id,
                        query=excerpt,
                        top_k=3,
                        paper_ids=[pid],
                        min_score=0.25,
                    )
                    for hit in rag_hits:
                        htext = hit.get("text") or ""
                        if norm_excerpt in _norm(htext) or _overlap_score(excerpt, htext) >= 0.72:
                            matched = True
                            break

                if not matched:
                    issues.append(
                        {
                            "claim_id": claim_key,
                            "paper_id": pid,
                            "issue_type": "quote_mismatch",
                            "severity": "high",
                            "description": f"Supporting quote for {pid} could not be confirmed verbatim against extracted source text.",
                            "requires_human_review": True,
                        }
                    )

                if pages and isinstance(claimed_page, int) and claimed_page > 0:
                    target_page_text = next(
                        (p.get("text", "") for p in pages if p.get("pageNumber") == claimed_page), ""
                    )
                    if not target_page_text or (
                        norm_excerpt not in _norm(target_page_text) and _overlap_score(excerpt, target_page_text) < 0.70
                    ):
                        issues.append(
                            {
                                "claim_id": claim_key,
                                "paper_id": pid,
                                "issue_type": "page_mismatch",
                                "severity": "medium",
                                "description": f"Quote page reference (Page {claimed_page}) did not match text on that PDF page.",
                                "requires_human_review": True,
                            }
                        )

            audited_claim_inputs.append(
                {
                    "claim_id": gid,
                    "title": g.get("title"),
                    "description": g.get("description"),
                    "evidence_strength": g.get("evidence_strength"),
                    "proposed_research_questions": g.get("proposed_research_questions") or [],
                    "supporting_evidence": supporting_evs,
                    "source_paper_summaries": [
                        {
                            "paper_id": pid,
                            "document_status": (paper_lookup.get(pid) or {}).get("document_status"),
                            "limitations": (paper_lookup.get(pid) or {}).get("limitations") or [],
                            "methodology": (paper_lookup.get(pid) or {}).get("methodology"),
                        }
                        for pid in affected_pids
                        if pid in paper_lookup
                    ],
                }
            )

        if audited_claim_inputs:
            audit_prompt = (
                f"Research Topic: {output3_payload.get('research_topic', '')}\n"
                f"Primary Research Question: {output3_payload.get('research_question', '')}\n"
                f"Claims & Grounded Evidence to Audit:\n"
                f"{self.llm.truncate_context(json.dumps(audited_claim_inputs, ensure_ascii=False), max_chars=44000)}\n\n"
                "Audit each claim_id for overstates_source, rq_beyond_evidence, and unrelated_evidence."
            )
            audit_result, usage = await self.llm.generate_structured(
                prompt=audit_prompt,
                response_schema=GeminiSemanticAuditOutput,
                system_instruction=VERIFICATION_SYSTEM_PROMPT,
                temperature=0.05,
                max_output_tokens=4096,
            )
            self._accumulate_usage(total_usage, usage)

            for item in audit_result.audited_claims:
                if item.overstates_source:
                    issues.append(
                        {
                            "claim_id": item.claim_id,
                            "paper_id": None,
                            "issue_type": "overstatement",
                            "severity": "medium",
                            "description": item.rationale or f"Gap {item.claim_id} may overstate what the source papers demonstrate.",
                            "requires_human_review": True,
                        }
                    )
                if item.rq_beyond_evidence:
                    issues.append(
                        {
                            "claim_id": item.claim_id,
                            "paper_id": None,
                            "issue_type": "beyond_evidence_rq",
                            "severity": "medium",
                            "description": item.rationale or f"Proposed RQs for {item.claim_id} extend beyond observed corpus evidence.",
                            "requires_human_review": True,
                        }
                    )
                if item.unrelated_evidence:
                    issues.append(
                        {
                            "claim_id": item.claim_id,
                            "paper_id": None,
                            "issue_type": "unrelated_evidence",
                            "severity": "high",
                            "description": item.rationale or f"Supporting excerpt does not directly substantiate {item.claim_id}.",
                            "requires_human_review": True,
                        }
                    )

        high_count = sum(1 for i in issues if i["severity"] == "high")
        med_count = sum(1 for i in issues if i["severity"] == "medium")
        low_count = sum(1 for i in issues if i["severity"] == "low")
        duration_ms = int((time.monotonic() - started) * 1000)

        verification_status = "warnings_found" if (high_count + med_count) > 0 else "verified_awaiting_human_signoff"

        if high_count > 0:
            warnings.append(f"Evidence Verification flagged {high_count} high-severity issue(s) requiring researcher review.")
            messages_emitted.append(
                {
                    "recipient_agent": "Research Gap Analysis Agent",
                    "message_type": "verification_flags_raised",
                    "payload": {"high_severity_count": high_count, "medium_severity_count": med_count},
                }
            )
        else:
            messages_emitted.append(
                {
                    "recipient_agent": "Academic Report Generation Agent",
                    "message_type": "evidence_audit_completed",
                    "payload": {"status": verification_status, "gaps_audited": len(gaps)},
                }
            )

        reasoning_trace.append(
            {
                "step": "audit_summary",
                "gaps_audited": len(gaps),
                "high": high_count,
                "medium": med_count,
                "low": low_count,
                "rag_used": rag_enabled,
            }
        )

        audit_summary = (
            f"Audited {len(gaps)} gap(s); flagged {len(issues)} item(s) "
            f"({high_count} high, {med_count} medium, {low_count} low). Auto-approval disabled."
        )

        verification_payload = {
            "agent_name": self.AGENT_NAME,
            "agent_role": self.AGENT_ROLE,
            "model_used": self.llm.model_name,
            "provider": self.llm.provider_name,
            "verification_timestamp": datetime.now(timezone.utc).isoformat(),
            "verification_status": verification_status,
            "auto_approved": False,
            "rag_verified": rag_enabled,
            "audit_summary": audit_summary,
            "summary": {
                "total_gaps_audited": len(gaps),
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
            objective="Verify verbatim quotes, PDF pages, boilerplate exclusion, and claim grounding",
            model_used=self.llm.model_name,
            status="completed",
            duration_ms=duration_ms,
            token_usage=total_usage,
            task_plan=task_plan,
            tools_used=tools_used,
            reasoning_trace=reasoning_trace,
            messages_emitted=messages_emitted,
            warnings=warnings,
            notes=f"Audited {len(gaps)} gap(s); flagged {len(issues)} item(s) ({high_count} high, {med_count} medium, {low_count} low). Auto-approval disabled.",
            output=verification_payload,
        )

    @staticmethod
    def _accumulate_usage(acc: Dict[str, Any], usage: Dict[str, Any]) -> None:
        acc["calls"] += 1
        for k in ("prompt_tokens", "output_tokens", "total_tokens"):
            val = usage.get(k)
            if isinstance(val, int):
                acc[k] += val
