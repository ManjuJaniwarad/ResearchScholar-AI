import test from 'node:test';
import assert from 'node:assert/strict';

import {
  normalizeOutput3Report,
  isSpeculativeGap,
  isUnverifiedCandidateGap,
  isEvidenceSupportedGap
} from './output3Normalizer.js';
import {
  normalizeObservations,
  clusterObservations,
  detectContradictionsAndTensions,
  formulateCandidateGaps,
  buildFinalGapReport
} from './researchGapEngine.js';
import {
  buildAcademicReportDocumentModel,
  generateMarkdownReport
} from './academicReportFormatter.js';
import { generateDocxBlob, generatePdfBlob } from './reportExportEngine.js';
import {
  evaluateReportValidation,
  PROVENANCE_CLASSIFICATIONS
} from './reportValidationEngine.js';

test('normalizeOutput3Report converts Python Output 3 Dict/snake_case structures, enforces 3-way gap taxonomy, preserves linked_gap_ids, and normalizes n.d.', () => {
  const pythonOutput3 = {
    schema_version: '3.0.0',
    project_id: 'py-sync-01',
    research_topic: 'eeg',
    research_question: 'How does domain shift degrade eeg decoding?',
    corpus_coverage: {
      totalPapers: 2,
      fullTextCount: 1,
      abstractOnlyCount: 1,
      totalEvidenceClaims: 1,
      publicationYearSpan: 'Unspecified',
      domainsRepresented: ['Neural Engineering']
    },
    papers_analysed: [
      {
        paper_id: 'eeg-1',
        title: 'Cross-Subject EEG Transformer',
        authors: [],
        year: null,
        document_status: 'full_text',
        objective: 'Decode motor imagery across subjects.',
        methodology_summary: 'Spatial-temporal transformer trained on BCI IV-2a.',
        key_algorithms: ['EEG-Transformer'],
        primary_dataset: 'BCI Competition IV-2a',
        evaluation_metrics: ['Accuracy'],
        reported_performance: '78.4% cross-subject accuracy',
        reported_limitations_count: 1
      },
      {
        paper_id: 'eeg-2',
        title: 'Abstract-Only Calibration Study',
        authors: [],
        year: null,
        document_status: 'abstract_only',
        objective: 'Evaluate session transfer.',
        methodology: 'Riemannian geometry baseline.',
        algorithms: ['MDM'],
        primary_dataset: 'Not reported',
        metrics: ['Kappa'],
        reported_performance: 'Not reported',
        reported_limitations_count: 1
      }
    ],
    evidence_strength_ratings: {
      'gap-001': { strength: 'moderate', supporting_paper_count: 1, excerpt_count: 1, rationale: '1 full-text excerpt verified.' },
      'gap-002': { strength: 'weak', supporting_paper_count: 1, excerpt_count: 0, rationale: '0 excerpts confirmed.' },
      'gap-003': { strength: 'speculative', supporting_paper_count: 1, excerpt_count: 0, rationale: 'Future work suggestion.' }
    },
    cross_paper_tensions: [
      {
        id: 't-1',
        conflict_type: 'Different Evaluation Metrics',
        topic: 'Metric Divergence',
        paper_ids: ['eeg-1', 'eeg-2'],
        observation_a: 'Uses Accuracy on BCI IV-2a.',
        observation_b: 'Uses Cohen Kappa.',
        comparability_basis: 'Distinct evaluation metrics',
        implication: 'Direct numeric ranking is not comparable.'
      }
    ],
    candidate_research_gaps: [
      {
        gap_id: 'gap-001',
        title: 'Subject-Shift Calibration Gap',
        gap_category: 'Evidence-Supported Gap',
        is_speculative: false,
        description: 'Cross-subject covariate shift degrades transfer.',
        affected_paper_ids: ['eeg-1'],
        supporting_evidence: [
          {
            paper_id: 'eeg-1',
            finding: 'Limitations',
            page: 5,
            section: 'Discussion',
            excerpt: 'Accuracy drops significantly across unseen test subjects without calibration.'
          }
        ],
        evidence_strength: 'moderate',
        evidence_strength_label: 'Moderate evidence',
        proposed_research_questions: ['How can unsupervised test-time calibration mitigate cross-subject EEG drift?'],
        proposed_objectives: ['Benchmark test-time calibration on BCI IV-2a.']
      },
      {
        gap_id: 'gap-002',
        title: 'Session Drift Candidate',
        gap_category: 'Unverified Candidate (Requires Review)',
        // Legacy bug payload with is_speculative: true MUST be coerced to false
        is_speculative: true,
        description: 'Multi-session drift unconfirmed by full-text excerpt.',
        affected_paper_ids: ['eeg-2'],
        supporting_evidence: [],
        evidence_strength: 'weak',
        proposed_research_questions: ['Preliminary: Does session drift affect Riemannian classifiers?'],
        proposed_objectives: ['Audit session drift in full-text protocols.']
      },
      {
        gap_id: 'gap-003',
        title: 'Self-Supervised Foundation EEG Direction',
        gap_category: 'Speculative Opportunity',
        is_speculative: true,
        description: 'Authors suggest pretraining larger self-supervised models.',
        affected_paper_ids: ['eeg-1'],
        supporting_evidence: [],
        evidence_strength: 'speculative',
        future_research_direction: 'Pretrain self-supervised encoders on multi-center EEG.',
        proposed_research_questions: ['Can self-supervised pretraining improve unseen-subject generalization?'],
        proposed_objectives: ['Explore contrastive pretraining on public EEG corpora.']
      }
    ],
    supporting_evidence: [
      {
        gap_id: 'gap-001',
        paper_id: 'eeg-1',
        excerpt: 'Accuracy drops significantly across unseen test subjects without calibration.',
        page: 5
      },
      {
        gap_id: 'gap-099',
        paper_id: 'eeg-1',
        excerpt: 'Accuracy drops significantly across unseen test subjects without calibration.',
        page: 5
      }
    ]
  };

  const normalized = normalizeOutput3Report(pythonOutput3);
  assert.ok(normalized);
  assert.equal(normalized.corpus_coverage.publicationYearSpan, 'n.d.');
  assert.equal(Array.isArray(normalized.evidence_strength_ratings), true);
  assert.equal(normalized.evidence_strength_ratings.length, 3);
  assert.equal(normalized.evidence_strength_ratings[0].gap_id, 'gap-001');
  assert.equal(normalized.evidence_strength_ratings[0].code, 'moderate');

  // Snake_case -> camelCase compatibility
  assert.equal(normalized.papers_analysed[1].methodology_summary, 'Riemannian geometry baseline.');
  assert.deepEqual(normalized.papers_analysed[1].key_algorithms, ['MDM']);
  assert.deepEqual(normalized.papers_analysed[1].evaluation_metrics, ['Kappa']);
  assert.equal(normalized.cross_paper_tensions[0].conflictType, 'Different Evaluation Metrics');
  assert.deepEqual(normalized.cross_paper_tensions[0].paperIds, ['eeg-1', 'eeg-2']);

  // 3-way separation enforcement & legacy coercion
  const g1 = normalized.candidate_research_gaps[0];
  const g2 = normalized.candidate_research_gaps[1];
  const g3 = normalized.candidate_research_gaps[2];
  assert.equal(isEvidenceSupportedGap(g1), true);
  assert.equal(isUnverifiedCandidateGap(g2), true);
  assert.equal(g2.is_speculative, false);
  assert.ok(g2.verification_warning && g2.verification_warning.includes('Unverified Candidate'));
  assert.equal(isSpeculativeGap(g3), true);

  assert.equal(normalized.gap_breakdown.evidence_supported_count, 1);
  assert.equal(normalized.gap_breakdown.unverified_candidates_count, 1);
  assert.equal(normalized.gap_breakdown.speculative_count, 1);
  assert.equal(normalized.gap_breakdown.speculative_opportunities_count, 1);

  // Deduplicated evidence ledger preserves linked_gap_ids across multiple gaps
  assert.equal(normalized.supporting_evidence.length, 1);
  assert.deepEqual(normalized.supporting_evidence[0].linked_gap_ids, ['gap-001', 'gap-099']);
});

test('Short 2-3 character lowercase topics ("llm", "rag") match relevant papers in JS gap engine without false-positive padding', () => {
  const shortTopicCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-short-rag',
    research_topic: 'rag',
    research_question: 'What limits rag faithfulness in clinical QA?',
    analyses: [
      {
        paper_id: 'rag-1',
        title: 'Evaluating RAG Faithfulness Under Multi-Hop Retrieval',
        authors: [],
        year: null,
        document_status: 'full_text',
        objective: 'Measure retrieval-augmented generation faithfulness across medical QA.',
        methodology: 'BM25 + dense RAG pipeline with human citation audit.',
        algorithms: ['RAG', 'BM25'],
        dataset: { name: 'MedQA-RAG', size: '1,200 queries', domain: 'Biomedical NLP' },
        evaluation_metrics: ['Faithfulness'],
        reported_results: ['Dense RAG achieved 0.71 citation faithfulness.'],
        limitations: ['Retriever chunking boundaries omit critical clinical dosage qualifiers and cause unsupported claims.'],
        future_work: ['Explore dynamic sentence-window RAG chunking.'],
        evidence: [
          {
            paper_id: 'rag-1',
            finding: 'Limitations',
            page: 7,
            section: 'Limitations',
            excerpt: 'Retriever chunking boundaries omit critical clinical dosage qualifiers and cause unsupported claims.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'off-1',
        title: 'Concrete Bridge Corrosion Modeling',
        authors: [],
        year: null,
        document_status: 'full_text',
        objective: 'Predict concrete rebar corrosion rate.',
        methodology: 'Finite element mesh over bridge piers.',
        algorithms: ['FEM'],
        dataset: { name: 'Highway Pier Logs', size: '50 spans', domain: 'Civil Engineering' },
        evaluation_metrics: ['RMSE'],
        reported_results: ['RMSE of 0.14 mm/year.'],
        limitations: ['Salt spray measurement noise limits calibration of rebar corrosion models.'],
        future_work: [],
        evidence: [
          {
            paper_id: 'off-1',
            finding: 'Limitations',
            page: 4,
            section: 'Discussion',
            excerpt: 'Salt spray measurement noise limits calibration of rebar corrosion models.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(shortTopicCorpus.analyses);
  const clusters = clusterObservations(norm, shortTopicCorpus.analyses);
  const tensions = detectContradictionsAndTensions(shortTopicCorpus.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, shortTopicCorpus.analyses, shortTopicCorpus.research_topic, tensions);
  const report = buildFinalGapReport(shortTopicCorpus, gaps, clusters, tensions, norm);

  assert.ok(gaps.some(g => g.affected_paper_ids.includes('rag-1')), 'Expected short topic "rag" to match rag-1');
  assert.equal(gaps.some(g => g.affected_paper_ids.includes('off-1')), false, 'Off-topic civil engineering paper must be excluded');
  assert.equal(report.corpus_coverage.publicationYearSpan, 'n.d.');
});

test('3-way Academic Report Formatter, DOCX/PDF/Markdown Exports, and Validation Engine remain consistent with n.d. and Unverified Disclosure', async () => {
  const reportPayload = normalizeOutput3Report({
    schema_version: '3.0.0',
    project_id: 'rs-3way-e2e',
    research_topic: 'llm',
    research_question: 'How reliable is llm tool invocation?',
    corpus_coverage: {
      totalPapers: 1,
      fullTextCount: 1,
      abstractOnlyCount: 0,
      totalEvidenceClaims: 1,
      publicationYearSpan: 'Unspecified',
      domainsRepresented: ['Software Engineering']
    },
    papers_analysed: [
      {
        paper_id: 'llm-1',
        title: 'Tool Calling Reliability in Small LLMs',
        authors: [],
        year: null,
        document_status: 'full_text',
        objective: 'Benchmark llm JSON tool schema adherence.',
        methodology_summary: 'Evaluated structured JSON tool calls across 300 API schemas.',
        key_algorithms: ['LLM-ToolFormer'],
        primary_dataset: 'ToolBench-Lite',
        evaluation_metrics: ['Schema Pass Rate'],
        reported_performance: '81.2% pass rate',
        reported_limitations_count: 2
      }
    ],
    candidate_research_gaps: [
      {
        gap_id: 'gap-001',
        title: 'Nested Schema Failure in LLM Tool Calling',
        gap_category: 'Evidence-Supported Gap',
        is_speculative: false,
        description: 'Nested object parameters frequently trigger schema violations.',
        affected_paper_ids: ['llm-1'],
        supporting_evidence: [
          {
            paper_id: 'llm-1',
            finding: 'Limitations',
            page: 4,
            section: 'Error Analysis',
            excerpt: 'Nested JSON arguments caused 68% of schema validation failures during multi-step llm tool execution.'
          }
        ],
        evidence_strength: 'moderate',
        evidence_strength_label: 'Moderate evidence',
        proposed_research_questions: ['How do constrained decoding grammars reduce nested llm schema errors?'],
        proposed_objectives: ['Evaluate grammar-constrained decoding on ToolBench-Lite.']
      },
      {
        gap_id: 'gap-002',
        title: 'Multi-Agent Recovery Candidate',
        gap_category: 'Unverified Candidate (Requires Review)',
        is_speculative: false,
        description: 'Retry latency under multi-agent recovery lacks directly linked excerpt.',
        affected_paper_ids: ['llm-1'],
        supporting_evidence: [],
        evidence_strength: 'weak',
        evidence_strength_label: 'Limited evidence',
        proposed_research_questions: ['Preliminary: Does automated retry bounding reduce multi-agent latency?'],
        proposed_objectives: ['Verify retry latency bottlenecks in full-text logs.']
      },
      {
        gap_id: 'gap-003',
        title: 'Speculative Speculative Verification Direction',
        gap_category: 'Speculative Opportunity',
        is_speculative: true,
        description: 'Author-proposed future work on formal type-checking verifiers.',
        affected_paper_ids: ['llm-1'],
        supporting_evidence: [],
        evidence_strength: 'speculative',
        evidence_strength_label: 'Speculative opportunity',
        future_research_direction: 'Integrate static type verification before executing llm tool calls.',
        proposed_research_questions: ['Could pre-execution type checkers prevent tool runtime errors?'],
        proposed_objectives: ['Prototype static argument verification for tool APIs.']
      }
    ],
    references: [
      {
        index: 1,
        paper_id: 'llm-1',
        citation_text: '[1] Author(s) not listed, "Tool Calling Reliability in Small LLMs," n.d.',
        document_status: 'full_text',
        verified_evidence_citations: 1
      }
    ]
  });

  const model = buildAcademicReportDocumentModel(reportPayload);
  assert.equal(model.corpusOverview.publicationYearSpan, 'n.d.');
  assert.equal(model.evidenceSupportedGaps.length, 1);
  assert.equal(model.unverifiedCandidates.length, 1);
  assert.equal(model.identifiedResearchGaps.length, 2);
  assert.equal(model.futureResearchDirections.groundedDirections.length, 1);
  assert.equal(model.futureResearchDirections.speculativeOpportunities.length, 1);

  const md = generateMarkdownReport(reportPayload);
  assert.ok(md.includes('**Verification Disclosure:**'));
  assert.ok(md.includes('n.d.'));
  assert.equal(md.includes('Unspecified'), false);

  const docxBlob = await generateDocxBlob(reportPayload);
  assert.ok(docxBlob.size > 1000);
  const pdfBlob = generatePdfBlob(reportPayload);
  assert.ok(pdfBlob.size > 1000);

  const evaluation = evaluateReportValidation(reportPayload);
  const unverifiedClaim = evaluation.claims.find(c => c.gap_id === 'gap-002');
  const specClaim = evaluation.claims.find(c => c.gap_id === 'gap-003');
  assert.ok(unverifiedClaim);
  assert.equal(unverifiedClaim.provenance_classification, 'unverified_requires_review');
  assert.equal(unverifiedClaim.provenance_label, PROVENANCE_CLASSIFICATIONS.unverified_requires_review);
  assert.equal(specClaim.provenance_classification, 'speculative_extrapolation');
});
