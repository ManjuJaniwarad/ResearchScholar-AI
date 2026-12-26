import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_DISCOVERY_FILTERS,
  extractUniqueVenues,
  extractYearBounds,
  countActiveDiscoveryFilters,
  filterAndSortPapers
} from './discoveryFilters.js';

const SAMPLE_PAPERS = [
  {
    paper_id: 'P1',
    title: 'Alpha Transformers for Clinical Notes',
    authors: ['Alice Smith', 'Bob Jones'],
    venue: 'NeurIPS',
    year: 2024,
    source: 'OpenAlex',
    open_access_status: 'gold',
    pdf_url: 'https://example.org/p1.pdf',
    relevance_score: 0.94,
    citation_count: 42
  },
  {
    paper_id: 'P2',
    title: 'Beta Federated Learning Benchmarks',
    authors: ['Carla Diaz'],
    venue: 'ICML',
    year: 2022,
    source: 'arXiv',
    open_access_status: 'green',
    pdf_url: 'https://arxiv.org/pdf/2201.0001.pdf',
    relevance_score: 0.82,
    citation_count: 110
  },
  {
    paper_id: 'P3',
    title: 'Gamma Graph Retrieval Survey',
    authors: ['David Kim', 'Anonymous Scholar'],
    venue: 'IEEE Transactions on Knowledge',
    year: 2020,
    source: 'Crossref',
    open_access_status: 'closed',
    pdf_url: null,
    relevance_score: 0.71,
    citation_count: 15
  }
];

test('extractUniqueVenues returns deduplicated sorted venue names', () => {
  const venues = extractUniqueVenues([
    ...SAMPLE_PAPERS,
    { paper_id: 'P4', venue: 'neurips' },
    { paper_id: 'P5', venue: '' }
  ]);
  assert.deepEqual(venues, ['ICML', 'IEEE Transactions on Knowledge', 'NeurIPS']);
});

test('extractYearBounds finds min and max years cleanly', () => {
  assert.deepEqual(extractYearBounds(SAMPLE_PAPERS), { min: 2020, max: 2024 });
  assert.deepEqual(extractYearBounds([]), { min: null, max: null });
});

test('filterAndSortPapers filters by author substring, ignoring placeholder authors', () => {
  const aliceHits = filterAndSortPapers(SAMPLE_PAPERS, { author: 'alice' });
  assert.deepEqual(aliceHits.map((p) => p.paper_id), ['P1']);

  const placeholderHits = filterAndSortPapers(SAMPLE_PAPERS, { author: 'Anonymous' });
  assert.equal(placeholderHits.length, 0);
});

test('filterAndSortPapers filters by venue and year range simultaneously', () => {
  const res = filterAndSortPapers(SAMPLE_PAPERS, {
    venue: 'ICML',
    yearMin: '2021',
    yearMax: '2023'
  });
  assert.deepEqual(res.map((p) => p.paper_id), ['P2']);

  const rangeOnly = filterAndSortPapers(SAMPLE_PAPERS, { yearMin: 2022 });
  assert.deepEqual(rangeOnly.map((p) => p.paper_id), ['P1', 'P2']);
});

test('filterAndSortPapers sorts by citations and title properly', () => {
  const byCitations = filterAndSortPapers(SAMPLE_PAPERS, { sortBy: 'citations' });
  assert.deepEqual(byCitations.map((p) => p.paper_id), ['P2', 'P1', 'P3']);

  const byTitle = filterAndSortPapers(SAMPLE_PAPERS, { sortBy: 'title' });
  assert.deepEqual(byTitle.map((p) => p.paper_id), ['P1', 'P2', 'P3']);
});

test('countActiveDiscoveryFilters counts only active filters beyond defaults', () => {
  assert.equal(countActiveDiscoveryFilters(DEFAULT_DISCOVERY_FILTERS), 0);
  assert.equal(
    countActiveDiscoveryFilters({
      ...DEFAULT_DISCOVERY_FILTERS,
      author: 'Smith',
      venue: 'NeurIPS',
      yearMin: 2021
    }),
    3
  );
});
