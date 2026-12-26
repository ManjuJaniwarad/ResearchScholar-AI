import test from 'node:test';
import assert from 'node:assert/strict';
import {
  normalizeTitle,
  normalizeDoi,
  normalizeAuthors,
  deduplicatePapers,
  filterPapers,
  expandSearchTerms,
  calculateRelevanceScore,
  validateModule2Schema,
  buildModule2Output,
  isGenuineAbstract,
  classifyContentAvailability
} from './academicSearchEngine.js';
import { searchAdapter } from '../../backend/adapters/orchestrator_node_adapter.mjs';
import { executeAcademicSearch } from '../services/academicApi.js';

test('normalizeTitle cleans punctuation, casing and extra spaces', () => {
  const raw = '  Attention Is All You Need! A Novel Transformer: Architecture?  ';
  const norm = normalizeTitle(raw);
  assert.equal(norm, 'attention is all you need a novel transformer architecture');
});

test('normalizeDoi extracts clean DOI substring', () => {
  assert.equal(normalizeDoi('https://doi.org/10.1145/3318464.3389700'), '10.1145/3318464.3389700');
  assert.equal(normalizeDoi('doi: 10.1038/s41586-020-2649-2 '), '10.1038/s41586-020-2649-2');
  assert.equal(normalizeDoi('invalid-doi-format'), null);
});

test('normalizeAuthors handles strings, arrays, OpenAlex objects, and Crossref objects', () => {
  const openAlexAuthors = [
    { author: { display_name: 'Vaswani, Ashish' } },
    { author: { display_name: 'Noam Shazeer' } }
  ];
  const names = normalizeAuthors(openAlexAuthors);
  assert.deepEqual(names, ['Vaswani, Ashish', 'Noam Shazeer']);

  const crossrefAuthors = [
    { given: 'Geoffrey', family: 'Hinton' }
  ];
  assert.deepEqual(normalizeAuthors(crossrefAuthors), ['Geoffrey Hinton']);

  assert.deepEqual(normalizeAuthors('Alice Smith and Bob Jones'), ['Alice Smith', 'Bob Jones']);
});

test('deduplicatePapers removes duplicate DOIs and near-identical titles', () => {
  const papers = [
    {
      paper_id: 'p1',
      title: 'Attention Is All You Need',
      doi: '10.5555/3295222.3295349',
      year: 2017
    },
    {
      paper_id: 'p2',
      title: 'Attention Is All You Need (Extended Edition)',
      doi: '10.5555/3295222.3295349', // duplicate DOI
      year: 2017
    },
    {
      paper_id: 'p3',
      title: 'Attention Is All You Need', // duplicate title
      doi: null,
      year: 2017
    },
    {
      paper_id: 'p4',
      title: 'BERT: Pre-training of Deep Bidirectional Transformers',
      doi: '10.18653/v1/N19-1423',
      year: 2019
    }
  ];

  const deduped = deduplicatePapers(papers);
  assert.equal(deduped.length, 2);
  assert.equal(deduped[0].paper_id, 'p1');
  assert.equal(deduped[1].paper_id, 'p4');
});

test('filterPapers enforces year range, inclusion, and exclusion rules', () => {
  const papers = [
    { title: 'Deep Neural Networks in Healthcare', year: 2023, abstract: 'Explores hospital diagnosis...' },
    { title: 'Early Neural Networks', year: 2010, abstract: 'Historical survey...' },
    { title: 'Quantum Neural Networks', year: 2024, abstract: 'Hardware qubits and gates...' },
    { title: 'Computer Vision Healthcare Survey', year: 2022, abstract: 'Vision transformers for MRI...' }
  ];

  // Year filter
  const modern = filterPapers(papers, { yearRange: [2020, 2025] });
  assert.equal(modern.length, 3);

  // Exclusion filter
  const noQuantum = filterPapers(papers, { exclusionTerms: ['quantum'] });
  assert.equal(noQuantum.length, 3);
  assert.ok(!noQuantum.some(p => p.title.includes('Quantum')));

  // Inclusion filter
  const healthcareOnly = filterPapers(papers, { inclusionTerms: ['healthcare'] });
  assert.equal(healthcareOnly.length, 2);
});

test('expandSearchTerms produces keywords, synonyms and Boolean query variations', () => {
  const expansion = expandSearchTerms(
    'Transformer Architectures for Long-Context Reasoning',
    'How do linear attention mechanisms scale context length?',
    'Computer Science / AI',
    ['efficiency', 'scaling']
  );

  assert.ok(expansion.generatedKeywords.length >= 3);
  assert.ok(expansion.searchQueries.length >= 2);
  assert.ok(expansion.searchQueries.some(q => q.includes('AND') || q.includes('Transformer')));
});

test('calculateRelevanceScore gives high scores to matching titles and abstracts', () => {
  const paper = {
    title: 'Linear Attention Mechanisms for Efficient Long-Context Transformers',
    abstract: 'We scale context lengths up to 1M tokens using novel linear attention formulations with sub-quadratic complexity.',
    keywords: ['linear attention', 'long context', 'transformers'],
    year: 2024,
    citation_count: 320
  };

  const score = calculateRelevanceScore(paper, {
    topic: 'Long-Context Transformer Attention',
    question: 'How to scale attention mechanisms linearly?'
  });

  assert.ok(score >= 0.85);
  assert.ok(score <= 1.0);
});

test('validateModule2Schema detects valid and invalid Output 1 objects', () => {
  const invalidOutput = {
    schema_version: '1.0.0',
    // missing project_id and research_topic
  };
  const resInvalid = validateModule2Schema(invalidOutput);
  assert.equal(resInvalid.valid, false);
  assert.ok(resInvalid.errors.length >= 2);

  const samplePapers = [
    {
      paper_id: 'rs-paper-001',
      title: 'Attention Is All You Need',
      authors: ['Ashish Vaswani', 'Noam Shazeer'],
      year: 2017,
      doi: '10.5555/3295222.3295349',
      abstract: 'The dominant sequence transduction models are based on complex recurrent or convolutional neural networks...',
      source: 'arXiv',
      verified_source_url: 'https://arxiv.org/abs/1706.03762',
      open_access_status: 'gold',
      full_text_status: 'available',
      pdf_url: 'https://arxiv.org/pdf/1706.03762.pdf',
      relevance_score: 0.98,
      relevance_explanation: 'Foundational paper introducing the Transformer architecture.'
    }
  ];

  const validOutput = buildModule2Output({
    topic: 'Transformer Attention',
    question: 'What is self-attention?',
    papers: samplePapers
  });

  const resValid = validateModule2Schema(validOutput);
  assert.equal(resValid.valid, true);
  assert.equal(resValid.errors.length, 0);
  assert.equal(resValid.paperCount, 1);
});

test('isGenuineAbstract rejects synthetic fallback strings and buildModule2Output preserves missing abstracts as null', () => {
  assert.equal(isGenuineAbstract('Scholarly work published in NeurIPS (2024).'), false);
  assert.equal(isGenuineAbstract('Indexed publication via Crossref registry.'), false);
  assert.equal(isGenuineAbstract('Abstract indexed in Semantic Scholar database.'), false);
  assert.equal(isGenuineAbstract('IEEE indexed research paper.'), false);
  assert.equal(isGenuineAbstract('Abstract unavailable from the publisher index.'), false);
  assert.equal(isGenuineAbstract(null), false);
  assert.equal(isGenuineAbstract('   '), false);
  assert.equal(isGenuineAbstract('We evaluate gradient compression across 12 clinical sites.'), true);

  assert.equal(classifyContentAvailability(null).content_availability_status, 'unavailable');
  assert.equal(
    classifyContentAvailability({ title: 'Metadata Paper', abstract: null }).content_availability_status,
    'metadata_only'
  );
  assert.equal(
    classifyContentAvailability({ title: 'Abstract Paper', abstract: 'Real abstract text for study.' }).content_availability_status,
    'actual_abstract'
  );
  assert.equal(
    classifyContentAvailability({
      title: 'Full Text Without Abstract',
      abstract: null,
      pages: [{ pageNumber: 1, text: '1. Introduction\nFull paper content discussing experimental results across clinical benchmarks with rigorous evaluation metrics.' }]
    }).content_availability_status,
    'full_text'
  );

  const out1 = buildModule2Output({
    topic: 'Test Null Abstract Handling',
    papers: [
      {
        paper_id: 'rs-null-1',
        title: 'Metadata Only Study',
        authors: ['A. Author'],
        year: 2024,
        doi: '10.1000/meta.only',
        abstract: 'Scholarly work published in Nature.',
        source: 'OpenAlex',
        verified_source_url: 'https://doi.org/10.1000/meta.only'
      }
    ]
  });

  assert.equal(out1.papers[0].abstract, null);
  assert.equal(out1.papers[0].abstract_available, false);
  assert.equal(out1.papers[0].content_availability_status, 'metadata_only');
  assert.equal(validateModule2Schema(out1).valid, true);
});

test('single-term topic relevance caps mismatched papers and empty query scores zero', () => {
  const offTopicPaper = {
    title: 'Soil Moisture Dynamics in Rainfed Maize Plots',
    abstract: 'Evaluates irrigation scheduling across agricultural corn fields.',
    keywords: ['agriculture', 'soil'],
    year: 2024,
    citation_count: 50
  };
  const scoreMismatch = calculateRelevanceScore(offTopicPaper, { topic: 'Quantum' });
  assert.ok(scoreMismatch <= 0.16, `Expected <= 0.16 for single-term off-topic match, got ${scoreMismatch}`);

  const emptyScore = calculateRelevanceScore(offTopicPaper, { topic: '   ', question: '' });
  assert.equal(emptyScore, 0);
});

test('buildModule2Output and validateModule2Schema preserve null year, empty authors, and null URL without fabrications', () => {
  const out = buildModule2Output({
    topic: 'Perovskite Stability',
    papers: [
      {
        paper_id: 'no-year-01',
        title: 'Stability of Lead-Free Perovskite Films',
        authors: [],
        year: null,
        abstract: 'Film stability evaluated under humidity cycling.',
        source: 'Crossref',
        verified_source_url: null
      }
    ]
  });
  assert.equal(out.papers[0].year, null);
  assert.deepEqual(out.papers[0].authors, []);
  assert.equal(out.papers[0].verified_source_url, null);
  assert.equal(out.papers[0].relevance_score, null);
  assert.equal(validateModule2Schema(out).valid, true);
  assert.deepEqual(normalizeAuthors('Alexander Hamilton and Thomas Jefferson'), ['Alexander Hamilton', 'Thomas Jefferson']);
});

test('executeAcademicSearch and orchestrator searchAdapter reject blank topics and propagate flat parameters without fake metadata', async () => {
  await assert.rejects(() => executeAcademicSearch({ topic: '   ' }), /required/i);
  await assert.rejects(() => searchAdapter({ topic: '  ' }), /required/i);

  const originalFetch = global.fetch;
  global.fetch = async (url) => {
    const sUrl = String(url);
    if (sUrl.includes('openalex.org')) {
      return {
        ok: true,
        json: async () => ({
          results: [
            {
              id: 'https://openalex.org/W9001',
              display_name: 'Quantum Error Correction with Surface Codes',
              publication_year: null,
              doi: null,
              abstract_inverted_index: { Surface: [0], codes: [1], suppress: [2], logical: [3], errors: [4], in: [5], quantum: [6], hardware: [7] },
              authorships: [],
              open_access: { is_oa: true, oa_status: 'gold' },
              primary_location: { landing_page_url: 'https://openalex.org/W9001' }
            },
            {
              id: 'https://openalex.org/W9002',
              display_name: 'Unrelated Medieval Ceramic Pottery',
              publication_year: 2022,
              abstract_inverted_index: { Pottery: [0], kilns: [1], in: [2], europe: [3] },
              authorships: [{ author: { display_name: 'M. Potter' } }],
              open_access: { is_oa: false },
              primary_location: { landing_page_url: 'https://openalex.org/W9002' }
            }
          ]
        })
      };
    }
    return { ok: true, text: async () => '<feed></feed>', json: async () => ({ message: { items: [] }, data: [] }) };
  };

  try {
    const res = await searchAdapter({
      topic: 'Quantum Error Correction',
      question: 'How do surface codes reduce logical errors?',
      preferredSources: ['OpenAlex'],
      papersRequired: 3,
      yearRange: [2018, 2026]
    });
    assert.equal(res.output1.research_topic, 'Quantum Error Correction');
    assert.equal(res.output1.research_question, 'How do surface codes reduce logical errors?');
    assert.equal(res.papers.length, 1, 'Off-topic pottery paper must not be padded to satisfy papersRequired');
    assert.equal(res.papers[0].year, null, 'Missing publication year must stay null');
    assert.deepEqual(res.papers[0].authors, [], 'Missing authors must stay empty');
    assert.equal(res.papers[0].venue, null, 'Missing venue must stay null');
  } finally {
    global.fetch = originalFetch;
  }
});
