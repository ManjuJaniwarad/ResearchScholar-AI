import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  validateOutput1Payload,
  validatePdfFile,
  identifySectionHeadings,
  chunkDocumentWithPages,
  retrieveRelevantChunks,
  findActualPageForExcerpt,
  analyzePaperRecord,
  cleanPdfPages,
  isCompleteAcademicSentence,
  isPublisherOrTemplateOrMastheadSentence,
  isPositiveProtectiveOrMitigationStatement,
  generateCrossPaperSynthesis,
  buildModule3Output,
  validateModule3Schema,
  NOT_REPORTED,
  SAMPLE_OUTPUT_1
} from './paperAnalysisEngine.js';

test('validateOutput1Payload validates compliant Output 1 JSON correctly', () => {
  const result = validateOutput1Payload(SAMPLE_OUTPUT_1);
  assert.equal(result.valid, true);
  assert.equal(result.errors.length, 0);
  assert.equal(result.paperCount, 5);
  assert.equal(result.project_id, 'rs-proj-mwd1ajtz');
  assert.equal(result.research_topic, 'Attention Mechanisms in Deep Learning');
});

test('validateOutput1Payload catches missing required fields', () => {
  const invalidPayload = { schema_version: '1.0.0' };
  const result = validateOutput1Payload(invalidPayload);
  assert.equal(result.valid, false);
  assert.ok(result.errors.some(e => e.includes('project_id')));
  assert.ok(result.errors.some(e => e.includes('research_topic')));
  assert.ok(result.errors.some(e => e.includes('papers')));
});

test('validatePdfFile enforces PDF MIME, extension and size limits', () => {
  const validFile = { name: 'paper.pdf', type: 'application/pdf', size: 1024 * 500 };
  assert.equal(validatePdfFile(validFile).valid, true);

  const nonPdfFile = { name: 'paper.docx', type: 'application/msword', size: 1024 * 500 };
  assert.equal(validatePdfFile(nonPdfFile).valid, false);

  const oversizedFile = { name: 'large.pdf', type: 'application/pdf', size: 40 * 1024 * 1024 };
  assert.equal(validatePdfFile(oversizedFile).valid, false);
});

test('identifySectionHeadings preserves real page numbers across multi-page documents', () => {
  const pages = [
    { pageNumber: 1, text: 'Abstract\nWe investigate quantum error correction in superconducting qubits.' },
    { pageNumber: 2, text: '1. Introduction\nDecoherence remains the key challenge in quantum processors.\n3. Methodology\nWe employ surface code stabilizer measurements.' },
    { pageNumber: 3, text: '4. Results\nOur experiments achieve a logical error rate of 0.14% per cycle.\nLimitations\nCryogenic wiring overhead limits qubit scaling.' }
  ];

  const sections = identifySectionHeadings(pages);
  const intro = sections.find(s => s.heading === 'Introduction');
  const methods = sections.find(s => s.heading === 'Methodology & Proposed Architecture');
  const results = sections.find(s => s.heading === 'Results & Findings');
  const limits = sections.find(s => s.heading === 'Limitations');

  assert.equal(intro?.page, 2);
  assert.equal(methods?.page, 2);
  assert.equal(results?.page, 3);
  assert.equal(limits?.page, 3);
});

test('chunkDocumentWithPages and retrieveRelevantChunks select relevant pages from large docs', () => {
  const pages = Array.from({ length: 12 }, (_, idx) => ({
    pageNumber: idx + 1,
    text:
      idx === 4
        ? 'Methodology\nWe train a Surface Code Decoder using a Graph Neural Network on 50,000 syndrome samples.'
        : idx === 8
        ? 'Results\nThe decoder achieves 99.2% logical fidelity and reduces inference latency to 1.4 microseconds.\nLimitations\nPerformance degrades under correlated leakage noise.'
        : `Background filler paragraph on page ${idx + 1} discussing historical literature context.`
  }));

  const chunks = chunkDocumentWithPages(pages, 1000, 100);
  assert.equal(chunks.length, 12);

  const relevant = retrieveRelevantChunks(chunks, 'surface code decoder accuracy limitations', 4);
  assert.equal(relevant.length, 4);
  const selectedPages = relevant.map(c => c.startPage);
  assert.ok(selectedPages.includes(5), 'Must retrieve methodology page 5');
  assert.ok(selectedPages.includes(9), 'Must retrieve results & limitations page 9');
});

test('analyzePaperRecord does NOT invent datasets, accuracy numbers, or page numbers when missing', () => {
  const sparsePaper = {
    paper_id: 'rs-sparse-001',
    title: 'Theoretical Remarks on Ceramic Catalysis',
    authors: ['A. Researcher'],
    year: 2025,
    abstract: 'This conceptual note discusses thermal stability mechanisms in porous ceramic catalysts without reporting experimental benchmarks.',
    open_access_status: 'gold',
    pdf_url: 'https://example.org/unavailable.pdf' // even with pdf_url, no actual fullText/pages parsed!
  };

  const analysis = analyzePaperRecord(sparsePaper);

  // Must honestly mark abstract_only since no PDF pages were extracted
  assert.equal(analysis.document_status, 'abstract_only');
  assert.equal(analysis.analysis_status, 'completed_abstract_only');

  // Must NEVER invent results, datasets, algorithms, or limitations
  assert.equal(analysis.dataset.name, NOT_REPORTED);
  assert.deepEqual(analysis.algorithms, [NOT_REPORTED]);
  assert.deepEqual(analysis.metrics, [NOT_REPORTED]);
  assert.deepEqual(analysis.reported_results, [NOT_REPORTED]);
  assert.equal(analysis.reported_performance, NOT_REPORTED);
  assert.deepEqual(analysis.limitations, [NOT_REPORTED]);

  // Must NEVER fabricate page numbers when abstract-only
  assert.ok(analysis.evidence.length >= 1);
  assert.equal(analysis.evidence[0].page, null);
  assert.equal(analysis.evidence[0].evidence_status, 'verbatim_abstract');
});

test('analyzePaperRecord grounds full-text PDF claims to exact actual page numbers', () => {
  const pages = [
    {
      pageNumber: 1,
      text: 'Abstract\nIn this paper, we propose a Transformer decoder for clinical ECG classification.'
    },
    {
      pageNumber: 2,
      text: 'Methodology\nWe train our model on the MIMIC-IV dataset containing 42,000 samples using binary cross-entropy loss.'
    },
    {
      pageNumber: 3,
      text: 'Results\nOur approach achieves 94.6% accuracy and 0.91 ROC-AUC on held-out patient cohorts.\nLimitations\nThe dataset is restricted to single-center ICU recordings.\nFuture Work\nFuture research will validate across multi-center ambulatory telemetry.'
    }
  ];

  const fullPaper = {
    paper_id: 'rs-full-001',
    title: 'Transformer Decoding for Clinical ECG Classification',
    authors: ['Jane Doe'],
    year: 2025,
    abstract: 'In this paper, we propose a Transformer decoder for clinical ECG classification.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  };

  const analysis = analyzePaperRecord(fullPaper);
  assert.equal(analysis.document_status, 'full_text');
  assert.equal(analysis.analysis_status, 'completed_full_text');
  assert.ok(analysis.algorithms.includes('Transformer'));
  assert.equal(analysis.dataset.name, 'MIMIC-III / MIMIC-IV');
  assert.ok(analysis.metrics.some(m => m.includes('Accuracy')));
  assert.ok(analysis.reported_performance.includes('94.6%'));

  // Verify exact page-level evidence mapping
  const resultEv = analysis.evidence.find(e => e.finding === 'Experimental Results');
  const limitEv = analysis.evidence.find(e => e.finding === 'Limitations');
  assert.equal(resultEv?.page, 3);
  assert.equal(limitEv?.page, 3);
  assert.equal(resultEv?.evidence_status, 'verbatim_full_text');
  assert.equal(findActualPageForExcerpt('achieves 94.6% accuracy', pages), 3);
});

test('buildModule3Output generates compliant Output 2 schema accepted by Module 3', () => {
  const analyses = SAMPLE_OUTPUT_1.papers.map(p => analyzePaperRecord(p));
  const synthesis = generateCrossPaperSynthesis(analyses, SAMPLE_OUTPUT_1.research_topic);
  const output2 = buildModule3Output(SAMPLE_OUTPUT_1, analyses, synthesis);

  assert.equal(output2.schema_version, '2.0.0');
  assert.equal(output2.project_id, SAMPLE_OUTPUT_1.project_id);
  assert.equal(output2.research_topic, SAMPLE_OUTPUT_1.research_topic);
  assert.equal(output2.analyses.length, 5);

  const validation = validateModule3Schema(output2);
  assert.equal(validation.valid, true);
  assert.equal(validation.errors.length, 0);
  assert.equal(validation.analysisCount, 5);
});

test('analyzePaperRecord preserves inline colon section content (Limitations:, Future Work:) and validateOutput1Payload rejects duplicates', () => {
  const pages = [
    { pageNumber: 1, text: '1. Introduction\nIn this paper we study federated medical imaging using FedAvg on CheXpert dataset.' },
    { pageNumber: 2, text: '4. Results\nOur method achieves 89.3% AUROC.\nLimitations: High communication overhead limits edge deployment.\nFuture Work: Future research will investigate gradient compression.' }
  ];
  const a = analyzePaperRecord({
    paper_id: 'rs-colon-1',
    title: 'Federated Study',
    abstract: 'Federated study abstract.',
    pages,
    fullText: pages.map(p => p.text).join('\n')
  });
  assert.ok(a.limitations.some(l => l.includes('High communication overhead')));
  assert.ok(a.future_work.some(f => f.includes('gradient compression')));
  const limEv = a.evidence.find(e => e.finding === 'Limitations');
  assert.equal(limEv?.page, 2);

  const dup = validateOutput1Payload({
    schema_version: '1.0.0',
    project_id: 'p1',
    research_topic: 'Topic',
    papers: [
      { paper_id: 'rs-paper-001', title: 'A' },
      { paper_id: 'rs-paper-001', title: 'B' }
    ]
  });
  assert.equal(dup.valid, false);
  assert.ok(dup.errors.some(e => e.toLowerCase().includes('duplicate')));
});

test('analyzePaperRecord marks metadata-only and synthetic-description records as unavailable/incomplete with zero fabricated evidence', () => {
  const metadataOnly = analyzePaperRecord({
    paper_id: 'rs-meta-only',
    title: 'Clinical Federated Learning on Encrypted Hospital Cohorts',
    authors: ['J. Doe'],
    year: 2024,
    doi: '10.1000/meta.only',
    abstract: null
  });

  assert.equal(metadataOnly.document_status, 'unavailable');
  assert.equal(metadataOnly.analysis_status, 'incomplete');
  assert.equal(metadataOnly.abstract_available, false);
  assert.equal(metadataOnly.content_availability_status, 'metadata_only');
  assert.equal(metadataOnly.objective, NOT_REPORTED);
  assert.equal(metadataOnly.methodology, NOT_REPORTED);
  assert.equal(metadataOnly.dataset.name, NOT_REPORTED);
  assert.equal(metadataOnly.reported_performance, NOT_REPORTED);
  assert.deepEqual(metadataOnly.algorithms, [NOT_REPORTED]);
  assert.deepEqual(metadataOnly.limitations, [NOT_REPORTED]);
  assert.equal(metadataOnly.evidence.length, 0);

  const syntheticFallback = analyzePaperRecord({
    paper_id: 'rs-synth-desc',
    title: 'Transformer Scaling Laws in Oncology',
    authors: ['K. Researcher'],
    year: 2023,
    abstract: 'Indexed publication via Crossref registry.'
  });

  assert.equal(syntheticFallback.document_status, 'unavailable');
  assert.equal(syntheticFallback.analysis_status, 'incomplete');
  assert.equal(syntheticFallback.abstract_available, false);
  assert.equal(syntheticFallback.evidence.length, 0);
  assert.equal(syntheticFallback.objective, NOT_REPORTED);
});

test('analyzePaperRecord supports full-text PDF analysis when abstract is null, and halts cleanly on scanned/failed PDF without abstract', () => {
  const pages = [
    { pageNumber: 1, text: '1. Introduction\nWe propose a Graph Neural Network on MIMIC-IV clinical records to predict sepsis.' },
    { pageNumber: 2, text: '4. Results\nOur GNN attains 91.5% AUROC.\nLimitations\nSingle-center cohort limits external generalizability.' }
  ];

  const fullTextNoAbstract = analyzePaperRecord({
    paper_id: 'rs-full-no-abs',
    title: 'Graph Neural Sepsis Prediction',
    authors: ['M. Clinician'],
    year: 2025,
    abstract: null,
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  assert.equal(fullTextNoAbstract.document_status, 'full_text');
  assert.equal(fullTextNoAbstract.analysis_status, 'completed_full_text');
  assert.equal(fullTextNoAbstract.abstract_available, false);
  assert.equal(fullTextNoAbstract.content_availability_status, 'full_text');
  assert.ok(fullTextNoAbstract.evidence.length >= 1);
  assert.ok(fullTextNoAbstract.reported_performance.includes('91.5%'));

  const scannedNoAbstract = analyzePaperRecord({
    paper_id: 'rs-scanned-no-abs',
    title: 'Scanned Legacy Paper',
    abstract: null,
    extraction_status: 'scanned_pdf'
  });
  assert.equal(scannedNoAbstract.document_status, 'scanned_pdf');
  assert.equal(scannedNoAbstract.analysis_status, 'incomplete');
  assert.equal(scannedNoAbstract.evidence.length, 0);
  assert.equal(scannedNoAbstract.objective, NOT_REPORTED);
});

test('Regression: Journal headers, repeated running footers, and stitched pagination metadata are stripped without dropping valid dated scientific sentences', () => {
  const dirtyPages = [
    {
      pageNumber: 1,
      text: [
        'Journal of Clinical Federated Systems',
        'Abstract',
        'In this paper, we propose a Federated Learning framework for clinical risk scoring across 2024 hospital cohorts.',
        'Copyright © 2025 Clinical Informatics Press. All rights reserved.',
        'Page 1 of 3'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        'Journal of Clinical Federated Systems',
        '1. Introduction',
        'In 2024, multicenter cohorts reached 91.2% AUROC when evaluated on MIMIC-IV patient records.',
        'September-October-2025, 12 (5): 279-284 281 thereby protecting sensitive health information.',
        'Page 2 of 3'
      ].join('\n')
    },
    {
      pageNumber: 3,
      text: [
        'Journal of Clinical Federated Systems',
        'Limitations',
        'Communication overhead across rural hospital nodes remains a major bottleneck during federated synchronization.',
        'September-October-2025, 12 (5): 279-284 283',
        'Page 3 of 3'
      ].join('\n')
    }
  ];

  const cleaned = cleanPdfPages(dirtyPages);
  assert.equal(cleaned[0].pageNumber, 1);
  assert.equal(cleaned[2].pageNumber, 3);
  assert.equal(cleaned.some(p => /Journal of Clinical Federated Systems/i.test(p.text)), false);
  assert.equal(cleaned.some(p => /September-October-2025/i.test(p.text)), false);

  const analysis = analyzePaperRecord({
    paper_id: 'rs-clean-001',
    title: 'Federated Clinical Risk Scoring',
    abstract: 'We propose a Federated Learning framework for clinical risk scoring.',
    pages: dirtyPages,
    fullText: dirtyPages.map(p => p.text).join('\n\n')
  });

  // Must NEVER extract journal citation / stitched pagination fragment as a limitation
  assert.equal(analysis.limitations.some(l => /September-October-2025/i.test(l)), false);
  assert.equal(analysis.limitations.some(l => /thereby protecting sensitive health information/i.test(l)), false);
  // Real limitation on page 3 IS preserved with exact page number 3
  assert.ok(analysis.limitations.some(l => l.includes('Communication overhead across rural hospital nodes')));
  const limEv = analysis.evidence.find(e => e.finding === 'Limitations');
  assert.equal(limEv?.page, 3);
  // Valid scientific sentence containing a year and percentage IS preserved
  assert.ok(analysis.reported_results.some(r => r.includes('91.2% AUROC')));
});

test('Regression: Incomplete PDF sentence fragments and reference-list entries are rejected from limitations and future work', () => {
  assert.equal(isCompleteAcademicSentence('thereby protecting sensitive health information.'), false);
  assert.equal(isCompleteAcademicSentence('September-October-2025, 12 (5): 279-284 281 thereby protecting sensitive health information.'), false);
  assert.equal(isCompleteAcademicSentence('[12] Smith J, Doe A. Federated Learning in Healthcare, pp. 12-20, 2024.'), false);
  assert.equal(isCompleteAcademicSentence('Communication overhead restricts cross-hospital synchronization across low-bandwidth clinics.'), true);

  const pages = [
    {
      pageNumber: 1,
      text: 'Abstract\nWe evaluate a federated logistic regression model on clinical EHR notes.'
    },
    {
      pageNumber: 2,
      text: 'Limitations\nthereby protecting sensitive health information.\nScarcity of labeled clinical cohorts across minority clinics restricts supervised calibration.\nFuture Work\nand future extensions will.\nFuture research will investigate semi-supervised label propagation across decentralized sites.'
    },
    {
      pageNumber: 3,
      text: 'References\n[1] Doe J. Limitations of ImageNet and CIFAR-10 benchmarks, 2023.'
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'rs-frag-001',
    title: 'Federated EHR Calibration',
    abstract: 'We evaluate a federated logistic regression model on clinical EHR notes.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  assert.deepEqual(analysis.limitations, [
    'Scarcity of labeled clinical cohorts across minority clinics restricts supervised calibration.'
  ]);
  assert.deepEqual(analysis.future_work, [
    'Future research will investigate semi-supervised label propagation across decentralized sites.'
  ]);
});

test('Regression: Methods, datasets, and metrics discussed only in Related Work or References are not misattributed as paper own implementation', () => {
  const pages = [
    {
      pageNumber: 1,
      text: [
        'Abstract',
        'In this paper, we propose a Federated Learning framework for sepsis prediction on MIMIC-IV.',
        '2. Related Work',
        'Prior work applied Support Vector Machine (SVM) and Vision Transformer (ViT) on CIFAR-10 and ImageNet benchmarks using BLEU and Perplexity [1, 2].'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        '3. Methodology',
        'Unlike conventional Random Forest baselines, we implement Federated Learning with Differential Privacy for distributed hospital training.',
        '4. Experimental Setup',
        'We train and evaluate on the MIMIC-IV dataset using ROC-AUC and F1-Score.',
        '5. Results',
        'Our model achieves 0.91 ROC-AUC and 84.5% F1-Score on held-out patient cohorts.',
        'References',
        '[1] Prior Author. Diffusion Model on MS COCO with RMSE evaluation, 2022.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'rs-attr-001',
    title: 'Federated Sepsis Prediction with Differential Privacy',
    abstract: 'In this paper, we propose a Federated Learning framework for sepsis prediction on MIMIC-IV.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  assert.ok(analysis.algorithms.includes('Federated Learning / FedAvg / FedProx'));
  assert.ok(analysis.algorithms.includes('Differential Privacy / Secure Aggregation'));
  assert.equal(analysis.algorithms.includes('Support Vector Machine (SVM)'), false);
  assert.equal(analysis.algorithms.includes('Vision Transformer (ViT)'), false);
  assert.equal(analysis.algorithms.includes('Random Forest / Decision Tree / XGBoost'), false);
  assert.equal(analysis.algorithms.includes('Diffusion Model'), false);

  assert.equal(analysis.dataset.name, 'MIMIC-III / MIMIC-IV');
  assert.ok(analysis.metrics.some(m => m.includes('ROC-AUC')));
  assert.ok(analysis.metrics.some(m => m.includes('F1-Score')));
  assert.equal(analysis.metrics.some(m => m.includes('BLEU') || m.includes('Perplexity') || m.includes('RMSE')), false);

  // Attribution details transparently preserve background mentions separately
  assert.ok(analysis.attribution_details.related_work_algorithms.includes('Support Vector Machine (SVM)'));
  assert.ok(analysis.attribution_details.background_metrics.some(m => m.includes('BLEU')));
});

test('Regression: Rejects verbless noun fragments, roadmap outlines, figure captions, footnotes, and privacy-guarantee cannot false positives', () => {
  assert.equal(isCompleteAcademicSentence('FL framework for smart healthcare services.'), false);
  assert.equal(isCompleteAcademicSentence('Section 5 explores recent advances, challenges, and pitfalls in federated optimization.'), false);
  assert.equal(isCompleteAcademicSentence('We used LLaMA 3.2-1B in our'), false);
  assert.equal(isCompleteAcademicSentence('These data are often sensitive and cannot be aggregated or accessed.'), true);

  const pages = [
    {
      pageNumber: 1,
      text: [
        'Abstract',
        'We propose FedCARE for cross-silo clinical prediction. ∗Both authors equally contributed to this research.'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        '3. Methodology',
        'FedCARE follows a two-stage training strategy across edge clinics.',
        'FL framework for smart healthcare services.',
        'In DP-SGD, gradient clipping ensures that the contribution of any single training example cannot be reliably detected.',
        'Secure Aggregation ensures the server cannot inspect individual client contributions.'
      ].join('\n')
    },
    {
      pageNumber: 3,
      text: [
        '6. Limitations and Future Work While Layer-Skipping FL improves throughput, communication latency remains a bottleneck across rural clinics.',
        'Un- fortunately, rare comorbidities cannot be aggregated or accessed across hospital silos.',
        'Future work could explore adaptive layer selection based on task requirements or client capabilities. • Model Capabilities: We used LLaMA 3.2-1B in our',
        'Real World Scenario Simulation Scenario S S S S R R R R Artificial Partition',
        'Figure 5: Simulation scenario VS. real-world distributed scenario.',
        'Section 5 explores recent advances, challenges, and pitfalls.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'rs-live-pdf-patterns',
    title: 'FedCARE Clinical Prediction',
    abstract: 'We propose FedCARE for cross-silo clinical prediction.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  // Positive DP/SecAgg privacy explanations and methodology statements must NOT appear as limitations
  assert.equal(analysis.limitations.some(l => /cannot be reliably detected|cannot inspect|two-stage training|smart healthcare/i.test(l)), false);
  // Author footnote, diagram text, and broken hyphen cleaned
  assert.equal(JSON.stringify(analysis.limitations).includes('Both authors equally'), false);
  assert.equal(JSON.stringify(analysis.limitations).includes('Figure 5:'), false);
  assert.ok(analysis.limitations.some(l => l.includes('Unfortunately, rare comorbidities')));
  assert.ok(analysis.limitations.some(l => l.includes('communication latency remains a bottleneck')));
  // Clipped bullet tail and roadmap outline rejected from future_work
  assert.equal(analysis.future_work.some(f => /LLaMA 3\.2-1B|Section 5 explores|S S S S/i.test(f)), false);
  assert.ok(analysis.future_work.some(f => f.includes('adaptive layer selection')));
});

test('UAT Regression (Items 1-4): Rejects publisher copyright, author mastheads, university affiliations, and IEEE/Word templates while preserving legitimate prose', () => {
  // Reject publisher copyright / licensing notices
  assert.equal(isPublisherOrTemplateOrMastheadSentence('No use, distribution or reproduction is permitted which does not comply with these terms.'), true);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('Copyright © 2026 Frontiers Media S.A. All rights reserved.'), true);

  // Reject author/publication-type mastheads and affiliation headers
  assert.equal(isPublisherOrTemplateOrMastheadSentence('PERSPECTIVE published: 12 May 2026 Francesca Corsini1, Gianmarco Griffini1, Politecnico di Milano, Milan, Italy.'), true);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('V and Jaisankar N (2026) Deep ensembles for tremor detection across ambulatory cohorts.'), true);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('Department of Chemistry, Materials and Chemical Engineering, Politecnico di Milano, Milan, Italy.'), true);

  // Reject template instructions
  assert.equal(isPublisherOrTemplateOrMastheadSentence('The template is designed for, but not limited to, six authors.'), true);

  // Preserve legitimate sentences containing "university", "review", "perspective", or "copyright"
  assert.equal(isPublisherOrTemplateOrMastheadSentence('A longitudinal university hospital cohort was evaluated across three clinical sites.'), false);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('This systematic review evaluates external validity boundaries in deep learning models.'), false);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('From an engineering perspective, moisture barrier films improve operational reliability.'), false);
  assert.equal(isPublisherOrTemplateOrMastheadSentence('Researchers noted that dataset copyright restrictions limit public benchmark sharing.'), false);

  const pages = [
    {
      pageNumber: 1,
      text: [
        'PERSPECTIVE published: 14 March 2026 Francesca Corsini, Politecnico di Milano, Milan, Italy.',
        'Department of Chemistry, Materials and Chemical Engineering, Politecnico di Milano, Milan, Italy.',
        'V and Jaisankar N (2026) Advances in Polymeric Encapsulation Barriers.',
        'Abstract',
        'In this review, we examine polymeric encapsulation barriers studied across university testing laboratories.',
        'No use, distribution or reproduction is permitted which does not comply with these terms.'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        '2. Experimental Setup',
        'The template is designed for, but not limited to, six authors.',
        'However, dataset copyright restrictions limit redistribution of raw aging curves across university cohorts.',
        'Future Work',
        'Future work should evaluate damp-heat encapsulation stability across multi-site field panels.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'uat-masthead-01',
    title: 'Polymeric Encapsulation Barriers Review',
    abstract: 'In this review, we examine polymeric encapsulation barriers.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  const allExtracted = JSON.stringify({
    objective: analysis.objective,
    problem: analysis.problem_statement,
    methodology: analysis.methodology,
    limitations: analysis.limitations,
    future_work: analysis.future_work,
    evidence: analysis.evidence
  });

  assert.equal(/No use, distribution or reproduction is permitted/i.test(allExtracted), false);
  assert.equal(/Politecnico di Milano|Department of Chemistry/i.test(allExtracted), false);
  assert.equal(/not limited to, six authors/i.test(allExtracted), false);
  assert.equal(/V and Jaisankar N \(2026\)/i.test(allExtracted), false);
  assert.ok(analysis.limitations.some(l => l.includes('dataset copyright restrictions limit redistribution')));
  assert.ok(analysis.future_work.some(f => f.includes('damp-heat encapsulation stability')));
  assert.equal(analysis.future_work.some(f => /Politecnico|University/i.test(f) && !/multi-site/i.test(f)), false);
});

test('UAT Regression (Items 5-6): Domain-agnostic filtering excludes clinical symptom enumerations and disease-progression background from limitations', () => {
  const pages = [
    {
      pageNumber: 1,
      text: [
        'Abstract',
        'In this paper, we propose a Convolutional Neural Network (CNN) trained on 1,200 speech recordings to classify Parkinson disease severity.'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        '1. Introduction',
        'Anxiety, breathing issues, sweating, constipation, loss of smell, and memory loss are nonmotor signs.',
        'The basic symptoms of Parkinson disease are tremors, rigidity, postural instability, and slowness of movement.',
        'The symptoms of Parkinson disease are increasing and its progression cannot be stopped [3].',
        '4. Limitations',
        'The proposed model was evaluated on a single-center voice cohort without external prospective validation.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'uat-symptom-01',
    title: 'Speech-Based Severity Assessment',
    abstract: 'In this paper, we propose a CNN trained on speech recordings.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  assert.equal(analysis.limitations.some(l => /Anxiety|nonmotor signs|basic symptoms|progression cannot be stopped/i.test(l)), false);
  assert.deepEqual(analysis.limitations, [
    'The proposed model was evaluated on a single-center voice cohort without external prospective validation.'
  ]);
});

test('UAT Regression (Items 7-9): Distinguishes positive protective mitigation statements from genuine limitations/failures', () => {
  assert.equal(isPositiveProtectiveOrMitigationStatement('Encapsulants impede potential lead leakage.'), true);
  assert.equal(isPositiveProtectiveOrMitigationStatement('The coating limits UV penetration.'), true);
  assert.equal(isPositiveProtectiveOrMitigationStatement('The proposed barrier reduces moisture ingress.'), true);

  assert.equal(isPositiveProtectiveOrMitigationStatement('Lead leakage remains unresolved under prolonged moisture exposure.'), false);
  assert.equal(isPositiveProtectiveOrMitigationStatement('The encapsulation layer fails to prevent moisture ingress.'), false);
  assert.equal(isPositiveProtectiveOrMitigationStatement('The material exhibits degradation under elevated temperature.'), false);

  const pages = [
    {
      pageNumber: 1,
      text: [
        '4. Results',
        'Encapsulants impede potential lead leakage under standard indoor illumination.',
        'The coating limits UV penetration across 1,000 hours of xenon exposure.',
        'The proposed barrier reduces moisture ingress compared with bare control cells.',
        '5. Limitations',
        'Lead leakage remains unresolved under prolonged moisture exposure and thermal cycling.',
        'The encapsulation layer fails to prevent moisture ingress at micro-cracked interfaces.',
        'The material exhibits degradation under elevated temperature above 85 C.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'uat-protective-01',
    title: 'Perovskite Encapsulation Durability Study',
    abstract: 'We study perovskite encapsulation durability.',
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  // Positive barrier achievements preserved as findings, NEVER misclassified as limitations
  assert.equal(analysis.limitations.some(l => /Encapsulants impede|coating limits UV|reduces moisture ingress/i.test(l)), false);
  assert.ok(analysis.reported_results.some(r => /Encapsulants impede potential lead leakage/i.test(r)));
  assert.ok(analysis.reported_results.some(r => /coating limits UV penetration/i.test(r)));

  // Genuine unresolved constraints ARE captured in limitations
  assert.ok(analysis.limitations.some(l => /Lead leakage remains unresolved/i.test(l)));
  assert.ok(analysis.limitations.some(l => /fails to prevent moisture ingress/i.test(l)));
  assert.ok(analysis.limitations.some(l => /exhibits degradation under elevated temperature/i.test(l)));
});

test('UAT Regression (Items 12 & 16): Excludes background algorithms without implementation cue, blocks OpenAlex parenthetical tags from dataset.domain, splits fused citations, and preserves null abstract pages', () => {
  const pages = [
    {
      pageNumber: 1,
      text: [
        'Abstract',
        'In this paper, we evaluate polymeric moisture barrier encapsulation films for outdoor photovoltaic modules.',
        '1. Introduction',
        'Prior reviews discussed Support Vector Machine (SVM) and Random Forest surrogates. [8] Smith J, Doe K. Encapsulation Models, 2024.'
      ].join('\n')
    },
    {
      pageNumber: 2,
      text: [
        '3. Discussion',
        'Unlike computational Diffusion Model simulations reported elsewhere, field aging depends on laminate adhesion.',
        '4. Results',
        'Our barrier maintains 92.4% efficiency after damp-heat exposure.'
      ].join('\n')
    }
  ];

  const fullAnalysis = analyzePaperRecord({
    paper_id: 'uat-attr-01',
    title: 'Polymeric Moisture Barrier Films for Perovskite Modules',
    abstract: 'We evaluate polymeric moisture barrier encapsulation films.',
    keywords: ['Encapsulation (networking)', 'Photovoltaics'],
    pages,
    fullText: pages.map(p => p.text).join('\n\n')
  });

  assert.deepEqual(fullAnalysis.algorithms, [NOT_REPORTED]);
  assert.ok(fullAnalysis.attribution_details.related_work_algorithms.includes('Support Vector Machine (SVM)'));
  assert.ok(fullAnalysis.attribution_details.related_work_algorithms.includes('Diffusion Model'));
  assert.equal(fullAnalysis.dataset.name, NOT_REPORTED);
  assert.equal(fullAnalysis.dataset.domain, NOT_REPORTED);
  assert.equal(fullAnalysis.reported_results.some(r => /\[8\]\s*Smith J/i.test(r)), false);

  // Abstract-only record preserves page: null
  const absOnly = analyzePaperRecord({
    paper_id: 'uat-abs-01',
    title: 'Polymer Aging Abstract Note',
    abstract: 'This study shows that thermal degradation limits long-term polymer stability under humid exposure.'
  });
  assert.equal(absOnly.document_status, 'abstract_only');
  assert.ok(absOnly.evidence.length >= 1);
  absOnly.evidence.forEach(ev => {
    assert.equal(ev.page, null);
    assert.equal(ev.verification_status, 'abstract_only');
  });
});

test('Phase 2 Regression (Group 2): Multi-dataset extraction, bare threshold exclusion, split/humidity condition filtering, and missing metadata preservation', () => {
  const clinicalAndBenchPages = [
    {
      pageNumber: 1,
      text: [
        'Abstract',
        'We evaluate a multimodal classifier across ImageNet, CIFAR-10, and the Framingham Heart cohort (4,500 patients; 1,200 controls).',
        '2. Methodology',
        'The dataset was divided into 80% for training and 20% for testing under 85% RH chamber conditioning before measuring blood glucose threshold.',
        '3. Results',
        'Our proposed model achieves 93.4% accuracy and 0.90 AUROC across external test folds.'
      ].join('\n')
    }
  ];

  const analysis = analyzePaperRecord({
    paper_id: 'phase2-ana-01',
    title: 'Multimodal Clinical and Benchmark Classification',
    abstract: 'We evaluate a multimodal classifier across ImageNet, CIFAR-10, and the Framingham Heart cohort.',
    pages: clinicalAndBenchPages,
    fullText: clinicalAndBenchPages.map(p => p.text).join('\n\n')
  });

  // Missing metadata must NOT be fabricated (no 2024, no Anonymous Scholar, no OpenAlex, no N/A)
  assert.equal(analysis.year, null);
  assert.deepEqual(analysis.authors, []);
  assert.equal(analysis.source, null);
  assert.equal(analysis.doi, null);

  // Multi-dataset & multi-cohort preservation
  assert.ok(analysis.datasets.includes('ImageNet / ILSVRC'));
  assert.ok(analysis.datasets.includes('CIFAR-10 / CIFAR-100'));
  assert.ok(analysis.datasets.some(d => /Framingham Heart cohort/i.test(d)));
  assert.ok(analysis.dataset.size.includes('4,500 patients'));
  assert.ok(analysis.attribution_details.used_datasets.length >= 3);

  // Bare clinical "threshold" must NOT trigger Quantum Error Correction metric
  assert.equal(analysis.metrics.some(m => m.includes('Logical Error Rate / Threshold / Fidelity')), false);

  // Methodology train/test split and humidity condition numbers excluded from reported_performance
  assert.equal(/80% for training|85% RH/i.test(analysis.reported_performance), false);
  assert.ok(analysis.reported_performance.includes('93.4% accuracy'));

  // Quantum error correction context DOES preserve Logical Error Rate / Threshold
  const qecAnalysis = analyzePaperRecord({
    paper_id: 'phase2-qec-01',
    title: 'Surface-Code Fault-Tolerant Decoding',
    abstract: 'We demonstrate a surface-code threshold of 1.1% physical error rate and reduced logical error rate on superconducting qubits.'
  });
  assert.ok(qecAnalysis.metrics.some(m => m.includes('Logical Error Rate / Threshold / Fidelity')));
});



