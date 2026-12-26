import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import JSZip from 'jszip';

import {
  calculateRelevanceScore,
  computeSearchCorpusStats,
  deduplicatePapers,
  buildModule2Output,
  validateModule2Schema
} from './academicSearchEngine.js';
import {
  validateOutput1Payload,
  validatePdfFile,
  isDomainBackgroundOrSymptomSentence,
  deduplicateSimilarSentences,
  analyzePaperRecord,
  generateCrossPaperSynthesis,
  buildModule3Output,
  validateModule3Schema
} from './paperAnalysisEngine.js';
import {
  validateOutput2Payload,
  normalizeObservations,
  clusterObservations,
  detectContradictionsAndTensions,
  formulateCandidateGaps,
  buildFinalGapReport,
  buildAcademicReportDocumentModel,
  generateMarkdownReport,
  generateDocxBlob,
  generatePdfBlob
} from './researchGapEngine.js';
import { clusterObservationsByTfIdf } from '../ml/index.js';
import {
  createEmptyValidationRecord,
  evaluateReportValidation,
  computeOutput3Fingerprint,
  detectValidationVersionMismatch
} from './reportValidationEngine.js';
import { OrchestrationFileStore } from '../orchestration/orchestrationStore.js';

test('End-to-End Scenario 1: Parkinson\'s disease prediction filters symptom prose & off-topic papers, grounds gaps, validates, and exports 13-section DOCX/PDF', async () => {
  const topic = 'Parkinson\'s disease prediction';
  const queryContext = {
    research_topic: topic,
    research_question: 'What limits generalizable early Parkinson\'s disease prediction across multimodal cohorts?',
    keywords: ['parkinson', 'prediction', 'voice', 'gait', 'validation', 'biomarker']
  };

  const discoveredRaw = [
    {
      paper_id: 'pd-001',
      title: 'Longitudinal Acoustic Biomarkers for Early Parkinson\'s Disease Prediction',
      authors: ['E. Morales', 'T. Nguyen'],
      year: 2024,
      source: 'OpenAlex',
      doi: '10.1001/pd-acoustic-2024-verylongidentifiersegmentfortestingwrapping',
      source_url: 'https://doi.org/10.1001/pd-acoustic-2024-verylongidentifiersegmentfortestingwrapping',
      abstract: 'Patients with Parkinson\'s disease frequently experience anxiety, breathing difficulties, and depression alongside motor deficits. We evaluate gradient boosted acoustic models on 180 speakers using stratified cross-validation. However, our dataset was collected from a single clinical center with a small sample cohort, which limits external generalization across multi-center populations. Future work should validate acoustic biomarkers across diverse multi-center longitudinal cohorts.',
      pages: [
        {
          page: 1,
          text: 'Abstract. Patients with Parkinson\'s disease frequently experience anxiety, breathing difficulties, and depression alongside motor deficits. We propose a multimodal Random Forest and XGBoost pipeline for early Parkinson\'s disease prediction achieving 0.89 ROC-AUC on sustained phonation recordings.'
        },
        {
          page: 6,
          text: 'Limitations. Although cross-validation yielded 0.89 ROC-AUC, our evaluation relies on a small single-center cohort without external multi-center validation, creating overfitting and calibration risks under recording device drift. Future work should validate acoustic biomarkers across diverse multi-center longitudinal cohorts.'
        }
      ],
      document_status: 'full_text',
      content_availability: 'full_text'
    },
    {
      paper_id: 'pd-002',
      title: 'Wearable Gait Sensor Fusion for Parkinson\'s Disease Progression Prediction',
      authors: ['H. Patel', 'K. Suzuki'],
      year: 2025,
      source: 'arXiv',
      doi: '10.48550/arXiv.2501.00412',
      source_url: 'https://arxiv.org/abs/2501.00412',
      abstract: 'Parkinson\'s disease patients exhibit gait freezing and anxiety or depression symptoms during disease progression. We trained a CNN-LSTM gait classifier achieving 91% accuracy on wearable inertial sensors. A key limitation is severe class imbalance across Hoehn-Yahr severity stages and lack of external multi-center validation across heterogeneous sensor hardware. Further studies should standardize multi-center wearable sensor calibration protocols.',
      pages: [
        {
          page: 2,
          text: 'Introduction. Patients with Parkinson\'s disease often suffer anxiety, breathing irregularities, and depression. Our CNN-LSTM model achieves 91% F1-score for early Parkinson\'s disease prediction using inertial measurement units.'
        },
        {
          page: 8,
          text: 'Discussion and Limitations. Severe class imbalance across early Hoehn-Yahr stages and absence of external multi-center validation degrade probability calibration when transferring between wearable sensor vendors. Further studies should standardize multi-center wearable sensor calibration protocols.'
        }
      ],
      document_status: 'full_text',
      content_availability: 'full_text'
    },
    {
      paper_id: 'pd-003',
      title: 'Multimodal MRI and Speech Screening in Prodromal Parkinson\'s Disease Prediction',
      authors: ['L. Rossi'],
      year: 2024,
      source: 'PubMed',
      doi: '10.1093/brain/pd-multimodal-2024',
      source_url: 'https://doi.org/10.1093/brain/pd-multimodal-2024',
      abstract: 'We combine structural MRI and speech acoustics for prodromal Parkinson\'s disease prediction using Ensemble Learning (0.87 Sensitivity & Specificity). However, missing longitudinal follow-up and lack of external multi-center validation restrict clinical deployment. Future work should evaluate standardized longitudinal external validation cohorts.',
      document_status: 'abstract_only',
      content_availability: 'abstract_only'
    },
    {
      paper_id: 'offtopic-999',
      title: 'Solar Desalination Membrane Fouling Mitigation via Graphene Oxide Coatings',
      authors: ['Z. Al-Mansoor'],
      year: 2024,
      source: 'Crossref',
      abstract: 'Membrane distillation desalination efficiency drops due to saline crystal scaling and thermal polarization across porous PTFE layers. Future work should test anti-fouling coatings in hypersaline brines.',
      document_status: 'abstract_only',
      content_availability: 'abstract_only'
    }
  ];

  // Module 1: Relevance Ranking & Output 1 construction
  const corpusStats = computeSearchCorpusStats(discoveredRaw);
  const scored = discoveredRaw.map(p => ({
    ...p,
    relevance_score: calculateRelevanceScore(p, queryContext, corpusStats)
  }));

  const pdScores = scored.filter(p => p.paper_id.startsWith('pd-')).map(p => p.relevance_score);
  const offScore = scored.find(p => p.paper_id === 'offtopic-999').relevance_score;
  assert.ok(Math.min(...pdScores) > offScore, `Expected PD papers (${pdScores}) > off-topic (${offScore})`);
  assert.ok(offScore < 0.28, `Expected completely off-topic paper score < 0.28, got ${offScore}`);

  // Keep mixed batch including off-topic paper into Module 2 -> Module 3 to also test Module 3 topic-relevance gating
  const output1 = buildModule2Output({
    projectId: 'rs-pd-e2e',
    topic,
    researchQuestion: queryContext.research_question,
    papers: scored,
    metadata: { total_discovered: scored.length }
  });
  assert.equal(validateModule2Schema(output1).valid, true);
  assert.equal(validateOutput1Payload(output1).valid, true);

  // Module 2: Paper Analysis (attach parsed PDF pages for full-text papers just as Module 2 PDF ingestion does)
  const fullTextById = new Map(discoveredRaw.filter(r => Array.isArray(r.pages)).map(r => [r.paper_id, r.pages]));
  const analyses = output1.papers.map(p =>
    analyzePaperRecord({
      ...p,
      ...(fullTextById.has(p.paper_id) ? { pages: fullTextById.get(p.paper_id), document_status: 'full_text' } : {})
    })
  );
  const pd1 = analyses.find(a => a.paper_id === 'pd-001');
  const pd2 = analyses.find(a => a.paper_id === 'pd-002');
  const pd3 = analyses.find(a => a.paper_id === 'pd-003');

  // Verify symptom-heavy sentences did NOT leak into limitations
  [pd1, pd2, pd3].forEach(a => {
    const joinedLims = (a.limitations || []).join(' ').toLowerCase();
    assert.equal(/\banxiety\b|\bbreathing\b|\bdepression\b/.test(joinedLims), false, `Symptom leaked into limitations for ${a.paper_id}: ${joinedLims}`);
  });
  assert.equal(pd3.document_status, 'abstract_only');
  assert.ok(pd3.evidence.every(e => e.page === null), 'Abstract-only paper must preserve page: null');
  assert.ok(pd1.evidence.some(e => e.page === 6), 'Full-text paper must preserve actual page number 6');

  const synthesis = generateCrossPaperSynthesis(analyses, topic);
  const output2 = buildModule3Output(output1, analyses, synthesis);
  assert.equal(validateModule3Schema(output2).valid, true);
  assert.equal(validateOutput2Payload(output2).valid, true);

  // Module 3: Gap Analysis & Output 3
  const norm = normalizeObservations(output2.analyses);
  const clusters = clusterObservations(norm, output2.analyses);
  const tensions = detectContradictionsAndTensions(output2.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, output2.analyses, output2.research_topic, tensions);
  const report = buildFinalGapReport(output2, gaps, clusters, tensions, norm);

  assert.equal(report.schema_version, '3.0.0');
  assert.ok(gaps.length >= 2, `Expected >= 2 gaps, got ${gaps.length}`);
  gaps.forEach(g => {
    assert.equal(/anxiety|breathing|depression/i.test(g.title), false, `Symptom leaked into gap title: ${g.title}`);
    assert.equal(/anxiety|breathing|depression/i.test(g.description), false, `Symptom leaked into gap description: ${g.description}`);
    assert.equal(g.affected_paper_ids.includes('offtopic-999'), false, 'Off-topic paper must not contaminate PD gap');
    assert.ok(g.proposed_research_questions.every(rq => rq.endsWith('?')));
  });

  // Report Validation: unreviewed default + manual review does NOT mutate Output 3
  const reportSnapshot = JSON.stringify(report);
  const valRecord = createEmptyValidationRecord(report, 'Dr. Reviewer', { output2Data: output2 });
  const initialEval = evaluateReportValidation(report, valRecord, output2);
  assert.ok(initialEval.claims.length >= 3);
  assert.equal(initialEval.metrics.unreviewedClaims, initialEval.claims.length);
  assert.equal(initialEval.metrics.evidenceSupportRate, null);

  valRecord.claim_verifications[initialEval.claims[0].claim_id] = {
    status: 'supported',
    notes: 'Confirmed on page 6.'
  };
  const updatedEval = evaluateReportValidation(report, valRecord, output2);
  assert.equal(updatedEval.metrics.supportedClaims, 1);
  assert.equal(updatedEval.metrics.evidenceSupportRate, 100);
  assert.equal(JSON.stringify(report), reportSnapshot, 'Validation must never mutate Output 3');

  // 13-Section Exports (Model, Markdown, DOCX, PDF)
  const docModel = buildAcademicReportDocumentModel(report, {
    validationRecord: valRecord,
    evaluatedValidation: updatedEval,
    output2Data: output2
  });
  assert.equal(docModel.tableOfContents.length, 13);
  assert.ok(docModel.evidenceTables.length === gaps.length);

  const md = generateMarkdownReport(report, { validationRecord: valRecord, evaluatedValidation: updatedEval, output2Data: output2 });
  assert.ok(md.includes('## 4. Research Topic and Scope'));
  assert.ok(md.includes('## 8. Evidence Tables for Each Gap'));
  assert.ok(md.includes('## 13. References'));
  assert.equal(/anxiety.*breathing/i.test(md), false);

  const docxBlob = await generateDocxBlob(report, { validationRecord: valRecord, evaluatedValidation: updatedEval, output2Data: output2 });
  const zip = await JSZip.loadAsync(Buffer.from(await docxBlob.arrayBuffer()));
  const docXml = await zip.file('word/document.xml').async('string');
  assert.ok(docXml.includes('4. Research Topic and Scope'));
  assert.ok(docXml.includes('8. Evidence Tables for Each Gap'));
  assert.ok(docXml.includes('13. References'));

  const pdfBlob = generatePdfBlob(report, { validationRecord: valRecord, evaluatedValidation: updatedEval, output2Data: output2 });
  const pdfAscii = Buffer.from(await pdfBlob.arrayBuffer()).toString('latin1');
  assert.ok(pdfAscii.startsWith('%PDF-'));
  assert.ok((pdfAscii.match(/\/Type\s*\/Page\b/g) || []).length >= 4);
});

test('End-to-End Scenario 2: Second completely unrelated domain (Perovskite Solar Cell Encapsulation Stability) runs end-to-end with zero domain hardcoding', async () => {
  const topic = 'Perovskite Solar Cell Encapsulation Stability';
  const output1 = buildModule2Output({
    projectId: 'rs-perovskite-e2e',
    topic,
    researchQuestion: 'What limits long-term damp-heat operational stability in encapsulated perovskite photovoltaics?',
    papers: [
      {
        paper_id: 'pv-001',
        title: 'Polyisobutylene Edge Sealants for Halide Perovskite Solar Modules',
        authors: ['M. Takahashi'],
        year: 2024,
        source: 'OpenAlex',
        abstract: 'Edge sealing with polyisobutylene suppresses moisture ingress during IEC 61215 damp-heat aging. However, outgassing of volatile methylammonium species under 85C thermal stress causes delamination at the encapsulant interface. Future work should develop chemically inert barrier interlayers to prevent thermal delamination.',
        pages: [
          {
            page: 4,
            text: 'Results and Limitations. Polyisobutylene encapsulation retained 92% power conversion efficiency after 500 hours, but volatile outgassing under 85C damp-heat thermal stress causes encapsulant delamination and reproducibility drift across module batches. Future work should develop chemically inert barrier interlayers to prevent thermal delamination.'
          }
        ],
        document_status: 'full_text',
        content_availability: 'full_text'
      },
      {
        paper_id: 'pv-002',
        title: 'ALD Alumina Moisture Barriers for Flexible Perovskite Photovoltaics',
        authors: ['R. Lindqvist', 'S. Park'],
        year: 2025,
        source: 'Crossref',
        abstract: 'Atomic layer deposition Al2O3 moisture barriers improve shelf stability across flexible substrates. Nevertheless, micro-cracking under mechanical bending and high vacuum deposition cost restrict scalable roll-to-roll manufacturing.',
        pages: [
          {
            page: 7,
            text: 'Limitations. Micro-cracking of brittle Al2O3 layers under repeated mechanical bending and slow vacuum deposition throughput limit roll-to-roll manufacturing scalability.'
          }
        ],
        document_status: 'full_text',
        content_availability: 'full_text'
      }
    ]
  });

  const pvPagesById = new Map([
    ['pv-001', [{ pageNumber: 4, text: 'Results and Limitations. Polyisobutylene encapsulation retained 92% power conversion efficiency after 500 hours, but volatile outgassing under 85C damp-heat thermal stress causes encapsulant delamination and reproducibility drift across module batches. Future work should develop chemically inert barrier interlayers to prevent thermal delamination.' }]],
    ['pv-002', [{ pageNumber: 7, text: 'Limitations. Micro-cracking of brittle Al2O3 layers under repeated mechanical bending and slow vacuum deposition throughput limit roll-to-roll manufacturing scalability.' }]]
  ]);
  const analyses = output1.papers.map(p =>
    analyzePaperRecord({
      ...p,
      pages: pvPagesById.get(p.paper_id),
      document_status: 'full_text'
    })
  );
  const synthesis = generateCrossPaperSynthesis(analyses, topic);
  const output2 = buildModule3Output(output1, analyses, synthesis);
  const norm = normalizeObservations(output2.analyses);
  const clusters = clusterObservations(norm, output2.analyses);
  const tensions = detectContradictionsAndTensions(output2.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, output2.analyses, output2.research_topic, tensions);
  const report = buildFinalGapReport(output2, gaps, clusters, tensions, norm);

  assert.equal(report.schema_version, '3.0.0');
  assert.ok(gaps.length >= 2);
  const combined = JSON.stringify(report).toLowerCase();
  assert.equal(combined.includes('parkinson'), false);
  assert.equal(combined.includes('crispr'), false);
  assert.equal(combined.includes('quadratic memory'), false);

  const md = generateMarkdownReport(report, { output2Data: output2 });
  assert.ok(md.includes('Perovskite Solar Cell Encapsulation Stability'));
  assert.ok(md.includes('## 8. Evidence Tables for Each Gap'));
});

test('Edge Cases: Invalid inputs, empty corpus, wrong schema versions, invalid PDF, duplicate papers/sentences, and unrelated TF-IDF split', async () => {
  // 1. Invalid inputs & wrong schema versions
  assert.equal(validateOutput1Payload(null).valid, false);
  assert.equal(validateOutput1Payload('{bad json').valid, false);
  assert.equal(validateOutput1Payload({ schema_version: '0.9.0', papers: [] }).valid, false);
  assert.equal(validateOutput2Payload('').valid, false);
  assert.equal(validateOutput2Payload({ schema_version: '0.9.0', analyses: [] }).valid, false);
  assert.equal(validateModule3Schema({ schema_version: '0.9.0', analyses: [] }).valid, false);

  // 2. Non-PDF file rejection
  const txtReject = validatePdfFile({ name: 'notes.txt', type: 'text/plain', size: 1024 });
  assert.equal(txtReject.valid, false);
  const emptyReject = validatePdfFile({ name: 'empty.pdf', type: 'application/pdf', size: 0 });
  assert.equal(emptyReject.valid, false);

  // 3. Clinical/symptom background detector rejects symptom prose but keeps genuine methodological limitations
  assert.equal(
    isDomainBackgroundOrSymptomSentence('Patients with Parkinson\'s disease frequently experience anxiety, breathing difficulties, and depression alongside motor deficits.'),
    true
  );
  assert.equal(
    isDomainBackgroundOrSymptomSentence('Small single-center cohorts and lack of external multi-center validation limit model generalization across diverse populations.'),
    false
  );

  // 4. Duplicate papers & near-duplicate sentence deduplication
  const dedupedPapers = deduplicatePapers([
    { paper_id: 'a', title: 'Multimodal Parkinson Prediction', doi: '10.1000/xyz', authors: ['A. Lee'] },
    { paper_id: 'b', title: 'Multimodal Parkinson Prediction!', doi: 'https://doi.org/10.1000/xyz', authors: ['A. Lee'], abstract: 'Detailed abstract text.' }
  ]);
  assert.equal(dedupedPapers.length, 1);

  const dedupedSentences = deduplicateSimilarSentences([
    'Lack of external multi-center validation limits clinical generalization across diverse populations.',
    'Lack of external multi-center validation limits clinical generalization across diverse patient populations.'
  ]);
  assert.equal(dedupedSentences.length, 1);

  // 5. Empty / 1-paper insufficient corpus
  const emptyNorm = normalizeObservations([]);
  const emptyGaps = formulateCandidateGaps([], emptyNorm, [], 'Empty Topic', []);
  const emptyReport = buildFinalGapReport({ research_topic: 'Empty Topic', analyses: [] }, emptyGaps, [], [], emptyNorm);
  assert.equal(emptyGaps.length, 0);
  assert.equal(emptyReport.evidence_sufficiency.is_sufficient, false);

  // 6. Unrelated observations in same batch split cleanly by TF-IDF clusterer
  const subclusters = clusterObservationsByTfIdf([
    { paper_id: 'p1', text: 'High electroporation cytotoxicity reduces primary T-cell viability after CRISPR editing.' },
    { paper_id: 'p2', text: 'Electroporation cytotoxicity severely degrades cell viability in primary T-cell samples.' },
    { paper_id: 'p3', text: 'Outgassing of methylammonium ions causes perovskite encapsulant delamination under damp heat.' }
  ], 0.14);
  assert.ok(subclusters.length >= 2, `Expected >= 2 subclusters for unrelated observations, got ${subclusters.length}`);
});

test('Edge Cases: Contradiction gating prevents false cross-topic tension while catching comparable empirical divergence, plus persistence & reload', () => {
  // Case A: Disjoint positive vs negative papers with no shared method/dataset/metric must NOT create tension-contextual-disagreement
  const unrelatedAnalyses = [
    {
      paper_id: 'u1',
      title: 'Transformer Attention for Protein Folding',
      objective: 'Predict protein tertiary structures.',
      methodology: 'Equivariant self-attention network.',
      algorithms: ['Graph Transformer'],
      dataset: { name: 'PDBBind', size: '5000', domain: 'Structural Biology' },
      evaluation_metrics: ['TM-score'],
      reported_results: ['Transformer achieved superior 0.94 TM-score across benchmark targets.'],
      limitations: ['High GPU VRAM training cost.']
    },
    {
      paper_id: 'u2',
      title: 'Soil Moisture Sensor Drift in Semi-Arid Agriculture',
      objective: 'Measure dielectric soil permittivity.',
      methodology: 'Capacitive probe calibration.',
      algorithms: ['Linear Regression'],
      dataset: { name: 'FieldStation-Arid', size: '40 sites', domain: 'Agronomy' },
      evaluation_metrics: ['RMSE'],
      reported_results: ['Probe accuracy remains lower under high salinity.'],
      limitations: ['Salinity interference degrades capacitive moisture estimates by 18%.']
    }
  ];
  const unrelatedTensions = detectContradictionsAndTensions(unrelatedAnalyses);
  assert.equal(unrelatedTensions.some(t => t.id === 'tension-contextual-disagreement'), false);

  // Case B: Comparable papers sharing dataset & algorithm SHOULD detect tension-contextual-disagreement
  const comparableAnalyses = [
    {
      paper_id: 'c1',
      title: 'XGBoost Acoustic Screening on mPower',
      objective: 'Detect early Parkinson speech changes.',
      methodology: 'XGBoost on MFCC features.',
      algorithms: ['XGBoost'],
      dataset: { name: 'mPower', size: '2000', domain: 'Neurology' },
      evaluation_metrics: ['ROC-AUC'],
      reported_results: ['XGBoost outperformed baselines achieving 0.91 ROC-AUC on mPower recordings.'],
      limitations: ['Single microphone sampling rate assumed.']
    },
    {
      paper_id: 'c2',
      title: 'Cross-Device Degradation of XGBoost on mPower',
      objective: 'Audit cross-device stability of Parkinson speech classifiers.',
      methodology: 'XGBoost stress test across mobile microphones.',
      algorithms: ['XGBoost'],
      dataset: { name: 'mPower', size: '2000', domain: 'Neurology' },
      evaluation_metrics: ['ROC-AUC'],
      reported_results: ['XGBoost ROC-AUC drops substantially on noisy consumer headsets.'],
      limitations: ['XGBoost calibration degrades significantly across heterogeneous microphone hardware, dropping specificity below 65%.']
    }
  ];
  const comparableTensions = detectContradictionsAndTensions(comparableAnalyses);
  assert.ok(comparableTensions.some(t => t.id === 'tension-contextual-disagreement'));

  // Persistence & Reload: OrchestrationFileStore + Validation Fingerprint Staleness
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'rs-e2e-store-'));
  try {
    const store = new OrchestrationFileStore(tmpDir);
    const execState = {
      executionId: 'exec-e2e-persistence-01',
      status: 'COMPLETED',
      topic: 'Parkinson\'s disease prediction',
      updatedAt: new Date().toISOString(),
      outputs: { output3: { schema_version: '3.0.0', project_id: 'rs-pd', research_topic: 'Parkinson\'s disease prediction', candidate_research_gaps: [{ gap_id: 'gap-001', title: 'Test Gap' }] } }
    };
    store.saveSync(execState);
    const reloaded = store.loadSync('exec-e2e-persistence-01');
    assert.deepEqual(reloaded.outputs.output3, execState.outputs.output3);

    // Validation fingerprint mismatch detection after Output 3 changes
    const fp1 = computeOutput3Fingerprint(execState.outputs.output3);
    const history = [{ output3_fingerprint: fp1, output3_version: 1, project_id: 'rs-pd' }];
    const modifiedReport = {
      ...execState.outputs.output3,
      candidate_research_gaps: [{ gap_id: 'gap-001', title: 'Modified Gap Title After Re-Synthesis' }]
    };
    const mismatch = detectValidationVersionMismatch(modifiedReport, history);
    assert.equal(mismatch.isModifiedReport, true);
    assert.equal(mismatch.hasExactMatch, false);
    assert.equal(mismatch.nextVersionNumber, 2);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});
