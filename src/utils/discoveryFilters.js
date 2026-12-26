/**
 * Pure filtering, sorting, and facet extraction helpers for Module 1 discovered papers.
 */

export const DEFAULT_DISCOVERY_FILTERS = Object.freeze({
  source: 'ALL',
  oa: 'ALL',
  minScore: 0,
  author: '',
  venue: 'ALL',
  yearMin: '',
  yearMax: '',
  sortBy: 'relevance'
});

const IGNORED_AUTHOR_RE = /^(?:Anonymous Scholar|Unknown Author|arXiv Contributor|IEEE Author)$/i;

export function extractUniqueVenues(papers = []) {
  const seen = new Map();
  for (const paper of Array.isArray(papers) ? papers : []) {
    const raw = String(paper?.venue || '').trim();
    if (!raw) continue;
    const key = raw.toLowerCase();
    if (!seen.has(key)) {
      seen.set(key, raw);
    }
  }
  return Array.from(seen.values()).sort((a, b) => a.localeCompare(b));
}

export function extractYearBounds(papers = []) {
  const years = [];
  for (const paper of Array.isArray(papers) ? papers : []) {
    const yr = Number(paper?.year);
    if (Number.isInteger(yr) && yr >= 1800 && yr <= 2100) {
      years.push(yr);
    }
  }
  if (years.length === 0) return { min: null, max: null };
  return {
    min: Math.min(...years),
    max: Math.max(...years)
  };
}

export function countActiveDiscoveryFilters(filters = {}) {
  let count = 0;
  if (filters.source && filters.source !== 'ALL') count += 1;
  if (filters.oa && filters.oa !== 'ALL') count += 1;
  if (Number(filters.minScore) > 0) count += 1;
  if (String(filters.author || '').trim()) count += 1;
  if (filters.venue && filters.venue !== 'ALL') count += 1;
  if (filters.yearMin !== '' && filters.yearMin !== null && filters.yearMin !== undefined) count += 1;
  if (filters.yearMax !== '' && filters.yearMax !== null && filters.yearMax !== undefined) count += 1;
  return count;
}

export function filterAndSortPapers(papers = [], rawFilters = {}) {
  const filters = { ...DEFAULT_DISCOVERY_FILTERS, ...rawFilters };
  let result = Array.isArray(papers) ? [...papers] : [];

  if (filters.source && filters.source !== 'ALL') {
    result = result.filter((p) => p?.source === filters.source);
  }

  if (filters.oa === 'OA_ONLY') {
    result = result.filter(
      (p) =>
        p?.open_access_status === 'gold' ||
        p?.open_access_status === 'green' ||
        p?.open_access_status === 'hybrid' ||
        p?.open_access_status === 'bronze' ||
        p?.full_text_status === 'available'
    );
  } else if (filters.oa === 'PDF_ONLY') {
    result = result.filter((p) => Boolean(p?.pdf_url));
  }

  const minScore = Number(filters.minScore) || 0;
  if (minScore > 0) {
    result = result.filter((p) => (Number(p?.relevance_score) || 0) >= minScore);
  }

  const authorQuery = String(filters.author || '').trim().toLowerCase();
  if (authorQuery) {
    result = result.filter((p) => {
      const authors = Array.isArray(p?.authors) ? p.authors : [];
      return authors.some((a) => {
        const clean = String(a || '').trim();
        return clean && !IGNORED_AUTHOR_RE.test(clean) && clean.toLowerCase().includes(authorQuery);
      });
    });
  }

  if (filters.venue && filters.venue !== 'ALL') {
    const venueTarget = String(filters.venue).trim().toLowerCase();
    result = result.filter((p) => String(p?.venue || '').trim().toLowerCase() === venueTarget);
  }

  const parsedYearMin =
    filters.yearMin !== '' && filters.yearMin !== null && filters.yearMin !== undefined
      ? Number(filters.yearMin)
      : NaN;
  if (Number.isFinite(parsedYearMin) && parsedYearMin > 0) {
    result = result.filter((p) => {
      const yr = Number(p?.year);
      return Number.isFinite(yr) && yr >= parsedYearMin;
    });
  }

  const parsedYearMax =
    filters.yearMax !== '' && filters.yearMax !== null && filters.yearMax !== undefined
      ? Number(filters.yearMax)
      : NaN;
  if (Number.isFinite(parsedYearMax) && parsedYearMax > 0) {
    result = result.filter((p) => {
      const yr = Number(p?.year);
      return Number.isFinite(yr) && yr <= parsedYearMax;
    });
  }

  const sortBy = filters.sortBy || 'relevance';
  result.sort((a, b) => {
    if (sortBy === 'relevance') {
      return (Number(b?.relevance_score) || 0) - (Number(a?.relevance_score) || 0);
    }
    if (sortBy === 'year_desc') {
      return (Number(b?.year) || 0) - (Number(a?.year) || 0);
    }
    if (sortBy === 'year_asc') {
      return (Number(a?.year) || 0) - (Number(b?.year) || 0);
    }
    if (sortBy === 'citations') {
      return (Number(b?.citation_count) || 0) - (Number(a?.citation_count) || 0);
    }
    if (sortBy === 'title') {
      return String(a?.title || '').localeCompare(String(b?.title || ''));
    }
    return 0;
  });

  return result;
}
