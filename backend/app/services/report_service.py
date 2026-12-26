"""Academic 13-Section Report Model Builder and Export Generators (Markdown, DOCX, PDF, JSON, BibTeX)."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Dict, List, Optional

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

REPORT_SECTIONS_13 = [
    {"sectionNumber": "1", "title": "Title Page", "anchor": "sec-1"},
    {"sectionNumber": "2", "title": "Table of Contents", "anchor": "sec-2"},
    {"sectionNumber": "3", "title": "Executive Summary", "anchor": "sec-3"},
    {"sectionNumber": "4", "title": "Research Topic and Scope", "anchor": "sec-4"},
    {"sectionNumber": "5", "title": "Literature Overview", "anchor": "sec-5"},
    {"sectionNumber": "6", "title": "Comparative Analysis of Existing Research", "anchor": "sec-6"},
    {"sectionNumber": "7", "title": "Identified Research Gaps", "anchor": "sec-7"},
    {"sectionNumber": "8", "title": "Evidence Tables for Each Gap", "anchor": "sec-8"},
    {"sectionNumber": "9", "title": "Cross-Paper Findings and Research Tensions", "anchor": "sec-9"},
    {"sectionNumber": "10", "title": "Proposed Research Questions and Objectives", "anchor": "sec-10"},
    {"sectionNumber": "11", "title": "Future Research Directions", "anchor": "sec-11"},
    {"sectionNumber": "12", "title": "Limitations and Methodological Disclosures", "anchor": "sec-12"},
    {"sectionNumber": "13", "title": "References", "anchor": "sec-13"},
]


def compute_output3_fingerprint(output3: Dict[str, Any]) -> str:
    canonical = json.dumps(
        {
            "project_id": output3.get("project_id"),
            "research_topic": output3.get("research_topic"),
            "papers_count": len(output3.get("papers_analysed") or []),
            "gaps": [g.get("gap_id") for g in (output3.get("candidate_research_gaps") or output3.get("identified_research_gaps") or output3.get("candidate_gaps") or [])],
            "timestamp": output3.get("report_timestamp") or output3.get("synthesis_timestamp"),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _format_review_status(validation_record: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(validation_record, dict) and isinstance(validation_record.get("_prebuilt_validation_summary"), dict):
        return dict(validation_record["_prebuilt_validation_summary"])
    if not validation_record:
        return {
            "status": "unreviewed",
            "reviewerName": "Not assigned",
            "label": "Unreviewed (pending human verification)",
            "notice": "Human review has not yet been completed for all generated claims. Unreviewed items are never automatically approved.",
            "supported_count": 0,
            "partially_supported_count": 0,
            "unsupported_count": 0,
            "revision_requested_count": 0,
        }
    claims = validation_record.get("claim_verifications") or {}
    counts = {
        "supported": 0,
        "partially_supported": 0,
        "unsupported": 0,
        "revision_requested": 0,
        "requires_further_investigation": 0,
        "unreviewed": 0,
    }
    for val in claims.values():
        st = (val or {}).get("status", "unreviewed")
        counts[st] = counts.get(st, 0) + 1
    total_reviewed = len(claims) - counts["unreviewed"]
    overall = validation_record.get("overall_status") or ("in_review" if total_reviewed > 0 else "unreviewed")
    reviewer = (validation_record.get("reviewer_name") or "").strip()
    reviewer_suffix = f" (Reviewer: {reviewer})" if reviewer else ""
    edited_count = len(validation_record.get("edited_claims") or {})
    removed_count = len(validation_record.get("removed_claim_ids") or [])
    mod_parts = []
    if edited_count:
        mod_parts.append(f"{edited_count} claim edit(s)")
    if removed_count:
        mod_parts.append(f"{removed_count} suppressed claim(s)")
    mod_suffix = f"; {'; '.join(mod_parts)}" if mod_parts else ""
    return {
        "status": overall,
        "reviewerName": reviewer or "Not assigned",
        "label": f"{overall.replace('_', ' ').title()} ({total_reviewed} claim decision(s) recorded){reviewer_suffix}",
        "notice": (
            f"Human validation summary{reviewer_suffix}: {counts['supported']} supported, "
            f"{counts['partially_supported']} partially supported, "
            f"{counts['unsupported']} unsupported, "
            f"{counts['revision_requested'] + counts['requires_further_investigation']} flagged for revision/investigation{mod_suffix}."
        ),
        "supported_count": counts["supported"],
        "partially_supported_count": counts["partially_supported"],
        "unsupported_count": counts["unsupported"],
        "revision_requested_count": counts["revision_requested"] + counts["requires_further_investigation"],
        "edited_claims_count": edited_count,
        "removed_claims_count": removed_count,
    }


def build_academic_report_document_model(
    output3: Dict[str, Any],
    output2: Optional[Dict[str, Any]] = None,
    validation_record: Optional[Dict[str, Any]] = None,
    target_venue: str = "Peer-Reviewed Academic Synthesis Standard",
) -> Dict[str, Any]:
    topic = output3.get("research_topic") or "Academic Research Corpus"
    question = output3.get("research_question") or f"What are the evidence-supported research gaps in {topic}?"
    project_id = output3.get("project_id") or "rs-project"
    ts_raw = output3.get("report_timestamp") or output3.get("synthesis_timestamp") or datetime.now(timezone.utc).isoformat()
    coverage = output3.get("corpus_coverage") or {}
    sufficiency = output3.get("evidence_sufficiency") or {}
    comparative = output3.get("comparative_findings") or {}
    papers = output3.get("papers_analysed") or []
    raw_gaps = (
        output3.get("candidate_research_gaps")
        or output3.get("identified_research_gaps")
        or output3.get("candidate_gaps")
        or []
    )
    tensions = output3.get("cross_paper_tensions") or []
    clusters = output3.get("observation_clusters") or []
    references = output3.get("references") or []

    # Build year distribution
    year_counts: Dict[str, int] = {}
    for p in papers:
        y = p.get("year")
        key = str(y) if isinstance(y, int) and y > 1900 else "n.d."
        year_counts[key] = year_counts.get(key, 0) + 1
    total_papers = max(1, len(papers))
    year_dist = [
        {"year": y, "count": c, "percentage": round((c / total_papers) * 100)}
        for y, c in sorted(year_counts.items(), key=lambda kv: (kv[0] == "n.d.", kv[0]))
    ]

    speculative_gaps = [
        g for g in raw_gaps
        if g.get("is_speculative") is True or g.get("gap_category") == "Speculative Opportunity"
    ]
    supported_gaps = [
        g for g in raw_gaps
        if g not in speculative_gaps
        and g.get("gap_category") != "Unverified Candidate (Requires Review)"
        and len(g.get("supporting_evidence") or []) > 0
    ]
    unverified_gaps = [
        g for g in raw_gaps
        if g not in speculative_gaps and g not in supported_gaps
    ]
    section7_gaps = supported_gaps + unverified_gaps
    review_summary = _format_review_status(validation_record)

    # Evidence tables (Section 8)
    evidence_tables = []
    for idx, g in enumerate(raw_gaps, 1):
        ev_rows = []
        for ev in g.get("supporting_evidence") or []:
            page_val = ev.get("page")
            page_str = f"Page {page_val}" if isinstance(page_val, int) and page_val > 0 else "Abstract / Unpaginated"
            ev_rows.append(
                {
                    "supportingPaper": ev.get("paper_id") or "Unknown",
                    "findingOrLimitation": ev.get("finding") or "Limitations",
                    "excerpt": ev.get("excerpt") or "",
                    "page": page_str,
                    "relevance": ev.get("relevance") or "Direct corpus match",
                }
            )
        evidence_tables.append(
            {
                "tableNumber": f"Table 8.{idx}",
                "gapId": g.get("gap_id") or f"gap-{idx:03d}",
                "gapTitle": g.get("title") or "Research Gap",
                "gapCategory": g.get("gap_category") or ("Speculative Opportunity" if g.get("is_speculative") else "Evidence-Supported Gap"),
                "evidenceStrengthLabel": g.get("evidence_strength_label") or ("Limited evidence" if len(ev_rows) == 0 else str(g.get("evidence_strength", "moderate")).title()),
                "supportingPaperIds": g.get("affected_paper_ids") or [],
                "hasDirectEvidence": len(ev_rows) > 0,
                "emptyEvidenceMessage": g.get("verification_warning") or "Direct supporting evidence not identified",
                "evidenceRows": ev_rows,
            }
        )

    # RQ-RO links (Section 10)
    rq_links = []
    for g in raw_gaps:
        rqs = g.get("proposed_research_questions") or []
        ros = g.get("proposed_objectives") or []
        for idx, rq in enumerate(rqs):
            ro = ros[idx] if idx < len(ros) else (ros[0] if ros else f"RO: Investigate {g.get('title')}")
            rq_links.append(
                {
                    "rqLabel": f"RQ{len(rq_links) + 1}",
                    "question": rq,
                    "gapId": g.get("gap_id"),
                    "gapTitle": g.get("title"),
                    "gapCategory": g.get("gap_category") or ("Speculative Opportunity" if g.get("is_speculative") else "Evidence-Supported Gap"),
                    "objective": ro,
                    "humanReviewStatus": review_summary["label"],
                }
            )

    # References fallback if absent
    formatted_refs = []
    for idx, r in enumerate(references, 1):
        formatted_refs.append(
            {
                "index": idx,
                "paperId": r.get("paper_id"),
                "ieeeText": r.get("citation_text") or f"[{idx}] {r.get('paper_id')}",
                "doi": r.get("doi"),
                "sourceUrl": r.get("source_url"),
                "scopeLabel": "Full-Text PDF" if r.get("document_status") == "full_text" else "Abstract / Metadata",
                "verifiedEvidenceCount": r.get("verified_evidence_citations") or 0,
            }
        )

    raw_year_span = coverage.get("publicationYearSpan")
    if not raw_year_span or str(raw_year_span).strip().lower() in {"not reported", "unspecified", "n/a", "unknown"}:
        valid_years = [p.get("year") for p in papers if isinstance(p.get("year"), int) and p.get("year") > 1900]
        effective_year_span = f"{min(valid_years)}–{max(valid_years)}" if valid_years else "n.d."
    else:
        effective_year_span = str(raw_year_span).strip()

    fingerprint = compute_output3_fingerprint(output3)
    return {
        "titlePage": {
            "reportTypeTitle": "Research Gap Analysis Report",
            "legacyReportTitle": output3.get("report_title") or f"Evidence-Grounded Research Gap Analysis: {topic}",
            "researchTopic": topic,
            "primaryResearchQuestion": question,
            "generationDate": ts_raw[:10],
            "isoTimestamp": ts_raw,
            "reportVersion": f"Output 3 Schema v{output3.get('schema_version', '3.0.0')} • {fingerprint[:8]}",
            "schemaVersion": output3.get("schema_version", "3.0.0"),
            "projectId": project_id,
            "targetVenue": target_venue,
            "systemName": "ResearchScholar AI",
            "moduleLabel": "6-Agent Local Ollama & FAISS RAG Academic Synthesis Pipeline",
            "validationSummary": review_summary,
        },
        "tableOfContents": REPORT_SECTIONS_13,
        "executiveSummary": {
            "researchProblem": f"This synthesis investigates open methodological, empirical, and operational gaps in \"{topic}\", anchored by: \"{question}\"",
            "scopeOfLiterature": (
                f"The analyzed corpus includes {coverage.get('totalPapers', len(papers))} scholarly paper(s) "
                f"spanning {effective_year_span} "
                f"({coverage.get('fullTextCount', 0)} full-text PDF(s), {coverage.get('abstractOnlyCount', 0)} abstract-only)."
            ),
            "mainFindings": (
                output3.get("executive_summary")
                or (
                    f"Preliminary Synthesis: {sufficiency.get('message', 'Evidence depth is limited.')}"
                    if (not sufficiency.get("is_sufficient") and sufficiency.get("can_generate_preliminary_report"))
                    else "Executive summary generated from verified corpus evidence."
                )
            ),
            "mostImportantGapsSummary": (
                f"Identified {len(supported_gaps)} evidence-supported research gap(s), "
                f"{len(unverified_gaps)} unverified candidate(s) requiring human review, and "
                f"{len(speculative_gaps)} speculative opportunity/opportunities."
            ),
            "topGapTitles": [f"{g.get('gap_id', '').upper()}: {g.get('title')}" for g in supported_gaps],
        },
        "topicAndScope": {
            "researchTopic": topic,
            "primaryResearchQuestion": question,
            "thematicDomains": coverage.get("domainsRepresented") or ["Derived from corpus metadata"],
            "corpusBoundaries": (output3.get("research_scope") or {}).get("corpus_boundaries")
            or f"Strictly bounded to {len(papers)} validated paper(s) from Module 2.",
            "inclusionCriteria": "Papers sourced from the project's local indexed PDF/bibliographic corpus (with optional permitted institutional records), selected by the researcher, and analyzed deterministically from verified text.",
            "epistemicBoundary": (output3.get("research_scope") or {}).get("anti_hallucination_guarantee")
            or "Every claim references analyzed paper IDs and verbatim excerpts; missing fields remain 'Not reported'.",
        },
        "corpusOverview": {
            "totalPapers": coverage.get("totalPapers", len(papers)),
            "fullTextCount": coverage.get("fullTextCount", 0),
            "abstractOnlyCount": coverage.get("abstractOnlyCount", 0),
            "totalEvidenceClaims": coverage.get("totalEvidenceClaims", 0),
            "publicationYearSpan": effective_year_span,
            "yearDistribution": year_dist,
            "domainsRepresented": coverage.get("domainsRepresented") or [],
            "methodologiesRepresented": (output3.get("literature_synthesis") or {}).get("primary_algorithmic_paradigms") or [],
            "metricsRepresented": (output3.get("literature_synthesis") or {}).get("dominant_evaluation_metrics") or [],
        },
        "comparativeAnalysis": {
            "paperRows": [
                {
                    **p,
                    "methodology": p.get("methodology") or p.get("methodology_summary") or "Not reported",
                    "methodology_summary": p.get("methodology_summary") or p.get("methodology") or "Not reported",
                    "year_display": str(p.get("year")) if isinstance(p.get("year"), int) and p.get("year") > 1900 else "n.d.",
                    "algorithms_list": p.get("key_algorithms") or p.get("algorithms") or [],
                    "primary_dataset": p.get("primary_dataset") or (p.get("dataset") or {}).get("name") or "Not reported",
                    "primary_dataset_display": p.get("primary_dataset") or (p.get("dataset") or {}).get("name") or "Not reported",
                    "metrics_list": p.get("evaluation_metrics") or p.get("metrics") or [],
                    "performance_display": p.get("reported_performance") or ((p.get("reported_results") or [None])[0]) or "Not reported",
                    "reported_performance": p.get("reported_performance") or ((p.get("reported_results") or [None])[0]) or "Not reported",
                    "limitations_count_display": p.get("reported_limitations_count") if p.get("reported_limitations_count") is not None else len(p.get("limitations") or []),
                }
                for p in papers
            ],
            "objectivesSummary": (comparative.get("objectives_comparison") or {}).get("summary") or "Not reported",
            "methodologiesSummary": (comparative.get("methodologies_and_algorithms_comparison") or {}).get("summary") or "Not reported",
            "datasetsSummary": (comparative.get("datasets_comparison") or {}).get("summary") or "Not reported",
            "metricsSummary": (comparative.get("evaluation_metrics_comparison") or {}).get("summary") or "Not reported",
            "resultsSummary": (comparative.get("reported_results_comparison") or {}).get("summary") or "Not reported",
        },
        "identifiedResearchGaps": section7_gaps,
        "evidenceSupportedGaps": supported_gaps,
        "unverifiedCandidates": unverified_gaps,
        "evidenceTables": evidence_tables,
        "crossPaperAnalysis": {
            "commonLimitations": comparative.get("recurring_limitations") or [],
            "recurringPatterns": clusters,
            "allTensions": tensions,
        },
        "researchQuestionsAndObjectives": {"links": rq_links},
        "futureResearchDirections": {
            "groundedDirections": [
                {
                    "gapId": g.get("gap_id"),
                    "gapTitle": g.get("title"),
                    "direction": g.get("potential_methodology") or g.get("future_research_direction"),
                    "supportingPaperIds": g.get("affected_paper_ids") or [],
                }
                for g in supported_gaps
            ],
            "speculativeOpportunities": speculative_gaps,
        },
        "limitationsOfAnalysis": {
            "abstractOnlyImpact": (output3.get("review_limitations") or {}).get("full_text_availability")
            or f"{coverage.get('fullTextCount', 0)} full-text PDFs and {coverage.get('abstractOnlyCount', 0)} abstract-only papers analyzed.",
            "incompleteSourceReporting": "Missing datasets, evaluation metrics, results, or limitations in primary papers are reported verbatim as 'Not reported' and never extrapolated as research gaps.",
            "automatedExtractionLimits": "AI-agent extraction relies on local Ollama LLM contextual reasoning anchored by local FAISS RAG retrieval, PyMuPDF/pypdf page parsing, and deterministic substring/page verification.",
            "corpusEpistemicBoundary": (output3.get("review_limitations") or {}).get("epistemic_boundary")
            or f"Synthesis is bounded strictly to the {len(papers)} analyzed papers.",
            "humanVerificationRequirement": review_summary["notice"],
        },
        "references": formatted_refs,
        "overallConclusion": output3.get("overall_conclusion") or output3.get("conclusion") or "",
        "evidenceSufficiency": sufficiency,
    }


def generate_markdown_report(
    output3: Dict[str, Any],
    output2: Optional[Dict[str, Any]] = None,
    validation_record: Optional[Dict[str, Any]] = None,
) -> str:
    m = build_academic_report_document_model(output3, output2=output2, validation_record=validation_record)
    tp = m["titlePage"]
    ex = m["executiveSummary"]
    ts = m["topicAndScope"]
    co = m["corpusOverview"]
    ca = m["comparativeAnalysis"]
    lim = m["limitationsOfAnalysis"]

    def safe(val: Any) -> str:
        return str(val or "").replace("|", "\\|").replace("\n", " ").strip()

    lines = [
        f"# {tp['legacyReportTitle']}",
        "",
        "## 1. Title Page",
        f"- **Document Type:** {tp['reportTypeTitle']}",
        f"- **Research Topic:** {tp['researchTopic']}",
        f"- **Primary Research Question:** {tp['primaryResearchQuestion']}",
        f"- **Generation Date:** {tp['generationDate']}",
        f"- **Report Version:** {tp['reportVersion']}",
        f"- **Project ID:** `{tp['projectId']}`",
        f"- **Human Validation Status:** {tp['validationSummary']['notice']}",
        "",
        "## 2. Table of Contents",
    ]
    for item in m["tableOfContents"]:
        lines.append(f"{item['sectionNumber']}. {item['title']}")
    lines.extend(["", "---", ""])

    lines.extend([
        "## 3. Executive Summary",
        f"- **Research Problem:** {ex['researchProblem']}",
        f"- **Scope of Literature:** {ex['scopeOfLiterature']}",
        f"- **Main Findings:** {ex['mainFindings']}",
        f"- **Key Identified Research Gaps:** {ex['mostImportantGapsSummary']}",
        "",
        "## 4. Research Topic and Scope",
        f"- **Research Topic:** {ts['researchTopic']}",
        f"- **Primary Research Question:** {ts['primaryResearchQuestion']}",
        f"- **Thematic Domains:** {', '.join(ts['thematicDomains']) or 'Not reported'}",
        f"- **Corpus Boundaries:** {ts['corpusBoundaries']}",
        f"- **Anti-Fabrication Guarantee:** {ts['epistemicBoundary']}",
        "",
        "## 5. Literature Overview",
        f"- **Total Papers Analyzed:** {co['totalPapers']}",
        f"- **Full-Text PDFs:** {co['fullTextCount']} | **Abstract-Only:** {co['abstractOnlyCount']}",
        f"- **Publication Year Span:** {co['publicationYearSpan']}",
        "",
        "| Publication Year | Paper Count | Share of Corpus |",
        "|---|---|---|",
    ])
    for y in co["yearDistribution"]:
        lines.append(f"| {y['year']} | {y['count']} | {y['percentage']}% |")

    lines.extend([
        "",
        "## 6. Comparative Analysis of Existing Research",
        "",
        "| Paper ID | Title & Year | Objective | Algorithms | Dataset | Metrics | Performance | Limitations |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for p in ca["paperRows"]:
        lines.append(
            f"| {safe(p.get('paper_id'))} | {safe(p.get('title'))} ({safe(p.get('year_display') or 'n.d.')}) | "
            f"{safe(p.get('objective'))} | {safe(', '.join(p.get('algorithms_list') or []))} | "
            f"{safe(p.get('primary_dataset_display'))} | {safe(', '.join(p.get('metrics_list') or []))} | "
            f"{safe(p.get('performance_display'))} | {safe(p.get('limitations_count_display', 0))} reported |"
        )
    lines.extend([
        "",
        f"- **Objectives Synthesis:** {ca['objectivesSummary']}",
        f"- **Methodologies Synthesis:** {ca['methodologiesSummary']}",
        f"- **Datasets Synthesis:** {ca['datasetsSummary']}",
        f"- **Evaluation Metrics Synthesis:** {ca['metricsSummary']}",
        f"- **Findings Synthesis:** {ca['resultsSummary']}",
        "",
        "## 7. Identified Research Gaps",
    ])
    if not m["identifiedResearchGaps"]:
        lines.append(f"> **Insufficient Evidence Notice:** {m['evidenceSufficiency'].get('message', 'No evidence-supported gaps confirmed.')}")
    else:
        for i, g in enumerate(m["identifiedResearchGaps"], 1):
            lines.extend([
                f"### 7.{i} [{str(g.get('gap_id', '')).upper()}] {g.get('title')}",
                f"- **Classification:** {g.get('gap_category')} ({g.get('gap_type')})",
                f"- **Description:** {g.get('description')}",
                f"- **Why Gap Exists:** {g.get('why_gap_exists')}",
                f"- **Evidence Strength:** {g.get('evidence_strength_label') or g.get('evidence_strength')} — {g.get('evidence_strength_rationale')}",
                f"- **Supporting Papers:** {', '.join(g.get('affected_paper_ids') or [])}",
            ])
            if g.get("verification_warning"):
                lines.append(f"- **Verification Disclosure:** {g.get('verification_warning')}")
            lines.append("")

    lines.append("## 8. Evidence Tables for Each Gap")
    if not m["evidenceTables"]:
        lines.append("No research gaps generated; no evidence tables required.")
    else:
        for tbl in m["evidenceTables"]:
            lines.extend([
                f"### {tbl['tableNumber']} [{str(tbl['gapId']).upper()}] {tbl['gapTitle']}",
                "",
                "| Supporting Paper | Finding | Verbatim Excerpt | Page | Relevance |",
                "|---|---|---|---|---|",
            ])
            if not tbl["hasDirectEvidence"]:
                lines.append(f"| {', '.join(tbl['supportingPaperIds'])} | N/A | {safe(tbl['emptyEvidenceMessage'])} | — | Pending review |")
            else:
                for row in tbl["evidenceRows"]:
                    lines.append(
                        f"| {safe(row['supportingPaper'])} | {safe(row['findingOrLimitation'])} | "
                        f"\"{safe(row['excerpt'])}\" | {safe(row['page'])} | {safe(row['relevance'])} |"
                    )
            lines.append("")

    lines.extend(["## 9. Cross-Paper Findings and Research Tensions", "### 9.1 Recurring Limitations"])
    for rl in m["crossPaperAnalysis"]["commonLimitations"] or []:
        lines.append(f"- **{rl.get('theme')}** ({', '.join(rl.get('affected_paper_ids') or [])})")
    lines.append("\n### 9.2 Cross-Paper Tensions & Contradictions")
    if not m["crossPaperAnalysis"]["allTensions"]:
        lines.append("No direct cross-paper empirical contradictions detected.")
    else:
        for t in m["crossPaperAnalysis"]["allTensions"]:
            lines.append(f"- **{t.get('conflictType', t.get('conflict_type', 'Tension'))} — {t.get('topic')}**: {t.get('implication')}")

    lines.extend(["", "## 10. Proposed Research Questions and Objectives"])
    if not m["researchQuestionsAndObjectives"]["links"]:
        lines.append("No research questions proposed due to insufficient evidence.")
    else:
        lines.extend(["| RQ | Linked Gap | Research Question | Associated Objective |", "|---|---|---|---|"])
        for link in m["researchQuestionsAndObjectives"]["links"]:
            lines.append(
                f"| {link['rqLabel']} | {safe(link['gapId']).upper()} | {safe(link['question'])} | {safe(link['objective'])} |"
            )

    lines.extend(["", "## 11. Future Research Directions", "### 11.1 Evidence-Grounded Directions"])
    for d in m["futureResearchDirections"]["groundedDirections"] or []:
        lines.append(f"- **[{str(d['gapId']).upper()}] {d['gapTitle']}:** {d['direction']}")
    lines.append("\n### 11.2 Speculative Opportunities (Author-Deferred Future Work)")
    if not m["futureResearchDirections"]["speculativeOpportunities"]:
        lines.append("No speculative opportunities separated.")
    else:
        for sp in m["futureResearchDirections"]["speculativeOpportunities"]:
            lines.append(f"- **[{str(sp.get('gap_id', '')).upper()}] {sp.get('title')}:** {sp.get('description')}")

    lines.extend([
        "",
        "## 12. Limitations and Methodological Disclosures",
        f"- **12.1 Full-Text Availability:** {lim['abstractOnlyImpact']}",
        f"- **12.2 Source Reporting:** {lim['incompleteSourceReporting']}",
        f"- **12.3 Extraction Boundaries:** {lim['automatedExtractionLimits']}",
        f"- **12.4 Epistemic Scope:** {lim['corpusEpistemicBoundary']}",
        f"- **12.5 Human Verification:** {lim['humanVerificationRequirement']}",
        "",
        "## 13. References",
    ])
    for ref in m["references"]:
        lines.append(f"{ref['ieeeText']} [{ref['scopeLabel']}; {ref['verifiedEvidenceCount']} excerpt(s)]")

    lines.extend(["", "## Overall Conclusion", m["overallConclusion"] or ""])
    return "\n".join(lines)


def generate_docx_bytes(
    output3: Dict[str, Any],
    output2: Optional[Dict[str, Any]] = None,
    validation_record: Optional[Dict[str, Any]] = None,
) -> bytes:
    m = build_academic_report_document_model(output3, output2=output2, validation_record=validation_record)
    doc = Document()

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Georgia"
    normal_style.font.size = Pt(10.5)

    forest = RGBColor(0x12, 0x3D, 0x32)
    tp = m["titlePage"]

    title_p = doc.add_heading(tp["legacyReportTitle"], level=0)
    if title_p.runs:
        title_p.runs[0].font.color.rgb = forest

    def add_sec_heading(text: str):
        h = doc.add_heading(text, level=1)
        if h.runs:
            h.runs[0].font.color.rgb = forest
        return h

    # 1. Title Page
    add_sec_heading("1. Title Page")
    for k, v in [
        ("Document Type", tp["reportTypeTitle"]),
        ("Research Topic", tp["researchTopic"]),
        ("Primary Research Question", tp["primaryResearchQuestion"]),
        ("Generation Date", tp["generationDate"]),
        ("Report Version", tp["reportVersion"]),
        ("Project ID", tp["projectId"]),
        ("Validation Notice", tp["validationSummary"]["notice"]),
    ]:
        p = doc.add_paragraph()
        r = p.add_run(f"{k}: ")
        r.bold = True
        p.add_run(str(v))

    # 2. TOC
    add_sec_heading("2. Table of Contents")
    for item in m["tableOfContents"]:
        doc.add_paragraph(f"{item['sectionNumber']}. {item['title']}")

    # 3. Executive Summary
    add_sec_heading("3. Executive Summary")
    ex = m["executiveSummary"]
    doc.add_paragraph(ex["researchProblem"])
    doc.add_paragraph(ex["scopeOfLiterature"])
    doc.add_paragraph(ex["mainFindings"])
    doc.add_paragraph(ex["mostImportantGapsSummary"])

    # 4. Research Topic and Scope
    add_sec_heading("4. Research Topic and Scope")
    ts = m["topicAndScope"]
    doc.add_paragraph(f"Thematic Domains: {', '.join(ts['thematicDomains']) or 'Not reported'}")
    doc.add_paragraph(f"Corpus Boundaries: {ts['corpusBoundaries']}")
    doc.add_paragraph(f"Epistemic Boundary: {ts['epistemicBoundary']}")

    # 5. Literature Overview
    add_sec_heading("5. Literature Overview")
    co = m["corpusOverview"]
    doc.add_paragraph(
        f"Total Papers: {co['totalPapers']} | Full-Text PDFs: {co['fullTextCount']} | "
        f"Abstract-Only: {co['abstractOnlyCount']} | Year Span: {co['publicationYearSpan']}"
    )

    # 6. Comparative Analysis
    add_sec_heading("6. Comparative Analysis of Existing Research")
    ca = m["comparativeAnalysis"]
    if ca["paperRows"]:
        tbl = doc.add_table(rows=1, cols=5)
        tbl.style = "Table Grid"
        hdr = tbl.rows[0].cells
        for i, htxt in enumerate(["Paper ID", "Title (Year)", "Objective", "Dataset / Metrics", "Limitations"]):
            hdr[i].text = htxt
        for row in ca["paperRows"]:
            c = tbl.add_row().cells
            c[0].text = str(row.get("paper_id") or "")
            c[1].text = f"{row.get('title', '')} ({row.get('year_display') or 'n.d.'})"
            c[2].text = str(row.get("objective") or "Not reported")[:180]
            c[3].text = f"{row.get('primary_dataset_display', 'Not reported')} | {', '.join(row.get('metrics_list') or [])}"
            c[4].text = str(row.get("limitations_count_display", 0)) + " limitation(s)"
    doc.add_paragraph(f"Methodologies Synthesis: {ca['methodologiesSummary']}")
    doc.add_paragraph(f"Results Synthesis: {ca['resultsSummary']}")

    # 7. Identified Research Gaps
    add_sec_heading("7. Identified Research Gaps")
    if not m["identifiedResearchGaps"]:
        doc.add_paragraph(m["evidenceSufficiency"].get("message") or "Insufficient evidence to confirm gaps.")
    else:
        for i, g in enumerate(m["identifiedResearchGaps"], 1):
            doc.add_heading(f"7.{i} [{str(g.get('gap_id', '')).upper()}] {g.get('title')}", level=2)
            doc.add_paragraph(str(g.get("description") or ""))
            doc.add_paragraph(f"Evidence Strength: {g.get('evidence_strength_label') or g.get('evidence_strength')} — {g.get('evidence_strength_rationale')}")

    # 8. Evidence Tables
    add_sec_heading("8. Evidence Tables for Each Gap")
    for et in m["evidenceTables"]:
        doc.add_heading(f"{et['tableNumber']} {et['gapTitle']}", level=2)
        if et["hasDirectEvidence"]:
            t = doc.add_table(rows=1, cols=4)
            t.style = "Table Grid"
            hdr = t.rows[0].cells
            for i, htxt in enumerate(["Paper", "Finding", "Verbatim Excerpt", "Page"]):
                hdr[i].text = htxt
            for r in et["evidenceRows"]:
                c = t.add_row().cells
                c[0].text = str(r["supportingPaper"])
                c[1].text = str(r["findingOrLimitation"])
                c[2].text = str(r["excerpt"])
                c[3].text = str(r["page"])
        else:
            doc.add_paragraph(et["emptyEvidenceMessage"])

    # 9. Cross-Paper Findings
    add_sec_heading("9. Cross-Paper Findings and Research Tensions")
    for rl in m["crossPaperAnalysis"]["commonLimitations"] or []:
        doc.add_paragraph(f"• {rl.get('theme')} ({', '.join(rl.get('affected_paper_ids') or [])})")
    for t in m["crossPaperAnalysis"]["allTensions"] or []:
        doc.add_paragraph(f"• {t.get('conflictType', t.get('conflict_type', 'Tension'))}: {t.get('implication')}")

    # 10. RQs & ROs
    add_sec_heading("10. Proposed Research Questions and Objectives")
    for link in m["researchQuestionsAndObjectives"]["links"]:
        doc.add_paragraph(f"{link['rqLabel']} ({link['gapId']}): {link['question']} | {link['objective']}")

    # 11. Future Directions
    add_sec_heading("11. Future Research Directions")
    for d in m["futureResearchDirections"]["groundedDirections"]:
        doc.add_paragraph(f"• [{d['gapId']}] {d['direction']}")
    for sp in m["futureResearchDirections"]["speculativeOpportunities"]:
        doc.add_paragraph(f"• [Speculative - {sp.get('gap_id')}] {sp.get('title')}: {sp.get('description')}")

    # 12. Limitations
    add_sec_heading("12. Limitations and Methodological Disclosures")
    lim = m["limitationsOfAnalysis"]
    for txt in [
        lim["abstractOnlyImpact"],
        lim["incompleteSourceReporting"],
        lim["automatedExtractionLimits"],
        lim["corpusEpistemicBoundary"],
        lim["humanVerificationRequirement"],
    ]:
        doc.add_paragraph(f"• {txt}")

    # 13. References
    add_sec_heading("13. References")
    for ref in m["references"]:
        doc.add_paragraph(f"{ref['ieeeText']} [{ref['scopeLabel']}]")

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generate_pdf_bytes(
    output3: Dict[str, Any],
    output2: Optional[Dict[str, Any]] = None,
    validation_record: Optional[Dict[str, Any]] = None,
) -> bytes:
    m = build_academic_report_document_model(output3, output2=output2, validation_record=validation_record)
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=m["titlePage"]["legacyReportTitle"],
    )
    styles = getSampleStyleSheet()
    forest = colors.HexColor("#123D32")
    sage_bg = colors.HexColor("#E8F1EA")

    h1 = ParagraphStyle("RS_H1", parent=styles["Heading1"], textColor=forest, fontName="Times-Bold", fontSize=14, spaceBefore=14, spaceAfter=6)
    h2 = ParagraphStyle("RS_H2", parent=styles["Heading2"], textColor=forest, fontName="Times-Bold", fontSize=11, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("RS_Body", parent=styles["BodyText"], fontName="Times-Roman", fontSize=9.5, leading=13, spaceAfter=5)
    title_style = ParagraphStyle("RS_Title", parent=styles["Title"], textColor=forest, fontName="Times-Bold", fontSize=17, spaceAfter=10)

    def esc(val: Any) -> str:
        s = str(val or "")
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    story: List[Any] = []
    tp = m["titlePage"]
    story.append(Paragraph(esc(tp["legacyReportTitle"]), title_style))
    story.append(Paragraph(f"<b>1. Title Page</b>", h1))
    story.append(Paragraph(f"<b>Topic:</b> {esc(tp['researchTopic'])}<br/><b>Primary Inquiry:</b> {esc(tp['primaryResearchQuestion'])}<br/><b>Generated:</b> {esc(tp['generationDate'])} | <b>Version:</b> {esc(tp['reportVersion'])}<br/><b>Human Review:</b> {esc(tp['validationSummary']['notice'])}", body))

    story.append(Paragraph("2. Table of Contents", h1))
    for item in m["tableOfContents"]:
        story.append(Paragraph(f"{item['sectionNumber']}. {esc(item['title'])}", body))

    ex = m["executiveSummary"]
    story.append(Paragraph("3. Executive Summary", h1))
    story.append(Paragraph(esc(ex["researchProblem"]), body))
    story.append(Paragraph(esc(ex["scopeOfLiterature"]), body))
    story.append(Paragraph(esc(ex["mainFindings"]), body))

    ts = m["topicAndScope"]
    story.append(Paragraph("4. Research Topic and Scope", h1))
    story.append(Paragraph(f"{esc(ts['corpusBoundaries'])} {esc(ts['epistemicBoundary'])}", body))

    co = m["corpusOverview"]
    story.append(Paragraph("5. Literature Overview", h1))
    story.append(Paragraph(f"Papers: {co['totalPapers']} | Full-Text: {co['fullTextCount']} | Abstract-Only: {co['abstractOnlyCount']} | Span: {esc(co['publicationYearSpan'])}", body))

    story.append(Paragraph("6. Comparative Analysis of Existing Research", h1))
    ca = m["comparativeAnalysis"]
    if ca["paperRows"]:
        tbl_data = [["Paper ID", "Title (Year)", "Dataset", "Metrics"]]
        for r in ca["paperRows"]:
            tbl_data.append([
                Paragraph(esc(r.get("paper_id")), body),
                Paragraph(esc(f"{r.get('title', '')[:85]} ({r.get('year_display') or 'n.d.'})"), body),
                Paragraph(esc(r.get("primary_dataset_display", "Not reported")), body),
                Paragraph(esc(", ".join(r.get("metrics_list") or []) or "Not reported"), body),
            ])
        t = Table(tbl_data, colWidths=[1.1 * inch, 2.7 * inch, 1.5 * inch, 1.6 * inch])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), sage_bg),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))

    story.append(Paragraph("7. Identified Research Gaps", h1))
    if not m["identifiedResearchGaps"]:
        story.append(Paragraph(esc(m["evidenceSufficiency"].get("message") or "Insufficient evidence."), body))
    else:
        for i, g in enumerate(m["identifiedResearchGaps"], 1):
            story.append(Paragraph(f"7.{i} [{esc(str(g.get('gap_id', '')).upper())}] {esc(g.get('title'))}", h2))
            story.append(Paragraph(esc(g.get("description")), body))
            story.append(Paragraph(f"<b>Strength:</b> {esc(g.get('evidence_strength_label') or g.get('evidence_strength'))}", body))

    story.append(Paragraph("8. Evidence Tables for Each Gap", h1))
    for et in m["evidenceTables"]:
        story.append(Paragraph(f"{esc(et['tableNumber'])}: {esc(et['gapTitle'])}", h2))
        if et["hasDirectEvidence"]:
            for row in et["evidenceRows"]:
                story.append(Paragraph(f"• <b>{esc(row['supportingPaper'])}</b> ({esc(row['page'])}): \"{esc(row['excerpt'][:280])}\"", body))
        else:
            story.append(Paragraph(esc(et["emptyEvidenceMessage"]), body))

    story.append(Paragraph("9. Cross-Paper Findings and Research Tensions", h1))
    for rl in m["crossPaperAnalysis"]["commonLimitations"] or []:
        story.append(Paragraph(f"• <b>{esc(rl.get('theme'))}</b> ({esc(', '.join(rl.get('affected_paper_ids') or []))})", body))
    for tens in m["crossPaperAnalysis"]["allTensions"] or []:
        story.append(Paragraph(f"• {esc(tens.get('implication'))}", body))

    story.append(Paragraph("10. Proposed Research Questions and Objectives", h1))
    for link in m["researchQuestionsAndObjectives"]["links"]:
        story.append(Paragraph(f"<b>{esc(link['rqLabel'])}:</b> {esc(link['question'])}<br/><i>{esc(link['objective'])}</i>", body))

    story.append(Paragraph("11. Future Research Directions", h1))
    for d in m["futureResearchDirections"]["groundedDirections"]:
        story.append(Paragraph(f"• [{esc(d['gapId'])}] {esc(d['direction'])}", body))
    for sp in m["futureResearchDirections"]["speculativeOpportunities"]:
        story.append(Paragraph(f"• [Speculative - {esc(sp.get('gap_id'))}] {esc(sp.get('title'))}: {esc(sp.get('description'))}", body))

    story.append(Paragraph("12. Limitations and Methodological Disclosures", h1))
    lim = m["limitationsOfAnalysis"]
    for txt in [lim["abstractOnlyImpact"], lim["incompleteSourceReporting"], lim["corpusEpistemicBoundary"], lim["humanVerificationRequirement"]]:
        story.append(Paragraph(f"• {esc(txt)}", body))

    story.append(Paragraph("13. References", h1))
    for ref in m["references"]:
        story.append(Paragraph(esc(ref["ieeeText"]), body))

    doc.build(story)
    return buf.getvalue()


def _bib_escape(val: Any) -> str:
    s = str(val or "").replace("{", "\\{").replace("}", "\\}")
    return re.sub(r"\s+", " ", s).strip()


def generate_bibtex_export(
    output3: Dict[str, Any],
    output2: Optional[Dict[str, Any]] = None,
) -> str:
    """Generate deterministic BibTeX entries strictly from analyzed papers and references."""
    papers_by_id: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []

    for src in (output2 or {}).get("papers") or []:
        pid = src.get("paper_id")
        if pid:
            papers_by_id[pid] = dict(src)
            order.append(pid)

    for src in (output3 or {}).get("papers_analysed") or []:
        pid = src.get("paper_id")
        if pid:
            merged = dict(papers_by_id.get(pid) or {})
            for k, v in src.items():
                if v not in (None, "", []):
                    merged[k] = v
            papers_by_id[pid] = merged
            if pid not in order:
                order.append(pid)

    for ref in (output3 or {}).get("references") or []:
        pid = ref.get("paper_id")
        if pid:
            merged = dict(papers_by_id.get(pid) or {})
            if ref.get("doi") and not merged.get("doi"):
                merged["doi"] = ref.get("doi")
            if ref.get("source_url") and not merged.get("verified_source_url"):
                merged["verified_source_url"] = ref.get("source_url")
            if ref.get("citation_text") and not merged.get("title"):
                merged["title"] = ref.get("citation_text")
            papers_by_id[pid] = merged
            if pid not in order:
                order.append(pid)

    if not order:
        return "% No verified bibliographic entries available in this report.\n"

    placeholder_authors = {"unknown author", "anonymous scholar", "arxiv contributor", "ieee author"}
    used_keys: set[str] = set()
    entries: List[str] = []

    for pid in order:
        p = papers_by_id[pid]
        raw_authors = p.get("authors") if isinstance(p.get("authors"), list) else []
        valid_authors = [
            str(a).strip()
            for a in raw_authors
            if str(a).strip() and str(a).strip().lower() not in placeholder_authors
        ]
        year_val = p.get("year") if isinstance(p.get("year"), int) and p.get("year") > 1900 else None
        title_str = str(p.get("title") or pid).strip()
        venue_str = str(p.get("venue") or "").strip()
        source_str = str(p.get("source") or "").strip()
        doi_str = str(p.get("doi") or "").strip()
        url_str = str(p.get("verified_source_url") or p.get("url") or "").strip()

        first_surname = (valid_authors[0].split()[-1] if valid_authors else "record").lower()
        first_surname = re.sub(r"[^a-z0-9]", "", first_surname) or "record"
        first_word = re.sub(r"[^a-z0-9]", "", (title_str.split()[0] if title_str.split() else "paper").lower()) or "paper"
        base_key = f"{first_surname}{year_val or 'nd'}{first_word}"
        cite_key = base_key
        suffix = 2
        while cite_key in used_keys:
            cite_key = f"{base_key}_{suffix}"
            suffix += 1
        used_keys.add(cite_key)

        is_conf = bool(venue_str and re.search(r"\b(?:conference|proceedings|symposium|workshop|neurips|icml|iclr|cvpr|acl|emnlp|aaai)\b", venue_str, re.I))
        entry_type = "inproceedings" if is_conf else "article"

        fields = [f"  title     = {{{_bib_escape(title_str)}}}"]
        if valid_authors:
            fields.append(f"  author    = {{{' and '.join(_bib_escape(a) for a in valid_authors)}}}")
        if venue_str:
            venue_key = "booktitle" if is_conf else "journal  "
            fields.append(f"  {venue_key} = {{{_bib_escape(venue_str)}}}")
        elif source_str:
            fields.append(f"  journal   = {{{_bib_escape(source_str)}}}")
        if year_val:
            fields.append(f"  year      = {{{year_val}}}")
        else:
            fields.append("  year      = {n.d.}")
        if doi_str:
            fields.append(f"  doi       = {{{_bib_escape(doi_str)}}}")
        if url_str:
            fields.append(f"  url       = {{{_bib_escape(url_str)}}}")
        if source_str:
            fields.append(f"  publisher = {{{_bib_escape(source_str)}}}")

        entries.append(f"@{entry_type}{{{cite_key},\n" + ",\n".join(fields) + "\n}")

    return "\n\n".join(entries) + "\n"
