"""Agent 5: Academic Report Generation Agent.

Validates Output 3 completeness & human validation traceability, then produces
the 13-section structured scholarly report model plus Markdown, DOCX, PDF, and JSON exports.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.services.report_service import (
    build_academic_report_document_model,
    compute_output3_fingerprint,
    generate_bibtex_export,
    generate_docx_bytes,
    generate_markdown_report,
    generate_pdf_bytes,
)


class AcademicReportGenerationAgent:
    AGENT_NAME = "Academic Report Generation Agent"
    AGENT_ROLE = "13-Section Academic Synthesis & Multi-Format Publication Export"

    def run(
        self,
        output3_payload: Dict[str, Any],
        output2_payload: Optional[Dict[str, Any]] = None,
        validation_record: Optional[Dict[str, Any]] = None,
        target_venue: str = "Peer-Reviewed Academic Synthesis Standard",
    ) -> AgentExecutionResult:
        started = time.monotonic()
        warnings: List[str] = []
        task_plan = [
            "1. Validate Output 3 structure and hydrate paper comparison matrix from Output 2",
            "2. Embed explicit human validation & verification traceability into title and limitations sections",
            "3. Compile canonical 13-section document model and IEEE reference list",
            "4. Render publication-ready Markdown, DOCX, PDF, JSON, and BibTeX artifacts",
        ]
        tools_used = ["13_section_report_builder", "markdown_renderer", "python_docx_exporter", "reportlab_pdf_exporter", "bibtex_exporter"]

        if not output3_payload or not isinstance(output3_payload, dict):
            raise ValueError("Output 3 synthesis payload is required to generate the academic report.")

        if not output3_payload.get("papers_analysed") and output2_payload:
            warnings.append("Output 3 lacked papers_analysed summary; hydrated metadata from Output 2.")

        doc_model = build_academic_report_document_model(
            output3=output3_payload,
            output2=output2_payload,
            validation_record=validation_record,
            target_venue=target_venue,
        )
        markdown_text = generate_markdown_report(
            output3=output3_payload,
            output2=output2_payload,
            validation_record=validation_record,
        )
        fingerprint = compute_output3_fingerprint(output3_payload)
        review_status = doc_model["titlePage"]["validationSummary"]["status"]

        if review_status == "unreviewed":
            warnings.append("Human validation is still incomplete; report preserves explicit unreviewed notice.")

        duration_ms = int((time.monotonic() - started) * 1000)

        return AgentExecutionResult(
            agent_name=self.AGENT_NAME,
            agent_role=self.AGENT_ROLE,
            objective="Assemble formal 13-section scholarly report with multi-format exports",
            model_used="deterministic-academic-formatter",
            status="completed",
            duration_ms=duration_ms,
            token_usage={"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0},
            task_plan=task_plan,
            tools_used=tools_used,
            reasoning_trace=[
                {
                    "step": "compile_13_sections",
                    "sections": len(doc_model.get("tableOfContents") or []),
                    "review_status": review_status,
                }
            ],
            messages_emitted=[
                {
                    "recipient_agent": "Report Validation Agent",
                    "message_type": "report_ready_for_validation",
                    "payload": {"fingerprint": fingerprint, "review_status": review_status},
                }
            ],
            warnings=warnings,
            notes=f"Compiled 13-section scholarly report (fingerprint={fingerprint}, review_status={review_status}).",
            output={
                "fingerprint": fingerprint,
                "review_status": review_status,
                "document_model": doc_model,
                "markdown": markdown_text,
            },
        )

    @staticmethod
    def export_docx(
        output3_payload: Dict[str, Any],
        output2_payload: Optional[Dict[str, Any]] = None,
        validation_record: Optional[Dict[str, Any]] = None,
    ) -> bytes:
        return generate_docx_bytes(output3_payload, output2=output2_payload, validation_record=validation_record)

    @staticmethod
    def export_pdf(
        output3_payload: Dict[str, Any],
        output2_payload: Optional[Dict[str, Any]] = None,
        validation_record: Optional[Dict[str, Any]] = None,
    ) -> bytes:
        return generate_pdf_bytes(output3_payload, output2=output2_payload, validation_record=validation_record)

    @staticmethod
    def export_bibtex(
        output3_payload: Dict[str, Any],
        output2_payload: Optional[Dict[str, Any]] = None,
    ) -> str:
        return generate_bibtex_export(output3_payload, output2=output2_payload)
