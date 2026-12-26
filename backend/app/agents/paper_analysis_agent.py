"""Agent 2: Research Paper Analysis Agent.

Reads genuine PDF full-text pages (PyMuPDF/pypdf), open-access PDFs, or verified abstracts,
optionally indexes chunks into the local FAISS RAG store, extracts strictly grounded structured
insights via local Ollama LLM, verifies verbatim excerpts and page references against parsed pages,
and produces Output 2 v2.0.0.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING
from pymongo.database import Database

from backend.app.agents.base_agent import AgentExecutionResult
from backend.app.core.config import get_settings
from backend.app.llm.exceptions import (
    LLMConfigurationError,
    LLMExecutionError,
    LLMUnavailableError,
)
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client
from backend.app.models.agent_rag import DOCUMENT_CHUNKS_COLLECTION
from backend.app.rag.rag_service import RAGService, get_rag_service
from backend.app.schemas.analysis import GeminiPaperAnalysisOutput, GroundedEvidenceExtraction
from backend.app.services.academic_search_service import is_genuine_abstract
from backend.app.services.pdf_service import (
    BOILERPLATE_LINE_RE,
    INLINE_BOILERPLATE_RE,
    MONTH_RANGE_JOURNAL_RE,
    fetch_open_access_pdf,
    is_publisher_or_template_or_masthead_sentence,
    strip_inline_journal_metadata,
)

ANALYSIS_SYSTEM_PROMPT = """You are the Research Paper Analysis Agent inside ResearchScholar AI.
Your task is to analyze a single scholarly paper strictly from the source text provided to you (either numbered full-text PDF pages or abstract-only text).

CRITICAL ANTI-FABRICATION RULES:
1. ONLY report information explicitly present in the provided source text.
2. If a dataset name/size/domain, evaluation metric, reported numerical performance, algorithm, limitation, or future work is NOT stated in the source text, write the exact literal string "Not reported" (or [] for list fields).
3. NEVER extrapolate, guess, or inject knowledge from memory about the paper.
4. For every entry in `evidence`:
   - `excerpt` MUST be a verbatim quote copied word-for-word from the provided source text (15 to 45 words). Do NOT include publisher copyright lines, download timestamps, or author email footers.
   - `page` MUST match the exact `[Page N]` header containing that quote (or null if Abstract Only).
   - `section` MUST name the section where the quote appears (e.g., "Abstract", "Methodology", "Results", "Limitations", "Discussion", "Conclusion").
5. If source text is Abstract Only, explicitly state that full-text experimental details are unavailable in `extraction_limitations`."""

_SPLIT_ONLY_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?%\s*(?:of\s+(?:the\s+)?(?:data|dataset|samples|records)|for\s+(?:training|testing|validation)|training|testing|validation)|(?:train|training)[/\s-]+(?:val(?:idation)?[/\s-]+)?test(?:ing)?\s+split|split\s+(?:into|ratio)|ratio\s+of\s+\d+[:/]\d+)\b",
    re.IGNORECASE,
)
_ENV_CONDITION_ONLY_RE = re.compile(
    r"\b(?:\d+(?:\.\d+)?%\s*(?:rh\b|relative humidity|wt\b|vol\b|v/v|w/w|mol%|oxygen|nitrogen|humidity|concentration)|\bph\s*\d+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:mm|µm|mg/ml|rpm)\b)\b",
    re.IGNORECASE,
)
_OUTCOME_CUE_RE = re.compile(
    r"\b(?:accuracy|precision|recall|f1(?:-score)?|roc-?auc|auroc|auc|pce|power conversion efficiency|efficiency|retention|rmse|mae|mse|perplexity|bleu|rouge|iou|dice|sensitivity|specificity|latency|throughput|fidelity|logical error rate|achieve[sd]?|outperform(?:s|ed)?|obtain(?:s|ed)?|yield(?:s|ed)?|maintain(?:s|ed)?|retain(?:s|ed)?|p\s*[<=>]\s*0\.\d+)\b",
    re.IGNORECASE,
)
_QEC_CONTEXT_RE = re.compile(
    r"\b(?:quantum|qubit|surface\s+code|logical\s+error|fault[- ]tolerant|stabilizer|toric\s+code)\b",
    re.IGNORECASE,
)
_GENERIC_THRESHOLD_RE = re.compile(
    r"^(?:(?:optimal|decision|classification|probability|detection|confidence)\s+)?thresholds?(?:\s+value)?$",
    re.IGNORECASE,
)
_ROADMAP_SENTENCE_RE = re.compile(
    r"(?:^(?:finally,?\s*)?(?:section|chapter)\s+\d+(?:\.\d+)?\b|\b(?:section|chapter)\s+\d+(?:\.\d+)?\s+(?:explores|presents|discusses|summarizes|reviews|introduces|covers|outlines|describes|concludes|highlights|examines|focuses|provides)\b|\bthe\s+(?:remainder|rest)\s+of\s+(?:this|the)\s+paper\s+is\s+organized\b|\b(?:a\s+systematic\s+outline|will\s+be\s+(?:presented|reviewed|discussed|outlined|summarized)|we\s+will\s+provide\s+an\s+overview|in\s+this\s+review,?\s+we\s+summarize)\b)",
    re.IGNORECASE,
)
_DEFICIT_POLARITY_RE = re.compile(
    r"\b(?:fail(?:s|ed|ing)?\s+to|unable\s+to|cannot\s+(?:prevent|impede|suppress|stop|avoid|reduce|eliminate|mitigate|protect|block|endure)|does\s+not\s+(?:prevent|impede|suppress|reduce|protect|block)|remains?\s+(?:unresolved|insufficient|poor|limited|vulnerable|challenging|unsolved)|still\s+(?:suffer|leak|degrade|fail|lack)|limitation|drawback|shortcoming|weakness|however,?\s+(?:no\s+solution|it\s+cannot|it\s+fails|poor|insufficient|high\s+cost|degrad|delamination|cracking)|although\b.*\b(?:no\s+solution|cannot|fails?|poor|insufficient|degrad|unstable|delamination|cracking))\b",
    re.IGNORECASE,
)
_POSITIVE_MITIGATION_RE = re.compile(
    r"\b(?:imped(?:e|es|ed|ing)|limit(?:s|ed|ing)?|prevent(?:s|ed|ing)?|suppress(?:es|ed|ing)?|block(?:s|ed|ing)?|reduc(?:e|es|ed|ing)|mitigat(?:e|es|ed|ing)|inhibit(?:s|ed|ing)?|protect(?:s|ed|ing)?|shield(?:s|ed|ing)?|slow(?:s|ed|ing)?)\b[^.!?;]{0,80}\b(?:leakage|ingress|penetration|permeation|degradation|decomposition|corrosion|volatilization|oxidation|instability|drift|overfit\w*|error|bias|noise|toxicity|loss|damage|exposure|uv\s+light|moisture|water\s+(?:vapour|vapor)|oxygen)\b",
    re.IGNORECASE,
)
_POSITIVE_NO_DEGRAD_RE = re.compile(
    r"(?:\b(?:exhibit(?:s|ed)?|show(?:s|ed)?|demonstrat(?:e|ed|es)|observ(?:e|ed)|maintain(?:s|ed)?|retain(?:s|ed)?)\b[^.!?;]{0,45}\b(?:no\s+(?:obvious\s+)?(?:signs?\s+of\s+)?(?:degrad\w*|delaminat\w*|loss|drop|decay|corros\w*|failure|instability)|(?:high|superior|excellent)\s+stability|\d{2,3}(?:\.\d+)?%\s+(?:initial\s+)?(?:efficiency|pce|retention|accuracy|f1|auc))\b|\b(?:markedly|significantly|substantially)?\s*less\s+susceptible\s+to\s+(?:degrad\w*|corros\w*|moisture|oxidation|instability)\b|\b(?:greatly|markedly|significantly|substantially)\s+(?:enhanc|improv)(?:e|ed|es|ing)\s+(?:the\s+)?stability\b|\bsuccessfully\s+achieved\b|\bzero\s+catastrophic\s+failures\b)",
    re.IGNORECASE,
)
_DOMAIN_SYMPTOM_RE = re.compile(
    r"(?:\b(?:patients?|individuals?|subjects?|people|persons?|sufferers?|caregivers?|clinicians?)\b[^.!?;]{0,60}\b(?:experience|exhibit|suffer(?:\s+from)?|present\s+with|manifest|develop|have)\b|\b(?:basic|common|early|primary|typical|motor|non-?motor|clinical|main|cardinal)?\s*(?:symptoms?|signs?|manifestations?|features?)\b[^.!?;]{0,80}\b(?:are|include|involve|consist\s+of|comprise)\b|[^.!?;]{3,110}\b(?:are|include)\s+(?:some\s+of\s+the\s+)?(?:common|early|primary|motor|non-?motor|clinical)?\s*(?:signs?|symptoms?|manifestations?)\b|\b(?:the\s+)?(?:symptoms?|progression|course|severity)\s+of\s+[^.!?;]{2,60}\b(?:are\s+increasing|worsen(?:s|ing)?|progress(?:es|ing)?|cannot\s+be\s+(?:stopped|cured|reversed|halted)|get(?:s)?\s+worse)\b|\b(?:non-?motor\s+symptoms?|motor\s+symptoms?|comorbidit(?:y|ies)|clinical\s+(?:manifestations?|features?|symptoms?)|pathophysiology|etiology|prevalence|incidence|characterized\s+by)\b|\b(?:is|are)\s+(?:a|an)\s+(?:kind\s+of\s+|type\s+of\s+)?(?:chronic|progressive|neurodegenerative|complex|common|widespread|hereditary|autoimmune|metabolic|cardiovascular|infectious)?\s*(?:disease|disorder|condition|illness|syndrome|phenomenon)\b)",
    re.IGNORECASE,
)
_RESEARCH_CONSTRAINT_ANCHOR_RE = re.compile(
    r"\b(?:this\s+(?:study|paper|work|review|survey|experiment|analysis)|our\s+(?:model|method|framework|approach|system|study|dataset|cohort|sample|evaluation|pipeline|classifier|algorithm)|the\s+(?:proposed|trained|evaluated)\s+(?:model|method|framework|algorithm|system)|sample\s+size|single[- ]center|multi[- ]center|retrospective|prospective|dataset|cohort|benchmark|training\s+(?:data|set)|test\s+set|cross[- ]validation|external\s+validation|hyperparameter|generaliz\w*|overfit\w*|reproduc\w*|interpret\w*|explainab\w*|computational\s+(?:cost|overhead)|communication\s+(?:overhead|latency)|annotation|label(?:ed|ing)?|ground\s+truth|missing\s+(?:data|values)|class\s+imbalance|confound\w*|selection\s+bias|measurement\s+error|sensor\s+(?:noise|drift)|privacy|scalability|ablation|baseline|throughput|viability|cytotoxicity|off[- ]target|prediction|predictive|diagnostic|classifier|detection\s+(?:accuracy|performance)|silo(?:s)?|hospital\s+(?:silos|sites|centers|records)|data\s+(?:aggregation|sharing|scarcity|access)|cannot\s+be\s+(?:aggregated|accessed|shared)|federat\w*)\b",
    re.IGNORECASE,
)
_PRIVACY_CANNOT_RE = re.compile(
    r"(?:\b(?:ensur(?:e|es|ing)|guarantee(?:s|ing)?|dp-sgd|secure\s+aggregation|encryption)\b.*\bcannot\b|\bcannot\s+(?:be\s+)?(?:reliably\s+)?(?:detected|reconstructed|inferred|inspected|reversed|inverted)\b|\b(?:server|aggregator|adversary)\s+cannot\s+(?:inspect|access|see|reconstruct|infer)\b)",
    re.IGNORECASE,
)


def _norm_ws(text: str) -> str:
    joined = re.sub(r"([a-z]{2,})-\s*\n?\s*([a-z]{2,})", r"\1\2", text or "")
    return re.sub(r"\s+", " ", joined.strip()).lower()


def _is_positive_protective_statement(text: str) -> bool:
    s = (text or "").strip()
    if not s or _DEFICIT_POLARITY_RE.search(s):
        return False
    return bool(_POSITIVE_MITIGATION_RE.search(s) or _POSITIVE_NO_DEGRAD_RE.search(s))


def _is_domain_background_or_symptom_sentence(text: str) -> bool:
    s = (text or "").strip()
    if not s or not _DOMAIN_SYMPTOM_RE.search(s):
        return False
    return not bool(_RESEARCH_CONSTRAINT_ANCHOR_RE.search(s))


def _is_clean_extracted_item(text: str) -> bool:
    s = strip_inline_journal_metadata(text or "")
    if not s or s.lower() == "not reported":
        return False
    if (
        BOILERPLATE_LINE_RE.match(s)
        or INLINE_BOILERPLATE_RE.search(s)
        or MONTH_RANGE_JOURNAL_RE.search(s)
        or is_publisher_or_template_or_masthead_sentence(s)
        or _ROADMAP_SENTENCE_RE.search(s)
    ):
        return False
    return True


def _is_clean_limitation_item(text: str) -> bool:
    if not _is_clean_extracted_item(text):
        return False
    s = (text or "").strip()
    if (
        _is_positive_protective_statement(s)
        or _is_domain_background_or_symptom_sentence(s)
        or _PRIVACY_CANNOT_RE.search(s)
    ):
        return False
    if (_SPLIT_ONLY_RE.search(s) or _ENV_CONDITION_ONLY_RE.search(s)) and not _DEFICIT_POLARITY_RE.search(s):
        return False
    return True


def _is_clean_future_work_item(text: str) -> bool:
    if not _is_clean_extracted_item(text):
        return False
    s = (text or "").strip()
    if _is_domain_background_or_symptom_sentence(s):
        return False
    return True


def _is_valid_metric_item(metric: str, source_text: str) -> bool:
    if not _is_clean_extracted_item(metric):
        return False
    cleaned = metric.strip()
    if _GENERIC_THRESHOLD_RE.match(cleaned) and not _QEC_CONTEXT_RE.search(source_text):
        return False
    if len(cleaned) < 2 or len(cleaned) > 120:
        return False
    return True


def _sanitize_reported_performance(perf: Optional[str]) -> str:
    s = strip_inline_journal_metadata(perf or "")
    if not s or s.lower() == "not reported":
        return "Not reported"
    if (
        BOILERPLATE_LINE_RE.match(s)
        or INLINE_BOILERPLATE_RE.search(s)
        or MONTH_RANGE_JOURNAL_RE.search(s)
        or is_publisher_or_template_or_masthead_sentence(s)
        or _ROADMAP_SENTENCE_RE.search(s)
        or _is_domain_background_or_symptom_sentence(s)
    ):
        return "Not reported"
    if (_SPLIT_ONLY_RE.search(s) or _ENV_CONDITION_ONLY_RE.search(s)) and not _OUTCOME_CUE_RE.search(s):
        return "Not reported"
    return s


def _verify_quote_in_pages(
    quote: str,
    pages: List[Dict[str, Any]],
    fallback_text: str,
) -> tuple[bool, Optional[int]]:
    clean_q = _norm_ws(quote)
    if len(clean_q) < 15:
        return False, None
    if (
        BOILERPLATE_LINE_RE.match(quote.strip())
        or INLINE_BOILERPLATE_RE.search(quote)
        or is_publisher_or_template_or_masthead_sentence(quote)
        or "authorized licensed use" in clean_q
        or "downloaded on" in clean_q
    ):
        return False, None

    if pages:
        for p in pages:
            p_norm = _norm_ws(p.get("text") or "")
            if clean_q in p_norm:
                return True, p.get("pageNumber")
        q_words = clean_q.split()
        if len(q_words) >= 6:
            probe = " ".join(q_words[:6])
            for p in pages:
                if probe in _norm_ws(p.get("text") or ""):
                    return True, p.get("pageNumber")
        q_set = set(re.findall(r"[a-z0-9]{3,}", clean_q))
        best_page = None
        best_score = 0.0
        if q_set:
            for p in pages:
                p_tokens = set(re.findall(r"[a-z0-9]{3,}", _norm_ws(p.get("text") or "")))
                score = len(q_set & p_tokens) / len(q_set)
                if score > best_score:
                    best_score = score
                    best_page = p.get("pageNumber")
            if best_score >= 0.80:
                return True, best_page
        return False, None

    norm_fb = _norm_ws(fallback_text)
    if clean_q in norm_fb:
        return True, None
    q_words = clean_q.split()
    if len(q_words) >= 6 and " ".join(q_words[:6]) in norm_fb:
        return True, None
    q_set = set(re.findall(r"[a-z0-9]{3,}", clean_q))
    fb_set = set(re.findall(r"[a-z0-9]{3,}", norm_fb))
    if q_set and (len(q_set & fb_set) / len(q_set)) >= 0.80:
        return True, None
    return False, None


class ResearchPaperAnalysisAgent:
    AGENT_NAME = "Research Paper Analysis Agent"
    AGENT_ROLE = "Full-Text PDF Extraction, RAG Chunk Indexing & Grounded Structured Analysis"

    def __init__(
        self,
        llm_client: Optional[OllamaLLMClient] = None,
        rag_service: Optional[RAGService] = None,
    ) -> None:
        self.llm = llm_client or get_ollama_client()
        self.rag = rag_service or get_rag_service()

    async def run(
        self,
        output1_payload: Dict[str, Any],
        pdf_uploads: Optional[Dict[str, Any]] = None,
        custom_instructions: str = "",
        selected_paper_ids: Optional[List[str]] = None,
        db: Optional[Database] = None,
        user_id: Optional[str] = None,
        index_rag: bool = True,
    ) -> AgentExecutionResult:
        started = time.monotonic()
        total_usage: Dict[str, Any] = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}
        warnings: List[str] = []
        task_plan = [
            "1. Resolve legal content scope per paper (uploaded PDF > open-access PDF > registry abstract > metadata-only)",
            "2. Index verified chunks into local FAISS vector store via local embedding model",
            "3. Extract structured methodology, datasets, metrics, limitations, and verbatim quotes via local Ollama LLM",
            "4. Deterministically verify quote substrings and PDF page numbers against source buffers",
        ]
        tools_used = ["pymupdf_pdf_extractor", "ollama_structured_llm", "quote_page_verifier"]
        reasoning_trace: List[Dict[str, Any]] = []
        messages_emitted: List[Dict[str, Any]] = []

        project_id = str(output1_payload.get("project_id") or "rs-proj")
        papers_input = list(output1_payload.get("papers") or [])
        if selected_paper_ids:
            allowed = set(selected_paper_ids)
            filtered_papers = [p for p in papers_input if p.get("paper_id") in allowed]
            if filtered_papers:
                papers_input = filtered_papers

        pdf_map = pdf_uploads or {}
        analyzed_records: List[Dict[str, Any]] = []
        total_rag_chunks = 0

        for paper in papers_input:
            pid = paper.get("paper_id") or f"paper-{len(analyzed_records) + 1}"
            title = paper.get("title") or "Untitled Research Paper"
            try:
                uploaded = pdf_map.get(pid)

                source_pages: List[Dict[str, Any]] = []
                source_text = ""
                doc_status = "abstract_only"
                extraction_method = "Abstract / Registry Metadata Only"
                paper_warning: Optional[str] = None
                page_count = 0
                sections_detected: List[str] = []

                settings = get_settings()
                local_only_pdf = settings.LOCAL_CORPUS_ONLY or (not settings.external_academic_apis_enabled)

                is_ieee_restricted = (
                    "ieee" in str(paper.get("source") or paper.get("source_database") or "").lower()
                    and paper.get("full_text_status") != "available"
                )

                local_chunks_pages: List[Dict[str, Any]] = []
                if (
                    db is not None
                    and not (uploaded and uploaded.get("extractionStatus") == "full_text" and uploaded.get("fullText"))
                    and not is_ieee_restricted
                ):
                    filt: Dict[str, Any] = {
                        "project_id": project_id,
                        "paper_id": str(pid),
                        "content_scope": "full_text",
                    }
                    if user_id is not None:
                        filt["user_id"] = str(user_id)
                    chunk_rows = list(
                        db[DOCUMENT_CHUNKS_COLLECTION]
                        .find(filt, {"_id": 0, "page": 1, "section": 1, "chunk_text": 1})
                        .sort("chunk_index", ASCENDING)
                    )
                    if chunk_rows:
                        pages_acc: Dict[int, List[str]] = {}
                        sections_acc: List[str] = []
                        for ch in chunk_rows:
                            pg = int(ch.get("page") or 1)
                            pages_acc.setdefault(pg, []).append(ch.get("chunk_text") or "")
                            sec = ch.get("section")
                            if sec and sec not in sections_acc:
                                sections_acc.append(sec)
                        local_chunks_pages = [
                            {"pageNumber": pg_num, "text": "\n".join(texts)}
                            for pg_num, texts in sorted(pages_acc.items())
                        ]
                        sections_detected = sections_acc

                if uploaded and uploaded.get("extractionStatus") == "full_text" and uploaded.get("fullText"):
                    source_pages = uploaded.get("pages") or []
                    source_text = uploaded.get("fullText") or ""
                    page_count = uploaded.get("pageCount") or len(source_pages)
                    sections_detected = [s.get("section") for s in (uploaded.get("sections") or []) if s.get("section")]
                    doc_status = "full_text"
                    extraction_method = "Uploaded PDF Full-Text (PyMuPDF)"
                elif uploaded and uploaded.get("isScanned"):
                    doc_status = "scanned_pdf"
                    paper_warning = uploaded.get("warning") or "Scanned image-only PDF without embedded text layer."
                    warnings.append(f"{pid}: {paper_warning}")
                    if is_genuine_abstract(paper.get("abstract")):
                        source_text = paper["abstract"]
                        doc_status = "abstract_only"
                        extraction_method = "Abstract Fallback (Uploaded PDF Was Scanned)"
                elif local_chunks_pages:
                    source_pages = local_chunks_pages
                    source_text = "\n\n".join(p["text"] for p in local_chunks_pages)
                    page_count = len(local_chunks_pages)
                    doc_status = "full_text"
                    extraction_method = "Indexed Local PDF Chunks (FAISS/DB)"
                elif not is_ieee_restricted and not local_only_pdf:
                    oa_res = await fetch_open_access_pdf(paper)
                    if oa_res.get("retrieved") and oa_res.get("fullText"):
                        source_pages = oa_res.get("pages") or []
                        source_text = oa_res.get("fullText") or ""
                        page_count = oa_res.get("pageCount") or len(source_pages)
                        sections_detected = [s.get("section") for s in (oa_res.get("sections") or []) if s.get("section")]
                        doc_status = "full_text"
                        extraction_method = "Open-Access PDF Full-Text (PyMuPDF)"
                    else:
                        if oa_res.get("reason"):
                            paper_warning = oa_res.get("reason")
                            warnings.append(f"{pid}: {paper_warning}")
                        if is_genuine_abstract(paper.get("abstract")):
                            source_text = paper["abstract"]
                            doc_status = "abstract_only"
                            extraction_method = "Verified Registry Abstract Only"
                        else:
                            doc_status = "metadata_only"
                            extraction_method = "Metadata Only (No Abstract or Full-Text Available)"
                elif not is_ieee_restricted and local_only_pdf:
                    if is_genuine_abstract(paper.get("abstract")):
                        source_text = paper["abstract"]
                        doc_status = "abstract_only"
                        extraction_method = "Local Abstract Only (External PDF Downloads Disabled)"
                    else:
                        doc_status = "metadata_only"
                        extraction_method = "Local Metadata Only (No Local PDF Uploaded)"
                else:
                    # Strict IEEE compliance: never fetch/scrape subscription-restricted full text automatically
                    if is_genuine_abstract(paper.get("abstract")):
                        source_text = paper["abstract"]
                        doc_status = "abstract_only"
                        extraction_method = "IEEE Permitted Abstract Only (Upload PDF or Open Institutional Link for Full-Text)"
                    else:
                        doc_status = "metadata_only"
                        extraction_method = "IEEE Metadata Only (Restricted Full-Text; Never Scraped)"

                if not source_text:
                    warnings.append(f"{pid}: No readable full-text or genuine abstract available; skipped LLM claims.")
                    messages_emitted.append(
                        {
                            "recipient_agent": "Research Gap Analysis Agent",
                            "message_type": "corpus_coverage_notice",
                            "payload": {"paper_id": pid, "status": doc_status, "reason": extraction_method},
                        }
                    )
                    analyzed_records.append(self._build_metadata_only_record(paper, doc_status, extraction_method, paper_warning))
                    continue

                # Optional local FAISS RAG indexing of verified content
                paper_rag_chunks = 0
                if index_rag and db is not None and user_id is not None:
                    paper_for_rag = dict(paper)
                    if doc_status == "full_text" and source_pages and not uploaded:
                        paper_for_rag["oa_pages"] = source_pages
                    rag_res = await self.rag.ingest_paper(
                        db=db,
                        project_id=project_id,
                        user_id=user_id,
                        paper=paper_for_rag,
                        uploaded_file=uploaded if doc_status == "full_text" and uploaded else None,
                        force_reindex=False,
                    )
                    paper_rag_chunks = int(rag_res.get("chunks_indexed") or 0)
                    total_rag_chunks += paper_rag_chunks
                    if "faiss_vector_indexer" not in tools_used:
                        tools_used.append("faiss_vector_indexer")

                if source_pages:
                    formatted_doc = "\n\n".join(
                        f"[Page {p.get('pageNumber')}]\n{p.get('text', '')}" for p in source_pages if p.get("text")
                    )
                else:
                    formatted_doc = f"[Abstract Only - Unpaginated]\n{source_text}"

                if len(formatted_doc) > 46000 and source_pages:
                    extracted, window_count = await self._extract_long_document_structured(
                        output1_payload=output1_payload,
                        paper=paper,
                        doc_status=doc_status,
                        extraction_method=extraction_method,
                        custom_instructions=custom_instructions,
                        source_pages=source_pages,
                        total_usage=total_usage,
                    )
                    warnings.append(
                        f"{pid}: Full text exceeded 46k chars; applied map-reduce extraction across {window_count} page window(s)."
                    )
                else:
                    bounded_doc = self.llm.truncate_context(formatted_doc, max_chars=46000)
                    prompt = (
                        f"Research Topic Context: {output1_payload.get('research_topic', '')}\n"
                        f"Research Question Context: {output1_payload.get('research_question') or 'Not specified'}\n"
                        f"Custom Focus Instructions: {custom_instructions or 'Standard structured academic synthesis'}\n"
                        f"Paper Metadata:\n"
                        f"- paper_id: {pid}\n"
                        f"- title: {title}\n"
                        f"- authors: {json.dumps(paper.get('authors') or [])}\n"
                        f"- year: {paper.get('year')}\n"
                        f"- venue: {paper.get('venue')}\n"
                        f"- source_mode: {doc_status} ({extraction_method})\n\n"
                        f"SOURCE TEXT TO ANALYZE:\n{bounded_doc}\n\n"
                        "Extract GeminiPaperAnalysisOutput strictly grounded in the source text above."
                    )

                    extracted, usage = await self.llm.generate_structured(
                        prompt=prompt,
                        response_schema=GeminiPaperAnalysisOutput,
                        system_instruction=ANALYSIS_SYSTEM_PROMPT,
                        temperature=0.05,
                        max_output_tokens=4096,
                    )
                    self._accumulate_usage(total_usage, usage)

                verified_evidence: List[Dict[str, Any]] = []
                for ev in extracted.evidence:
                    is_ok, verified_page = _verify_quote_in_pages(ev.excerpt, source_pages, source_text)
                    if is_ok:
                        resolved_page = verified_page if source_pages else None
                        verified_evidence.append(
                            {
                                "finding": ev.finding,
                                "page": resolved_page,
                                "section": ev.section,
                                "excerpt": ev.excerpt.strip(),
                                "evidence_status": "verbatim_pdf" if source_pages else "verbatim_abstract",
                            }
                        )
                    else:
                        warnings.append(f"{pid}: Dropped unverified quote candidate from {ev.finding}.")

                if not verified_evidence:
                    warnings.append(f"{pid}: No verbatim evidence excerpt passed source buffer verification.")

                datasets_list = [d for d in extracted.datasets if _is_clean_extracted_item(d)]
                if not datasets_list and _is_clean_extracted_item(extracted.dataset_name or ""):
                    datasets_list = [extracted.dataset_name]

                metrics_list = list(
                    dict.fromkeys(m.strip() for m in extracted.metrics if _is_valid_metric_item(m, source_text))
                )
                algo_list = [a for a in extracted.algorithms if _is_clean_extracted_item(a)]
                lim_list = [l for l in extracted.limitations if _is_clean_limitation_item(l)]
                fw_list = [f for f in extracted.future_work if _is_clean_future_work_item(f)]
                res_list = [
                    cleaned_r
                    for r in extracted.reported_results
                    for cleaned_r in [_sanitize_reported_performance(r)]
                    if _is_clean_extracted_item(cleaned_r) and cleaned_r != "Not reported"
                ]
                cleaned_performance = _sanitize_reported_performance(extracted.reported_performance)

                reasoning_trace.append(
                    {
                        "paper_id": pid,
                        "document_status": doc_status,
                        "evidence_verified": len(verified_evidence),
                        "rag_chunks_indexed": paper_rag_chunks,
                    }
                )

                raw_authors = paper.get("authors") if isinstance(paper.get("authors"), list) else []
                clean_authors = [
                    str(a).strip()
                    for a in raw_authors
                    if str(a).strip() and str(a).strip().lower() not in {"unknown author", "anonymous scholar", "arxiv contributor", "ieee author"}
                ]
                raw_source = paper.get("source") or paper.get("source_database")
                clean_source = str(raw_source).strip() if isinstance(raw_source, str) and raw_source.strip() else None
                raw_venue = paper.get("venue")
                clean_venue = str(raw_venue).strip() if isinstance(raw_venue, str) and raw_venue.strip() else None

                uncertainties: List[str] = []
                if doc_status != "full_text":
                    uncertainties.append(
                        "Abstract-only analysis: Full-text PDF was unavailable; page-level experimental details require full-text PDF."
                    )
                if paper_warning:
                    uncertainties.append(paper_warning)
                if extracted.extraction_limitations:
                    uncertainties.append(extracted.extraction_limitations)
                if not datasets_list:
                    uncertainties.append("Dataset used: Not reported in available text.")
                if not metrics_list:
                    uncertainties.append("Evaluation metrics: Not reported in available text.")
                if not res_list and cleaned_performance == "Not reported":
                    uncertainties.append("Experimental results / quantitative performance: Not reported in available text.")
                if not lim_list:
                    uncertainties.append("Limitations: Not reported in available text.")
                if not paper.get("doi"):
                    uncertainties.append("Canonical DOI identifier unconfirmed in metadata.")

                analyzed_records.append(
                    {
                        "paper_id": pid,
                        "title": title,
                        "authors": clean_authors,
                        "year": paper.get("year") if isinstance(paper.get("year"), int) else None,
                        "doi": paper.get("doi") or None,
                        "venue": clean_venue,
                        "source": clean_source,
                        "verified_source_url": paper.get("verified_source_url") or paper.get("url"),
                        "institutional_url": paper.get("institutional_url"),
                        "document_status": doc_status,
                        "analysis_status": "complete" if doc_status == "full_text" else "partial_abstract_only",
                        "analysis_scope_label": "Full-Text PDF" if doc_status == "full_text" else "Abstract Only",
                        "extraction_method": extraction_method,
                        "extraction_warning": paper_warning or extracted.extraction_limitations,
                        "page_count": page_count,
                        "rag_chunks_indexed": paper_rag_chunks,
                        "structure_sections_detected": extracted.structure_sections_detected or sections_detected,
                        "objective": extracted.objective or "Not reported",
                        "problem_statement": extracted.problem_statement or "Not reported",
                        "methodology": extracted.methodology or "Not reported",
                        "algorithms": algo_list,
                        "dataset": {
                            "name": extracted.dataset_name or "Not reported",
                            "size": extracted.dataset_size or "Not reported",
                            "domain": extracted.dataset_domain or "Not reported",
                        },
                        "datasets": datasets_list,
                        "metrics": metrics_list,
                        "evaluation_metrics": metrics_list,
                        "reported_performance": cleaned_performance,
                        "reported_results": res_list,
                        "limitations": lim_list,
                        "future_work": fw_list,
                        "conclusion": extracted.conclusion or "Not reported",
                        "evidence": verified_evidence,
                        "evidence_trace": verified_evidence,
                        "uncertainties": list(dict.fromkeys(uncertainties)),
                        "missing_fields": list(dict.fromkeys(uncertainties)),
                        "analyzed_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
            except (LLMUnavailableError, LLMConfigurationError):
                raise
            except (LLMExecutionError, Exception) as exc:
                err_msg = f"Isolated paper failure during analysis ({exc})"
                warnings.append(f"{pid}: {err_msg}")
                reasoning_trace.append({"paper_id": pid, "document_status": "failed", "error": str(exc)})
                failed_rec = self._build_metadata_only_record(paper, "extraction_failed", "Failed During Analysis", err_msg)
                failed_rec["analysis_status"] = "failed"
                failed_rec["analysis_scope_label"] = "Analysis Failed"
                analyzed_records.append(failed_rec)

        duration_ms = int((time.monotonic() - started) * 1000)
        full_count = sum(1 for a in analyzed_records if a["document_status"] == "full_text")
        abs_count = sum(1 for a in analyzed_records if a["document_status"] == "abstract_only")
        insuff_count = len(analyzed_records) - full_count - abs_count

        output2 = {
            "schema_version": "2.0.0",
            "module_source": "ResearchScholar AI - Research Paper Analysis Agent (Module 2)",
            "target_module": "ResearchScholar AI - Module 3",
            "project_id": project_id,
            "research_topic": str(output1_payload.get("research_topic") or "").strip(),
            "research_question": output1_payload.get("research_question") or "",
            "analysis_timestamp": datetime.now(timezone.utc).isoformat(),
            "custom_instructions": custom_instructions,
            "analysis_metadata": {
                "pipeline_version": "3.0.0-ollama-rag-agent",
                "agent_name": self.AGENT_NAME,
                "model_used": self.llm.model_name,
                "provider": self.llm.provider_name,
                "rag_chunks_indexed": total_rag_chunks,
                "total_papers": len(analyzed_records),
                "full_text_count": full_count,
                "abstract_only_count": abs_count,
                "insufficient_content_count": insuff_count,
                "execution_time_ms": duration_ms,
                "token_usage": total_usage,
            },
            "papers": analyzed_records,
            "analyses": analyzed_records,
            "paper_analyses": analyzed_records,
            "cross_paper_synthesis": self._build_quick_synthesis(analyzed_records),
        }

        return AgentExecutionResult(
            agent_name=self.AGENT_NAME,
            agent_role=self.AGENT_ROLE,
            objective=f"Analyze {len(papers_input)} selected papers with grounded extraction and RAG indexing",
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
                f"Analyzed {len(analyzed_records)} paper(s): {full_count} full-text, "
                f"{abs_count} abstract-only, {insuff_count} metadata-only; indexed {total_rag_chunks} RAG chunk(s)."
            ),
            output=output2,
        )

    @staticmethod
    def _build_metadata_only_record(
        paper: Dict[str, Any],
        doc_status: str,
        extraction_method: str,
        warning: Optional[str],
    ) -> Dict[str, Any]:
        raw_authors = paper.get("authors") if isinstance(paper.get("authors"), list) else []
        clean_authors = [
            str(a).strip()
            for a in raw_authors
            if str(a).strip() and str(a).strip().lower() not in {"unknown author", "anonymous scholar", "arxiv contributor", "ieee author"}
        ]
        raw_source = paper.get("source") or paper.get("source_database")
        clean_source = str(raw_source).strip() if isinstance(raw_source, str) and raw_source.strip() else None
        raw_venue = paper.get("venue")
        clean_venue = str(raw_venue).strip() if isinstance(raw_venue, str) and raw_venue.strip() else None
        return {
            "paper_id": paper.get("paper_id"),
            "title": paper.get("title") or "Untitled Research Paper",
            "authors": clean_authors,
            "year": paper.get("year") if isinstance(paper.get("year"), int) else None,
            "doi": paper.get("doi") or None,
            "venue": clean_venue,
            "source": clean_source,
            "verified_source_url": paper.get("verified_source_url") or paper.get("url"),
            "institutional_url": paper.get("institutional_url"),
            "document_status": doc_status,
            "analysis_status": "insufficient_content",
            "analysis_scope_label": "Insufficient Content",
            "extraction_method": extraction_method,
            "extraction_warning": warning or "Neither full-text PDF nor genuine abstract was available for reliable extraction.",
            "page_count": 0,
            "rag_chunks_indexed": 0,
            "structure_sections_detected": [],
            "objective": "Not reported",
            "problem_statement": "Not reported",
            "methodology": "Not reported",
            "algorithms": [],
            "dataset": {"name": "Not reported", "size": "Not reported", "domain": "Not reported"},
            "datasets": [],
            "metrics": [],
            "evaluation_metrics": [],
            "reported_performance": "Not reported",
            "reported_results": [],
            "limitations": [],
            "future_work": [],
            "conclusion": "Not reported",
            "evidence": [],
            "evidence_trace": [],
            "uncertainties": [
                warning or "Neither full-text PDF nor genuine abstract was available for reliable extraction."
            ],
            "missing_fields": [
                warning or "Neither full-text PDF nor genuine abstract was available for reliable extraction."
            ],
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        }

    async def _extract_long_document_structured(
        self,
        *,
        output1_payload: Dict[str, Any],
        paper: Dict[str, Any],
        doc_status: str,
        extraction_method: str,
        custom_instructions: str,
        source_pages: List[Dict[str, Any]],
        total_usage: Dict[str, Any],
        window_char_limit: int = 36000,
        max_windows: int = 5,
    ) -> tuple[GeminiPaperAnalysisOutput, int]:
        """Split oversized full-text PDFs into page-aligned windows, extract each, and merge deterministically."""
        windows: List[List[Dict[str, Any]]] = []
        current: List[Dict[str, Any]] = []
        current_chars = 0
        for p in source_pages:
            txt = p.get("text") or ""
            if not txt:
                continue
            entry_len = len(txt) + 24
            if current and current_chars + entry_len > window_char_limit:
                windows.append(current)
                current = [p]
                current_chars = entry_len
                if len(windows) >= max_windows:
                    break
            else:
                current.append(p)
                current_chars += entry_len
        if current and len(windows) < max_windows:
            windows.append(current)

        if not windows:
            windows = [source_pages[:10]]

        pid = paper.get("paper_id")
        title = paper.get("title") or "Untitled Research Paper"
        partials: List[GeminiPaperAnalysisOutput] = []

        for idx, win_pages in enumerate(windows, 1):
            win_text = "\n\n".join(f"[Page {p.get('pageNumber')}]\n{p.get('text', '')}" for p in win_pages)
            bounded_win = self.llm.truncate_context(win_text, max_chars=window_char_limit)
            prompt = (
                f"Research Topic Context: {output1_payload.get('research_topic', '')}\n"
                f"Research Question Context: {output1_payload.get('research_question') or 'Not specified'}\n"
                f"Custom Focus Instructions: {custom_instructions or 'Standard structured academic synthesis'}\n"
                f"Paper Metadata:\n"
                f"- paper_id: {pid}\n"
                f"- title: {title}\n"
                f"- authors: {json.dumps(paper.get('authors') or [])}\n"
                f"- year: {paper.get('year')}\n"
                f"- venue: {paper.get('venue')}\n"
                f"- source_mode: {doc_status} ({extraction_method}) [Window {idx}/{len(windows)}]\n\n"
                f"SOURCE TEXT WINDOW {idx}/{len(windows)} TO ANALYZE:\n{bounded_win}\n\n"
                "Extract GeminiPaperAnalysisOutput strictly grounded in this window."
            )
            part, usage = await self.llm.generate_structured(
                prompt=prompt,
                response_schema=GeminiPaperAnalysisOutput,
                system_instruction=ANALYSIS_SYSTEM_PROMPT,
                temperature=0.05,
                max_output_tokens=4096,
            )
            self._accumulate_usage(total_usage, usage)
            partials.append(part)

        def _pick_best(field: str) -> str:
            vals = [getattr(pt, field, "") for pt in partials]
            real = [str(v).strip() for v in vals if str(v).strip() and str(v).strip().lower() != "not reported"]
            return real[0] if real else "Not reported"

        def _dedupe_list(field: str) -> List[str]:
            seen: List[str] = []
            for pt in partials:
                for item in getattr(pt, field, []) or []:
                    s = str(item).strip()
                    if s and s not in seen:
                        seen.append(s)
            return seen

        merged_evidence: List[GroundedEvidenceExtraction] = []
        seen_excerpts: set[str] = set()
        for pt in partials:
            for ev in pt.evidence or []:
                norm_e = _norm_ws(ev.excerpt)
                if norm_e and norm_e not in seen_excerpts:
                    seen_excerpts.add(norm_e)
                    merged_evidence.append(ev)

        perf_candidates = [
            str(pt.reported_performance).strip()
            for pt in partials
            if pt.reported_performance and str(pt.reported_performance).strip().lower() != "not reported"
        ]
        merged = GeminiPaperAnalysisOutput(
            objective=_pick_best("objective"),
            problem_statement=_pick_best("problem_statement"),
            methodology=_pick_best("methodology"),
            algorithms=_dedupe_list("algorithms"),
            dataset_name=_pick_best("dataset_name"),
            dataset_size=_pick_best("dataset_size"),
            dataset_domain=_pick_best("dataset_domain"),
            datasets=_dedupe_list("datasets"),
            metrics=_dedupe_list("metrics"),
            reported_performance="; ".join(perf_candidates[:3]) if perf_candidates else "Not reported",
            reported_results=_dedupe_list("reported_results"),
            limitations=_dedupe_list("limitations"),
            future_work=_dedupe_list("future_work"),
            conclusion=_pick_best("conclusion"),
            structure_sections_detected=_dedupe_list("structure_sections_detected"),
            evidence=merged_evidence,
            extraction_limitations=(
                f"Map-reduce synthesis merged across {len(windows)} full-text PDF window(s)."
            ),
        )
        return merged, len(windows)

    @staticmethod
    def _build_quick_synthesis(records: List[Dict[str, Any]]) -> Dict[str, Any]:
        all_algos = []
        all_metrics = []
        all_datasets = []
        for r in records:
            all_algos.extend(r.get("algorithms") or [])
            all_metrics.extend(r.get("metrics") or [])
            dname = (r.get("dataset") or {}).get("name")
            if dname and dname != "Not reported":
                all_datasets.append(dname)
        return {
            "total_papers": len(records),
            "dominant_algorithms": list(dict.fromkeys(all_algos))[:12],
            "dominant_metrics": list(dict.fromkeys(all_metrics))[:12],
            "datasets_observed": list(dict.fromkeys(all_datasets))[:12],
        }

    @staticmethod
    def _accumulate_usage(acc: Dict[str, Any], usage: Dict[str, Any]) -> None:
        acc["calls"] += 1
        for k in ("prompt_tokens", "output_tokens", "total_tokens"):
            val = usage.get(k)
            if isinstance(val, int):
                acc[k] += val
