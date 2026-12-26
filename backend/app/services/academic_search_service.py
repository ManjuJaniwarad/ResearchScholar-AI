"""Live federated scholarly search, deduplication, filtering, and Output 1 v1.0.0 builder."""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
from pymongo import ASCENDING
from pymongo.database import Database

from backend.app.core.config import get_settings
from backend.app.core.logging import logger
from backend.app.llm.exceptions import LLMExecutionError

USER_AGENT = "ResearchScholarAI/5.0 (academic research assistant; mailto:scholar@researchscholar.ai)"
_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


async def _http_get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    provider_name: str = "Scholarly API",
    max_attempts: int = 3,
) -> httpx.Response:
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code in _RETRYABLE_STATUS_CODES:
                retry_after_raw = resp.headers.get("Retry-After")
                delay = 0.6 * (2 ** attempt)
                if retry_after_raw:
                    try:
                        delay = min(4.0, max(0.2, float(retry_after_raw)))
                    except ValueError:
                        pass
                if attempt < max_attempts - 1:
                    logger.warning(
                        "%s returned HTTP %s (attempt %d/%d); retrying in %.2fs",
                        provider_name,
                        resp.status_code,
                        attempt + 1,
                        max_attempts,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                if resp.status_code == 429:
                    raise RuntimeError(f"RATE_LIMITED: {provider_name} API rate limit reached (HTTP 429)")
                resp.raise_for_status()
            return resp
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt < max_attempts - 1:
                delay = 0.6 * (2 ** attempt)
                logger.warning(
                    "%s request timed out (attempt %d/%d); retrying in %.2fs",
                    provider_name,
                    attempt + 1,
                    max_attempts,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError(f"{provider_name} request failed after {max_attempts} attempts")


def build_ieee_institutional_link(
    target_url: Optional[str],
    doi: Optional[str] = None,
    institutional_url: Optional[str] = None,
) -> Optional[str]:
    """Build an institutional access link without scraping or bypassing IEEE paywalls."""
    resolved_inst = (institutional_url or get_settings().IEEE_INSTITUTIONAL_URL or "").strip()
    clean_doi = normalize_doi(doi)
    canonical = (target_url or "").strip() or (f"https://doi.org/{clean_doi}" if clean_doi else "")
    if not resolved_inst:
        return None

    if "{url}" in resolved_inst or "{doi}" in resolved_inst:
        out = resolved_inst
        if "{doi}" in out:
            if not clean_doi:
                return None
            out = out.replace("{doi}", quote(clean_doi, safe="/.:-"))
        if "{url}" in out:
            if not canonical:
                return None
            out = out.replace("{url}", canonical)
        return out

    if not canonical:
        return None
    sep = "" if resolved_inst.endswith(("=", "/", "?")) else "?url="
    return f"{resolved_inst}{sep}{canonical}"

PLACEHOLDER_ABSTRACT_RE = re.compile(
    r"^(?:no\s+abstract\s+available|abstract\s+not\s+available|not\s+reported|n/?a|none|unavailable)\.?$",
    re.IGNORECASE,
)


def is_genuine_abstract(text: Optional[str]) -> bool:
    if not text or not isinstance(text, str):
        return False
    cleaned = " ".join(text.strip().split())
    if len(cleaned) < 25:
        return False
    if PLACEHOLDER_ABSTRACT_RE.match(cleaned):
        return False
    return True


def reconstruct_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> Optional[str]:
    if not inverted_index or not isinstance(inverted_index, dict):
        return None
    words_with_pos: List[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                words_with_pos.append((pos, word))
    if not words_with_pos:
        return None
    words_with_pos.sort(key=lambda x: x[0])
    reconstructed = " ".join(w for _, w in words_with_pos).strip()
    return reconstructed if is_genuine_abstract(reconstructed) else None


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    if not doi or not isinstance(doi, str):
        return None
    cleaned = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi.strip(), flags=re.IGNORECASE)
    cleaned = cleaned.rstrip(".").strip().lower()
    return cleaned or None


async def _fetch_crossref_abstract_by_doi(
    client: httpx.AsyncClient,
    doi: str,
) -> Optional[str]:
    """Retrieve an abstract only when Crossref confirms the exact DOI."""
    url = f"https://api.crossref.org/works/{quote(doi, safe='')}"
    response = await _http_get_with_retry(
        client,
        url,
        headers={"User-Agent": USER_AGENT},
        provider_name="Crossref DOI enrichment",
    )
    response.raise_for_status()

    message = (response.json() or {}).get("message") or {}
    returned_doi = normalize_doi(message.get("DOI"))
    if returned_doi != doi:
        logger.warning("Crossref DOI mismatch; refusing abstract enrichment for %s", doi)
        return None

    raw_abstract = message.get("abstract") or ""
    cleaned = html.unescape(re.sub(r"<[^>]+>", " ", raw_abstract))
    cleaned = " ".join(cleaned.split())
    return cleaned if is_genuine_abstract(cleaned) else None

async def _fetch_openalex_abstract_by_doi(
    client: httpx.AsyncClient,
    doi: str,
) -> Optional[str]:
    """Retrieve an abstract only when OpenAlex confirms the exact DOI."""
    url = "https://api.openalex.org/works/https://doi.org/" + quote(doi, safe="/.:-")

    response = await _http_get_with_retry(
        client,
        url,
        headers={"User-Agent": USER_AGENT},
        provider_name="OpenAlex DOI enrichment",
    )
    response.raise_for_status()

    work = response.json() or {}
    returned_doi = normalize_doi(work.get("doi"))

    if returned_doi != doi:
        logger.warning(
            "OpenAlex DOI mismatch; refusing abstract enrichment for %s",
            doi,
        )
        return None

    return reconstruct_openalex_abstract(
        work.get("abstract_inverted_index")
    )
    

async def enrich_missing_abstracts(
    papers: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Enrich missing abstracts using DOI-verified Crossref and OpenAlex metadata."""
    doi_map: Dict[str, List[Dict[str, Any]]] = {}

    for paper in papers:
        if is_genuine_abstract(paper.get("abstract")):
            continue

        doi = normalize_doi(paper.get("doi"))
        if doi:
            doi_map.setdefault(doi, []).append(paper)

    if not doi_map:
        return papers

    semaphore = asyncio.Semaphore(4)

    async with httpx.AsyncClient(timeout=8.0) as client:

        async def fetch_one(doi: str):
            async with semaphore:
                try:
                    abstract = await _fetch_crossref_abstract_by_doi(
                        client, doi
                    )
                    if abstract:
                        return doi, abstract, "Crossref DOI lookup"

                except Exception as exc:
                    logger.warning(
                        "Crossref abstract enrichment failed for DOI %s: %s",
                        doi,
                        exc,
                    )

                try:
                    abstract = await _fetch_openalex_abstract_by_doi(
                        client, doi
                    )
                    if abstract:
                        return doi, abstract, "OpenAlex DOI lookup"

                except Exception as exc:
                    logger.warning(
                        "OpenAlex abstract enrichment failed for DOI %s: %s",
                        doi,
                        exc,
                    )

                return doi, None, None

        results = await asyncio.gather(
            *(fetch_one(doi) for doi in doi_map)
        )

    for doi, abstract, enrichment_source in results:
        if not abstract:
            continue

        for paper in doi_map[doi]:
            paper["abstract"] = abstract
            paper["abstract_enrichment_source"] = enrichment_source
            paper["abstract_enrichment_verified"] = True
            paper.update(classify_content_availability(paper))

    return papers



def normalize_title(title: Optional[str]) -> str:
    if not title:
        return ""
    return re.sub(r"[^a-z0-9\s]", "", title.lower()).strip()


def _levenshtein_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    prev = list(range(len(a) + 1))
    for i, cb in enumerate(b, 1):
        curr = [i]
        for j, ca in enumerate(a, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    max_len = max(len(a), len(b))
    return 1.0 - (prev[-1] / max_len) if max_len else 1.0


def classify_content_availability(paper: Dict[str, Any]) -> Dict[str, Any]:
    has_abstract = is_genuine_abstract(paper.get("abstract"))
    has_pdf = bool(paper.get("pdf_url")) or paper.get("full_text_status") == "available" or bool(paper.get("has_uploaded_pdf"))
    if has_pdf and has_abstract:
        status = "full_text_available"
    elif has_pdf:
        status = "pdf_available"
    elif has_abstract:
        status = "abstract_only"
    else:
        status = "metadata_only"

    warnings: List[str] = []
    if not has_abstract and not has_pdf:
        warnings.append("Abstract unavailable from local metadata")
    if not paper.get("doi"):
        warnings.append("DOI identifier missing")
    if not has_pdf:
        warnings.append("No local full-text PDF indexed yet (PDF upload supported in Module 2)")

    return {
        "content_availability": status,
        "has_abstract": has_abstract,
        "has_open_pdf": has_pdf,
        "metadata_warnings": warnings,
    }


def _make_import_paper_id(prefix: str, key_hint: Optional[str], title: str, year: Optional[int]) -> str:
    if key_hint:
        cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(key_hint).strip()).strip("-")
        if cleaned:
            return f"{prefix}-{cleaned[:80]}"
    seed = f"{normalize_title(title)}:{year or ''}"
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def _clean_bib_value(raw: str) -> str:
    val = (raw or "").strip().rstrip(",").strip()
    while len(val) >= 2 and ((val[0] == "{" and val[-1] == "}") or (val[0] == '"' and val[-1] == '"')):
        val = val[1:-1].strip()
    val = re.sub(r"[{}]", "", val)
    return " ".join(val.split())


def _normalize_imported_record(
    raw: Dict[str, Any],
    default_source: str,
    prefix: str,
    ieee_institutional_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    title = " ".join(str(raw.get("title") or raw.get("TI") or raw.get("T1") or "").split()).strip()
    if not title:
        return None

    authors_raw = raw.get("authors") or raw.get("author") or []
    if isinstance(authors_raw, str):
        authors = [a.strip() for a in re.split(r"\s+and\s+|;", authors_raw) if a.strip()]
    elif isinstance(authors_raw, list):
        authors = [str(a).strip() for a in authors_raw if str(a).strip()]
    else:
        authors = []

    year_raw = raw.get("year") or raw.get("publication_year")
    year: Optional[int] = None
    if isinstance(year_raw, int) and 1800 <= year_raw <= 2100:
        year = year_raw
    elif isinstance(year_raw, str):
        ym = re.search(r"\b(19\d{2}|20\d{2})\b", year_raw)
        if ym:
            year = int(ym.group(1))

    doi = normalize_doi(raw.get("doi") or raw.get("DOI"))
    abs_raw = raw.get("abstract") or raw.get("summary") or ""
    abs_clean = " ".join(str(abs_raw).split()).strip()
    abstract = abs_clean if is_genuine_abstract(abs_clean) else None

    venue = str(raw.get("venue") or raw.get("journal") or raw.get("booktitle") or "").strip() or None
    kw_raw = raw.get("keywords") or []
    if isinstance(kw_raw, str):
        keywords = [k.strip() for k in re.split(r"[,;]", kw_raw) if k.strip()][:12]
    elif isinstance(kw_raw, list):
        keywords = [str(k).strip() for k in kw_raw if str(k).strip()][:12]
    else:
        keywords = []

    verified_url = (
        str(raw.get("verified_source_url") or raw.get("url") or "").strip()
        or (f"https://doi.org/{doi}" if doi else None)
    )
    raw_source = str(raw.get("source") or raw.get("source_database") or "").strip()
    if raw_source:
        source_name = raw_source
    elif doi and doi.startswith("10.1109/"):
        source_name = "IEEE Xplore"
    else:
        source_name = default_source

    pid = str(raw.get("paper_id") or "").strip() or _make_import_paper_id(
        prefix, raw.get("citation_key") or doi, title, year
    )

    inst_url = None
    if "ieee" in source_name.lower() or (doi and doi.startswith("10.1109/")):
        inst_url = build_ieee_institutional_link(verified_url, doi=doi, institutional_url=ieee_institutional_url)

    record = {
        "paper_id": pid,
        "title": title,
        "authors": authors,
        "year": year,
        "doi": doi,
        "abstract": abstract,
        "source": source_name,
        "source_database": source_name,
        "verified_source_url": verified_url,
        "url": verified_url,
        "institutional_url": inst_url,
        "open_access_status": "imported_metadata",
        "full_text_status": "restricted",
        "pdf_url": None,
        "citation_count": int(raw.get("citation_count") or 0),
        "venue": venue,
        "keywords": keywords,
        "is_imported": True,
    }
    record.update(classify_content_availability(record))
    return record


def _parse_bibtex(content: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    i = 0
    n = len(content)
    while i < n:
        at_idx = content.find("@", i)
        if at_idx == -1:
            break
        brace_idx = content.find("{", at_idx)
        if brace_idx == -1:
            break
        entry_type = content[at_idx + 1 : brace_idx].strip().lower()
        if entry_type in ("comment", "preamble", "string"):
            i = brace_idx + 1
            continue
        depth = 0
        end_idx = brace_idx
        while end_idx < n:
            ch = content[end_idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            end_idx += 1
        if depth != 0:
            break
        body = content[brace_idx + 1 : end_idx]
        i = end_idx + 1

        comma_idx = body.find(",")
        if comma_idx == -1:
            continue
        cite_key = body[:comma_idx].strip()
        fields_str = body[comma_idx + 1 :]
        fields: Dict[str, Any] = {"citation_key": cite_key}

        pos = 0
        m_len = len(fields_str)
        while pos < m_len:
            while pos < m_len and fields_str[pos] in " \t\r\n,":
                pos += 1
            if pos >= m_len:
                break
            eq_idx = fields_str.find("=", pos)
            if eq_idx == -1:
                break
            key = fields_str[pos:eq_idx].strip().lower()
            pos = eq_idx + 1
            while pos < m_len and fields_str[pos] in " \t\r\n":
                pos += 1
            if pos >= m_len:
                break
            if fields_str[pos] == "{":
                f_depth = 0
                start_v = pos
                while pos < m_len:
                    if fields_str[pos] == "{":
                        f_depth += 1
                    elif fields_str[pos] == "}":
                        f_depth -= 1
                        if f_depth == 0:
                            pos += 1
                            break
                    pos += 1
                raw_val = fields_str[start_v:pos]
            elif fields_str[pos] == '"':
                start_v = pos
                pos += 1
                while pos < m_len:
                    if fields_str[pos] == '"' and fields_str[pos - 1] != "\\":
                        pos += 1
                        break
                    pos += 1
                raw_val = fields_str[start_v:pos]
            else:
                start_v = pos
                while pos < m_len and fields_str[pos] not in ",\r\n":
                    pos += 1
                raw_val = fields_str[start_v:pos]
            fields[key] = _clean_bib_value(raw_val)

        if fields.get("title"):
            entries.append(fields)
    return entries


def _parse_ris(content: str) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    last_tag: Optional[str] = None
    tag_re = re.compile(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$")

    for line in content.splitlines():
        m = tag_re.match(line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "TY":
                current = {"authors": [], "keywords": []}
                continue
            if current is None:
                continue
            if tag == "ER":
                if current.get("title"):
                    records.append(current)
                current = None
                last_tag = None
                continue
            if tag in ("TI", "T1"):
                current["title"] = val
            elif tag in ("AU", "A1"):
                if val:
                    current["authors"].append(val)
            elif tag in ("PY", "Y1"):
                current["year"] = val
            elif tag == "DO":
                current["doi"] = val
            elif tag in ("AB", "N2"):
                current["abstract"] = (current.get("abstract", "") + " " + val).strip()
            elif tag in ("JO", "JF", "T2"):
                if not current.get("venue"):
                    current["venue"] = val
            elif tag == "KW":
                if val:
                    current["keywords"].append(val)
            elif tag == "UR":
                if not current.get("url"):
                    current["url"] = val
            elif tag == "ID":
                current["citation_key"] = val
            elif tag in ("DB", "DP"):
                current["source"] = val
        elif current is not None and last_tag in ("AB", "N2", "TI", "T1") and line.strip():
            field_name = "abstract" if last_tag in ("AB", "N2") else "title"
            current[field_name] = (current.get(field_name, "") + " " + line.strip()).strip()

    if current and current.get("title"):
        records.append(current)
    return records


def parse_bibliographic_records(
    content: Optional[str] = None,
    records: Optional[List[Dict[str, Any]]] = None,
    fmt: str = "auto",
    source_label: Optional[str] = None,
    ieee_institutional_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Safely parse imported JSON, BibTeX, or RIS bibliographic records into local corpus metadata."""
    resolved_fmt = (fmt or "auto").lower()
    raw_items: List[Dict[str, Any]] = []
    prefix = "imp"
    default_source = source_label or "Imported Metadata"

    if records is not None:
        raw_items = [r for r in records if isinstance(r, dict)]
        prefix = "json"
        default_source = source_label or "Imported Metadata (JSON)"
    else:
        text = (content or "").strip()
        if not text:
            raise ValueError("Bibliographic import payload is empty.")
        if resolved_fmt == "auto":
            if text.startswith("[") or text.startswith("{"):
                resolved_fmt = "json"
            elif re.search(r"^\s*TY\s{1,2}-", text, re.MULTILINE):
                resolved_fmt = "ris"
            elif "@" in text and "{" in text:
                resolved_fmt = "bibtex"
            else:
                raise ValueError("Unable to detect bibliographic format; specify 'json', 'bibtex', or 'ris'.")

        if resolved_fmt == "json":
            parsed = json.loads(text)
            if isinstance(parsed, list):
                raw_items = [r for r in parsed if isinstance(r, dict)]
            elif isinstance(parsed, dict):
                candidate_list = parsed.get("papers") or parsed.get("records") or parsed.get("items")
                raw_items = [r for r in candidate_list if isinstance(r, dict)] if isinstance(candidate_list, list) else [parsed]
            prefix = "json"
            default_source = source_label or "Imported Metadata (JSON)"
        elif resolved_fmt == "bibtex":
            raw_items = _parse_bibtex(text)
            prefix = "bib"
            default_source = source_label or "Imported Metadata (BibTeX)"
        elif resolved_fmt == "ris":
            raw_items = _parse_ris(text)
            prefix = "ris"
            default_source = source_label or "Imported Metadata (RIS)"
        else:
            raise ValueError(f"Unsupported bibliographic format '{fmt}'.")

    normalized: List[Dict[str, Any]] = []
    for item in raw_items:
        rec = _normalize_imported_record(
            item,
            default_source=default_source,
            prefix=prefix,
            ieee_institutional_url=ieee_institutional_url,
        )
        if rec:
            normalized.append(rec)

    if not normalized:
        raise ValueError("No valid bibliographic records with titles were found in the import payload.")
    return deduplicate_papers(normalized)


async def search_local_corpus(
    db: Database,
    user_id: str,
    project_id: Optional[str],
    queries: List[str],
    search_scope: str = "all",
    ieee_institutional_url: Optional[str] = None,
    rag_service: Optional[Any] = None,
    max_candidates: int = 40,
) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Retrieve candidate papers strictly owned by user_id from MongoDB records, uploaded PDFs, and FAISS chunks."""
    from backend.app.models.agent_rag import DOCUMENT_CHUNKS_COLLECTION
    from backend.app.models.paper import DISCOVERED_PAPERS_COLLECTION, UPLOADED_FILES_COLLECTION

    uid = str(user_id)
    pid_proj = str(project_id) if project_id is not None else None
    scope_mode = (search_scope or "all").lower()

    # 1. Uploaded PDFs owned by user
    uf_filt: Dict[str, Any] = {"user_id": uid}
    if scope_mode == "project" and pid_proj:
        uf_filt["project_id"] = pid_proj
    uploaded_rows = list(db[UPLOADED_FILES_COLLECTION].find(uf_filt, {"_id": 0}))

    uploads_by_key: Dict[tuple[str, str], Dict[str, Any]] = {}
    uploads_by_paper: Dict[str, Dict[str, Any]] = {}
    for uf in uploaded_rows:
        uploads_by_key[(uf["project_id"], uf["paper_id"])] = uf
        if uf["project_id"] == pid_proj or uf["paper_id"] not in uploads_by_paper:
            uploads_by_paper[uf["paper_id"]] = uf

    # 2. Local DocumentChunks owned by user (+ optional FAISS semantic hits)
    chunk_filt: Dict[str, Any] = {"user_id": uid}
    if scope_mode == "project" and pid_proj:
        chunk_filt["project_id"] = pid_proj
    chunk_rows = list(
        db[DOCUMENT_CHUNKS_COLLECTION]
        .find(chunk_filt, {"_id": 0})
        .sort("chunk_index", ASCENDING)
    )

    chunks_by_paper: Dict[str, List[Dict[str, Any]]] = {}
    for ch in chunk_rows:
        chunks_by_paper.setdefault(ch["paper_id"], []).append(ch)

    faiss_scores_by_paper: Dict[str, float] = {}
    faiss_excerpts_by_paper: Dict[str, List[Dict[str, Any]]] = {}
    candidate_project_ids = sorted(
        {pid for pid in ([pid_proj] if pid_proj else []) + [c["project_id"] for c in chunk_rows] if pid}
    )
    if scope_mode == "project" and pid_proj:
        candidate_project_ids = [pid_proj]

    if rag_service is not None and queries:
        joined_query = " ".join(q.strip() for q in queries[:3] if q and q.strip())[:800]
        if joined_query:
            for pid_target in candidate_project_ids[:5]:
                try:
                    stats = rag_service.store.get_stats(pid_target)
                    if stats.get("total_vectors", 0) == 0:
                        continue
                    hits = await rag_service.retrieve(
                        db=db,
                        project_id=pid_target,
                        query=joined_query,
                        top_k=12,
                        min_score=0.05,
                    )
                    for h in hits:
                        p_id = str(h.get("paper_id") or "")
                        if not p_id:
                            continue
                        sc = float(h.get("score") or 0.0)
                        if sc > faiss_scores_by_paper.get(p_id, 0.0):
                            faiss_scores_by_paper[p_id] = sc
                        faiss_excerpts_by_paper.setdefault(p_id, []).append(
                            {
                                "page": h.get("page"),
                                "section": h.get("section") or "Body",
                                "score": sc,
                                "text": (h.get("text") or "")[:450],
                            }
                        )
                except LLMExecutionError:
                    break
                except Exception:
                    continue

    # 3. Existing DiscoveredPaper records owned by user (current project prioritized)
    dp_filt: Dict[str, Any] = {"user_id": uid}
    if scope_mode == "project" and pid_proj:
        dp_filt["project_id"] = pid_proj
    dp_rows = list(db[DISCOVERED_PAPERS_COLLECTION].find(dp_filt, {"_id": 0}))
    dp_rows.sort(
        key=lambda r: (
            1 if r.get("project_id") == pid_proj else 0,
            1 if r.get("is_saved") else 0,
            1 if r.get("paper_id") in faiss_scores_by_paper else 0,
        ),
        reverse=True,
    )

    candidates: List[Dict[str, Any]] = []
    seen_paper_ids: set[str] = set()

    def _enrich_local_candidate(
        rec: Dict[str, Any], uf: Optional[Dict[str, Any]], p_id: str
    ) -> Dict[str, Any]:
        if uf is not None:
            rec["has_uploaded_pdf"] = True
            rec["uploaded_file_id"] = uf["id"]
            rec["page_count"] = uf.get("page_count", 0)
            rec["extraction_status"] = uf.get("extraction_status")
            if uf.get("extraction_status") == "full_text":
                rec["full_text_status"] = "available"
                if uf.get("extracted_text"):
                    rec["extracted_text_preview"] = uf["extracted_text"][:1800]
        p_chunks = chunks_by_paper.get(p_id) or []
        if p_chunks:
            rec["indexed_chunk_count"] = len(p_chunks)
            rec["rag_indexed"] = True
            if not rec.get("extracted_text_preview"):
                rec["extracted_text_preview"] = " ... ".join((c.get("chunk_text") or "")[:450] for c in p_chunks[:3])
        if p_id in faiss_excerpts_by_paper:
            rec["matched_excerpts"] = faiss_excerpts_by_paper[p_id][:3]
            rec["faiss_similarity"] = round(faiss_scores_by_paper.get(p_id, 0.0), 4)
        if "ieee" in str(rec.get("source") or "").lower() or (rec.get("doi") and str(rec.get("doi")).startswith("10.1109/")):
            inst = build_ieee_institutional_link(
                rec.get("verified_source_url") or rec.get("url"),
                doi=rec.get("doi"),
                institutional_url=ieee_institutional_url,
            )
            if inst:
                rec["institutional_url"] = inst
        rec.update(classify_content_availability(rec))
        return rec

    for row in dp_rows:
        if row["paper_id"] in seen_paper_ids:
            continue
        seen_paper_ids.add(row["paper_id"])
        rec = dict(row.get("raw_record_json") or {})
        rec.update(
            {
                "paper_id": row["paper_id"],
                "title": row["title"],
                "authors": row.get("authors_json") or [],
                "year": row.get("year"),
                "doi": row.get("doi"),
                "abstract": row.get("abstract"),
                "source": row.get("source"),
                "source_database": row.get("source"),
                "verified_source_url": row.get("verified_source_url"),
                "url": row.get("verified_source_url"),
                "pdf_url": row.get("pdf_url"),
                "open_access_status": row.get("open_access_status") or "local_corpus",
                "full_text_status": row.get("full_text_status") or "restricted",
                "citation_count": int(row.get("citation_count") or 0),
                "venue": row.get("venue") or None,
                "keywords": row.get("keywords_json") or [],
                "is_saved": bool(row.get("is_saved")),
                "source_project_id": row["project_id"],
            }
        )
        uf = uploads_by_key.get((row["project_id"], row["paper_id"])) or uploads_by_paper.get(row["paper_id"])
        candidates.append(_enrich_local_candidate(rec, uf, row["paper_id"]))

    # 4. Synthesize records for UploadedFiles that lack a DiscoveredPaper row
    for uf in uploaded_rows:
        if uf["paper_id"] in seen_paper_ids:
            continue
        seen_paper_ids.add(uf["paper_id"])
        first_line = ""
        for ln in (uf.get("extracted_text") or "").splitlines():
            clean_ln = " ".join(ln.split()).strip()
            if len(clean_ln) >= 8 and not clean_ln.lower().startswith(("abstract", "introduction")):
                first_line = clean_ln[:180]
                break
        derived_title = first_line or re.sub(
            r"\.pdf$", "", uf.get("original_filename") or uf["paper_id"], flags=re.IGNORECASE
        ).replace("_", " ").strip()
        rec = {
            "paper_id": uf["paper_id"],
            "title": derived_title,
            "authors": [],
            "year": None,
            "doi": None,
            "abstract": None,
            "source": "Uploaded PDF (Local)",
            "source_database": "Uploaded PDF (Local)",
            "verified_source_url": f"local://files/{uf['id']}",
            "url": f"local://files/{uf['id']}",
            "pdf_url": None,
            "open_access_status": "local_upload",
            "full_text_status": "available" if uf.get("extraction_status") == "full_text" else "restricted",
            "citation_count": 0,
            "venue": None,
            "keywords": [],
            "is_local_upload": True,
            "source_project_id": uf["project_id"],
        }
        candidates.append(_enrich_local_candidate(rec, uf, uf["paper_id"]))

    # 5. Synthesize records for orphaned DocumentChunks lacking DiscoveredPaper & UploadedFile
    for p_id, ch_list in chunks_by_paper.items():
        if p_id in seen_paper_ids or not ch_list:
            continue
        seen_paper_ids.add(p_id)
        first = ch_list[0]
        rec = {
            "paper_id": p_id,
            "title": first.get("title") or f"Indexed Document {p_id}",
            "authors": first.get("authors_json") or [],
            "year": first.get("year"),
            "doi": first.get("doi"),
            "abstract": (first.get("chunk_text") or "")[:900] if first.get("content_scope") == "abstract_only" else None,
            "source": first.get("source"),
            "source_database": first.get("source"),
            "verified_source_url": first.get("original_document_ref"),
            "url": first.get("original_document_ref"),
            "pdf_url": None,
            "open_access_status": "local_indexed",
            "full_text_status": "available" if first.get("content_scope") == "full_text" else "restricted",
            "citation_count": 0,
            "venue": None,
            "keywords": [],
            "source_project_id": first["project_id"],
        }
        candidates.append(_enrich_local_candidate(rec, None, p_id))

    candidates.sort(
        key=lambda c: (
            1 if c.get("source_project_id") == project_id else 0,
            float(c.get("faiss_similarity") or 0.0),
            1 if c.get("has_uploaded_pdf") else 0,
            1 if c.get("rag_indexed") else 0,
        ),
        reverse=True,
    )

    stats = {
        "total_local_candidates": len(candidates),
        "uploaded_pdfs_checked": len(uploaded_rows),
        "indexed_chunks_checked": len(chunk_rows),
        "faiss_semantic_hits": len(faiss_scores_by_paper),
        "search_scope": scope_mode,
    }
    return candidates[:max_candidates], stats


async def search_openalex(query: str, limit: int = 15) -> List[Dict[str, Any]]:
    url = "https://api.openalex.org/works"
    params = {"search": query, "per-page": min(50, limit), "mailto": "scholar@researchscholar.ai"}
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await _http_get_with_retry(
            client,
            url,
            params=params,
            headers={"User-Agent": USER_AGENT},
            provider_name="OpenAlex",
        )
        resp.raise_for_status()
        data = resp.json()

    papers: List[Dict[str, Any]] = []
    for idx, item in enumerate(data.get("results") or []):
        doi = normalize_doi(item.get("doi"))
        abstract = reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
        oa_info = item.get("open_access") or {}
        primary_loc = item.get("primary_location") or {}
        is_oa = bool(oa_info.get("is_oa"))
        oa_status = oa_info.get("oa_status") or ("gold" if is_oa else "closed")
        pdf_url = primary_loc.get("pdf_url") or oa_info.get("oa_url")
        verified_url = primary_loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else item.get("id"))
        full_text_status = "available" if pdf_url else ("open_landing" if is_oa else "restricted")
        authors = [
            (a.get("author") or {}).get("display_name")
            for a in (item.get("authorships") or [])
            if (a.get("author") or {}).get("display_name")
        ]
        venue = (primary_loc.get("source") or {}).get("display_name") or None
        keywords = [c.get("display_name") for c in (item.get("concepts") or [])[:5] if c.get("display_name")]
        raw_id = (item.get("id") or f"idx-{idx + 1}").split("/")[-1]
        record = {
            "paper_id": f"openalex-{raw_id}",
            "title": item.get("display_name") or item.get("title") or "Untitled Research",
            "authors": authors,
            "year": item.get("publication_year") or None,
            "doi": doi,
            "abstract": abstract,
            "source": "OpenAlex",
            "source_database": "OpenAlex",
            "verified_source_url": verified_url,
            "url": verified_url,
            "open_access_status": oa_status,
            "full_text_status": full_text_status,
            "pdf_url": pdf_url,
            "citation_count": item.get("cited_by_count") or 0,
            "venue": venue,
            "keywords": keywords,
        }
        record.update(classify_content_availability(record))
        papers.append(record)
    return papers


async def search_arxiv(query: str, limit: int = 15) -> List[Dict[str, Any]]:
    tokens = [t for t in re.sub(r"[^\w\s]", " ", query).split() if t][:6]
    search_expr = " AND ".join(tokens) if tokens else query
    url = "https://export.arxiv.org/api/query"
    params = {"search_query": f"all:{search_expr}", "start": 0, "max_results": min(40, limit)}
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await _http_get_with_retry(
            client,
            url,
            params=params,
            headers={"User-Agent": USER_AGENT},
            provider_name="arXiv",
        )
        resp.raise_for_status()
        xml_text = resp.text

    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(xml_text)
    papers: List[Dict[str, Any]] = []
    for idx, entry in enumerate(root.findall("atom:entry", ns)):
        id_el = entry.find("atom:id", ns)
        title_el = entry.find("atom:title", ns)
        summary_el = entry.find("atom:summary", ns)
        pub_el = entry.find("atom:published", ns)
        doi_el = entry.find("arxiv:doi", ns)

        arxiv_url = (id_el.text or "").strip() if id_el is not None else ""
        arxiv_id = arxiv_url.split("/abs/")[-1] if "/abs/" in arxiv_url else f"arxiv-{idx + 1}"
        title = " ".join(((title_el.text or "arXiv Paper") if title_el is not None else "arXiv Paper").split())
        raw_abs = " ".join(((summary_el.text or "") if summary_el is not None else "").split())
        abstract = raw_abs if is_genuine_abstract(raw_abs) else None
        year = int(pub_el.text[:4]) if pub_el is not None and pub_el.text and pub_el.text[:4].isdigit() else None
        authors = [
            (a.find("atom:name", ns).text or "").strip()
            for a in entry.findall("atom:author", ns)
            if a.find("atom:name", ns) is not None and (a.find("atom:name", ns).text or "").strip()
        ]
        pdf_url = None
        for link in entry.findall("atom:link", ns):
            if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href")
                break
        if not pdf_url and arxiv_url:
            pdf_url = arxiv_url.replace("/abs/", "/pdf/") + ".pdf"
        verified_url = arxiv_url or f"https://arxiv.org/abs/{arxiv_id}"
        doi = normalize_doi(doi_el.text if doi_el is not None else None)
        safe_arxiv_id = re.sub(r"[^\w.-]", "_", arxiv_id)
        record = {
            "paper_id": f"arxiv-{safe_arxiv_id}",
            "title": title,
            "authors": authors,
            "year": year,
            "doi": doi,
            "abstract": abstract,
            "source": "arXiv",
            "source_database": "arXiv",
            "verified_source_url": verified_url,
            "url": verified_url,
            "open_access_status": "green",
            "full_text_status": "available",
            "pdf_url": pdf_url,
            "citation_count": 0,
            "venue": None,
            "keywords": [],
        }
        record.update(classify_content_availability(record))
        papers.append(record)
    return papers


async def search_crossref(query: str, limit: int = 15) -> List[Dict[str, Any]]:
    url = "https://api.crossref.org/works"
    params = {"query": query, "rows": min(40, limit), "mailto": "scholar@researchscholar.ai"}
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await _http_get_with_retry(
            client,
            url,
            params=params,
            headers={"User-Agent": USER_AGENT},
            provider_name="Crossref",
        )
        resp.raise_for_status()
        data = resp.json()

    items = (data.get("message") or {}).get("items") or []
    papers: List[Dict[str, Any]] = []
    for idx, item in enumerate(items):
        raw_title = item.get("title")
        title = raw_title[0] if isinstance(raw_title, list) and raw_title else (raw_title or "Crossref Publication")
        authors = []
        for a in item.get("author") or []:
            full = f"{a.get('given', '')} {a.get('family', '')}".strip()
            if full:
                authors.append(full)
        pub_parts = ((item.get("published") or {}).get("date-parts") or [[None]])[0]
        created_parts = ((item.get("created") or {}).get("date-parts") or [[None]])[0]
        year = pub_parts[0] if pub_parts and pub_parts[0] else (created_parts[0] if created_parts else None)
        doi = normalize_doi(item.get("DOI"))
        container = item.get("container-title")
        venue = container[0] if isinstance(container, list) and container else (container or None)
        raw_abs = html.unescape(re.sub(r"<[^>]+>", " ", item.get("abstract") or "")).strip()
        raw_abs = " ".join(raw_abs.split())
        abstract = raw_abs if is_genuine_abstract(raw_abs) else None
        verified_url = item.get("URL") or (f"https://doi.org/{doi}" if doi else None)
        safe_doi_id = re.sub(r"[^\w.-]", "_", doi) if doi else str(idx + 1)
        record = {
            "paper_id": f"cr-{safe_doi_id}",
            "title": title,
            "authors": authors,
            "year": year if isinstance(year, int) else None,
            "doi": doi,
            "abstract": abstract,
            "source": "Crossref",
            "source_database": "Crossref",
            "verified_source_url": verified_url,
            "url": verified_url,
            "open_access_status": "hybrid",
            "full_text_status": "restricted",
            "pdf_url": None,
            "citation_count": item.get("is-referenced-by-count") or 0,
            "venue": venue,
            "keywords": (item.get("subject") or [])[:5],
        }
        record.update(classify_content_availability(record))
        papers.append(record)
    return papers


async def search_semantic_scholar(query: str, limit: int = 15) -> List[Dict[str, Any]]:
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": query,
        "limit": min(40, limit),
        "fields": "paperId,title,abstract,authors,year,citationCount,openAccessPdf,externalIds,url,venue",
    }
    headers = {"User-Agent": USER_AGENT}
    s2_key = get_settings().SEMANTIC_SCHOLAR_API_KEY
    if s2_key:
        headers["x-api-key"] = s2_key

    async with httpx.AsyncClient(timeout=7.0) as client:
        resp = await _http_get_with_retry(
            client,
            url,
            params=params,
            headers=headers,
            provider_name="Semantic Scholar",
        )
        resp.raise_for_status()
        data = resp.json()

    papers: List[Dict[str, Any]] = []
    for idx, item in enumerate(data.get("data") or []):
        ext_ids = item.get("externalIds") or {}
        doi = normalize_doi(ext_ids.get("DOI"))
        pdf_url = (item.get("openAccessPdf") or {}).get("url")
        authors = [a.get("name") for a in (item.get("authors") or []) if a.get("name")]
        raw_abs = (item.get("abstract") or "").strip()
        abstract = raw_abs if is_genuine_abstract(raw_abs) else None
        pid = item.get("paperId") or str(idx + 1)
        verified_url = item.get("url") or (
            f"https://doi.org/{doi}" if doi else f"https://www.semanticscholar.org/paper/{pid}"
        )
        full_text_status = "available" if pdf_url else "restricted"
        record = {
            "paper_id": f"s2-{pid[:12]}",
            "title": item.get("title") or "Untitled Scholar Paper",
            "authors": authors,
            "year": item.get("year") or None,
            "doi": doi,
            "abstract": abstract,
            "source": "Semantic Scholar",
            "source_database": "Semantic Scholar",
            "verified_source_url": verified_url,
            "url": verified_url,
            "open_access_status": "gold" if pdf_url else "hybrid",
            "full_text_status": full_text_status,
            "pdf_url": pdf_url,
            "citation_count": item.get("citationCount") or 0,
            "venue": item.get("venue") or None,
            "keywords": [],
        }
        record.update(classify_content_availability(record))
        papers.append(record)
    return papers


async def search_ieee(
    query: str,
    limit: int = 15,
    api_key: Optional[str] = None,
    institutional_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    resolved_key = (api_key or get_settings().IEEE_API_KEY or "").strip()
    if not resolved_key:
        raise RuntimeError(
            "AUTHORIZED_ACCESS_REQUIRED: IEEE Xplore metadata API requires an authorized IEEE_API_KEY. "
            "Configure IEEE_INSTITUTIONAL_URL for institutional login links or upload authorized PDFs directly in Module 2."
        )
    url = "https://ieeexploreapi.ieee.org/api/v1/search/articles"
    params = {"querytext": query, "max_records": min(25, limit), "apikey": resolved_key}
    async with httpx.AsyncClient(timeout=7.0) as client:
        resp = await _http_get_with_retry(
            client,
            url,
            params=params,
            provider_name="IEEE Xplore",
        )
        resp.raise_for_status()
        data = resp.json()

    papers: List[Dict[str, Any]] = []
    for idx, art in enumerate(data.get("articles") or []):
        doi = normalize_doi(art.get("doi"))
        raw_abs = (art.get("abstract") or "").strip()
        abstract = raw_abs if is_genuine_abstract(raw_abs) else None
        is_oa = art.get("access_type") == "OPEN_ACCESS"
        # Compliance: never ingest/propagate restricted subscription PDF links automatically
        pdf_url = art.get("pdf_url") if is_oa else None
        verified_url = art.get("html_url") or (f"https://doi.org/{doi}" if doi else None)
        inst_url = build_ieee_institutional_link(verified_url, doi=doi, institutional_url=institutional_url)
        full_text_status = "available" if is_oa else "restricted"
        authors = [a.get("full_name") for a in ((art.get("authors") or {}).get("authors") or []) if a.get("full_name")]
        year_val = art.get("publication_year")
        year = int(year_val) if str(year_val).isdigit() else None
        record = {
            "paper_id": f"ieee-{art.get('article_number') or idx + 1}",
            "title": art.get("title") or "IEEE Article",
            "authors": authors,
            "year": year,
            "doi": doi,
            "abstract": abstract,
            "source": "IEEE Xplore",
            "source_database": "IEEE Xplore",
            "verified_source_url": verified_url,
            "url": verified_url,
            "institutional_url": inst_url,
            "open_access_status": "gold" if is_oa else "closed",
            "full_text_status": full_text_status,
            "pdf_url": pdf_url,
            "citation_count": art.get("citing_paper_count") or 0,
            "venue": art.get("publication_title") or None,
            "keywords": ((art.get("index_terms") or {}).get("ieee_terms") or {}).get("terms") or [],
            "access_policy_note": (
                "IEEE Open Access record."
                if is_oa
                else "IEEE permitted metadata & abstract only. Access full text via official IEEE/institutional link or upload your PDF manually."
            ),
        }
        record.update(classify_content_availability(record))
        papers.append(record)
    return papers


def deduplicate_papers(papers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    unique: List[Dict[str, Any]] = []
    seen_dois: set[str] = set()
    seen_titles: List[str] = []

    for paper in papers:
        doi = normalize_doi(paper.get("doi"))
        norm_title = normalize_title(paper.get("title"))

        if doi and doi in seen_dois:
            continue

        is_dup_title = False
        if norm_title:
            for existing_t in seen_titles:
                if norm_title == existing_t or _levenshtein_similarity(norm_title, existing_t) >= 0.90:
                    is_dup_title = True
                    break
        if is_dup_title:
            continue

        if doi:
            seen_dois.add(doi)
        if norm_title:
            seen_titles.append(norm_title)
        unique.append(paper)

    return unique


def filter_papers(
    papers: List[Dict[str, Any]],
    year_range: Optional[List[int]] = None,
    inclusion_terms: Optional[List[str]] = None,
    exclusion_terms: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    y_min, y_max = (year_range[0], year_range[1]) if year_range and len(year_range) == 2 else (1950, 2026)
    inc = [t.strip().lower() for t in (inclusion_terms or []) if t and t.strip()]
    exc = [t.strip().lower() for t in (exclusion_terms or []) if t and t.strip()]

    filtered: List[Dict[str, Any]] = []
    for p in papers:
        yr = p.get("year")
        if isinstance(yr, int) and (yr < y_min or yr > y_max):
            continue
        excerpts_text = " ".join(str(e.get("text") or "") for e in (p.get("matched_excerpts") or []))
        kw_text = " ".join(str(k) for k in (p.get("keywords") or []))
        haystack = f"{p.get('title', '')} {p.get('abstract') or ''} {p.get('extracted_text_preview') or ''} {excerpts_text} {kw_text}".lower()
        if inc and sum(term in haystack for term in inc) < min(2, len(inc)):
            continue
        if exc and any(term in haystack for term in exc):
            continue
        filtered.append(p)
    return filtered


async def execute_federated_search(
    queries: List[str],
    preferred_sources: List[str],
    limit_per_source: int = 15,
    ieee_api_key: Optional[str] = None,
    ieee_institutional_url: Optional[str] = None,
) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], List[str]]:
    """Queries optional academic APIs when explicitly enabled by configuration."""
    settings = get_settings()
    primary_query = queries[0]
    secondary_query = queries[1] if len(queries) > 1 else None

    source_funcs = {
        "OpenAlex": search_openalex,
        "arXiv": search_arxiv,
        "Crossref": search_crossref,
        "Semantic Scholar": search_semantic_scholar,
    }

    async def _run_source(src_name: str):
        try:
            if src_name == "Local Corpus":
                return src_name, "local_handled", [], None
            if src_name == "IEEE Xplore":
                if not settings.ieee_discovery_enabled:
                    return (
                        src_name,
                        "disabled_by_local_policy",
                        [],
                        "IEEE Xplore discovery is disabled by default (ENABLE_IEEE_DISCOVERY=false).",
                    )
                results = await search_ieee(
                    primary_query,
                    limit_per_source,
                    api_key=ieee_api_key,
                    institutional_url=ieee_institutional_url,
                )
                return src_name, "success", results, None

            fn = source_funcs.get(src_name)
            if not fn:
                return src_name, "unsupported", [], f"Unsupported source {src_name}"
            if not settings.external_academic_apis_enabled:
                return (
                    src_name,
                    "disabled_by_local_policy",
                    [],
                    "External academic APIs are disabled in local-first mode (LOCAL_CORPUS_ONLY=true / ENABLE_EXTERNAL_ACADEMIC_APIS=false).",
                )
            results = await fn(primary_query, limit_per_source)
            if secondary_query and len(results) < limit_per_source:
                try:
                    extra = await fn(secondary_query, max(5, limit_per_source // 2))
                    results.extend(extra)
                except Exception:
                    pass
            return src_name, "success", results, None
        except Exception as exc:
            msg = str(exc)
            if "RATE_LIMITED" in msg:
                status = "rate_limited"
            elif "AUTHORIZED_ACCESS_REQUIRED" in msg:
                resolved_inst = (ieee_institutional_url or settings.IEEE_INSTITUTIONAL_URL or "").strip()
                if src_name == "IEEE Xplore" and resolved_inst:
                    inst_search_url = build_ieee_institutional_link(
                        f"https://ieeexplore.ieee.org/search/searchresult.jsp?queryText={quote(primary_query)}",
                        institutional_url=resolved_inst,
                    )
                    return (
                        src_name,
                        "institutional_link_only",
                        [],
                        f"IEEE_API_KEY not configured; institutional access link available: {inst_search_url}",
                    )
                status = "authorized_access_required"
            else:
                status = "error"
            logger.warning("Scholarly source %s failed: %s", src_name, msg)
            return src_name, status, [], msg

    tasks = [_run_source(src) for src in preferred_sources]
    outcomes = await asyncio.gather(*tasks)

    raw_papers: List[Dict[str, Any]] = []
    source_attribution: Dict[str, Dict[str, Any]] = {}
    sources_succeeded: List[str] = []

    for src_name, status_str, results, err_msg in outcomes:
        if status_str == "local_handled":
            continue
        attr: Dict[str, Any] = {
            "status": status_str,
            "count": len(results),
            "message": err_msg,
        }
        if status_str == "institutional_link_only":
            attr["institutional_search_url"] = build_ieee_institutional_link(
                f"https://ieeexplore.ieee.org/search/searchresult.jsp?queryText={quote(primary_query)}",
                institutional_url=ieee_institutional_url,
            )
        source_attribution[src_name] = attr
        if status_str == "success":
            sources_succeeded.append(src_name)
            raw_papers.extend(results)

    raw_papers = await enrich_missing_abstracts(raw_papers)
    return raw_papers, source_attribution, sources_succeeded


def build_output1_payload(
    project_id: str,
    research_topic: str,
    research_question: str,
    domain: str,
    papers: List[Dict[str, Any]],
    query_expansion: Dict[str, Any],
    sources_queried: List[str],
    sources_succeeded: List[str],
    source_attribution: Dict[str, Any],
    filters_applied: Dict[str, Any],
    total_retrieved: int,
    deduplicated_count: int,
    execution_time_ms: int,
    agent_metadata: Optional[Dict[str, Any]] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    retrieval_status = (
        "success"
        if papers
        else ("empty_matches" if sources_succeeded else "all_sources_failed")
    )
    search_metadata = {
        "pipeline_version": "3.0.0-ollama-rag-agent",
        "query_expansion": query_expansion,
        "sources_queried": sources_queried,
        "sources_succeeded": sources_succeeded,
        "source_attribution": source_attribution,
        "total_retrieved": total_retrieved,
        "deduplicated_count": deduplicated_count,
        "execution_time_ms": execution_time_ms,
        "retrieval_status": retrieval_status,
        "filters_applied": filters_applied,
        "agent_metadata": agent_metadata or {},
    }
    if extra_metadata:
        search_metadata.update(extra_metadata)
    return {
        "schema_version": "1.0.0",
        "module_source": "ResearchScholar AI - Academic Discovery Agent (Module 1)",
        "target_module": "ResearchScholar AI - Module 2",
        "project_id": project_id,
        "research_topic": research_topic,
        "research_question": research_question or "",
        "domain": domain or None,
        "search_timestamp": timestamp,
        "search_metadata": search_metadata,
        "papers": papers,
    }

