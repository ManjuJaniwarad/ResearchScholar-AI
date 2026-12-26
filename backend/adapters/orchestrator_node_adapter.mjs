/**
 * Isolated Node Compatibility Adapter for Immutable ResearchOrchestrator.
 *
 * Exposes the untouched src/orchestration/ResearchOrchestrator engine over a
 * local loopback HTTP server so FastAPI can enforce user/project ownership,
 * record orchestration runs in SQLAlchemy, and proxy orchestration calls cleanly
 * without modifying any file inside src/orchestration/.
 */

import http from 'node:http';
import path from 'node:path';
import { URL, fileURLToPath } from 'node:url';
import {
  ResearchOrchestrator,
  DuplicateExecutionError,
  OrchestrationExecutionNotFoundError
} from '../../src/orchestration/ResearchOrchestrator.js';
import { validateOrchestrationRequest } from '../../src/orchestration/orchestrationValidator.js';
import {
  deduplicatePapers,
  filterPapers,
  computeSearchCorpusStats,
  calculateRelevanceScore,
  generateRelevanceExplanation,
  expandSearchTerms,
  buildModule2Output,
  isGenuineAbstract,
  classifyContentAvailability,
  normalizeAuthors
} from '../../src/utils/academicSearchEngine.js';
import {
  reconstructOpenAlexAbstract,
  searchSemanticScholar,
  searchCrossref
} from '../../src/services/academicApi.js';

const PORT = Number(process.env.ORCHESTRATOR_ADAPTER_PORT || 8011);
const STORE_DIR = path.resolve(process.cwd(), '.data', 'orchestrations');

async function searchOpenAlex(query, limit = 10) {
  const url = `https://api.openalex.org/works?search=${encodeURIComponent(query)}&per-page=${limit}&mailto=scholar@researchscholar.ai`;
  const res = await fetch(url, {
    headers: { 'User-Agent': 'ResearchScholarAI/4.0 (mailto:scholar@researchscholar.ai)' },
    signal: AbortSignal.timeout(6500)
  });
  if (!res.ok) throw new Error(`OpenAlex HTTP ${res.status}`);
  const data = await res.json();
  return (data.results || []).map((item, idx) => {
    const doi = item.doi ? item.doi.replace(/^https?:\/\/doi\.org\//i, '') : null;
    const reconstructed = reconstructOpenAlexAbstract(item.abstract_inverted_index);
    const abstract = isGenuineAbstract(reconstructed) ? reconstructed.trim() : null;
    const pdfUrl = item.primary_location?.pdf_url || item.open_access?.oa_url || null;
    const verifiedUrl = item.primary_location?.landing_page_url || (doi ? `https://doi.org/${doi}` : item.id || null);
    const fullTextStatus = pdfUrl ? 'available' : (item.open_access?.is_oa ? 'open_landing' : 'restricted');
    return {
      paper_id: `openalex-${item.id ? item.id.split('/').pop() : idx + 1}`,
      title: item.display_name || item.title || 'Untitled Research',
      authors: normalizeAuthors(item.authorships),
      year: typeof item.publication_year === 'number' && Number.isFinite(item.publication_year) ? item.publication_year : null,
      doi,
      abstract,
      ...classifyContentAvailability({
        title: item.display_name || item.title,
        doi,
        abstract,
        pdf_url: pdfUrl,
        full_text_status: fullTextStatus,
        verified_source_url: verifiedUrl
      }),
      source: 'OpenAlex',
      source_database: 'OpenAlex',
      verified_source_url: verifiedUrl,
      open_access_status: item.open_access?.oa_status || 'closed',
      full_text_status: fullTextStatus,
      pdf_url: pdfUrl,
      citation_count: item.cited_by_count || 0,
      venue: item.primary_location?.source?.display_name || null,
      keywords: (item.concepts || []).slice(0, 5).map((c) => c.display_name).filter(Boolean)
    };
  });
}

async function searchArxiv(query, limit = 10) {
  const cleanQ = query.replace(/[^\w\s]/g, ' ').trim().split(/\s+/).slice(0, 5).join(' AND ');
  const url = `https://export.arxiv.org/api/query?search_query=all:${encodeURIComponent(cleanQ || query)}&start=0&max_results=${limit}`;
  const res = await fetch(url, {
    headers: { 'User-Agent': 'ResearchScholarAI/4.0 (mailto:scholar@researchscholar.ai)' },
    signal: AbortSignal.timeout(6500)
  });
  if (!res.ok) throw new Error(`arXiv HTTP ${res.status}`);
  const xml = await res.text();
  const papers = [];
  const entryRegex = /<entry>([\s\S]*?)<\/entry>/gi;
  let match;
  while ((match = entryRegex.exec(xml)) !== null) {
    const entry = match[1];
    const idMatch = entry.match(/<id>(.*?)<\/id>/);
    const titleMatch = entry.match(/<title>([\s\S]*?)<\/title>/);
    const summaryMatch = entry.match(/<summary>([\s\S]*?)<\/summary>/);
    const publishedMatch = entry.match(/<published>(.*?)<\/published>/);
    const authors = [];
    const authRegex = /<author>\s*<name>(.*?)<\/name>\s*<\/author>/gi;
    let aMatch;
    while ((aMatch = authRegex.exec(entry)) !== null) {
      if (aMatch[1] && aMatch[1].trim()) authors.push(aMatch[1].trim());
    }
    const arxivUrl = idMatch ? idMatch[1].trim() : '';
    const arxivId = arxivUrl.split('/abs/').pop() || `arxiv-${papers.length + 1}`;
    const title = titleMatch ? titleMatch[1].replace(/\s+/g, ' ').trim() : 'arXiv Paper';
    const rawAbs = summaryMatch ? summaryMatch[1].replace(/\s+/g, ' ').trim() : '';
    const abstract = isGenuineAbstract(rawAbs) ? rawAbs : null;
    const year = publishedMatch ? parseInt(publishedMatch[1].substring(0, 4), 10) : NaN;
    const pdfUrl = arxivUrl ? arxivUrl.replace('/abs/', '/pdf/') + '.pdf' : null;
    const verifiedUrl = arxivUrl || `https://arxiv.org/abs/${arxivId}`;
    papers.push({
      paper_id: `arxiv-${arxivId.replace(/[^\w.-]/g, '_')}`,
      title,
      authors,
      year: Number.isFinite(year) ? year : null,
      doi: null,
      abstract,
      ...classifyContentAvailability({
        title,
        abstract,
        pdf_url: pdfUrl,
        full_text_status: 'available',
        verified_source_url: verifiedUrl
      }),
      source: 'arXiv',
      source_database: 'arXiv',
      verified_source_url: verifiedUrl,
      open_access_status: 'green',
      full_text_status: 'available',
      pdf_url: pdfUrl,
      citation_count: 0,
      venue: 'arXiv Preprint Server',
      keywords: []
    });
  }
  return papers;
}

export async function searchAdapter(params = {}) {
  const resolvedTopic = String(params?.topic ?? params?.researchTopic ?? '').trim();
  if (!resolvedTopic) {
    const err = new Error('Research topic is required and cannot be empty.');
    err.code = 'INVALID_INPUT';
    err.recoverable = false;
    throw err;
  }

  const resolvedQuestion = String(params?.question ?? params?.researchQuestion ?? '').trim();
  const nestedPrefs = params?.preferences && typeof params.preferences === 'object' ? params.preferences : {};
  const resolvedPreferences = {
    ...nestedPrefs,
    ...(params?.preferredSources !== undefined ? { preferredSources: params.preferredSources } : {}),
    ...(params?.papersRequired !== undefined ? { papersRequired: params.papersRequired } : {}),
    ...(params?.yearRange !== undefined ? { yearRange: params.yearRange } : {}),
    ...(params?.inclusionTerms !== undefined ? { inclusionTerms: params.inclusionTerms } : {}),
    ...(params?.exclusionTerms !== undefined ? { exclusionTerms: params.exclusionTerms } : {}),
    ...(params?.domain !== undefined ? { domain: params.domain } : {}),
    ...(params?.keywords !== undefined ? { keywords: params.keywords } : {}),
    ...(params?.customInstructions !== undefined ? { customInstructions: params.customInstructions } : {})
  };
  const projectId = params?.projectId || null;
  const startTime = Date.now();
  const resolvedDomain = typeof resolvedPreferences.domain === 'string' ? resolvedPreferences.domain.trim() : '';
  const resolvedKeywords = Array.isArray(resolvedPreferences.keywords) ? resolvedPreferences.keywords : [];

  const expansion = expandSearchTerms(resolvedTopic, resolvedQuestion, resolvedDomain, resolvedKeywords);
  const query = resolvedTopic;
  const preferredSources =
    Array.isArray(resolvedPreferences.preferredSources) && resolvedPreferences.preferredSources.length > 0
      ? resolvedPreferences.preferredSources
      : ['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref'];
  const papersRequired = Number(resolvedPreferences.papersRequired) || 6;

  const sourceAttribution = {};
  const sourcesSucceeded = [];
  const raw = [];
  const fetchLimit = Math.max(15, Math.ceil(papersRequired * 1.5));

  await Promise.all(
    preferredSources.map(async (src) => {
      try {
        let items = [];
        if (src === 'OpenAlex') {
          items = await searchOpenAlex(query, fetchLimit);
        } else if (src === 'arXiv') {
          items = await searchArxiv(query, fetchLimit);
        } else if (src === 'Semantic Scholar') {
          const s2 = await searchSemanticScholar(query, { limit: fetchLimit });
          if (s2.status !== 'success') throw new Error(s2.error || 'Semantic Scholar error');
          items = s2.papers || [];
        } else if (src === 'Crossref') {
          const cr = await searchCrossref(query, { limit: fetchLimit });
          if (cr.status !== 'success') throw new Error(cr.error || 'Crossref error');
          items = cr.papers || [];
        } else {
          return;
        }
        sourceAttribution[src] = { status: 'success', count: items.length };
        sourcesSucceeded.push(src);
        raw.push(...items);
      } catch (err) {
        sourceAttribution[src] = { status: 'error', count: 0, message: err.message };
      }
    })
  );

  const deduped = deduplicatePapers(raw);
  const filtered = filterPapers(deduped, {
    yearRange: resolvedPreferences.yearRange || [2018, 2026],
    inclusionTerms: resolvedPreferences.inclusionTerms || [],
    exclusionTerms: resolvedPreferences.exclusionTerms || []
  });

  const corpusStats = computeSearchCorpusStats(filtered);
  const scored = filtered.map((p) => {
    const score = calculateRelevanceScore(
      p,
      {
        topic: resolvedTopic,
        question: resolvedQuestion,
        keywords: expansion.generatedKeywords
      },
      corpusStats
    );
    const explanation = generateRelevanceExplanation(
      { ...p, relevance_score: score },
      { topic: resolvedTopic, question: resolvedQuestion }
    );
    return { ...p, relevance_score: score, relevance_explanation: explanation };
  });

  scored.sort((a, b) => (b.relevance_score || 0) - (a.relevance_score || 0));
  const relevantPapers = scored.filter((p) => (p.relevance_score || 0) >= 0.28);
  const finalPapers = relevantPapers.slice(0, papersRequired).map((p, idx) => ({
    ...p,
    paper_id: `rs-paper-${String(idx + 1).padStart(3, '0')}`
  }));

  const output1 = buildModule2Output({
    projectId: projectId || `rs-proj-${Date.now().toString(36)}`,
    topic: resolvedTopic,
    question: resolvedQuestion,
    domain: resolvedDomain || expansion.classifiedDomain || null,
    papers: finalPapers,
    queryExpansion: expansion,
    sourcesQueried: preferredSources,
    filtersApplied: resolvedPreferences
  });
  output1.search_metadata.sources_succeeded = sourcesSucceeded;
  output1.search_metadata.source_attribution = sourceAttribution;
  output1.search_metadata.total_retrieved = raw.length;
  output1.search_metadata.deduplicated_count = deduped.length;
  output1.search_metadata.execution_time_ms = Date.now() - startTime;
  output1.search_metadata.retrieval_status =
    finalPapers.length > 0
      ? 'success'
      : sourcesSucceeded.length > 0
        ? 'empty_matches'
        : 'all_sources_failed';
  return { output1, papers: finalPapers, expansion };
}

const orchestrator = new ResearchOrchestrator({
  storeDir: STORE_DIR,
  searchPapers: searchAdapter
});

function sanitizeExecutionId(rawId) {
  if (!rawId || typeof rawId !== 'string') return null;
  const cleaned = rawId.trim();
  if (!/^[a-zA-Z0-9_-]{3,80}$/.test(cleaned)) return null;
  return cleaned;
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = '';
    req.on('data', (chunk) => {
      raw += chunk;
      if (raw.length > 5 * 1024 * 1024) {
        reject(new Error('Body too large'));
      }
    });
    req.on('end', () => {
      if (!raw.trim()) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch (err) {
        reject(err);
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, status, payload) {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(payload));
}

const server = http.createServer(async (req, res) => {
  const urlObj = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const pathname = urlObj.pathname;
  const method = req.method || 'GET';

  try {
    if (method === 'GET' && pathname === '/health') {
      return sendJson(res, 200, orchestrator.getHealth());
    }

    if (method === 'GET' && pathname === '/executions') {
      const projectId = urlObj.searchParams.get('projectId') || null;
      const limit = Number(urlObj.searchParams.get('limit') || 25);
      return sendJson(res, 200, {
        success: true,
        executions: orchestrator.listExecutions({ projectId, limit })
      });
    }

    if (method === 'POST' && pathname === '/start') {
      const body = await readJsonBody(req);
      const {
        executionId: rawExecId,
        projectId,
        researchTopic,
        researchQuestion = '',
        preferences = {},
        maxRetries = 2,
        autoRetry = false
      } = body;

      let executionId;
      if (rawExecId) {
        executionId = sanitizeExecutionId(rawExecId);
        if (!executionId) {
          return sendJson(res, 400, { success: false, error: 'Invalid executionId format.' });
        }
      }

      const reqCheck = validateOrchestrationRequest({ researchTopic, preferences });
      if (!reqCheck.valid) {
        return sendJson(res, 400, {
          success: false,
          error: 'Invalid orchestration request.',
          details: reqCheck.errors
        });
      }

      const started = orchestrator.startExecution({
        executionId,
        projectId,
        researchTopic: researchTopic.trim(),
        researchQuestion: typeof researchQuestion === 'string' ? researchQuestion.trim() : '',
        preferences: preferences || {},
        maxRetries: Math.min(5, Math.max(0, Number(maxRetries) || 2)),
        autoRetry: Boolean(autoRetry)
      });

      return sendJson(res, 202, {
        success: true,
        executionId: started.executionId,
        state: orchestrator.getPublicSnapshot(started.executionId)
      });
    }

    const match = pathname.match(/^\/executions\/([^/]+)\/(status|logs|result|cancel|retry|resume|stream)$/);
    if (match) {
      const executionId = sanitizeExecutionId(match[1]);
      const action = match[2];
      if (!executionId) {
        return sendJson(res, 400, { success: false, error: 'Invalid executionId.' });
      }

      if (method === 'GET' && action === 'status') {
        const snapshot = orchestrator.getPublicSnapshot(executionId);
        if (!snapshot) return sendJson(res, 404, { success: false, error: 'Execution not found.' });
        return sendJson(res, 200, { success: true, state: snapshot });
      }

      if (method === 'GET' && action === 'logs') {
        const logs = orchestrator.getLogs(executionId);
        if (!logs) return sendJson(res, 404, { success: false, error: 'Execution not found.' });
        return sendJson(res, 200, { success: true, executionId, logs });
      }

      if (method === 'GET' && action === 'result') {
        const result = orchestrator.getResult(executionId);
        if (!result) return sendJson(res, 404, { success: false, error: 'Execution not found.' });
        return sendJson(res, 200, { success: true, result });
      }

      if (method === 'POST' && action === 'cancel') {
        orchestrator.cancelExecution(executionId);
        return sendJson(res, 200, {
          success: true,
          executionId,
          state: orchestrator.getPublicSnapshot(executionId)
        });
      }

      if (method === 'POST' && (action === 'retry' || action === 'resume')) {
        const body = await readJsonBody(req);
        const resExec =
          action === 'retry'
            ? orchestrator.retryExecution(executionId, { autoRetry: Boolean(body.autoRetry) })
            : orchestrator.resumeExecution(executionId, { autoRetry: Boolean(body.autoRetry) });
        return sendJson(res, 202, {
          success: true,
          executionId: resExec.executionId,
          state: orchestrator.getPublicSnapshot(resExec.executionId)
        });
      }

      if (method === 'GET' && action === 'stream') {
        const snapshot = orchestrator.getPublicSnapshot(executionId);
        if (!snapshot) return sendJson(res, 404, { success: false, error: 'Execution not found.' });

        res.writeHead(200, {
          'Content-Type': 'text/event-stream',
          'Cache-Control': 'no-cache',
          Connection: 'keep-alive'
        });

        const sendEvent = (eventName, data) => {
          res.write(`event: ${eventName}\n`);
          res.write(`data: ${JSON.stringify(data)}\n\n`);
        };

        sendEvent('snapshot', { snapshot, logs: orchestrator.getLogs(executionId) || [] });

        if (['COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED'].includes(snapshot.executionStatus)) {
          sendEvent('done', { executionStatus: snapshot.executionStatus });
          return res.end();
        }

        const unsub = orchestrator.subscribe(executionId, (ev) => {
          sendEvent(ev.type, ev.payload);
          if (ev.type === 'done') {
            unsub();
            res.end();
          }
        });
        req.on('close', () => unsub());
        return;
      }
    }

    return sendJson(res, 404, { success: false, error: 'Not found' });
  } catch (err) {
    if (err instanceof DuplicateExecutionError || err.code === 'DUPLICATE_EXECUTION') {
      return sendJson(res, 409, { success: false, error: err.message, code: err.code });
    }
    if (err instanceof OrchestrationExecutionNotFoundError || err.code === 'NOT_FOUND') {
      return sendJson(res, 404, { success: false, error: err.message, code: err.code });
    }
    return sendJson(res, 500, { success: false, error: err.message });
  }
});

const isMainModule =
  typeof process !== 'undefined' &&
  Array.isArray(process.argv) &&
  process.argv[1] &&
  path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);

if (isMainModule) {
  server.listen(PORT, '127.0.0.1', () => {
    console.log(`[OrchestratorAdapter] Listening on http://127.0.0.1:${PORT}`);
  });
}
