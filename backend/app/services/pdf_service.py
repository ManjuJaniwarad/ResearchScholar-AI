"""PDF binary validation, page-by-page extraction, scanned PDF detection, and SSRF-safe OA PDF download."""

from __future__ import annotations

import ipaddress
import re
import shutil
import socket
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from backend.app.core.config import get_settings

SECTION_PATTERNS = [
    ("Abstract", re.compile(r"^(?:\d+\.?\s*)?(?:abstract|executive\s+summary)\b[:.\s-]*$", re.IGNORECASE)),
    ("Introduction", re.compile(r"^(?:\d+\.?\s*|I\.?\s*)?introduction\b[:.\s-]*$", re.IGNORECASE)),
    ("Related Work", re.compile(r"^(?:\d+\.?\s*|II\.?\s*)?(?:related\s+work|literature\s+review|prior\s+work|background)\b", re.IGNORECASE)),
    ("Methodology", re.compile(r"^(?:\d+\.?\s*|III\.?\s*|[IVX]+\.?\s*)?(?:method(?:ology)?|methods|proposed\s+(?:model|method|architecture|approach|framework)|experimental\s+setup|materials\s+and\s+methods|system\s+design)\b", re.IGNORECASE)),
    ("Results", re.compile(r"^(?:\d+\.?\s*|IV\.?\s*|[IVX]+\.?\s*)?(?:results?(?:\s+and\s+discussion)?|experiments?|evaluation|empirical\s+evaluation|comparative\s+analysis|findings)\b", re.IGNORECASE)),
    ("Discussion", re.compile(r"^(?:\d+\.?\s*|V\.?\s*|[IVX]+\.?\s*)?(?:discussion|ablation\s+study|sensitivity\s+analysis)\b", re.IGNORECASE)),
    ("Limitations", re.compile(r"^(?:\d+\.?\s*|[IVX]+\.?\s*)?(?:limitations?(?:\s*(?:and|&|/)\s*future\s+(?:work|directions))?|threats\s+to\s+validity|constraints|(?:challenges|discussion|conclusion)\s+(?:and|&)\s+limitations?)\b", re.IGNORECASE)),
    ("Conclusion", re.compile(r"^(?:\d+\.?\s*|VI\.?\s*|[IVX]+\.?\s*)?(?:conclusions?(?:\s+and\s+future\s+work)?|concluding\s+remarks|future\s+(?:work|directions|research)|open\s+challenges)\b", re.IGNORECASE)),
    ("References", re.compile(r"^(?:\d+\.?\s*)?(?:references|bibliography)\b", re.IGNORECASE)),
]

MONTH_RANGE_JOURNAL_RE = re.compile(
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"(?:\s*[-–/]\s*(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))?"
    r"[-\s,]+\d{4}[,;\s]+\d+\s*\(\d+\)\s*:\s*\d+\s*[-–]\s*\d+(?:\s+\d{1,4})?",
    re.IGNORECASE,
)

JOURNAL_VOLUME_PREFIX_RE = re.compile(
    r"^(?:(?:[A-Z][A-Za-z.&'\-\s]{2,45}[,;\s]+)?(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"(?:\s*[-–/]\s*(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))?"
    r"[-\s,]+\d{4}[,;\s]+\d+\s*\(\d+\)\s*:\s*\d+\s*[-–]\s*\d+(?:\s+\d{1,4})?|(?:Vol(?:ume)?\.?\s*\d+[,;\s]+(?:No\.?|Issue)\s*\d+[,;\s]+(?:pp\.?|pages?)\s*\d+\s*[-–]\s*\d+(?:\s+\d{1,4})?)|(?:Page\s+\d+\s+(?:of|/)\s+\d+)))\s+",
    re.IGNORECASE,
)

BOILERPLATE_LINE_RE = re.compile(
    r"^(?:authorized\s+licensed\s+use|downloaded\s+on|copyright\s*©|copyright\s*\(c\)|©\s*\d{4}|issn\s*\d|eissn\s*\d|isbn\s*\d|doi:\s*10\.|https?://doi\.org/|arxiv:\d{4}\.\d+|all\s+rights\s+reserved|no\s+use,\s*distribution\s*(?:or|,)?\s*reproduction\s+is\s+permitted|this\s+is\s+an\s+open[- ]access\s+article\s+distributed\s+under|published\s+by\s+(?:elsevier|springer|ieee|mdpi|wiley|acm|frontiers|iop|nature)|author\s+to\s+whom\s+(?:any\s+)?correspondence\s+should\s+be\s+addressed|(?:the|this)\s+template\s+is\s+(?:designed|intended|prepared|formatted)\s+for|not\s+limited\s+to,?\s+(?:six|four|three|five|\d+)\s+authors|insert\s+your\s+title|camera[- ]ready\s+submission|do\s+not\s+change\s+the\s+font|received\s*[:\-]|revised\s*[:\-]|accepted\s*[:\-]|published(?:\s+online)?\s*[:\-]|available\s+online\s*[:\-]|corresponding\s+author\s*[:\-]|e-?mail\s*[:\-]|page\s+\d+\s*(?:of|/)\s*\d+|-?\s*\d{1,4}\s*-?$)",
    re.IGNORECASE,
)

INLINE_BOILERPLATE_RE = re.compile(
    r"\b(?:no use,\s*distribution\s*(?:or|,)?\s*reproduction\s+is\s+permitted|does not comply with these terms|creative commons attribution|permitted under the terms of|all rights reserved|this is an open[- ]access article distributed under|published by\s+(?:frontiers|elsevier|springer|ieee|wiley|mdpi|iop|nature)|author\s+to\s+whom\s+(?:any\s+)?correspondence\s+should\s+be\s+addressed|cite\s+this\s+article|how\s+to\s+cite|(?:the|this)\s+template\s+is\s+(?:designed|intended|prepared|formatted)\s+for|not\s+limited\s+to,?\s+(?:six|four|three|five|\d+)\s+authors|insert\s+your\s+title|camera[- ]ready\s+submission|do\s+not\s+change\s+the\s+font)\b",
    re.IGNORECASE,
)

_HYPHEN_PREFIX_RE = re.compile(
    r"\b(un|non|pre|post|multi|cross|sub|anti|semi|auto|over|under|inter|intra|co|re|in|dis|im)-\s+([a-z]{3,})\b",
    re.IGNORECASE,
)
_WRAPPED_HYPHEN_RE = re.compile(r"([a-z]{2,})-\s*\n+\s*([a-z]{2,})")
_INLINE_HEADING_SPLIT_RE = re.compile(
    r"^((?:\d+(?:\.\d+)?\.?\s*|[IVX]+\.?\s*)?(?:Limitations\s+and\s+Future\s+(?:Work|Directions)|Challenges\s+and\s+Limitations|Discussion\s+and\s+Limitations|Conclusion\s+and\s+Future\s+Work))\s+(?=[A-Z])"
)
_PREF_PUB_TYPE_RE = re.compile(
    r"^(?:PERSPECTIVE|REVIEW|ORIGINAL\s+RESEARCH|RESEARCH\s+ARTICLE|ARTICLE|LETTER|EDITORIAL)\s+(?:published\s*:|[A-Z])"
)
_AFFILIATION_LINE_RE = re.compile(
    r"^(?:department\s+of|faculty\s+of|school\s+of|institute\s+of|laboratory\s+of)\b",
    re.IGNORECASE,
)
_AFFILIATION_INST_RE = re.compile(
    r"\b(?:university|politecnico|polytechnic|college|hospital|institute|italy|china|usa|uk|germany|india|japan|korea)\b",
    re.IGNORECASE,
)


def strip_inline_journal_metadata(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    for _ in range(3):
        nxt = JOURNAL_VOLUME_PREFIX_RE.sub("", cleaned)
        nxt = re.sub(r"^(?:©|Copyright\s*\(?c\)?)\s*\d{4}[^.]{0,100}(?:\.\s+|$)", "", nxt, flags=re.IGNORECASE)
        nxt = re.sub(
            r"^(?:arXiv:\d{4}\.\d+(?:v\d+)?(?:\s*\[[^\]]+\])?(?:\s+\d{1,2}\s+[A-Za-z]+\s+\d{4})?\s+)",
            "",
            nxt,
            flags=re.IGNORECASE,
        )
        nxt = re.sub(r"^(?:ISSN|eISSN)\s*[:\s]*\d{4}[-\dXx]+(?:\s+|$)", "", nxt, flags=re.IGNORECASE)
        nxt = re.sub(
            r"^\d{1,4},\s+\d{4,6}\s+[A-Z][A-Za-z-]+,\s+[A-Z][a-z]{2,20}(?:\s+[A-Z][a-z]{2,20}){0,2}\s+(?=[A-Z][a-z]+\s+[a-z])",
            "",
            nxt,
        )
        nxt = re.sub(
            r"^[^.]{0,220}\b(?:Department|University|Institute|Faculty|College|School)\s+of\b[^.]{0,220}\bKeywords:\s+(?:[A-Za-z0-9()\-]+\s+){1,24}(?=[A-Z][a-z-]+\s+(?:is|are|was|were|have|has|address|remain|provide|offer|present|solar|photovoltaic|deep|machine)\b)",
            "",
            nxt,
        )
        nxt = re.sub(r"^\d{1,4}\s+(?=[a-z])", "", nxt).strip()
        if nxt == cleaned:
            break
        cleaned = nxt

    cleaned = re.sub(r"\s+\|\s*(?:Page\s+)?\d{1,4}$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*[∗*†‡]\s*(?:Both|All|Equal|The)\s+authors?[^.\n]{0,160}\.?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*(?:Corresponding\s+author|E-?mail)\s*[:\-]\s*\S+@\S+\.?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+Figure\s+\d+\s*:[^.\n]{5,180}\.", " ", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def is_publisher_or_template_or_masthead_sentence(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    if BOILERPLATE_LINE_RE.match(s) or INLINE_BOILERPLATE_RE.search(s):
        return True
    if _PREF_PUB_TYPE_RE.match(s):
        return True
    if re.search(r"\b[A-Z][a-z]{1,20}(?:-[A-Z][a-z]{1,20})?\s+[A-Z]\.$", s) or re.search(r"\s[A-Z]\.\s*[A-Z]\.$", s):
        return True
    if _AFFILIATION_LINE_RE.match(s) and _AFFILIATION_INST_RE.search(s):
        return True
    if re.search(r"\b(?:department\s+of|faculty\s+of|school\s+of|keywords:)\b", s, re.IGNORECASE) and re.search(
        r"\b(?:author\s+to\s+whom|correspondence|@\S+|\d{5}\s+[A-Z][a-z]+|university\s+of)\b",
        s,
        re.IGNORECASE,
    ):
        return True
    if re.match(
        r"^(?:[A-Z]\s+and\s+[A-Z][A-Za-z'-]+(?:\s+[A-Z]\.?)?|[A-Z][A-Za-z'-]+\s+[A-Z]\.?(?:,\s*[A-Z][A-Za-z'-]+\s+[A-Z]\.?)*)\s*\((?:19|20)\d{2}\)\s+[A-Z]",
        s,
    ):
        return True
    return False


def is_artifact_line(line: str) -> bool:
    trimmed = (line or "").strip()
    if not trimmed:
        return True
    if is_publisher_or_template_or_masthead_sentence(trimmed):
        return True
    if re.match(r"^(?:e?issn\b|isbn\b|doi\s*:|https?://doi\.org/|arxiv:\d{4}\.\d+)", trimmed, re.IGNORECASE) and len(trimmed) < 140:
        return True
    if re.match(r"^(?:received|revised|accepted|published(?:\s+online)?|available\s+online)\s*[:\-]", trimmed, re.IGNORECASE) and len(trimmed) < 160:
        return True
    if re.match(r"^(?:corresponding author|e-?mail)\s*[:\-]", trimmed, re.IGNORECASE) and len(trimmed) < 140:
        return True
    if re.match(r"^[∗*†‡]\s*(?:both|all|equal|corresponding)\s+authors?\b", trimmed, re.IGNORECASE):
        return True
    if re.match(r"^(?:fig(?:ure)?|table)\s+\d+(?:\.\d+)?[:.\s]", trimmed, re.IGNORECASE):
        return True
    if re.search(r"\b(?:[A-Z]\s+){3,}[A-Z]\b", trimmed):
        return True
    if len(re.findall(r"[≤≥∑∏∈∀∃≈≠]", trimmed)) >= 2:
        return True
    if MONTH_RANGE_JOURNAL_RE.search(trimmed) and len(strip_inline_journal_metadata(trimmed)) < 15:
        return True
    if re.match(r"^(?:Vol(?:ume)?\.?\s*\d+|Issue\s+\d+|pp\.?\s*\d+\s*[-–]\s*\d+)", trimmed, re.IGNORECASE) and len(trimmed) < 100:
        return True
    return False


def validate_pdf_bytes(data: bytes, filename: str = "paper.pdf", max_size: Optional[int] = None) -> Tuple[bool, Optional[str]]:
    limit = max_size or get_settings().MAX_UPLOAD_SIZE
    if not data or len(data) < 5:
        return False, "Empty or corrupted file buffer."
    if len(data) > limit:
        mb = round(limit / (1024 * 1024), 1)
        return False, f"File size exceeds the {mb} MB upload limit."
    if not data[:5].startswith(b"%PDF-"):
        return False, f"Invalid PDF file ({filename}): missing %PDF- magic header."
    return True, None


def clean_page_text(raw_text: str) -> str:
    normalized = (raw_text or "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    normalized = _WRAPPED_HYPHEN_RE.sub(r"\1\2", normalized)
    lines: List[str] = []
    for raw_line in normalized.splitlines():
        line = " ".join(raw_line.split()).strip()
        line = _HYPHEN_PREFIX_RE.sub(r"\1\2", line).strip()
        if not line:
            continue
        line = _INLINE_HEADING_SPLIT_RE.sub(r"\1\n", line)
        for sub_line in line.split("\n"):
            piece = sub_line.strip()
            if not piece or is_artifact_line(piece):
                continue
            before_meta = piece
            piece = strip_inline_journal_metadata(piece)
            if not piece or is_artifact_line(piece):
                continue
            prev_line = lines[-1] if lines else ""
            if piece != before_meta and re.match(r"^[a-z]", piece) and (not prev_line or re.search(r'[.!?]["\')\]]*$', prev_line)):
                continue
            lines.append(piece)
    return "\n".join(lines)


def _strip_repeated_running_headers_footers(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if len(pages) < 2:
        return pages

    def _sig(line: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"\b\d+\b", "#", (line or "").strip().lower()))

    sig_hits: Dict[str, int] = {}
    for p in pages:
        non_empty = [ln.strip() for ln in (p.get("text") or "").splitlines() if ln.strip()]
        edge = non_empty[:3] + non_empty[max(0, len(non_empty) - 3) :]
        seen_on_page = set()
        for ln in edge:
            if len(ln) > 140:
                continue
            if any(pat.match(ln) for _lbl, pat in SECTION_PATTERNS):
                continue
            s = _sig(ln)
            if len(s) >= 4 and s not in seen_on_page:
                seen_on_page.add(s)
                sig_hits[s] = sig_hits.get(s, 0) + 1

    repeated = {s for s, cnt in sig_hits.items() if cnt >= 2}
    if not repeated:
        return pages

    cleaned_pages: List[Dict[str, Any]] = []
    for p in pages:
        lines = (p.get("text") or "").splitlines()
        non_empty_indices = [idx for idx, ln in enumerate(lines) if ln.strip()]
        edge_set = set(non_empty_indices[:3] + non_empty_indices[max(0, len(non_empty_indices) - 3) :])
        kept = []
        for idx, ln in enumerate(lines):
            stripped = ln.strip()
            if not stripped:
                continue
            s = _sig(stripped)
            if (idx in edge_set and s in repeated) or (s in repeated and len(stripped) <= 120):
                continue
            kept.append(stripped)
        cleaned_pages.append({"pageNumber": p.get("pageNumber"), "text": "\n".join(kept).strip()})
    return cleaned_pages


def detect_sections_in_pages(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sections: List[Dict[str, Any]] = []
    seen = set()
    for p in pages:
        page_num = p.get("pageNumber", 1)
        for line in (p.get("text") or "").splitlines():
            stripped = line.strip()
            if not stripped or len(stripped) > 90:
                continue
            for label, pat in SECTION_PATTERNS:
                if pat.match(stripped) and (label, page_num) not in seen:
                    seen.add((label, page_num))
                    sections.append({"section": label, "heading": stripped, "page": page_num})
                    break
    return sections


def _run_optional_tesseract_ocr(data: bytes) -> Tuple[List[Dict[str, Any]], bool, Optional[str]]:
    """Run local Tesseract OCR on rendered PDF pages if binary and bindings are available."""
    if not shutil.which("tesseract"):
        return [], False, "Local tesseract CLI is not installed."
    try:
        import fitz  # type: ignore
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except Exception:
        return [], False, "Python OCR dependencies (pytesseract / Pillow / PyMuPDF) are unavailable."

    ocr_pages: List[Dict[str, Any]] = []
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            for idx, page in enumerate(doc):
                pix = page.get_pixmap(dpi=180)
                img = Image.open(BytesIO(pix.tobytes("png")))
                raw_ocr = pytesseract.image_to_string(img) or ""
                cleaned = clean_page_text(raw_ocr)
                ocr_pages.append({"pageNumber": idx + 1, "text": cleaned})
        return ocr_pages, True, None
    except Exception as exc:
        return [], False, f"Local OCR failed ({exc})."


def extract_pdf_from_bytes(data: bytes, filename: str = "paper.pdf") -> Dict[str, Any]:
    ok, err = validate_pdf_bytes(data, filename)
    if not ok:
        return {
            "success": False,
            "extractionStatus": "extraction_failed",
            "isScanned": False,
            "ocrApplied": False,
            "error": err,
            "pageCount": 0,
            "pages": [],
            "fullText": "",
            "sections": [],
        }

    pages: List[Dict[str, Any]] = []
    page_count = 0

    # Primary parser: PyMuPDF (fitz) for accurate layout & page preservation
    try:
        import fitz  # type: ignore

        with fitz.open(stream=data, filetype="pdf") as doc:
            page_count = len(doc)
            for idx, page in enumerate(doc):
                raw_text = page.get_text("text") or ""
                cleaned = clean_page_text(raw_text)
                pages.append({"pageNumber": idx + 1, "text": cleaned})
    except Exception as fitz_exc:
        # Fallback parser: pypdf
        try:
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(data))
            page_count = len(reader.pages)
            for idx, page in enumerate(reader.pages):
                raw_text = page.extract_text() or ""
                cleaned = clean_page_text(raw_text)
                pages.append({"pageNumber": idx + 1, "text": cleaned})
        except Exception as pypdf_exc:
            return {
                "success": False,
                "extractionStatus": "extraction_failed",
                "isScanned": False,
                "ocrApplied": False,
                "error": f"PDF extraction failed for {filename}: {fitz_exc}; fallback error: {pypdf_exc}",
                "pageCount": 0,
                "pages": [],
                "fullText": "",
                "sections": [],
            }

    pages = _strip_repeated_running_headers_footers(pages)
    non_empty_pages = [p for p in pages if p["text"].strip()]
    full_text = "\n\n".join(p["text"] for p in non_empty_pages).strip()
    alnum_count = len(re.sub(r"[^a-zA-Z0-9]", "", full_text))
    avg_chars_per_page = alnum_count / max(1, page_count)

    ocr_applied = False
    ocr_note: Optional[str] = None
    if alnum_count < 80 or (page_count >= 2 and avg_chars_per_page < 25):
        ocr_raw_pages, ocr_ran, ocr_reason = _run_optional_tesseract_ocr(data)
        if ocr_ran and ocr_raw_pages:
            ocr_clean_pages = _strip_repeated_running_headers_footers(ocr_raw_pages)
            ocr_non_empty = [p for p in ocr_clean_pages if p["text"].strip()]
            ocr_full_text = "\n\n".join(p["text"] for p in ocr_non_empty).strip()
            ocr_alnum = len(re.sub(r"[^a-zA-Z0-9]", "", ocr_full_text))
            ocr_avg = ocr_alnum / max(1, page_count)
            if ocr_alnum >= 80 and (page_count < 2 or ocr_avg >= 25):
                non_empty_pages = ocr_non_empty
                full_text = ocr_full_text
                alnum_count = ocr_alnum
                ocr_applied = True
                ocr_note = (
                    f"Scanned PDF detected; local Tesseract OCR extracted {ocr_alnum} characters "
                    f"across {len(ocr_non_empty)} page(s)."
                )
        if not ocr_applied:
            ocr_hint = f" ({ocr_reason})" if ocr_reason else ""
            return {
                "success": True,
                "extractionStatus": "scanned_pdf",
                "isScanned": True,
                "ocrApplied": False,
                "warning": (
                    f"Scanned or image-only PDF detected ({page_count} page(s), {alnum_count} readable characters). "
                    f"No embedded text layer is available; OCR is required for full-text analysis.{ocr_hint}"
                ),
                "pageCount": page_count,
                "pages": [],
                "fullText": "",
                "sections": [],
            }

    sections = detect_sections_in_pages(non_empty_pages)
    return {
        "success": True,
        "extractionStatus": "full_text",
        "isScanned": False,
        "ocrApplied": ocr_applied,
        "warning": ocr_note,
        "pageCount": page_count or len(non_empty_pages),
        "pages": non_empty_pages,
        "fullText": full_text,
        "sections": sections,
    }


def _is_public_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
            return False
        # Resolve DNS to ensure no private/link-local/loopback SSRF
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for _fam, _type, _proto, _canon, sockaddr in infos:
            ip_str = sockaddr[0]
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
                return False
        return True
    except Exception:
        return False


async def fetch_open_access_pdf(paper: Dict[str, Any]) -> Dict[str, Any]:
    candidate_url = paper.get("pdf_url") or None
    fallback_url = paper.get("verified_source_url") or paper.get("source_url") or paper.get("url") or ""

    if not candidate_url and fallback_url and re.search(r"arxiv\.org/abs/", fallback_url, re.IGNORECASE):
        candidate_url = re.sub(r"/abs/", "/pdf/", fallback_url, flags=re.IGNORECASE) + ".pdf"
    elif candidate_url and re.search(r"arxiv\.org/abs/", candidate_url, re.IGNORECASE):
        candidate_url = re.sub(r"/abs/", "/pdf/", candidate_url, flags=re.IGNORECASE) + ".pdf"

    if not candidate_url or not _is_public_http_url(candidate_url):
        return {"retrieved": False, "reason": "No valid public open-access PDF URL available."}

    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(
                candidate_url,
                headers={
                    "User-Agent": "ResearchScholarAI/4.0 (Academic Research Assistant; mailto:scholar@researchscholar.ai)",
                    "Accept": "application/pdf,*/*;q=0.8",
                },
            )
            if resp.status_code != 200:
                return {"retrieved": False, "reason": f"Open-access PDF endpoint returned HTTP {resp.status_code}."}

            if len(resp.content) > 25 * 1024 * 1024:
                return {"retrieved": False, "reason": "Open-access PDF exceeds 25 MB automatic download limit."}

            if not resp.content[:5].startswith(b"%PDF-"):
                return {
                    "retrieved": False,
                    "reason": "Remote URL returned HTML/landing page rather than a raw PDF binary.",
                }

            parsed = extract_pdf_from_bytes(resp.content, f"{paper.get('paper_id', 'paper')}.pdf")
            if not parsed.get("success"):
                return {
                    "retrieved": False,
                    "extractionStatus": parsed.get("extractionStatus"),
                    "reason": parsed.get("error"),
                }
            if parsed.get("isScanned"):
                return {
                    "retrieved": False,
                    "extractionStatus": "scanned_pdf",
                    "reason": parsed.get("warning"),
                }

            return {
                "retrieved": True,
                "extractionStatus": "full_text",
                "pageCount": parsed["pageCount"],
                "pages": parsed["pages"],
                "fullText": parsed["fullText"],
                "sections": parsed["sections"],
                "sourceUrl": candidate_url,
            }
    except Exception as exc:
        return {"retrieved": False, "reason": f"Automatic open-access PDF retrieval unavailable ({exc})."}
