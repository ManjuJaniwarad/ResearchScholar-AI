import test from 'node:test';
import assert from 'node:assert/strict';
import JSZip from 'jszip';
import {
  validateOutput2Payload,
  normalizeObservations,
  clusterObservations,
  detectContradictionsAndTensions,
  formulateCandidateGaps,
  gradeEvidenceStrength,
  collectSupportingEvidenceForPapers,
  extractKeywords,
  buildFinalGapReport,
  buildAcademicReportDocumentModel,
  generateMarkdownReport,
  generateDocxBlob,
  generatePdfBlob,
  assessEvidenceSufficiency,
  classifyResearchScopeRelevance,
  isReviewOrIntroBackgroundSentence,
  isExcerptRelevantToGap,
  SAMPLE_OUTPUT_2
} from './researchGapEngine.js';
import { formatAcademicGapTitle, formatIeeeAuthors, formatIeeeReference } from './academicReportFormatter.js';
import { generateBibTeX } from './storage.js';
import { validateOutput1Payload, validateModule3Schema, analyzePaperRecord, isPositiveProtectiveOrMitigationStatement, SAMPLE_OUTPUT_1 } from './paperAnalysisEngine.js';

const CRISPR_OUTPUT_2 = {
  schema_version: '2.0.0',
  project_id: 'rs-crispr-test',
  research_topic: 'CRISPR-Cas9 Gene Editing Specificity in Primary T Cells',
  research_question: 'What limits on-target efficiency vs off-target cleavage across delivery vectors?',
  analyses: [
    {
      paper_id: 'crispr-001',
      title: 'High-Fidelity Cas9 RNP Delivery in Primary Human T Cells',
      authors: ['A. Patel', 'B. Chen'],
      year: 2023,
      source: 'OpenAlex',
      document_status: 'full_text',
      objective: 'Maximize knockout efficiency while reducing off-target indels in primary T cells.',
      methodology: 'Electroporation of recombinant HiFi-Cas9 ribonucleoprotein complexes with GUIDE-seq profiling.',
      algorithms: ['GUIDE-seq Off-Target Profiling', 'HiFi-Cas9'],
      dataset: { name: 'Primary T-Cell Cohort', size: '24 donors', domain: 'Gene Editing' },
      evaluation_metrics: ['Editing Efficiency (%)', 'Off-Target Indel Frequency'],
      reported_results: ['Achieved 91.4% TRAC knockout with <0.1% off-target indels across 24 donors.'],
      reported_performance: '91.4% on-target efficiency',
      limitations: ['High electroporation cytotoxicity reduces post-editing cell viability below 65% in fragile patient samples.'],
      future_work: ['Evaluate non-viral lipid nanoparticles (LNPs) to preserve post-delivery viability.'],
      evidence: [
        {
          paper_id: 'crispr-001',
          finding: 'Limitations',
          page: 7,
          section: 'Discussion',
          excerpt: 'High electroporation cytotoxicity reduces post-editing cell viability below 65% in fragile patient samples.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    },
    {
      paper_id: 'crispr-002',
      title: 'Lipid Nanoparticle Mediated CRISPR Delivery for Immunotherapy',
      authors: ['C. Rivera'],
      year: 2024,
      source: 'arXiv',
      document_status: 'full_text',
      objective: 'Replace electroporation with ionizable LNP delivery of Cas9 mRNA.',
      methodology: 'Formulated ionizable lipid nanoparticles encapsulating Cas9 mRNA and sgRNA.',
      algorithms: ['LNP mRNA Delivery'],
      dataset: { name: 'Ex Vivo PBMCs', size: '12 donors', domain: 'Gene Editing' },
      evaluation_metrics: ['Cell Viability (%)', 'Knockout Efficiency (%)'],
      reported_results: ['Preserved 88% cell viability but yielded lower knockout efficiency (64%) than RNP electroporation.'],
      reported_performance: '88% cell viability, 64% knockout',
      limitations: ['Prolonged mRNA expression increases off-target cleavage risk compared to transient RNP complexes.'],
      future_work: ['Combine direct RNP encapsulation inside biodegradable LNP shells to improve viability without off-target spikes.'],
      evidence: [
        {
          paper_id: 'crispr-002',
          finding: 'Limitations',
          page: 5,
          section: 'Limitations',
          excerpt: 'Prolonged mRNA expression increases off-target cleavage risk compared to transient RNP complexes.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    }
  ]
};

test('validateOutput2Payload validates compliant Output 2 JSON correctly', () => {
  const result = validateOutput2Payload(SAMPLE_OUTPUT_2);
  assert.equal(result.valid, true);
  assert.equal(result.errors.length, 0);
  assert.equal(result.coverage.totalPapers, 3);
  assert.equal(result.coverage.fullTextCount, 2);
  assert.equal(result.coverage.abstractOnlyCount, 1);
});

test('validateOutput2Payload detects missing fields or wrong schema_version', () => {
  const invalid = {
    schema_version: '1.0.0',
    project_id: 'test'
  };
  const result = validateOutput2Payload(invalid);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some(e => e.includes('Expected "2.0.0"')));
});

test('normalizeObservations strips Not reported placeholders and preserves null pages for abstract-only items', () => {
  const normalized = normalizeObservations(SAMPLE_OUTPUT_2.analyses);
  assert.ok(!normalized.metrics.includes('Not reported'));
  assert.ok(!normalized.reportedResults.some(r => r.text === 'Not reported'));
  const absEvidence = normalized.evidenceBank.find(e => e.paper_id === 'demo-paper-003');
  assert.ok(absEvidence);
  assert.equal(absEvidence.page, null);
});

test('clusterObservations dynamically clusters domain-specific observations without unrelated Attention boilerplate', () => {
  const normalized = normalizeObservations(CRISPR_OUTPUT_2.analyses);
  const clusters = clusterObservations(normalized, CRISPR_OUTPUT_2.analyses);
  assert.ok(clusters.length >= 1);
  // Must NOT inject hardcoded quadratic memory or INT8 quantization boilerplate into a CRISPR corpus
  const combinedText = JSON.stringify(clusters).toLowerCase();
  assert.ok(!combinedText.includes('quadratic memory'));
  assert.ok(!combinedText.includes('int8'));
});

test('formulateCandidateGaps traces directly to real paper IDs, comparative findings, and distinguishes speculative opportunities', () => {
  const normalized = normalizeObservations(CRISPR_OUTPUT_2.analyses);
  const clusters = clusterObservations(normalized, CRISPR_OUTPUT_2.analyses);
  const tensions = detectContradictionsAndTensions(CRISPR_OUTPUT_2.analyses, normalized);
  const gaps = formulateCandidateGaps(clusters, normalized, CRISPR_OUTPUT_2.analyses, CRISPR_OUTPUT_2.research_topic, tensions);

  assert.ok(gaps.length >= 2);
  const validIds = new Set(['crispr-001', 'crispr-002']);

  gaps.forEach(g => {
    assert.ok(g.gap_id);
    assert.ok(g.title);
    assert.ok(g.description);
    assert.ok(g.why_gap_exists);
    assert.ok(g.research_significance);
    assert.ok(g.potential_methodology);
    assert.ok(['Strong evidence', 'Moderate evidence', 'Limited evidence', 'Speculative opportunity'].includes(g.evidence_strength_label));
    assert.ok(g.supporting_papers.length > 0);
    g.supporting_papers.forEach(sp => assert.ok(validIds.has(sp.paper_id)));
    assert.ok(g.supporting_evidence.length > 0);
    g.supporting_evidence.forEach(ev => {
      assert.ok(validIds.has(ev.paper_id));
      assert.equal(typeof ev.page, 'number');
    });
  });

  assert.ok(gaps.some(g => g.is_speculative === false));
  assert.ok(gaps.some(g => g.is_speculative === true && g.evidence_strength_label === 'Speculative opportunity'));
});

test('Insufficient evidence: sparse Not-reported papers do NOT fabricate gaps and flag more papers needed', () => {
  const sparseOutput2 = {
    schema_version: '2.0.0',
    project_id: 'rs-sparse',
    research_topic: 'Novel Ceramic Superconductors',
    analyses: [
      {
        paper_id: 'sparse-1',
        title: 'Brief Abstract Note 1',
        authors: ['X. Doe'],
        year: 2025,
        document_status: 'abstract_only',
        objective: 'Investigate ceramic superconductor synthesis.',
        methodology: 'Not reported',
        algorithms: ['Not reported'],
        dataset: { name: 'Not reported', size: 'Not reported', domain: 'Not reported' },
        evaluation_metrics: ['Not reported'],
        reported_results: ['Not reported'],
        limitations: ['Not reported'],
        future_work: ['Not reported'],
        evidence: []
      },
      {
        paper_id: 'sparse-2',
        title: 'Brief Abstract Note 2',
        authors: ['Y. Roe'],
        year: 2025,
        document_status: 'abstract_only',
        objective: 'Screen candidate oxides.',
        methodology: 'Not reported',
        algorithms: ['Not reported'],
        dataset: { name: 'Not reported', size: 'Not reported', domain: 'Not reported' },
        evaluation_metrics: ['Not reported'],
        reported_results: ['Not reported'],
        limitations: ['Not reported'],
        future_work: ['Not reported'],
        evidence: []
      }
    ]
  };

  const normalized = normalizeObservations(sparseOutput2.analyses);
  const clusters = clusterObservations(normalized, sparseOutput2.analyses);
  const tensions = detectContradictionsAndTensions(sparseOutput2.analyses, normalized);
  const gaps = formulateCandidateGaps(clusters, normalized, sparseOutput2.analyses, sparseOutput2.research_topic, tensions);
  const report = buildFinalGapReport(sparseOutput2, gaps, clusters, tensions, normalized);

  assert.equal(gaps.length, 0);
  assert.equal(report.evidence_sufficiency.is_sufficient, false);
  assert.equal(report.evidence_sufficiency.sufficiency_level, 'insufficient');
  assert.ok(report.evidence_sufficiency.message.toLowerCase().includes('more research papers'));
});

test('buildFinalGapReport compiles all 10 comparative dimensions and Output 3 schema with export support', () => {
  const normalized = normalizeObservations(CRISPR_OUTPUT_2.analyses);
  const clusters = clusterObservations(normalized, CRISPR_OUTPUT_2.analyses);
  const tensions = detectContradictionsAndTensions(CRISPR_OUTPUT_2.analyses, normalized);
  const gaps = formulateCandidateGaps(clusters, normalized, CRISPR_OUTPUT_2.analyses, CRISPR_OUTPUT_2.research_topic, tensions);
  const report = buildFinalGapReport(CRISPR_OUTPUT_2, gaps, clusters, tensions, normalized);

  assert.equal(report.schema_version, '3.0.0');
  assert.equal(report.research_topic, CRISPR_OUTPUT_2.research_topic);
  assert.equal(report.papers_analysed.length, 2);
  assert.ok(report.comparative_findings.objectives_comparison);
  assert.ok(report.comparative_findings.methodologies_and_algorithms_comparison);
  assert.ok(report.comparative_findings.datasets_comparison);
  assert.ok(report.comparative_findings.evaluation_metrics_comparison);
  assert.ok(report.comparative_findings.reported_results_comparison);
  assert.ok(Array.isArray(report.comparative_findings.recurring_limitations));
  assert.ok(Array.isArray(report.comparative_findings.contradictory_findings));
  assert.ok(Array.isArray(report.comparative_findings.underexplored_research_areas));
  assert.ok(Array.isArray(report.comparative_findings.methodological_limitations));
  assert.ok(Array.isArray(report.comparative_findings.future_research_opportunities));
  assert.ok(report.evidence_strength_ratings.length === gaps.length);
  assert.ok(report.overall_conclusion.length > 30);

  const md = generateMarkdownReport(report);
  assert.ok(md.includes('# Evidence-Grounded Research Gap Analysis: CRISPR-Cas9'));
  assert.ok(!md.includes('Page null'));
  assert.ok(!md.includes('quadratic memory'));
});

test('Regression: Labeled-data limitation receives relevant annotation evidence and rejects unrelated privacy or communication-overhead excerpts', () => {
  const analyses = [
    {
      paper_id: 'fl-001',
      title: 'Federated Clinical Labeling Study',
      document_status: 'full_text',
      limitations: ['Scarcity of labeled clinical cohorts across regional hospitals limits supervised training.'],
      evidence: [
        {
          paper_id: 'fl-001',
          finding: 'Limitations',
          page: 6,
          section: 'Limitations',
          excerpt: 'Scarcity of labeled clinical cohorts across regional hospitals limits supervised training.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        },
        {
          paper_id: 'fl-001',
          finding: 'Problem Statement',
          page: 2,
          section: 'Introduction',
          excerpt: 'Centralized patient data repositories expose sensitive electronic health records to privacy leakage.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    },
    {
      paper_id: 'fl-002',
      title: 'Communication-Efficient Federated ECG',
      document_status: 'full_text',
      limitations: ['High communication overhead delays multi-round gradient synchronization.'],
      evidence: [
        {
          paper_id: 'fl-002',
          finding: 'Limitations',
          page: 8,
          section: 'Discussion',
          excerpt: 'High communication overhead delays multi-round gradient synchronization.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    }
  ];

  const matched = collectSupportingEvidenceForPapers(
    ['fl-001', 'fl-002'],
    analyses,
    ['limitation', 'problem'],
    { queryText: 'Scarcity of labeled clinical cohorts across regional hospitals limits supervised training.' }
  );

  assert.equal(matched.length, 1);
  assert.equal(matched[0].paper_id, 'fl-001');
  assert.ok(matched[0].excerpt.includes('labeled clinical cohorts'));
  assert.equal(matched.some(e => e.excerpt.includes('Centralized patient data')), false);
  assert.equal(matched.some(e => e.excerpt.includes('communication overhead')), false);

  // When a labeled-data limitation paper has only an unrelated privacy excerpt, return [] instead of attaching unrelated text
  const unmatchedOnly = collectSupportingEvidenceForPapers(
    ['fl-002'],
    analyses,
    ['limitation'],
    { queryText: 'Scarcity of labeled clinical cohorts limits supervised training.' }
  );
  assert.deepEqual(unmatchedOnly, []);
});

test('Regression: gradeEvidenceStrength never returns Strong from unrelated excerpts or multiple excerpts from a single paper', () => {
  const analyses = [
    { paper_id: 'p1', document_status: 'full_text' },
    { paper_id: 'p2', document_status: 'full_text' },
    { paper_id: 'p3', document_status: 'full_text' }
  ];

  // Case A: 3 papers listed in supportingPaperIds, but 0 relevant evidence excerpts matched -> Limited evidence
  const zeroRelevant = gradeEvidenceStrength({
    supportingPaperIds: ['p1', 'p2', 'p3'],
    supportingEvidence: [],
    analyses,
    isSpeculative: false
  });
  assert.equal(zeroRelevant.code, 'weak');
  assert.equal(zeroRelevant.label, 'Limited evidence');
  assert.notEqual(zeroRelevant.label, 'Strong evidence');

  // Case B: 3 excerpts, but ALL from the same single paper p1 -> Limited evidence (never Strong)
  const singlePaperManyExcerpts = gradeEvidenceStrength({
    supportingPaperIds: ['p1', 'p2', 'p3'],
    supportingEvidence: [
      { paper_id: 'p1', page: 2, excerpt: 'First excerpt on label scarcity.' },
      { paper_id: 'p1', page: 4, excerpt: 'Second excerpt on label scarcity.' },
      { paper_id: 'p1', page: 7, excerpt: 'Third excerpt on label scarcity.' }
    ],
    analyses,
    isSpeculative: false
  });
  assert.equal(singlePaperManyExcerpts.code, 'weak');
  assert.equal(singlePaperManyExcerpts.label, 'Limited evidence');

  // Case C: 3 distinct papers with genuinely relevant excerpts and >= 2 full-text page-grounded -> Strong evidence
  const strongSupport = gradeEvidenceStrength({
    supportingPaperIds: ['p1', 'p2', 'p3'],
    supportingEvidence: [
      { paper_id: 'p1', page: 3, excerpt: 'Relevant full-text excerpt 1.' },
      { paper_id: 'p2', page: 5, excerpt: 'Relevant full-text excerpt 2.' },
      { paper_id: 'p3', page: 6, excerpt: 'Relevant full-text excerpt 3.' }
    ],
    analyses,
    isSpeculative: false
  });
  assert.equal(strongSupport.code, 'strong');
  assert.equal(strongSupport.label, 'Strong evidence');
});

test('Regression: Generic filler words filtered from keywords/methodology, RQs avoid truncated quotes, malformed fragments suppressed, and OOXML .docx blob generated cleanly', async () => {
  const kw = extractKeywords('Fundamental limitation of conventional approaches in isolating non-IID gradient divergence across clinical cohorts.');
  assert.equal(kw.includes('fundamental'), false);
  assert.equal(kw.includes('limitation'), false);
  assert.equal(kw.includes('conventional'), false);
  assert.equal(kw.includes('isolating'), false);
  assert.ok(kw.includes('non-iid') || kw.includes('gradient') || kw.includes('divergence'));

  const corpusWithNoiseAndLongLim = {
    schema_version: '2.0.0',
    project_id: 'rs-qual-check',
    research_topic: 'Federated Learning Clinical Healthcare',
    analyses: [
      {
        paper_id: 'q1',
        title: 'FedProx Clinical Calibration',
        authors: ['A. Smith'],
        year: 2025,
        document_status: 'full_text',
        objective: 'Improve federated clinical prediction under site heterogeneity.',
        methodology: 'Federated optimization with proximal regularization across multi-center EHR cohorts.',
        algorithms: ['Federated Learning / FedAvg / FedProx'],
        dataset: { name: 'MIMIC-IV', size: '30,000 patients', domain: 'Clinical' },
        evaluation_metrics: ['ROC-AUC'],
        reported_results: ['Achieved 0.88 ROC-AUC under non-IID hospital splits.'],
        limitations: [
          'September-October-2025, 12 (5): 279-284 281 thereby protecting sensitive health information.',
          'Fundamental limitation of conventional aggregation under non-IID clinical covariate shift causes calibration degradation across underrepresented rural clinics with heterogeneous lab frequencies.'
        ],
        future_work: ['Explore personalized federated calibration layers for heterogeneous clinical sites.'],
        evidence: [
          {
            paper_id: 'q1',
            finding: 'Limitations',
            page: 9,
            section: 'Limitations',
            excerpt: 'Fundamental limitation of conventional aggregation under non-IID clinical covariate shift causes calibration degradation across underrepresented rural clinics with heterogeneous lab frequencies.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'q2',
        title: 'Privacy-Preserving Hospital Networks',
        authors: ['B. Lee'],
        year: 2024,
        document_status: 'abstract_only',
        objective: 'Evaluate differential privacy overhead in clinical networks.',
        methodology: 'Gaussian DP-SGD perturbation across distributed nodes.',
        algorithms: ['Differential Privacy / Secure Aggregation'],
        dataset: { name: 'Not reported', size: 'Not reported', domain: 'Clinical' },
        evaluation_metrics: ['Accuracy'],
        reported_results: ['Maintained 85% accuracy under epsilon=2.0.'],
        limitations: ['Strong privacy budgets degrade minority subgroup recall across small community clinics.'],
        future_work: ['Not reported'],
        evidence: []
      }
    ]
  };

  const norm = normalizeObservations(corpusWithNoiseAndLongLim.analyses);
  assert.equal(norm.limitations.some(l => /September-October-2025/i.test(l.text)), false);

  const clusters = clusterObservations(norm, corpusWithNoiseAndLongLim.analyses);
  const tensions = detectContradictionsAndTensions(corpusWithNoiseAndLongLim.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, corpusWithNoiseAndLongLim.analyses, corpusWithNoiseAndLongLim.research_topic, tensions);

  assert.ok(gaps.length >= 1);
  gaps.forEach(g => {
    assert.equal(/September-October-2025/i.test(g.description), false);
    assert.equal(g.why_gap_exists.includes('have not yet validated a general solution'), false);
    assert.equal(g.potential_methodology.includes('isolating fundamental, limitation, conventional'), false);
    (g.proposed_research_questions || []).forEach(rq => {
      assert.equal(/\("[^"]{115,125}"\)/.test(rq), false);
      assert.ok(rq.endsWith('?'));
    });
  });

  const report = buildFinalGapReport(corpusWithNoiseAndLongLim, gaps, clusters, tensions, norm);
  const docBlob = await generateDocxBlob(report);
  assert.equal(docBlob.type, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  assert.ok(docBlob.size > 3000);
});

test('Regression: Short stopwords, outline sentences, and clipped fragments never leak into technical concepts or Exploratory Future Direction gaps', () => {
  const mixedOutput2 = {
    schema_version: '2.0.0',
    project_id: 'rs-bigram-check',
    research_topic: 'Federated Learning Clinical Healthcare',
    analyses: [
      {
        paper_id: 'b1',
        title: 'Communication-Efficient Clinical FL',
        document_status: 'full_text',
        objective: 'Reduce communication overhead in clinical FL.',
        methodology: 'Gradient compression across distributed clinical nodes.',
        algorithms: ['Federated Learning / FedAvg / FedProx'],
        dataset: { name: 'MIMIC-IV', size: '10,000', domain: 'Clinical' },
        evaluation_metrics: ['Accuracy'],
        reported_results: ['Achieved 87% accuracy.'],
        limitations: [
          'Addressing the communication overhead for smart healthcare services across decentralized rural hospital clinics remains computationally prohibitive under heterogeneous bandwidth constraints.'
        ],
        future_work: [
          'Section 5 explores recent advances, challenges, and pitfalls.',
          'We used LLaMA 3.2-1B in our',
          'Future research should evaluate personalized federated aggregation on multi-hospital EHR cohorts.'
        ],
        evidence: [
          {
            paper_id: 'b1',
            finding: 'Limitations',
            page: 4,
            section: 'Limitations',
            excerpt: 'Addressing the communication overhead for smart healthcare services across decentralized rural hospital clinics remains computationally prohibitive under heterogeneous bandwidth constraints.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          },
          {
            paper_id: 'b1',
            finding: 'Future Work',
            page: 5,
            section: 'Future Work',
            excerpt: 'Future research should evaluate personalized federated aggregation on multi-hospital EHR cohorts.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(mixedOutput2.analyses);
  assert.equal(norm.futureWork.some(f => /Section 5 explores|LLaMA 3\.2-1B/i.test(f.text)), false);
  assert.equal(norm.futureWork.length, 1);

  const clusters = clusterObservations(norm, mixedOutput2.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, mixedOutput2.analyses, mixedOutput2.research_topic, []);

  gaps.forEach(g => {
    assert.equal(/\b(?:for smart|the communication|section & explores)\b/i.test(g.title), false);
    assert.equal(/\b(?:for smart|the communication)\b/i.test(g.why_gap_exists), false);
    assert.equal(/\b(?:for smart|the communication)\b/i.test(g.potential_methodology), false);
    (g.proposed_research_questions || []).forEach(rq => {
      assert.equal(/\b(?:for smart|the communication)\b/i.test(rq), false);
    });
  });
});

test('Academic Report Presentation: 13-section model, descriptive gap titles, dedicated evidence tables, IEEE citations, and genuine OOXML DOCX + PDF exports', async () => {
  const norm = normalizeObservations(CRISPR_OUTPUT_2.analyses);
  const clusters = clusterObservations(norm, CRISPR_OUTPUT_2.analyses);
  const tensions = detectContradictionsAndTensions(CRISPR_OUTPUT_2.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, CRISPR_OUTPUT_2.analyses, CRISPR_OUTPUT_2.research_topic, tensions);
  const report = buildFinalGapReport(CRISPR_OUTPUT_2, gaps, clusters, tensions, norm);

  // Inject an ungrounded edge-case gap to verify empty evidence table handling & title normalization
  report.candidate_research_gaps.push({
    gap_id: 'gap-099',
    title: 'Unresolved Corpus-Specific Reported Constraints & Open Problems in CRISPR-Cas9',
    gap_type: 'Domain-Specific Challenges',
    is_speculative: false,
    gap_category: 'Evidence-Supported Gap',
    cluster_ref: 'cluster-corpus-specific',
    description: 'Vector packaging limits co-delivery of multiplexed guide RNAs in resting T cells.',
    why_gap_exists: 'Analyzed studies report constraints involving vector packaging, guide multiplexing without controlled evaluation.',
    supporting_papers: [{ paper_id: 'crispr-001', title: 'High-Fidelity Cas9 RNP Delivery', year: 2023 }],
    affected_paper_ids: ['crispr-001'],
    supporting_evidence: [],
    relevant_limitations: ['crispr-001: Vector packaging limits co-delivery of multiplexed guide RNAs in resting T cells.'],
    evidence_strength: 'weak',
    evidence_strength_label: 'Limited evidence',
    evidence_strength_rationale: 'Limited evidence: 0 directly matched relevant evidence excerpts confirmed.',
    potential_methodology: 'Evaluate dual-vector delivery across primary T cell donors.',
    proposed_research_questions: ['RQ99: How can multiplexed guide RNAs be delivered to resting T cells?'],
    proposed_objectives: ['RO99: Benchmark multiplexed RNP packaging efficiency in resting T cells.']
  });

  const model = buildAcademicReportDocumentModel(report, { output2Data: CRISPR_OUTPUT_2 });
  assert.equal(model.tableOfContents.length, 13);
  assert.equal(model.tableOfContents[0].title, 'Title Page');
  assert.equal(model.tableOfContents[1].title, 'Table of Contents');
  assert.equal(model.tableOfContents[3].title, 'Research Topic and Scope');
  assert.equal(model.tableOfContents[7].title, 'Evidence Tables for Each Gap');
  assert.equal(model.tableOfContents[12].title, 'References');
  assert.equal(model.titlePage.reportTypeTitle, 'Research Gap Analysis Report');
  assert.equal(model.titlePage.systemName, 'ResearchScholar AI');
  assert.ok(model.validationSummary.unreviewedNotice.includes('Unreviewed'));
  assert.ok(model.evidenceTables.length >= 2);

  // Title normalization: never output "Corpus-Specific Reported Constraints & Open Problems"
  model.identifiedResearchGaps.forEach(g => {
    assert.equal(/Corpus-Specific Reported Constraints & Open Problems/i.test(g.title), false);
  });

  // Gap with empty supporting_evidence preserves "Direct supporting evidence not identified"
  const emptyEvGap = model.identifiedResearchGaps.find(g => g.gapId === 'gap-099');
  assert.ok(emptyEvGap);
  assert.equal(emptyEvGap.hasDirectEvidence, false);
  assert.equal(emptyEvGap.emptyEvidenceMessage, 'Direct supporting evidence not identified');

  // IEEE References formatted cleanly without inventing DOIs
  assert.ok(model.references.length >= 2);
  assert.match(model.references[0].ieeeText, /^\[1\]\s+A\. Patel and B\. Chen,/);
  assert.equal(/10\.1234/.test(model.references[0].ieeeText), false);

  // Markdown preserves legacy H1 + all 13 sections
  const md = generateMarkdownReport(report, { output2Data: CRISPR_OUTPUT_2 });
  assert.ok(md.includes('## 1. Title Page'));
  assert.ok(md.includes('## 2. Table of Contents'));
  assert.ok(md.includes('## 3. Executive Summary'));
  assert.ok(md.includes('## 4. Research Topic and Scope'));
  assert.ok(md.includes('## 5. Literature Overview'));
  assert.ok(md.includes('## 6. Comparative Analysis of Existing Research'));
  assert.ok(md.includes('## 7. Identified Research Gaps'));
  assert.ok(md.includes('## 8. Evidence Tables for Each Gap'));
  assert.ok(md.includes('Direct supporting evidence not identified'));
  assert.ok(md.includes('## 13. References'));

  // Genuine OOXML .docx verification via JSZip
  const docxBlob = await generateDocxBlob(report, { output2Data: CRISPR_OUTPUT_2 });
  assert.equal(docxBlob.type, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  const docxBuf = Buffer.from(await docxBlob.arrayBuffer());
  assert.equal(docxBuf[0], 0x50); // 'P'
  assert.equal(docxBuf[1], 0x4b); // 'K'

  const zip = await JSZip.loadAsync(docxBuf);
  assert.ok(zip.file('[Content_Types].xml'));
  assert.ok(zip.file('word/document.xml'));
  assert.ok(zip.file('word/styles.xml'));

  const docXml = await zip.file('word/document.xml').async('string');
  assert.equal(/<html/i.test(docXml), false);
  assert.ok(docXml.includes('Research Gap Analysis Report'));
  assert.ok(docXml.includes('2. Table of Contents'));
  assert.ok(docXml.includes('3. Executive Summary'));
  assert.ok(docXml.includes('4. Research Topic and Scope'));
  assert.ok(docXml.includes('6. Comparative Analysis of Existing Research'));
  assert.ok(docXml.includes('7. Identified Research Gaps'));
  assert.ok(docXml.includes('8. Evidence Tables for Each Gap'));
  assert.ok(docXml.includes('13. References'));
  assert.ok(docXml.includes('Direct supporting evidence not identified'));
  assert.ok(docXml.includes('w:cantSplit'));
  assert.ok(docXml.includes('w:tblHeader'));
  assert.ok(docXml.includes('w:br w:type="page"'));

  // Genuine Vector PDF export verification
  const pdfBlob = generatePdfBlob(report, { output2Data: CRISPR_OUTPUT_2 });
  assert.equal(pdfBlob.type, 'application/pdf');
  const pdfBuf = Buffer.from(await pdfBlob.arrayBuffer());
  const pdfAscii = pdfBuf.toString('latin1');
  assert.ok(pdfAscii.startsWith('%PDF-'));
  assert.ok(pdfBuf.length > 4000);
  const pageMatches = pdfAscii.match(/\/Type\s*\/Page\b/g) || [];
  assert.ok(pageMatches.length >= 3, `Expected multi-page PDF (>= 3 pages), got ${pageMatches.length}`);
});

test('UAT Regression (Items 10-11): Physical lead leakage does not route to Privacy & Data Governance while computational data/gradient leakage still does', () => {
  const mixedCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-leakage-taxonomy',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'pv-001',
        title: 'Lead Leakage Mitigation in Perovskite Modules',
        document_status: 'full_text',
        objective: 'Evaluate polymeric encapsulants for outdoor perovskite durability.',
        methodology: 'Accelerated damp-heat and UV aging tests on encapsulated modules.',
        limitations: ['Lead leakage from perovskite solar cells remains unresolved under prolonged wet cracking.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-001',
            finding: 'Limitations',
            page: 4,
            section: 'Discussion',
            excerpt: 'Lead leakage from perovskite solar cells remains unresolved under prolonged wet cracking.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const pvNorm = normalizeObservations(mixedCorpus.analyses);
  const pvClusters = clusterObservations(pvNorm, mixedCorpus.analyses);
  assert.equal(pvClusters.some(c => c.id === 'cluster-privacy-security-governance'), false);
  const pvGaps = formulateCandidateGaps(pvClusters, pvNorm, mixedCorpus.analyses, mixedCorpus.research_topic, []);
  assert.equal(pvGaps.some(g => g.gap_type === 'Privacy & Data Governance'), false);

  // Computational data leakage & gradient leakage MUST still route to cluster-privacy-security-governance
  const mlCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-data-leakage',
    research_topic: 'Federated Clinical Modeling',
    analyses: [
      {
        paper_id: 'ml-001',
        title: 'Gradient Leakage in Federated Healthcare',
        document_status: 'full_text',
        objective: 'Analyze inversion risk during federated optimization.',
        methodology: 'Empirical gradient reconstruction audit.',
        limitations: [
          'Data leakage during model training exposes sensitive patient attributes.',
          'Information leakage through gradients allows reconstruction of clinical records.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'ml-001',
            finding: 'Limitations',
            page: 3,
            section: 'Limitations',
            excerpt: 'Information leakage through gradients allows reconstruction of clinical records.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const mlNorm = normalizeObservations(mlCorpus.analyses);
  const mlClusters = clusterObservations(mlNorm, mlCorpus.analyses);
  assert.ok(mlClusters.some(c => c.id === 'cluster-privacy-security-governance' && c.theme === 'Privacy & Data Governance'));
});

test('UAT Regression (Items 13-14): Excludes malformed n-grams from gap titles & concepts, keeps RQs grammatical and traces RQs strictly to valid gaps', () => {
  const title1 = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['pv-1: In addition, most perovskites remain vulnerable to cyclic thermal moisture stress.']
    },
    'Perovskite Solar Cell Encapsulation Stability'
  );
  const title2 = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['pv-2: Performance is limited mainly because encapsulating polymers are mainly dependent on adhesive interfaces.']
    },
    'Perovskite Solar Cell Encapsulation Stability'
  );
  const title3 = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['dl-1: Increasing progression of acoustic drift cannot endure longitudinal ambient variability.']
    },
    "Parkinson's Disease Prediction Using Deep Learning"
  );

  for (const t of [title1, title2, title3]) {
    assert.equal(/Addition Most|Mainly Dependent|Increasing Progression|Increase Avoiding/i.test(t), false, `Malformed title detected: ${t}`);
  }

  const corpus = {
    schema_version: '2.0.0',
    project_id: 'rs-rq-grammar',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'rq-1',
        title: 'Barrier Polymer Stability',
        document_status: 'full_text',
        objective: 'Assess barrier degradation.',
        methodology: 'Damp-heat cycling.',
        limitations: [
          'However, increasing progression of moisture ingress cannot be avoided in increase avoiding scalability preserve protocols.',
          'However, only limited attention has been paid to cyclic thermal delamination in perovskite encapsulants.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'rq-1',
            finding: 'Limitations',
            page: 5,
            section: 'Discussion',
            excerpt: 'However, only limited attention has been paid to cyclic thermal delamination in perovskite encapsulants.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(corpus.analyses);
  const clusters = clusterObservations(norm, corpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, corpus.analyses, corpus.research_topic, []);
  const report = buildFinalGapReport(corpus, gaps, clusters, [], norm);

  assert.ok(gaps.length >= 1);
  gaps.forEach(g => {
    assert.equal(/Addition Most|Mainly Dependent|Increasing Progression|increase avoiding|preserve/i.test(g.title), false);
    assert.equal(/increase avoiding|preserve/i.test(g.why_gap_exists), false);
  });
  report.research_questions.forEach(rq => {
    assert.equal(/that however,/i.test(rq), false, `Ungrammatical RQ connective leaked: ${rq}`);
    assert.ok(rq.endsWith('?'));
  });
  assert.equal(report.research_questions.length, gaps.length);

  // If no valid gaps exist (e.g., only mastheads / protective statements / symptoms), NO RQs are forced
  const noGapCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-nogap',
    research_topic: 'Encapsulation',
    analyses: [
      {
        paper_id: 'ng-1',
        title: 'Encapsulant Protection',
        document_status: 'abstract_only',
        objective: 'Test protective barrier.',
        methodology: 'Not reported',
        limitations: [
          'Encapsulants impede potential lead leakage.',
          'No use, distribution or reproduction is permitted which does not comply with these terms.'
        ],
        future_work: ['Not reported'],
        evidence: []
      },
      {
        paper_id: 'ng-2',
        title: 'Symptom Note',
        document_status: 'abstract_only',
        objective: 'Observe motor tremors.',
        methodology: 'Not reported',
        limitations: ['The symptoms of Parkinson disease are increasing and its progression cannot be stopped [3].'],
        future_work: ['Not reported'],
        evidence: []
      }
    ]
  };
  const ngNorm = normalizeObservations(noGapCorpus.analyses);
  const ngClusters = clusterObservations(ngNorm, noGapCorpus.analyses);
  const ngTensions = detectContradictionsAndTensions(noGapCorpus.analyses, ngNorm);
  const ngGaps = formulateCandidateGaps(ngClusters, ngNorm, noGapCorpus.analyses, noGapCorpus.research_topic, ngTensions);
  const ngReport = buildFinalGapReport(noGapCorpus, ngGaps, ngClusters, ngTensions, ngNorm);
  assert.equal(ngGaps.length, 0);
  assert.deepEqual(ngReport.research_questions, []);
});

test('UAT Regression (Items 15, 17, 18): Ungrounded gap emits empty evidence + Limited rating + verification_warning, schemas remain valid, and 13 sections stay consistent across UI/MD/DOCX/PDF', async () => {
  assert.equal(validateOutput1Payload(SAMPLE_OUTPUT_1).valid, true);
  assert.equal(validateModule3Schema(SAMPLE_OUTPUT_2).valid, true);
  assert.equal(validateOutput2Payload(SAMPLE_OUTPUT_2).valid, true);

  const ungroundedCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-ungrounded-gap',
    research_topic: 'Photovoltaic Stability',
    analyses: [
      {
        paper_id: 'ug-1',
        title: 'Moisture Barrier Failure Analysis',
        document_status: 'full_text',
        objective: 'Test damp heat aging.',
        methodology: 'IEC damp heat protocol.',
        limitations: ['Adhesive delamination degrades module efficiency after 500 hours of thermal cycling.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'ug-1',
            finding: 'Experimental Results',
            page: 3,
            section: 'Results',
            excerpt: 'The baseline module achieved 21.4% initial power conversion efficiency under standard illumination.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(ungroundedCorpus.analyses);
  const clusters = clusterObservations(norm, ungroundedCorpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, ungroundedCorpus.analyses, ungroundedCorpus.research_topic, []);
  const report = buildFinalGapReport(ungroundedCorpus, gaps, clusters, [], norm);

  assert.equal(report.schema_version, '3.0.0');
  assert.equal(gaps.length, 1);
  assert.deepEqual(gaps[0].supporting_evidence, []);
  assert.equal(gaps[0].is_speculative, false);
  assert.equal(gaps[0].gap_category, 'Unverified Candidate (Requires Review)');
  assert.equal(gaps[0].evidence_strength, 'weak');
  assert.equal(gaps[0].evidence_strength_label, 'Limited evidence');
  assert.ok(gaps[0].verification_warning && gaps[0].verification_warning.includes('No directly matched supporting excerpt'));
  assert.ok(gaps[0].evidence_strength_rationale.includes('0 directly matched relevant evidence excerpts'));
  assert.equal(report.gap_breakdown.evidence_supported_count, 0);
  assert.equal(report.gap_breakdown.unverified_candidates_count, 1);

  const model = buildAcademicReportDocumentModel(report, { output2Data: ungroundedCorpus });
  const md = generateMarkdownReport(report, { output2Data: ungroundedCorpus });
  const docxBlob = await generateDocxBlob(report, { output2Data: ungroundedCorpus });
  const pdfBlob = generatePdfBlob(report, { output2Data: ungroundedCorpus });

  assert.equal(model.tableOfContents.length, 13);
  for (let i = 1; i <= 13; i++) {
    assert.ok(md.includes(`## ${i}. ${model.tableOfContents[i - 1].title}`), `Markdown missing section ${i}`);
  }
  assert.ok(md.includes('Direct supporting evidence not identified'));
  assert.equal(docxBlob.type, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  assert.equal(pdfBlob.type, 'application/pdf');
});

test('Prompt 6 Regression (Section 1): Gap titles preserve technical phrases, reject cross-stopword/punctuation word salad, and fall back conservatively when evidence is insufficient', () => {
  // Real-world problematic limitation phrases that previously produced "Aging Attention & Like PD" and "Depending Perovskite & Generation Thermal"
  const pdTitle = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: [
        'pd-1: Normal aging, with limited attention given to distinguishing early motor changes from chronic conditions like PD.'
      ],
      supporting_evidence: [{ paper_id: 'pd-1', page: 4, excerpt: 'Normal aging, with limited attention given to distinguishing early motor changes from chronic conditions like PD.' }],
      evidence_strength: 'weak'
    },
    "Parkinson's Disease Prediction Using Deep Learning"
  );
  assert.equal(/aging attention|like pd/i.test(pdTitle), false, `Malformed PD title: ${pdTitle}`);
  assert.ok(pdTitle.includes("Parkinson's Disease Prediction Using Deep Learning"));

  const pvTitle = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: [
        'pv-1: High temperature (i.e. temperature higher than 130 °C–170 °C depending on the perovskite composition) due to the generation of thermal stresses degrades encapsulation layers.'
      ],
      supporting_evidence: [{ paper_id: 'pv-1', page: 6, excerpt: 'High temperature due to the generation of thermal stresses degrades encapsulation layers.' }],
      evidence_strength: 'weak'
    },
    'Perovskite Solar Cell Encapsulation Stability'
  );
  assert.equal(/depending perovskite|generation thermal/i.test(pvTitle), false, `Malformed PV title: ${pvTitle}`);
  assert.match(pvTitle, /Thermal Stress|Encapsulation/i);

  // Insufficient linguistic/supporting evidence -> conservative human-review title, never fabricated word salad
  const weakTitle = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['x-1: Results vary somewhat across tested items under routine use.'],
      supporting_evidence: [],
      evidence_strength: 'weak'
    },
    'Perovskite Solar Cell Encapsulation Stability'
  );
  assert.match(weakTitle, /Human Review|Review/i);
});

test('Prompt 6 Regression (Section 2): Research questions strip stacked connectives (hence/therefore/thus), avoid awkward colloquial clauses, and preserve epistemic uncertainty under limited evidence', () => {
  const limitedCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p6-rq',
    research_topic: "Parkinson's Disease Prediction Using Deep Learning",
    analyses: [
      {
        paper_id: 'rq-pd-1',
        title: 'Acoustic Tremor Screening',
        document_status: 'abstract_only',
        objective: 'Detect Parkinsonian vocal tremor.',
        methodology: '1D CNN on vowel recordings (abstract-only).',
        algorithms: ['CNN'],
        dataset: { name: 'Private Clinic Audio', size: '45 subjects', domain: 'Neurology' },
        evaluation_metrics: ['Accuracy'],
        reported_results: ['Achieved 89% accuracy on small private recordings.'],
        limitations: [
          'Hence, for the sick person, clinical tremor fluctuations complicate acoustic calibration across sessions.',
          'Therefore, single-center acoustic calibration remains unvalidated across external hospital cohorts.'
        ],
        future_work: ['Explore multi-center calibration layers.'],
        evidence: [] // 0 directly matched excerpts -> Limited evidence + epistemic uncertainty required
      }
    ]
  };

  const norm = normalizeObservations(limitedCorpus.analyses);
  const clusters = clusterObservations(norm, limitedCorpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, limitedCorpus.analyses, limitedCorpus.research_topic, []);
  const report = buildFinalGapReport(limitedCorpus, gaps, clusters, [], norm);

  assert.ok(gaps.length >= 1);
  report.research_questions.forEach(rq => {
    assert.equal(/that\s+(?:hence|therefore|thus|however|moreover|for the sick person)/i.test(rq), false, `Ungrammatical RQ: ${rq}`);
    assert.ok(rq.endsWith('?'));
  });
  // Limitation-derived gap with 0 verified excerpts is demoted to Unverified Candidate while preserving preliminary epistemic framing
  const unverifiedGap = gaps.find(g => g.gap_category === 'Unverified Candidate (Requires Review)');
  assert.ok(unverifiedGap);
  assert.equal(unverifiedGap.is_speculative, false);
  assert.equal(report.gap_breakdown.unverified_candidates_count, gaps.filter(g => g.gap_category === 'Unverified Candidate (Requires Review)').length);
  assert.ok(report.gap_breakdown.unverified_candidates_count >= 1);
  assert.match(unverifiedGap.proposed_research_questions[0], /preliminary|unverified|empirical feasibility remains untested/i);
  // Speculative gap must also explicitly preserve untested feasibility framing and never contain filler "(examination)"
  const specGap = gaps.find(g => g.gap_category === 'Speculative Opportunity');
  assert.ok(specGap);
  assert.equal(specGap.is_speculative, true);
  assert.match(specGap.proposed_research_questions[0], /empirical feasibility remains untested/i);
  assert.equal(/\(examination\)/i.test(specGap.proposed_research_questions[0]), false);
});

test('Prompt 6 Regression (Section 3): Distinguishes metrics, datasets, validation protocols, experimental conditions, insufficient comparability, and genuine empirical contradictions', () => {
  // Case 1: Different metrics (Accuracy vs F1-Score) + Different datasets -> NOT a contradiction
  const diffMetricsAndDatasets = [
    {
      paper_id: 'm1',
      title: 'Deep Speech Classifier for Parkinson Detection',
      document_status: 'full_text',
      objective: 'Classify Parkinson speech biomarkers.',
      methodology: 'CNN classifier evaluated via 10-fold cross-validation on clinical microphone recordings.',
      algorithms: ['CNN'],
      dataset: { name: 'UCI Parkinson Voice', size: '195 samples', domain: 'Neurology' },
      evaluation_metrics: ['Accuracy'],
      reported_results: ['CNN achieved 94.2% accuracy on UCI Parkinson Voice recordings.'],
      limitations: ['Single-center clinical microphone dataset limits ecological generalization.']
    },
    {
      paper_id: 'm2',
      title: 'Wearable Gait Transformer Under External Hospital Validation',
      document_status: 'full_text',
      objective: 'Classify Parkinson gait impairment.',
      methodology: 'CNN baseline tested with external multi-center validation on wearable inertial sensors.',
      algorithms: ['CNN'],
      dataset: { name: 'PPMI Gait Cohort', size: '420 patients', domain: 'Neurology' },
      evaluation_metrics: ['F1-Score'],
      reported_results: ['CNN gait sensitivity drops to 0.72 F1-Score on external multi-center wearable streams.'],
      limitations: ['Gait classification degrades under uncontrolled wearable sensor noise.']
    }
  ];

  const t1 = detectContradictionsAndTensions(diffMetricsAndDatasets);
  assert.ok(t1.some(t => t.conflictType === 'Different Evaluation Metrics'), 'Expected Different Evaluation Metrics');
  assert.ok(t1.some(t => t.conflictType === 'Different Datasets'), 'Expected Different Datasets');
  assert.ok(t1.some(t => t.conflictType === 'Different Validation Protocols'), 'Expected Different Validation Protocols');
  assert.ok(t1.some(t => t.conflictType === 'Different Experimental Conditions'), 'Expected Different Experimental Conditions');
  assert.ok(t1.some(t => t.conflictType === 'Insufficiently Comparable Evidence'), 'Expected Insufficiently Comparable Evidence');
  assert.equal(
    t1.some(t => t.conflictType === 'Genuine Empirical Contradiction' || t.id === 'tension-contextual-disagreement'),
    false,
    'Disjoint datasets/metrics/protocols must NOT produce a genuine empirical contradiction'
  );

  // Verify academicReportFormatter puts all methodological/metric/dataset/protocol/condition/comparability items into methodologicalDifferences (not genuineContradictions)
  const norm1 = normalizeObservations(diffMetricsAndDatasets);
  const clusters1 = clusterObservations(norm1, diffMetricsAndDatasets);
  const gaps1 = formulateCandidateGaps(clusters1, norm1, diffMetricsAndDatasets, "Parkinson's Disease Prediction", t1);
  const rep1 = buildFinalGapReport({ research_topic: "Parkinson's Disease Prediction", analyses: diffMetricsAndDatasets }, gaps1, clusters1, t1, norm1);
  const model1 = buildAcademicReportDocumentModel(rep1);
  assert.ok(model1.crossPaperAnalysis.methodologicalDifferences.some(t => t.conflictType === 'Different Evaluation Metrics'));
  assert.ok(model1.crossPaperAnalysis.methodologicalDifferences.some(t => t.conflictType === 'Different Datasets'));
  assert.equal(
    model1.crossPaperAnalysis.genuineContradictions.some(t => t.conflictType === 'Genuine Empirical Contradiction'),
    false
  );

  // Case 2: Comparable dataset + comparable metric + comparable method + compatible conditions with opposing results -> Genuine Empirical Contradiction
  const comparableContradiction = [
    {
      paper_id: 'gc1',
      title: 'ResNet-50 Speech Classification on mPower Cohort',
      document_status: 'full_text',
      objective: 'Detect PD from sustained vowel phonation.',
      methodology: 'ResNet-50 evaluated with 10-fold cross-validation under clinical microphone recording.',
      algorithms: ['ResNet-50'],
      dataset: { name: 'mPower', size: '2000 subjects', domain: 'Neurology' },
      evaluation_metrics: ['ROC-AUC'],
      reported_results: ['ResNet-50 outperformed classical baselines achieving 0.93 ROC-AUC on mPower.'],
      limitations: ['High training runtime on full spectrograms.']
    },
    {
      paper_id: 'gc2',
      title: 'Replication Audit of ResNet-50 on mPower Cohort',
      document_status: 'full_text',
      objective: 'Re-evaluate ResNet-50 generalization on mPower sustained vowels.',
      methodology: 'ResNet-50 evaluated with 10-fold cross-validation under clinical microphone recording.',
      algorithms: ['ResNet-50'],
      dataset: { name: 'mPower', size: '2000 subjects', domain: 'Neurology' },
      evaluation_metrics: ['ROC-AUC'],
      reported_results: ['ResNet-50 ROC-AUC drops to 0.61 and fails to outperform logistic regression on mPower when speaker leakage is controlled.'],
      limitations: ['ResNet-50 performance collapses once subject-level confounding is removed on mPower.']
    }
  ];

  const t2 = detectContradictionsAndTensions(comparableContradiction);
  const genuine = t2.find(t => t.id === 'tension-contextual-disagreement');
  assert.ok(genuine, 'Expected genuine contradiction/tension for matched dataset + metric + algorithm');
  assert.equal(genuine.conflictType, 'Genuine Empirical Contradiction');
  assert.ok(genuine.comparabilityBasis && genuine.comparabilityBasis.includes('mPower'));
});

test('Prompt 6 Regression (Live UAT Edge Cases): Rejects Roman-numeral roadmaps, pure training/architecture/LED setup lines, biological definitions, positive minimal-degradation results, and subset-only condition differences', () => {
  const noisyCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p6-live-noise',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'noise-1',
        title: 'CNN Baseline Study',
        document_status: 'full_text',
        objective: 'Evaluate baseline architecture.',
        methodology: 'Controlled ambient indoor illumination under red LED and damp-heat testing.',
        algorithms: ['CNN'],
        dataset: { name: 'Lab Set A', size: '100 samples', domain: 'Materials' },
        evaluation_metrics: ['Accuracy'],
        reported_results: ['The CNN managed to learn the baseline dynamics with minimal degradation over 100 cycles.'],
        limitations: [
          'Section VII provides concluding remarks and future roadmap directions.',
          'We implemented the training using a batch size of 10 and a fixed learning rate of 0.001.',
          'The CNN was fed with spectrogram inputs and three Fully-Connected layers with a Dropout layer.',
          'These spectra were recorded at open circuit potential using red light (LED) as the illumination source.',
          'DaT Scans are a specific form of neuroimaging used to detect lack of dopamine in the striatum.'
        ],
        future_work: [
          'Section VII provides concluding observations.',
          'Conclusions and future work are presented in Section V.',
          'Our future work will follow three directions.',
          'Cyclic moisture ingress degrades perovskite encapsulation interfaces over prolonged damp-heat aging.'
        ],
        evidence: [
          {
            paper_id: 'noise-1',
            finding: 'Limitations',
            page: 5,
            section: 'Discussion',
            excerpt: 'Cyclic moisture ingress degrades perovskite encapsulation interfaces over prolonged damp-heat aging.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'noise-2',
        title: 'Ambient Encapsulation Barrier Audit',
        document_status: 'full_text',
        objective: 'Assess encapsulation barrier.',
        methodology: 'Controlled ambient indoor aging protocol.',
        algorithms: ['CNN'],
        dataset: { name: 'Lab Set A', size: '100 samples', domain: 'Materials' },
        evaluation_metrics: ['Accuracy'],
        reported_results: ['Encapsulation barrier retained 94% PCE after 500 h.'],
        limitations: ['Edge sealant delamination degrades perovskite encapsulation interfaces over prolonged exposure.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'noise-2',
            finding: 'Limitations',
            page: 4,
            section: 'Discussion',
            excerpt: 'Edge sealant delamination degrades perovskite encapsulation interfaces over prolonged exposure.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(noisyCorpus.analyses);
  const clusters = clusterObservations(norm, noisyCorpus.analyses);
  const tensions = detectContradictionsAndTensions(noisyCorpus.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, noisyCorpus.analyses, noisyCorpus.research_topic, tensions);

  // None of the filtered noise artifacts may appear in titles or gap claims
  const allTitles = gaps.map(g => g.title).join(' | ');
  const allDescriptions = gaps.map(g => `${g.description} ${g.why_gap_exists}`).join(' | ');
  assert.equal(/VII Provides|Fixed Learning Rate|Three Fully-Connected|Light LED|DaT Scans|Minimal Degradation|Follow Three Directions|Section V/i.test(allTitles), false, `Noise leaked into titles: ${allTitles}`);
  assert.equal(/batch size of 10|open circuit potential|detect lack of dopamine|Section VII provides|presented in Section V|follow three directions/i.test(allDescriptions), false, `Noise leaked into gap descriptions: ${allDescriptions}`);

  // Direct Roman numeral & decimal token (AM1.5G) check in formatAcademicGapTitle / extractCleanTechnicalPhrases
  const romanTitle = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['x-1: Section VII provides concluding remarks.'],
      supporting_evidence: [],
      evidence_strength: 'weak'
    },
    "Parkinson's Disease Prediction Using Deep Learning"
  );
  assert.equal(/\bVII\b/i.test(romanTitle), false, `Roman numeral leaked into title: ${romanTitle}`);

  const amTitle = formatAcademicGapTitle(
    {
      cluster_ref: 'cluster-corpus-specific',
      relevant_limitations: ['x-2: Reference sample degrades under AM1.5G illumination stress.'],
      supporting_evidence: [],
      evidence_strength: 'weak'
    },
    'Perovskite Solar Cell Encapsulation Stability'
  );
  assert.equal(/(?:^|\s)5G\b/i.test(amTitle), false, `Decimal AM1.5G was split into 5G: ${amTitle}`);
  assert.ok(amTitle.includes('AM1.5G'), `Expected AM1.5G to be preserved cleanly: ${amTitle}`);

  // Subset-only condition ([Controlled/Ambient, Damp-Heat/High-Humidity] vs [Controlled/Ambient]) must NOT emit Different Experimental Conditions
  assert.equal(
    tensions.some(t => t.id === 'tension-different-conditions'),
    false,
    'Subset experimental conditions should not trigger Different Experimental Conditions'
  );
});

test('Prompt 7 Regression (§1 & §2): Excludes experimental setup details and positive metrics from RQs, preserves domain-appropriate terminology (no clinical cohorts in materials science), and traces RQs to evidence', () => {
  const pvCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p7-pv',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'pv-001',
        title: 'Plasma Polymer Barrier Layers for Perovskite Solar Cells',
        document_status: 'full_text',
        objective: 'Evaluate plasma polymer encapsulation barrier durability.',
        methodology: 'Accelerated damp-heat and illumination stability testing.',
        reported_results: ['Encapsulated devices retained 92% efficiency over 500 hours of thermal exposure.'],
        limitations: [
          'It is clearly noticeable how the ADA-5nm sample shows no obvious signs of degradation while the reference sample appears completely degraded. – AM1.5G illumination in the reverse scan using a scan rate of 100 mW s−1.',
          'Moisture ingress and thermal stress still induce barrier delamination under prolonged environmental exposure.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-001',
            finding: 'Limitations',
            page: 4,
            section: 'Discussion',
            excerpt: 'Moisture ingress and thermal stress still induce barrier delamination under prolonged environmental exposure.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pv-002',
        title: 'Charge Extraction Interface Constraints in PSCs',
        document_status: 'full_text',
        objective: 'Optimize extraction layers for encapsulated solar cells.',
        methodology: 'Device fabrication across candidate transport layers.',
        reported_results: ['Achieved 19.4% power conversion efficiency under indoor testing.'],
        limitations: [
          'This method has shown its efficiency, but it is limited to an available selection of extraction layers and limits free choice, regarding the largest open-circuit voltage and hence the highest cell efficiencies.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-002',
            finding: 'Limitations',
            page: 6,
            section: 'Results & Discussion',
            excerpt: 'This method has shown its efficiency, but it is limited to an available selection of extraction layers and limits free choice, regarding the largest open-circuit voltage and hence the highest cell efficiencies.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pv-003',
        title: 'Low-Temperature Processing of Inorganic CsPbI3 Devices',
        document_status: 'full_text',
        objective: 'Fabricate inorganic perovskite solar cells at low annealing temperature.',
        methodology: 'Low-temperature thermal annealing protocol.',
        reported_results: ['Low-temperature CsPbI3 film achieved 16.8% PCE.'],
        limitations: ['However, achieving high-performing photovoltaic devices processed at low temperatures is still challenging.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-003',
            finding: 'Limitations',
            page: 2,
            section: 'Introduction',
            excerpt: 'However, achieving high-performing photovoltaic devices processed at low temperatures is still challenging.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pv-004',
        title: 'Scalable Pinhole-Free Encapsulation Barriers for Large-Area Perovskite Modules',
        document_status: 'full_text',
        objective: 'Assess scalable vapor-deposited barrier sealing for perovskite photovoltaic modules.',
        methodology: 'Damp-heat reliability testing of encapsulated large-area perovskite modules.',
        reported_results: ['Atomic-layer alumina/polymer barriers reduced water-vapor transmission rate across small-area cells.'],
        limitations: [
          'Scalable barrier coating deposition remains costly and lacks reproducible pinhole-free sealing across large-area perovskite modules.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-004',
            finding: 'Limitations',
            page: 7,
            section: 'Conclusion',
            excerpt: 'Scalable barrier coating deposition remains costly and lacks reproducible pinhole-free sealing across large-area perovskite modules.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(pvCorpus.analyses);
  const clusters = clusterObservations(norm, pvCorpus.analyses);
  const tensions = detectContradictionsAndTensions(pvCorpus.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, pvCorpus.analyses, pvCorpus.research_topic, tensions);
  const report = buildFinalGapReport(pvCorpus, gaps, clusters, tensions, norm);

  assert.ok(gaps.length >= 2);
  const allRqs = report.research_questions.join(' | ');
  const allTitles = gaps.map(g => g.title).join(' | ');

  // 1. Sample IDs, illumination settings, and positive superlative metrics must NOT enter RQs or limitation titles
  assert.equal(/ADA-5nm|AM1\.5G|reverse scan|largest open-circuit voltage|highest cell efficiencies/i.test(allRqs), false, `Setup or positive metric leaked into PV RQs: ${allRqs}`);
  assert.equal(/High-performing Photovoltaic Devices/i.test(allTitles), false, `Positive goal became gap title: ${allTitles}`);
  assert.match(allTitles, /Environmental|Moisture|Thermal|Delamination|Scalability|Reproducibility/i);

  // 2. No clinical vocabulary ("cohort", "clinical", "patient") in materials-science RQs
  assert.equal(/\b(?:cohorts?|clinical|patients?)\b/i.test(allRqs), false, `Clinical term leaked into PV RQs: ${allRqs}`);

  // 3. Adjacent PV papers without encapsulation-stability link (pv-002 Voc, pv-003 low-T processing) are excluded from primary gaps
  const rejectedIds = (report.research_scope?.rejected_out_of_scope_candidates || []).map(r => r.paper_id);
  assert.ok(rejectedIds.includes('pv-002'));
  assert.ok(rejectedIds.includes('pv-003'));

  // 4. Every non-speculative gap with supporting evidence traces to valid excerpts
  gaps.filter(g => !g.is_speculative).forEach(g => {
    assert.ok(g.supporting_evidence.length >= 1, `Expected traceable evidence for ${g.gap_id}`);
    assert.ok(g.proposed_research_questions[0].includes(g.supporting_evidence[0].paper_id));
  });
});

test('Prompt 7 Regression (§2 & §6): Clinical RQs avoid materials-science terms and keep limited future-work trajectories clearly speculative', () => {
  const pdCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p7-pd',
    research_topic: "Parkinson's Disease Prediction Using Deep Learning",
    analyses: [
      {
        paper_id: 'pd-001',
        title: 'Deep Multimodal Screening for Early Parkinsonian Signs',
        document_status: 'abstract_only',
        objective: 'Predict Parkinsonian motor impairment using deep learning.',
        methodology: 'CNN trained on clinical voice recordings.',
        reported_results: ['Achieved 91% classification accuracy on internal cross-validation.'],
        limitations: ['Model generalization declines across external multi-center hospital recordings due to microphone and speaker variability.'],
        future_work: ['Future research should explore additional sensor modalities, transferability to different PD cohorts, longitudinal data, and real-time deployment in clinical environments.'],
        evidence: [
          {
            paper_id: 'pd-001',
            finding: 'Limitations',
            page: null,
            section: 'Abstract',
            excerpt: 'Model generalization declines across external multi-center hospital recordings due to microphone and speaker variability.',
            evidence_status: 'verbatim_abstract',
            verification_status: 'abstract_only'
          },
          {
            paper_id: 'pd-001',
            finding: 'Future Work',
            page: null,
            section: 'Abstract',
            excerpt: 'Future research should explore additional sensor modalities, transferability to different PD cohorts, longitudinal data, and real-time deployment in clinical environments.',
            evidence_status: 'verbatim_abstract',
            verification_status: 'abstract_only'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(pdCorpus.analyses);
  const clusters = clusterObservations(norm, pdCorpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, pdCorpus.analyses, pdCorpus.research_topic, []);
  const report = buildFinalGapReport(pdCorpus, gaps, clusters, [], norm);

  const allRqs = report.research_questions.join(' | ');
  assert.equal(/\b(?:encapsulation|moisture|accelerated aging|photovoltaic|damp-heat)\b/i.test(allRqs), false, `Materials terminology leaked into clinical RQ: ${allRqs}`);

  const limGap = gaps.find(g => !g.is_speculative);
  assert.ok(limGap);
  assert.match(limGap.proposed_research_questions[0], /clinical cohorts|external validation/i);

  const specGap = gaps.find(g => g.is_speculative);
  assert.ok(specGap, 'Expected speculative gap for future-work modalities & PD cohorts');
  assert.equal(specGap.is_speculative, true);
  assert.equal(specGap.gap_category, 'Speculative Opportunity');
  assert.match(specGap.proposed_research_questions[0], /empirical feasibility remains untested/i);
});

test('Prompt 7 Regression (§3 & §4): Excludes PDF author masthead fragments ("Jose M.") and affiliation prefixes from reported_results and cross-paper observations, while classifying trade-offs separately from contradictions', () => {
  const analyzed = analyzePaperRecord({
    paper_id: 'mh-001',
    title: 'Ultrathin plasma polymer passivation of perovskite solar cells for improved stability and reproducibility',
    pages: [
      {
        pageNumber: 1,
        text: [
          'Ultrathin plasma polymer passivation of perovskite solar cells for improved stability and reproducibility',
          'Jose M.',
          'Abstract',
          'We demonstrate that ultrathin plasma polymer encapsulation achieves 93% efficiency retention after 500 hours.',
          'Limitations',
          '81, 47057 Duisburg, Germany One of the main challenges for perovskite solar cells is their low reproducibility under humid ambient exposure.'
        ].join('\n')
      }
    ]
  });

  // Author masthead & title-byline run-on must NEVER appear in reported_results
  const joinedResults = (analyzed.reported_results || []).join(' ');
  assert.equal(/Jose M\./i.test(joinedResults), false, `Author masthead leaked into reported_results: ${joinedResults}`);
  assert.match(joinedResults, /93% efficiency retention/i);

  // Leading postal/affiliation prefix stripped cleanly while preserving the genuine scientific statement
  const joinedLims = (analyzed.limitations || []).join(' ');
  assert.equal(/47057 Duisburg/i.test(joinedLims), false, `Affiliation masthead leaked into limitations: ${joinedLims}`);
  assert.match(joinedLims, /One of the main challenges for perovskite solar cells/i);

  // Cross-paper synthesis preserves clean observation, paper IDs, and keeps Performance vs Practicality Trade-off out of genuineContradictions
  const secondPaper = {
    paper_id: 'mh-002',
    title: 'Thermal Cycling Durability of Encapsulated Perovskites',
    document_status: 'full_text',
    reported_results: ['Ultrathin plasma polymer passivation of perovskite solar cells for improved stability and reproducibility Jose M.'],
    limitations: ['Thermal cycling induces interfacial delamination across encapsulation layers.'],
    evidence: []
  };

  const tensions = detectContradictionsAndTensions([analyzed, secondPaper]);
  const tradeOff = tensions.find(t => t.id === 'tension-efficacy-vs-constraints');
  assert.ok(tradeOff);
  assert.equal(/Jose M\./i.test(`${tradeOff.observationA} ${tradeOff.observationB}`), false, `Masthead fragment leaked into tension observation: ${tradeOff.observationA}`);
  assert.match(tradeOff.observationA, /93% efficiency retention/i);
  assert.ok(tradeOff.paperIds.includes('mh-001'));
  assert.equal(tradeOff.conflictType, 'Performance vs Practicality Trade-off');

  const model = buildAcademicReportDocumentModel(
    buildFinalGapReport({ research_topic: 'Perovskite Solar Cell Encapsulation Stability', analyses: [analyzed, secondPaper] }, [], [], tensions)
  );
  assert.equal(model.crossPaperAnalysis.genuineContradictions.length, 0, 'Trade-off between positive outcomes and limitations must NOT be classified as a genuine contradiction');
  assert.ok(model.crossPaperAnalysis.methodologicalDifferences.some(t => t.conflictType === 'Performance vs Practicality Trade-off'));
});

test('Prompt 7 Regression (Live UAT verification): Exact RQ paper_id attribution, domain-adapted cluster titles, and outline/no-degradation filtering', () => {
  const corpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p7-uat',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'rs-paper-001',
        title: 'Encapsulation Advances in Halide Perovskite Solar Cells',
        document_status: 'full_text',
        objective: 'Review encapsulation techniques for perovskite photovoltaics.',
        methodology: 'Barrier film evaluation.',
        reported_results: ['Moreover, this plasma polymer passivation strategy significantly improves the coverage of the mesoporous scaffold by the perovskite layer, providing the solar cells with enhanced performance stability.'],
        limitations: [
          'In this chapter, we report the state of the art of encapsulation techniques against extrinsic degradation mechanisms.',
          'MAPbBr3 film exhibited no degradation.'
        ],
        future_work: ['Not reported'],
        evidence: []
      },
      {
        paper_id: 'rs-paper-002',
        title: 'Scalable Passivation for Perovskite Solar Modules',
        document_status: 'full_text',
        objective: 'Improve reproducibility of scalable perovskite solar cells.',
        methodology: 'Plasma polymer passivation.',
        reported_results: ['Passivated devices retained 94% efficiency after ambient exposure.'],
        limitations: [
          'Yet, the scalability of these devices is a challenge due to their low reproducibility and stability under environmental conditions.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'rs-paper-002',
            finding: 'Limitations',
            page: 1,
            section: 'Abstract',
            excerpt: 'Yet, the scalability of these devices is a challenge due to their low reproducibility and stability under environmental conditions.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'rs-paper-009',
        title: 'Thin-Film Photovoltaic Technologies Review',
        document_status: 'full_text',
        objective: 'Compare thin-film PV scalability and cost-effectiveness.',
        methodology: 'Comparative thin-film PV analysis.',
        reported_results: ['Thin-film modules reduce raw semiconductor usage.'],
        limitations: [
          'Thin-film photovoltaic (PV) technologies address crucial challenges in solar energy applications, including scalability, cost-effectiveness, and environmental sustainability.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'rs-paper-009',
            finding: 'Limitations',
            page: 1,
            section: 'Abstract',
            excerpt: 'Thin-film photovoltaic (PV) technologies address crucial challenges in solar energy applications, including scalability, cost-effectiveness, and environmental sustainability.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'rs-paper-003',
        title: 'Extraction Layer Selection in Encapsulated PSCs',
        document_status: 'full_text',
        objective: 'Evaluate extraction layer corrosion and efficiency limits.',
        methodology: 'Extraction layer screening.',
        reported_results: ['Demonstrated 18.5% PCE with selected contact layers.'],
        limitations: [
          'The often-reported low stability of PSCs is caused by different degradation processes of the absorber material, as well as the corrosion of the extraction and contact layers.',
          'This method has shown its efficiency, but it is limited to an available selection of extraction layers and limits free choice, regarding the largest open-circuit voltage and hence the highest cell efficiencies.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'rs-paper-003',
            finding: 'Limitations',
            page: 2,
            section: 'Introduction',
            excerpt: 'The often-reported low stability of PSCs is caused by different degradation processes of the absorber material, as well as the corrosion of the extraction and contact layers.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          },
          {
            paper_id: 'rs-paper-003',
            finding: 'Limitations',
            page: 3,
            section: 'Introduction',
            excerpt: 'This method has shown its efficiency, but it is limited to an available selection of extraction layers and limits free choice, regarding the largest open-circuit voltage and hence the highest cell efficiencies.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'rs-paper-004',
        title: 'Low-Temperature Processing of Perovskite Films',
        document_status: 'full_text',
        objective: 'Lower annealing temperature of perovskite films.',
        methodology: 'Low-temperature film annealing.',
        reported_results: ['Low-temperature film achieved 16% efficiency.'],
        limitations: [
          'However, achieving high-performing photovoltaic devices processed at low temperatures is still challenging.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'rs-paper-004',
            finding: 'Limitations',
            page: 1,
            section: 'Abstract',
            excerpt: 'However, achieving high-performing photovoltaic devices processed at low temperatures is still challenging.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(corpus.analyses);
  // 1. Outline & no-degradation positive statements must NOT enter limitations
  assert.equal(norm.limitations.some(l => /In this chapter, we report|exhibited no degradation/i.test(l.text)), false);

  const clusters = clusterObservations(norm, corpus.analyses);
  const tensions = detectContradictionsAndTensions(corpus.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, corpus.analyses, corpus.research_topic, tensions);

  const allTitles = gaps.map(g => g.title).join(' | ');
  const allRqs = gaps.flatMap(g => g.proposed_research_questions || []).join(' | ');

  // 2. No ML/computing jargon in PV cluster titles, and no awkward "Photovoltaic Devices Processed"
  assert.equal(/Computational, Communication|Generalization, Heterogeneity|Photovoltaic Devices Processed/i.test(allTitles), false, `Unexpected gap title: ${allTitles}`);

  // 3. No positive open-circuit voltage / cell efficiencies leakage in RQs
  assert.equal(/open-circuit voltage|cell efficiencies/i.test(allRqs), false, `Positive metric leaked into RQ: ${allRqs}`);

  // 4. Exact RQ paper_id attribution matches the paper that stated the limitation
  const scalabilityGap = gaps.find(g => g.cluster_ref === 'cluster-scalability-efficiency');
  assert.ok(scalabilityGap);
  if (scalabilityGap.description.includes('low reproducibility')) {
    assert.ok(scalabilityGap.proposed_research_questions[0].includes('rs-paper-002'), `Expected rs-paper-002 attribution, got: ${scalabilityGap.proposed_research_questions[0]}`);
  }

  // 5. Tension observationA never truncates mid-word
  const tradeOff = tensions.find(t => t.id === 'tension-efficacy-vs-constraints');
  assert.ok(tradeOff);
  assert.equal(/\senhanced p"\)\.?$/i.test(tradeOff.observationA), false);
});

test('Prompt 8 (§7.1): Adjacent research directions are excluded from primary gap list across PV and clinical prediction topics', () => {
  const pvVoc = classifyResearchScopeRelevance(
    'This method is limited to an available selection of extraction layers regarding the largest open-circuit voltage and highest cell efficiencies.',
    'Perovskite Solar Cell Encapsulation Stability',
    { title: 'Charge Extraction Layer Optimization', objective: 'Maximize open-circuit voltage.' }
  );
  assert.equal(pvVoc.scope, 'adjacent');

  const pvThinFilm = classifyResearchScopeRelevance(
    'This paper reviews critically thin-film PV technologies including a-Si, CdTe, and CIGS solar modules.',
    'Perovskite Solar Cell Encapsulation Stability',
    { title: 'Review of Thin-Film Photovoltaics', objective: 'Survey a-Si, CdTe, and CIGS technologies.' }
  );
  assert.equal(pvThinFilm.scope, 'adjacent');

  const pdTreatment = classifyResearchScopeRelevance(
    'Long-term levodopa therapy induces motor fluctuations and dyskinesia in advanced patients.',
    "Parkinson's Disease Prediction Using Deep Learning",
    { title: 'Pharmacological Management of Motor Fluctuations', objective: 'Evaluate dopamine replacement dosing.' }
  );
  assert.equal(pdTreatment.scope, 'adjacent');
});

test('Prompt 8 (§7.2): Directly relevant limitations are retained in both PV encapsulation and PD prediction topics', () => {
  const pvBarrier = classifyResearchScopeRelevance(
    'Moisture and oxygen ingress through micro-pinholes accelerates perovskite absorber decomposition and electrode corrosion.',
    'Perovskite Solar Cell Encapsulation Stability',
    { title: 'Encapsulation Barrier Films for Perovskite Solar Cells' }
  );
  assert.equal(pvBarrier.scope, 'directly_relevant');

  const pdGeneralization = classifyResearchScopeRelevance(
    'Convolutional neural network voice classifiers suffer performance drops under external multi-center validation due to cross-cohort domain shift.',
    "Parkinson's Disease Prediction Using Deep Learning",
    { title: 'Deep Speech Classification for Parkinsonian Detection' }
  );
  assert.equal(pdGeneralization.scope, 'directly_relevant');
});

test('Prompt 8 (§7.3): Potentially relevant limitations require explicit supporting evidence linking to the target research scope', () => {
  const withoutStabilityLink = classifyResearchScopeRelevance(
    'Thermal cycling causes interfacial delamination across candidate transport layers.',
    'Perovskite Solar Cell Encapsulation Stability',
    {
      title: 'Thermal Cycling of Charge Transport Layers',
      objective: 'Measure series resistance under heat.',
      evidence: [{ finding: 'Experimental Results', excerpt: 'Series resistance rose slightly after annealing.' }]
    }
  );
  assert.equal(withoutStabilityLink.scope, 'adjacent');

  const withStabilityLink = classifyResearchScopeRelevance(
    'Thermal cycling causes interfacial delamination across candidate transport layers.',
    'Perovskite Solar Cell Encapsulation Stability',
    {
      title: 'Encapsulated Perovskite Module Reliability',
      objective: 'Evaluate barrier encapsulation stability.',
      evidence: [{ finding: 'Limitations', excerpt: 'Interfacial delamination opened moisture ingress pathways and accelerated perovskite degradation.' }]
    }
  );
  assert.equal(withStabilityLink.scope, 'potentially_relevant');
});

test('Prompt 8 (§7.4): Positive experimental results and protective outcomes are never classified as limitations or limitation evidence', () => {
  const positiveStatement = 'The encapsulated MAPbBr3 film exhibited no degradation after 1000 hours of damp-heat exposure.';
  assert.equal(isPositiveProtectiveOrMitigationStatement(positiveStatement), true);
  assert.equal(
    isExcerptRelevantToGap(
      { finding: 'Limitations', excerpt: positiveStatement },
      'perovskite moisture degradation',
      { isSpeculative: false, allowResults: false }
    ),
    false
  );
  assert.equal(
    isExcerptRelevantToGap(
      { finding: 'Experimental Results', excerpt: 'Our deep learning classifier achieved 97.4% accuracy on internal validation.' },
      'Parkinson prediction generalization',
      { isSpeculative: false, allowResults: false }
    ),
    false
  );
});

test('Prompt 8 (§7.5): Research questions remain faithful to source limitations without injecting unrelated experimental settings', () => {
  const corpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p8-rq-faithfulness',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'pv-layer-01',
        title: 'Encapsulated Perovskite Interface Stability',
        document_status: 'full_text',
        objective: 'Evaluate encapsulation stability and transport-layer corrosion.',
        methodology: 'Encapsulated device impedance analysis.',
        reported_results: ['Encapsulated devices maintained performance under room storage.'],
        limitations: ['Transport layers remain restricted to a narrow set of corrosion-resistant contacts that limit interface stability.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-layer-01',
            finding: 'Limitations',
            page: 5,
            section: 'Discussion',
            excerpt: 'Transport layers remain restricted to a narrow set of corrosion-resistant contacts that limit interface stability.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };
  const norm = normalizeObservations(corpus.analyses);
  const clusters = clusterObservations(norm, corpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, corpus.analyses, corpus.research_topic, []);
  assert.equal(gaps.length, 1);
  const rq = gaps[0].proposed_research_questions[0];
  assert.equal(/accelerated aging|IEC 61215|damp-heat/i.test(rq), false, `Unrelated aging protocol injected into RQ: ${rq}`);
  assert.match(rq, /pv-layer-01/);
  assert.match(rq, /corrosion-resistant contacts|interface stability|transport layers/i);
});

test('Prompt 8 (§7.6): Unrelated background, review-outline, and non-limitation excerpts are rejected as supporting gap evidence', () => {
  const reviewIntro = 'This paper reviews critically the state of the art in thin-film PV technologies.';
  const climateIntro = 'Under the scenario of the climate crisis, renewable energy adoption has grown rapidly.';
  const outlineSentence = 'Additionally, this paper explores current innovations in photovoltaic manufacturing.';

  assert.equal(isReviewOrIntroBackgroundSentence(reviewIntro), true);
  assert.equal(isReviewOrIntroBackgroundSentence(climateIntro), true);
  assert.equal(isReviewOrIntroBackgroundSentence(outlineSentence), true);

  assert.equal(
    isExcerptRelevantToGap(
      { finding: 'Research Objective', excerpt: climateIntro },
      'perovskite moisture barrier degradation',
      { isSpeculative: false, allowResults: false }
    ),
    false
  );
  assert.equal(
    isExcerptRelevantToGap(
      { finding: 'Core Paper Statement', excerpt: 'We fabricate perovskite solar cells using spin coating.' },
      'perovskite moisture barrier degradation',
      { isSpeculative: false, allowResults: false }
    ),
    false
  );
});

test('Prompt 8 (§7.7): Paper-ID attribution matches across gaps, supporting evidence, and research questions', () => {
  const corpus = {
    schema_version: '2.0.0',
    project_id: 'rs-p8-attribution',
    research_topic: "Parkinson's Disease Prediction Using Deep Learning",
    analyses: [
      {
        paper_id: 'pd-voice-01',
        title: 'CNN Speech Classification for Parkinsonian Screening',
        document_status: 'full_text',
        objective: 'Predict PD from sustained vowel phonations.',
        methodology: '1D CNN with 5-fold cross-validation.',
        reported_results: ['91% accuracy on internal split.'],
        limitations: ['Small single-center speech cohorts overfit acoustic recording conditions and fail external validation.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pd-voice-01',
            finding: 'Limitations',
            page: 6,
            section: 'Limitations',
            excerpt: 'Small single-center speech cohorts overfit acoustic recording conditions and fail external validation.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pd-gait-02',
        title: 'Wearable Gait Transformer for Freezing of Gait Prediction',
        document_status: 'full_text',
        objective: 'Predict freezing of gait using wearable IMU streams.',
        methodology: 'Temporal transformer evaluated on wearable inertial sensors.',
        reported_results: ['0.88 ROC-AUC on home-monitoring data.'],
        limitations: ['Severe class imbalance in freezing of gait episodes degrades sensitivity across unseen patients.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pd-gait-02',
            finding: 'Limitations',
            page: 8,
            section: 'Discussion',
            excerpt: 'Severe class imbalance in freezing of gait episodes degrades sensitivity across unseen patients.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };
  const norm = normalizeObservations(corpus.analyses);
  const clusters = clusterObservations(norm, corpus.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, corpus.analyses, corpus.research_topic, []);
  const nonSpecGaps = gaps.filter(g => !g.is_speculative);
  assert.ok(nonSpecGaps.length >= 1);
  for (const gap of nonSpecGaps) {
    const allowedIds = new Set(gap.affected_paper_ids);
    for (const ev of gap.supporting_evidence) {
      assert.ok(allowedIds.has(ev.paper_id), `Evidence ${ev.paper_id} not in gap affected_paper_ids`);
    }
    const rq = gap.proposed_research_questions[0] || '';
    const citedMatch = rq.match(/\bpd-(?:voice-01|gait-02)\b/);
    assert.ok(citedMatch, `RQ missing valid source paper ID: ${rq}`);
    assert.ok(allowedIds.has(citedMatch[0]), `RQ cited ${citedMatch[0]} outside gap affected_paper_ids`);
  }
});

test('Prompt 8 (§7.8 & §6): Speculative opportunities remain explicitly labelled and 13-section disclosures distinguish completeness from accuracy', () => {
  const norm = normalizeObservations(SAMPLE_OUTPUT_2.analyses);
  const clusters = clusterObservations(norm, SAMPLE_OUTPUT_2.analyses);
  const tensions = detectContradictionsAndTensions(SAMPLE_OUTPUT_2.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, SAMPLE_OUTPUT_2.analyses, SAMPLE_OUTPUT_2.research_topic, tensions);
  const report = buildFinalGapReport(SAMPLE_OUTPUT_2, gaps, clusters, tensions, norm);
  const docModel = buildAcademicReportDocumentModel(report, { output2Data: SAMPLE_OUTPUT_2 });
  const md = generateMarkdownReport(report, { output2Data: SAMPLE_OUTPUT_2 });

  const speculative = gaps.filter(g => g.is_speculative);
  assert.ok(speculative.length >= 1);
  speculative.forEach(sp => {
    assert.equal(sp.gap_category, 'Speculative Opportunity');
    assert.equal(sp.evidence_strength, 'speculative');
    assert.match(sp.title, /^Exploratory Future Direction:/);
  });

  assert.match(docModel.limitationsOfAnalysis.humanVerificationRequirement, /do not imply scientific accuracy/i);
  assert.match(md, /do not imply scientific accuracy/i);
});

test('Final Micro-Fix (§1): Perovskite gap titles omit "Cost" unless supporting excerpts explicitly establish a cost limitation, and ignore generic cost-effectiveness claims', () => {
  const pvScalabilityNoCost = {
    schema_version: '2.0.0',
    project_id: 'rs-mf-pv-nocost',
    research_topic: 'Perovskite Solar Cell Encapsulation Stability',
    analyses: [
      {
        paper_id: 'pv-scale-01',
        title: 'Plasma Polymer Encapsulation Barriers for Perovskite Solar Cells',
        document_status: 'full_text',
        objective: 'Evaluate cost-effective plasma polymer encapsulation for stable perovskite solar cells.',
        methodology: 'Environmental stability and scalability testing.',
        reported_results: ['This cost-effective passivation strategy significantly improved moisture resistance.'],
        limitations: [
          'Yet, the scalability of these devices is a challenge due to their low reproducibility and stability under environmental conditions.'
        ],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pv-scale-01',
            finding: 'Limitations',
            page: 1,
            section: 'Abstract',
            excerpt: 'Yet, the scalability of these devices is a challenge due to their low reproducibility and stability under environmental conditions.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          },
          {
            paper_id: 'pv-scale-01',
            finding: 'Experimental Results',
            page: 3,
            section: 'Results',
            excerpt: 'Perovskite solar cells offer a cost-effective alternative to silicon photovoltaics.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm1 = normalizeObservations(pvScalabilityNoCost.analyses);
  const clusters1 = clusterObservations(norm1, pvScalabilityNoCost.analyses);
  const gaps1 = formulateCandidateGaps(clusters1, norm1, pvScalabilityNoCost.analyses, pvScalabilityNoCost.research_topic, []);
  const report1 = buildFinalGapReport(pvScalabilityNoCost, gaps1, clusters1, [], norm1);

  assert.equal(gaps1.length, 1);
  assert.match(gaps1[0].title, /Scalability & Reproducibility/i);
  assert.equal(/\bCost\b/i.test(gaps1[0].title), false, `Unsupported Cost leaked into gap title: ${gaps1[0].title}`);
  assert.equal(/\bCost\b/i.test(report1.observation_clusters[0].name), false, `Unsupported Cost leaked into Section 9 cluster name: ${report1.observation_clusters[0].name}`);

  // When an excerpt explicitly states a cost barrier, "Cost" IS permitted
  const pvWithExplicitCost = {
    ...pvScalabilityNoCost,
    project_id: 'rs-mf-pv-withcost',
    analyses: [
      {
        ...pvScalabilityNoCost.analyses[0],
        paper_id: 'pv-cost-02',
        limitations: ['High fabrication costs and poor batch-to-batch reproducibility limit industrial scalability of barrier coatings.'],
        evidence: [
          {
            paper_id: 'pv-cost-02',
            finding: 'Limitations',
            page: 4,
            section: 'Discussion',
            excerpt: 'High fabrication costs and poor batch-to-batch reproducibility limit industrial scalability of barrier coatings.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };
  const norm2 = normalizeObservations(pvWithExplicitCost.analyses);
  const clusters2 = clusterObservations(norm2, pvWithExplicitCost.analyses);
  const gaps2 = formulateCandidateGaps(clusters2, norm2, pvWithExplicitCost.analyses, pvWithExplicitCost.research_topic, []);
  assert.equal(gaps2.length, 1);
  assert.match(gaps2[0].title, /\bCost\b/i);
});

test('Final Micro-Fix (§2): Rejects DBS optimization and control-theory studies in Parkinson prediction even when title contains Parkinson, Deep Learning, and Predictive', () => {
  const pdTopic = "Parkinson's Disease Prediction Using Deep Learning";

  // 1. Deep Learning MPC for DBS paper must be classified adjacent
  const dbsMpcScope = classifyResearchScopeRelevance(
    'A limitation of the multi-step predictor approach is that it is unable to ensure recursive feasibility since there is no guarantee that the errors in multi-step predictions will be consistent for predictions made at different times.',
    pdTopic,
    {
      title: "Deep Learning Model Predictive Control for Deep Brain Stimulation in Parkinson's Disease",
      objective: 'Design a deep learning MPC feedback controller for closed-loop DBS stimulation.',
      methodology: 'Receding-horizon multi-step predictor for adaptive stimulation control.'
    }
  );
  assert.equal(dbsMpcScope.scope, 'adjacent');

  // 2. Unrelated Lyapunov / PID control-system study mentioning Parkinson in title must also be rejected
  const pidControlScope = classifyResearchScopeRelevance(
    'Closed-loop PID controller gains cannot guarantee Lyapunov stability under actuator saturation.',
    pdTopic,
    {
      title: "Deep Predictive Control for Neuromodulation in Parkinson's Disease",
      objective: 'Stabilize stimulation feedback loop via adaptive control law.'
    }
  );
  assert.equal(pidControlScope.scope, 'adjacent');

  // 3. Statement explicitly linking prediction error to PD disease/symptom prediction IS retained
  const linkedPredScope = classifyResearchScopeRelevance(
    'Multi-step predictor errors degrade early freezing-of-gait onset prediction before closed-loop stimulation.',
    pdTopic,
    {
      title: "Predictive Freezing-of-Gait Detection Using Deep Learning in Parkinson's Disease",
      objective: "Predict Parkinson's disease freezing-of-gait episodes from wearable sensors."
    }
  );
  assert.equal(linkedPredScope.scope, 'directly_relevant');

  // 4. End-to-end mixed corpus: RQs must ground in genuine PD diagnostic prediction papers, never DBS control
  const mixedCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-mf-pd-control-filter',
    research_topic: pdTopic,
    analyses: [
      {
        paper_id: 'pd-dbs-mpc',
        title: "Deep Learning Model Predictive Control for Deep Brain Stimulation in Parkinson's Disease",
        document_status: 'full_text',
        objective: 'Optimize closed-loop deep brain stimulation parameters via neural MPC.',
        methodology: 'Model predictive control with multi-step predictor.',
        reported_results: ['Closed-loop DBS reduced stimulation energy in simulation.'],
        limitations: [
          'A limitation of the multi-step predictor approach is that it is unable to ensure recursive feasibility since there is no guarantee that the errors in multi-step predictions will be consistent for predictions made at different times.'
        ],
        future_work: ['Explore Lyapunov stability guarantees for closed-loop DBS controllers.'],
        evidence: [
          {
            paper_id: 'pd-dbs-mpc',
            finding: 'Limitations',
            page: 6,
            section: 'Conclusion',
            excerpt: 'A limitation of the multi-step predictor approach is that it is unable to ensure recursive feasibility since there is no guarantee that the errors in multi-step predictions will be consistent for predictions made at different times.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pd-diag-01',
        title: "Voice-Based Deep Learning Classification for Early Parkinson's Disease Detection",
        document_status: 'full_text',
        objective: "Predict early Parkinson's disease from sustained vowel recordings using CNNs.",
        methodology: '5-fold cross-validation on single-center speech recordings.',
        reported_results: ['Achieved 93.2% accuracy on internal split.'],
        limitations: ['Single-center voice datasets lack external multi-center validation and degrade across noisy consumer microphones.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'pd-diag-01',
            finding: 'Limitations',
            page: 5,
            section: 'Discussion',
            excerpt: 'Single-center voice datasets lack external multi-center validation and degrade across noisy consumer microphones.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'pd-diag-02',
        title: "Multimodal MRI and Gait Transformers for Parkinson's Disease Prediction",
        document_status: 'full_text',
        objective: 'Predict PD diagnosis and severity across neuroimaging and wearable gait sensors.',
        methodology: 'Cross-modal transformer evaluated on PPMI cohort.',
        reported_results: ['Reached 0.91 ROC-AUC on PPMI hold-out split.'],
        limitations: ['Small longitudinal sample sizes and class imbalance restrict differential diagnosis of early PD vs atypical parkinsonism.'],
        future_work: ['Validate multimodal prediction across independent prospective cohorts.'],
        evidence: [
          {
            paper_id: 'pd-diag-02',
            finding: 'Limitations',
            page: 8,
            section: 'Limitations',
            excerpt: 'Small longitudinal sample sizes and class imbalance restrict differential diagnosis of early PD vs atypical parkinsonism.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };

  const norm = normalizeObservations(mixedCorpus.analyses);
  const clusters = clusterObservations(norm, mixedCorpus.analyses);
  const tensions = detectContradictionsAndTensions(mixedCorpus.analyses, norm);
  const gaps = formulateCandidateGaps(clusters, norm, mixedCorpus.analyses, mixedCorpus.research_topic, tensions);
  const report = buildFinalGapReport(mixedCorpus, gaps, clusters, tensions, norm);

  const allGapPaperIds = gaps.flatMap(g => g.affected_paper_ids || []);
  const allRqs = report.research_questions.join(' | ');
  assert.equal(allGapPaperIds.includes('pd-dbs-mpc'), false, 'DBS control paper must be excluded from candidate gaps');
  assert.equal(/pd-dbs-mpc|recursive feasibility|multi-step predictor|Lyapunov/i.test(allRqs), false, `Control-theory limitation leaked into RQs: ${allRqs}`);
  assert.ok(allGapPaperIds.some(id => id === 'pd-diag-01' || id === 'pd-diag-02'), 'Gaps/RQs must remain grounded in genuine PD prediction papers');
  const rejectedIds = (report.research_scope?.rejected_out_of_scope_candidates || []).map(r => r.paper_id);
  assert.ok(rejectedIds.includes('pd-dbs-mpc'), 'DBS control paper should appear in rejected_out_of_scope_candidates');
});

test('Phase 2 Regression (Group 3): Abstract-only is_sufficient=false with preliminary report eligibility, single-term topic rejection, and linked_gap_ids ledger merge', () => {
  // 1. Abstract-only corpus with 0 full-text PDFs sets is_sufficient: false + can_generate_preliminary_report: true
  const absOnlyCorpus = {
    schema_version: '2.0.0',
    project_id: 'rs-abs-suff',
    research_topic: 'Graphene Supercapacitor Electrodes',
    analyses: [
      {
        paper_id: 'gr-1',
        title: 'Porous Graphene Electrodes for High-Rate Supercapacitors',
        document_status: 'abstract_only',
        objective: 'Improve graphene electrode capacitance under rapid charge cycling.',
        methodology: 'Hydrothermal graphene aerogel synthesis.',
        limitations: ['Restacking of graphene sheets reduces accessible electrolyte surface area over repeated cycling.'],
        future_work: ['Prevent graphene sheet restacking using heteroatom spacer pillars.'],
        evidence: [
          {
            paper_id: 'gr-1',
            finding: 'Limitations',
            page: null,
            section: 'Abstract',
            excerpt: 'Restacking of graphene sheets reduces accessible electrolyte surface area over repeated cycling.',
            evidence_status: 'verbatim_abstract',
            verification_status: 'abstract_only'
          }
        ]
      },
      {
        paper_id: 'gr-2',
        title: 'Nitrogen-Doped Graphene Supercapacitors in Aqueous Electrolytes',
        document_status: 'abstract_only',
        objective: 'Evaluate graphene electrode cycle stability.',
        methodology: 'Chemical vapor deposition graphene electrodes.',
        limitations: ['Graphene binder detachment and sheet restacking degrade cycling stability after 5,000 cycles.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'gr-2',
            finding: 'Limitations',
            page: null,
            section: 'Abstract',
            excerpt: 'Graphene binder detachment and sheet restacking degrade cycling stability after 5,000 cycles.',
            evidence_status: 'verbatim_abstract',
            verification_status: 'abstract_only'
          }
        ]
      }
    ]
  };

  const normAbs = normalizeObservations(absOnlyCorpus.analyses);
  const clAbs = clusterObservations(normAbs, absOnlyCorpus.analyses);
  const gapsAbs = formulateCandidateGaps(clAbs, normAbs, absOnlyCorpus.analyses, absOnlyCorpus.research_topic, []);
  const repAbs = buildFinalGapReport(absOnlyCorpus, gapsAbs, clAbs, [], normAbs);

  assert.equal(repAbs.evidence_sufficiency.is_sufficient, false);
  assert.equal(repAbs.evidence_sufficiency.can_generate_preliminary_report, true);
  assert.equal(repAbs.evidence_sufficiency.sufficiency_level, 'limited');
  assert.ok(gapsAbs.some(g => !g.is_speculative), 'Preliminary abstract-only report can still surface verified abstract gaps');

  // 2. Single-term topic filtering rejects completely unrelated papers even when majority are off-topic
  const mixedSingleTerm = {
    schema_version: '2.0.0',
    project_id: 'rs-single-term',
    research_topic: 'Graphene',
    analyses: [
      {
        paper_id: 'on-1',
        title: 'Graphene Oxide Membrane Desalination Performance',
        document_status: 'full_text',
        objective: 'Evaluate graphene oxide nanofiltration flux.',
        methodology: 'Cross-flow membrane testing.',
        limitations: ['Graphene oxide swelling limits long-term salt rejection stability in brine.'],
        future_work: ['Cross-link graphene laminates to suppress swelling.'],
        evidence: [
          {
            paper_id: 'on-1',
            finding: 'Limitations',
            page: 3,
            section: 'Discussion',
            excerpt: 'Graphene oxide swelling limits long-term salt rejection stability in brine.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'off-1',
        title: 'Autonomous Quadrotor Trajectory Planning in Wind',
        document_status: 'full_text',
        objective: 'Plan drone flight paths.',
        methodology: 'Model predictive control.',
        limitations: ['Wind gust estimation latency destabilizes quadrotor hovering control.'],
        future_work: ['Add onboard anemometer fusion.'],
        evidence: [
          {
            paper_id: 'off-1',
            finding: 'Limitations',
            page: 5,
            section: 'Limitations',
            excerpt: 'Wind gust estimation latency destabilizes quadrotor hovering control.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      },
      {
        paper_id: 'off-2',
        title: 'Compiler Register Allocation for Embedded DSPs',
        document_status: 'full_text',
        objective: 'Minimize spill code in DSP compilers.',
        methodology: 'Graph coloring allocator.',
        limitations: ['Irregular register banks complicate static spill cost heuristics in legacy compilers.'],
        future_work: ['Not reported'],
        evidence: [
          {
            paper_id: 'off-2',
            finding: 'Limitations',
            page: 4,
            section: 'Conclusion',
            excerpt: 'Irregular register banks complicate static spill cost heuristics in legacy compilers.',
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };
  const normSingle = normalizeObservations(mixedSingleTerm.analyses);
  const clSingle = clusterObservations(normSingle, mixedSingleTerm.analyses);
  const gapsSingle = formulateCandidateGaps(clSingle, normSingle, mixedSingleTerm.analyses, mixedSingleTerm.research_topic, []);
  const singleGapPaperIds = gapsSingle.flatMap(g => g.affected_paper_ids || []);
  assert.equal(singleGapPaperIds.includes('off-1'), false);
  assert.equal(singleGapPaperIds.includes('off-2'), false);
  assert.ok(singleGapPaperIds.includes('on-1'));

  // 3. supportingEvidenceLedger preserves ALL linked_gap_ids when an excerpt supports multiple gaps
  const sharedExcerpt = 'Scalability overhead and privacy leakage degrade federated convergence under heterogeneous edge nodes.';
  const multiGapOut2 = {
    schema_version: '2.0.0',
    project_id: 'rs-ledger-merge',
    research_topic: 'Federated Learning',
    analyses: [
      {
        paper_id: 'fl-m1',
        title: 'Federated Learning Systems Study',
        document_status: 'full_text',
        objective: 'Study federated convergence.',
        methodology: 'FedAvg simulation.',
        evidence: [
          {
            paper_id: 'fl-m1',
            finding: 'Limitations',
            page: 2,
            section: 'Limitations',
            excerpt: sharedExcerpt,
            evidence_status: 'verbatim_full_text',
            verification_status: 'verified'
          }
        ]
      }
    ]
  };
  const fakeMultiGaps = [
    {
      gap_id: 'gap-001',
      title: 'Gap One',
      is_speculative: false,
      supporting_papers: [{ paper_id: 'fl-m1', title: 'Federated Learning Systems Study', year: 2024 }],
      affected_paper_ids: ['fl-m1'],
      supporting_evidence: [{ paper_id: 'fl-m1', excerpt: sharedExcerpt, page: 2, section: 'Limitations' }],
      evidence_strength: 'weak',
      evidence_strength_label: 'Limited evidence',
      proposed_research_questions: ['RQ1?'],
      proposed_objectives: ['RO1.']
    },
    {
      gap_id: 'gap-002',
      title: 'Gap Two',
      is_speculative: false,
      supporting_papers: [{ paper_id: 'fl-m1', title: 'Federated Learning Systems Study', year: 2024 }],
      affected_paper_ids: ['fl-m1'],
      supporting_evidence: [{ paper_id: 'fl-m1', excerpt: sharedExcerpt, page: 2, section: 'Limitations' }],
      evidence_strength: 'weak',
      evidence_strength_label: 'Limited evidence',
      proposed_research_questions: ['RQ2?'],
      proposed_objectives: ['RO2.']
    }
  ];
  const mergedReport = buildFinalGapReport(multiGapOut2, fakeMultiGaps, [], []);
  assert.equal(mergedReport.supporting_evidence.length, 1);
  assert.deepEqual(mergedReport.supporting_evidence[0].linked_gap_ids, ['gap-001', 'gap-002']);
});

test('Phase 2 Regression (Group 4): Preserves Unverified Candidate labels, emits n.d. across UI/MD/DOCX/PDF/BibTeX, and strips fabricated author/venue placeholders', async () => {
  assert.equal(formatIeeeAuthors(['Unknown Author', 'Anonymous Scholar']), 'Author(s) not listed');
  const ieeeRef = formatIeeeReference(
    { paper_id: 'p-nd', citation_text: 'Unknown Author (n.d.). Sparse Kernel Scaling. Academic Repository.', verified_evidence_citations: 0 },
    { paper_id: 'p-nd', title: 'Sparse Kernel Scaling', authors: [], year: null, source: null, document_status: 'abstract_only' },
    1
  );
  assert.ok(ieeeRef.ieeeText.includes('Author(s) not listed'));
  assert.ok(ieeeRef.ieeeText.includes('n.d.'));
  assert.equal(ieeeRef.ieeeText.includes('Academic Repository'), false);
  assert.equal(ieeeRef.ieeeText.includes('Unknown Author'), false);

  const bib = generateBibTeX({ title: 'Sparse Kernel Scaling', authors: ['Jane Doe'], year: null, source: null });
  assert.ok(bib.includes('year      = {n.d.}'));
  assert.equal(bib.includes('2024'), false);
  assert.equal(bib.includes('Preprint'), false);

  const prelimOutput2 = {
    schema_version: '2.0.0',
    project_id: 'rs-p2-g4',
    research_topic: 'Federated Clinical Diagnostics',
    analyses: [
      {
        paper_id: 'fed-nd-1',
        title: 'Federated Clinical Diagnostics Without Central Labeling',
        authors: [],
        year: null,
        source: null,
        document_status: 'abstract_only',
        objective: 'Evaluate federated training across hospital clinics.',
        methodology: 'FedAvg without cross-site calibration (abstract-only).',
        algorithms: ['FedAvg'],
        dataset: { name: 'Not reported', size: 'Not reported', domain: 'Healthcare' },
        evaluation_metrics: ['AUROC'],
        reported_results: ['Reported baseline AUROC on abstract summary.'],
        limitations: ['Client label shift degrades cross-hospital diagnostic generalization.'],
        future_work: ['Explore client-side conformal calibration across hospitals.'],
        evidence: []
      }
    ]
  };
  const norm = normalizeObservations(prelimOutput2.analyses);
  const clusters = clusterObservations(norm, prelimOutput2.analyses);
  const gaps = formulateCandidateGaps(clusters, norm, prelimOutput2.analyses, prelimOutput2.research_topic, []);
  const report = buildFinalGapReport(prelimOutput2, gaps, clusters, [], norm);

  assert.equal(report.evidence_sufficiency.is_sufficient, false);
  assert.equal(report.evidence_sufficiency.can_generate_preliminary_report, true);
  assert.equal(report.references[0].citation_text.includes('Unknown Author'), false);
  assert.equal(report.references[0].citation_text.includes('Academic Repository'), false);
  assert.ok(report.references[0].citation_text.includes('n.d.'));

  const model = buildAcademicReportDocumentModel(report, { output2Data: prelimOutput2 });
  const demoted = model.unverifiedCandidates.find(
    sp => sp.gapCategory === 'Unverified Candidate (Requires Review)'
  );
  assert.ok(demoted);
  assert.equal(demoted.isUnverifiedCandidate, true);
  assert.equal(demoted.evidenceStrengthLabel, 'Limited evidence');
  assert.equal(
    model.futureResearchDirections.speculativeOpportunities.some(
      sp => sp.gapCategory === 'Unverified Candidate (Requires Review)'
    ),
    false
  );
  assert.ok(model.executiveSummary.mainFindings.includes('Preliminary Synthesis'));

  const md = generateMarkdownReport(report, { output2Data: prelimOutput2 });
  assert.ok(md.includes('Unverified Candidate (Requires Review)'));
  assert.ok(md.includes('n.d.'));
  assert.equal(md.includes('Unknown Author'), false);
  assert.equal(md.includes('Academic Repository'), false);

  const docxBlob = await generateDocxBlob(report, { output2Data: prelimOutput2 });
  assert.ok(docxBlob.size > 1000);
  const pdfBlob = generatePdfBlob(report, { output2Data: prelimOutput2 });
  assert.ok(pdfBlob.size > 1000);
});



