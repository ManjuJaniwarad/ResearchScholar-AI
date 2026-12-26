/**
 * ResearchScholar AI - Module 3: Research Gap Identification Engine
 * Evidence-grounded cross-paper synthesis and research gap analysis.
 *
 * Strictly compares actual Module 2 (Output 2 v2.0.0) findings without
 * fabricating limitations, datasets, citations, percentages, or page numbers,
 * and never treats "Not reported" / missing metadata as proof of a domain gap.
 */

import { clusterObservationsByTfIdf, tokenizeText, sparseCosineSimilarity } from '../ml/index.js';
import {
  isDomainBackgroundOrSymptomSentence,
  isPublisherOrTemplateOrMastheadSentence,
  isPositiveProtectiveOrMitigationStatement
} from './paperAnalysisEngine.js';
import {
  buildAcademicReportDocumentModel,
  generateMarkdownReport,
  formatAcademicGapTitle,
  extractCleanTechnicalPhrases
} from './academicReportFormatter.js';
import {
  generateDocxBlob,
  generatePdfBlob
} from './reportExportEngine.js';
import {
  isSpeculativeGap,
  isUnverifiedCandidateGap,
  isEvidenceSupportedGap
} from './output3Normalizer.js';

export {
  buildAcademicReportDocumentModel,
  generateMarkdownReport,
  generateDocxBlob,
  generatePdfBlob
};

const SENTINEL_VALUES = new Set([
  '',
  'not reported',
  'unspecified',
  'n/a',
  'na',
  'none',
  'unknown',
  'unavailable',
  'insufficient content',
  'insufficient content (no full text or abstract)'
]);

export function isReportedValue(val) {
  if (val === null || val === undefined) return false;
  if (typeof val !== 'string') return Boolean(val);
  const norm = val.trim().toLowerCase();
  if (!norm || SENTINEL_VALUES.has(norm)) return false;
  if (norm.startsWith('not reported')) return false;
  return true;
}

function cleanArrayValues(arr) {
  if (!Array.isArray(arr)) return [];
  return arr
    .map(v => (typeof v === 'string' ? v.trim() : ''))
    .filter(v => isReportedValue(v));
}

const GENERIC_FILLER_WORDS = new Set([
  // Short 2-3 char & standard stopwords, determiners, prepositions, pronouns
  'of', 'in', 'on', 'to', 'at', 'by', 'is', 'it', 'as', 'or', 'an', 'be', 'do', 'we',
  'so', 'no', 'if', 'my', 'up', 'he', 'me', 'us', 'am', 'go', 'oh', 'ok', 'vs',
  'the', 'for', 'and', 'are', 'but', 'not', 'our', 'out', 'can', 'has', 'had', 'was',
  'may', 'via', 'per', 'new', 'one', 'two', 'use', 'way', 'who', 'all', 'any', 'how',
  'its', 'yet', 'now', 'non', 'etc', 'due', 'low', 'few', 'own', 'far', 'off', 'see',
  'sub', 'pre', 'pro', 'she', 'him', 'his', 'her', 'you', 'did', 'let', 'put', 'set',
  // Standard academic filler terms
  'that', 'this', 'with', 'from', 'have', 'been', 'were', 'which', 'their', 'about',
  'into', 'using', 'used', 'based', 'study', 'studies', 'paper', 'papers', 'research',
  'results', 'model', 'models', 'approach', 'approaches', 'method', 'methods', 'analysis',
  'evaluation', 'reported', 'across', 'through', 'between', 'under', 'over', 'when',
  'where', 'while', 'such', 'than', 'more', 'most', 'only', 'also', 'well', 'high',
  'large', 'limited', 'lack', 'lacks', 'remaining', 'future', 'work', 'further',
  'direction', 'directions', 'however', 'current', 'currently', 'either', 'both',
  'since', 'thus', 'therefore', 'although', 'despite', 'many', 'some', 'several',
  'various', 'different', 'other', 'often', 'still', 'even', 'because', 'could',
  'would', 'should', 'there', 'these', 'those', 'they', 'them', 'what', 'each',
  'every', 'very', 'much', 'make', 'made', 'need', 'needs', 'show', 'shows', 'shown',
  'present', 'presents', 'propose', 'proposed', 'existing', 'previous', 'recent',
  'mechanism', 'mechanisms', 'framework', 'system', 'systems', 'performance',
  'additional', 'significant', 'investigate', 'explore', 'exploring', 'property',
  'opens', 'multitude', 'regarding', 'toward', 'towards', 'within', 'without', 'among',
  // Generic academic, structural outline & adjectival filler terms
  'section', 'sections', 'chapter', 'explores', 'explored', 'advances', 'pitfalls',
  'offering', 'outlining', 'services', 'addressed', 'unique', 'impose', 'assumptions',
  'smart', 'survey', 'review', 'overview', 'concludes', 'discusses', 'summarizes',
  'fundamental', 'fundamentals', 'limitation', 'limitations', 'conventional', 'traditional',
  'standard', 'general', 'central', 'critical', 'major', 'minor', 'primary', 'secondary',
  'main', 'core', 'basic', 'novel', 'improved', 'effective', 'efficient', 'effectiveness',
  'efficiency', 'challenge', 'challenges', 'barrier', 'barriers', 'issue', 'issues',
  'problem', 'problems', 'drawback', 'drawbacks', 'constraint', 'constraints',
  'shortcoming', 'shortcomings', 'aspect', 'aspects', 'factor', 'factors', 'context',
  'setting', 'settings', 'scenario', 'scenarios', 'condition', 'conditions', 'environment',
  'environments', 'potential', 'possible', 'overall', 'particular', 'specific', 'typically',
  'commonly', 'widely', 'largely', 'mostly', 'mainly', 'essentially', 'inherently',
  'thereby', 'protecting', 'including', 'involving', 'requiring', 'causing', 'leading',
  'resulting', 'preventing', 'limiting', 'restricting', 'addressing', 'overcoming',
  'solving', 'mitigating', 'improving', 'reducing', 'increasing', 'achieving',
  'demonstrating', 'indicating', 'suggesting', 'observing', 'reporting', 'evaluating',
  'testing', 'training', 'applying', 'building', 'developing', 'designing', 'creating',
  'utilized', 'employing', 'compared', 'comparative', 'baseline', 'baselines',
  'literature', 'works', 'authors', 'findings', 'outcomes', 'isolating', 'conducted',
  'observed', 'remain', 'remains', 'cannot', 'does', 'real', 'world', 'beyond', 'around',
  'above', 'below', 'against', 'important', 'crucial', 'essential', 'needed', 'necessary',
  'encompass', 'characterised', 'characterized', 'variants', 'compatible', 'precise',
  'offer', 'offers', 'individual', 'clarity', 'understanding', 'underlying',
  'especially', 'relevant', 'particularly', 'notably', 'specifically', 'highly',
  'follows', 'strategy', 'strategies',
  // Weak adverbs, discourse transitions, quantifiers & non-domain verbs
  'addition', 'increase', 'increasing', 'progression', 'avoiding', 'avoid', 'avoided',
  'preserve', 'preserving', 'preserved', 'dependent', 'depend', 'depends', 'depending',
  'generation', 'attention', 'aging', 'like', 'versus', 'endure',
  'provoked', 'available', 'unable', 'repeated', 'active', 'passive', 'relatively',
  'previously', 'recently', 'moreover', 'furthermore', 'unfortunately', 'nevertheless',
  'nonetheless', 'additionally', 'stop', 'stops', 'stopped', 'better', 'worse', 'good',
  'poor', 'higher', 'lower', 'small', 'smaller', 'greater', 'strong', 'weak', 'become',
  'becomes', 'becoming', 'sometimes', 'usually', 'generally', 'simply', 'merely',
  'actually', 'already', 'hence', 'though', 'instead', 'rather', 'quite', 'somewhat',
  'enough', 'almost', 'partially', 'fully', 'extremely', 'severely', 'adversely',
  'negatively', 'positively', 'clear', 'clearly', 'ensure', 'ensuring', 'obtain',
  'obtained', 'obtaining', 'provide', 'provides', 'provided', 'providing', 'allow',
  'allows', 'allowed', 'allowing', 'enable', 'enables', 'enabled', 'enabling', 'cause',
  'causes', 'caused', 'leads', 'led', 'result', 'resulted', 'require', 'requires',
  'required', 'occur', 'occurs', 'occurred', 'occurring', 'remained', 'exhibit',
  'exhibits', 'exhibited', 'exhibiting', 'suffer', 'suffers', 'suffered', 'suffering',
  'face', 'faces', 'faced', 'facing', 'pose', 'poses', 'posed', 'posing', 'demonstrate',
  'demonstrates', 'demonstrated', 'indicate', 'indicates', 'indicated', 'suggest',
  'suggests', 'suggested', 'investigated', 'explored', 'address', 'addresses', 'mitigate',
  'mitigated', 'prevent', 'prevented', 'will', 'less', 'upon', 'during', 'after', 'before',
  'further', 'limits', 'limit', 'reducing', 'reduce', 'cannot',
  'effort', 'efforts', 'concentrated', 'promoting', 'normal', 'afflicted', 'task', 'tasks',
  'employed', 'population', 'elderly', 'challenging', 'categorization', 'networks', 'network',
  'examination', 'given', 'paid', 'devoted', 'owing', 'accordingly', 'consequently',
  'conversely', 'similarly', 'alternatively', 'degree', 'level', 'levels', 'number', 'amount'
]);

const JOURNAL_CONTAMINATION_REGEX =
  /(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*[-–/]\s*(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?))?[-\s,]+\d{4}[,;\s]+\d+\s*\(\d+\)\s*:\s*\d+\s*[-–]\s*\d+/i;

export function extractKeywords(text) {
  const tokens = String(text || '')
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, ' ')
    .split(/\s+/)
    .map(w => w.replace(/^-+|-+$/g, '').replace(/^([a-z]{3,})\d+$/i, '$1'))
    .filter(w => w.length >= 2 && !/^\d+$/.test(w) && !GENERIC_FILLER_WORDS.has(w));
  return Array.from(new Set(tokens));
}

const METHOD_CONCEPT_BONUS_REGEX =
  /\b(?:validation|generaliz\w*|calibrat\w*|multimodal|cohort|sample|dataset|benchmark|annotat\w*|label\w*|scarcity|imbalance|bias|privacy|latency|overhead|memory|scalab\w*|reproduc\w*|interpret\w*|explainab\w*|overfit\w*|drift|robust\w*|sensor|wearable|acoustic|speech|gait|imaging|mri|eeg|biomarker|longitudinal|multi[- ]?center|single[- ]?center|retrospective|prospective|feature|extraction|fusion|gradient|convergence|compression|protocol|baseline|ablation|uncertainty|threshold|electroporation|cytotoxicity|viability|off[- ]?target|encapsulation|stability|encapsul\w*|stabiliz\w*|decoder|qubit|leakage|fidelity|heterogene\w*|non-iid|aggregation|synchronization|perovskite|moisture|thermal|humidity|degrad\w*|toxicit\w*|corrosion|delamination|micro-?cracking)\b/i;

const WEAK_SUBJECT_NOUNS = new Set([
  'patient', 'patients', 'individual', 'individuals', 'person', 'persons', 'people',
  'subject', 'subjects', 'disease', 'diseases', 'disorder', 'disorders', 'illness',
  'symptom', 'symptoms', 'human', 'humans', 'clinical', 'health', 'healthcare',
  'medical', 'condition', 'conditions', 'medicine', 'care', 'life', 'quality'
]);

function extractTechnicalConcepts(text, fallback = 'domain constraints', corpusTexts = [], mode = 'problem') {
  const cleaned = String(text || '').trim();
  if (!cleaned) return fallback;

  const cleanPhrases = extractCleanTechnicalPhrases(cleaned, { maxPhrases: 3, corpusTexts, mode });
  if (cleanPhrases.length > 0) {
    return cleanPhrases.map(p => p.text).join(', ');
  }

  const fallbackTokens = extractKeywords(cleaned).filter(t =>
    !WEAK_SUBJECT_NOUNS.has(t) &&
    !/^(?:largest|highest|greatest|best|maximum|optimal|high-performing|illumination|reverse|scan|am1\.5g|ada-5nm)$/i.test(t)
  );
  return fallbackTokens.slice(0, 2).join(', ') || fallback;
}

function inferResearchDomainProfile(researchTopic = '', corpusText = '') {
  const combined = `${researchTopic} ${corpusText}`.toLowerCase();
  const isPvMaterials = /\b(?:perovskite|solar|photovoltaic|encapsul\w*|barrier\s+film|moisture\s+ingress|damp[- ]?heat|cell\s+stability|electrolyte|anode|cathode|battery|catalyst|thin[- ]?film|polymer|semiconductor|annealing)\b/i.test(combined);
  const isClinicalBio = /\b(?:parkinson|alzheimer|cancer|patient|clinical|diagnosis|diagnostic|neurolog\w*|tremor|speech|gait|eeg|mri|ecg|biomarker|hospital|medical|healthcare|disease|disorder|crispr|genomic|in\s+vivo)\b/i.test(combined);

  if (isPvMaterials && !isClinicalBio) {
    return {
      id: 'photovoltaics_materials',
      independentEvalClause: 'under standardized environmental exposure, accelerated aging, and independent device testing',
      sharedEvalTarget: `standardized ${researchTopic} environmental and device protocols`,
      objectiveTarget: `reproducible ${researchTopic} device and environmental stress protocols`
    };
  }
  if (isClinicalBio && !isPvMaterials) {
    return {
      id: 'clinical_biomedical',
      independentEvalClause: 'across independent clinical cohorts and external validation settings',
      sharedEvalTarget: `external multi-center ${researchTopic} cohorts`,
      objectiveTarget: `external clinical ${researchTopic} validation cohorts`
    };
  }
  return {
    id: 'general',
    independentEvalClause: 'across independent evaluation benchmarks',
    sharedEvalTarget: `standardized ${researchTopic} benchmarks`,
    objectiveTarget: `reproducible ${researchTopic} evaluation benchmarks`
  };
}

function isSubstantiveGapStatement(text) {
  const s = String(text || '').trim();
  if (!isReportedValue(s)) return false;
  if (s.length < 24 || s.length > 650) return false;
  if (JOURNAL_CONTAMINATION_REGEX.test(s)) return false;
  if (isPublisherOrTemplateOrMastheadSentence(s)) return false;
  // Reject trailing author initials or isolated masthead fragments
  if (/\b[A-Z][a-z]{1,20}(?:-[A-Z][a-z]{1,20})?\s+[A-Z]\.$/.test(s)) return false;
  // Reject isolated lowercase continuation fragments, clipped tails, or bibliography entries
  if (/^[a-z•▪◦‣●]/.test(s)) return false;
  if (!/[.!?]["')\]]*$/.test(s)) return false;
  if (/^\[\d+\]\s+[A-Z]/.test(s)) return false;
  if (/\b(?:and|or|but|with|for|the|a|an|of|to|in|on|by|from|our|their|its|his|her|that|which|where|while|thereby|however)\s*[.,;:-]?$/i.test(s)) return false;
  if (/\b(?:fig|eq|ref|sec|al)\.\s*$/i.test(s)) return false;
  // Reject paper outline / roadmap sentences (Arabic and Roman numerals), meta-direction placeholders, figure/diagram artifacts, and math display dumps
  if (
    /^(?:finally,?\s*)?(?:section|chapter)\s+(?:\d+(?:\.\d+)?|[IVXLCDM]+)\b/i.test(s) ||
    /\b(?:section|chapter)\s+(?:\d+(?:\.\d+)?|[IVXLCDM]+)\s+(?:explores|presents|discusses|summarizes|reviews|introduces|covers|outlines|describes|concludes|highlights|examines|focuses|provides)\b/i.test(s) ||
    /\b(?:presented|summarized|discussed|outlined|covered|detailed)\s+in\s+(?:section|chapter)\s+(?:\d+(?:\.\d+)?|[IVXLCDM]+)\b/i.test(s) ||
    /\b(?:our|the)\s+(?:future\s+)?work\s+(?:will|shall|can)\s+follow\s+(?:two|three|four|several|multiple)\s+directions?\b/i.test(s) ||
    /^(?:additionally,?\s+)?(?:the|this)\s+paper\s+(?:explores|discusses|presents|reviews)\s+current\s+innovations\b/i.test(s) ||
    /^in\s+this\s+(?:chapter|paper|article|study|review|work|section),?\s+we\s+(?:report|present|review|summarize|discuss|describe|outline|propose)\b/i.test(s)
  ) {
    return false;
  }
  if (/\b(?:figure|fig\.|table)\s+\d+\s*:|\b(?:[A-Z]\s+){3,}[A-Z]\b|[≤≥∑∏∈∀∃′]|=\s*\{\s*\(/i.test(s)) return false;
  // Reject positive privacy-guarantee explanations or positive barrier/protective achievements mistaken for limitations
  if (/\bcannot\s+(?:be\s+)?(?:reliably\s+)?(?:detected|reconstructed|inferred|inspected|reversed|inverted)\b|\b(?:server|aggregator|adversary)\s+cannot\s+(?:inspect|access|see|reconstruct|infer)\b/i.test(s)) {
    return false;
  }
  if (isPositiveProtectiveOrMitigationStatement(s)) return false;
  // Reject pure biological/clinical definitions and positive sample comparison / measurement captions
  if (/\b(?:is|are)\s+a\s+(?:specific\s+)?(?:form|type|class|method)\s+of\b/i.test(s) || /\bdetect\s+(?:a\s+)?lack\s+of\s+(?:dopamine|serotonin|insulin|oxygen|blood)\b/i.test(s)) {
    return false;
  }
  if (/\b(?:minimal|negligible|no\s+significant|slight)\s+(?:degradation|drop|loss|error)\b/i.test(s) && /\b(?:managed|achieved|learned|succeeded|performed|attained|reached|correctly\s+classif\w*)\b/i.test(s)) {
    return false;
  }
  if (
    (/\b(?:exhibit(?:s|ed)?|show(?:s|ed)?|demonstrat(?:es?|ed)|display(?:s|ed)?)\s+no\s+(?:obvious\s+|significant\s+|detectable\s+|measurable\s+)?(?:signs?\s+of\s+)?degradation\b/i.test(s) ||
      /\b(?:am\s*1\.5g\s+illumination|reverse\s+scan\s+using\s+a\s+scan\s+rate)\b/i.test(s)) &&
    !/\b(?:limitation|challenge|bottleneck|reproduc\w*|scalab\w*|remains?\s+(?:challenging|unresolved|limited)|cannot)\b/i.test(s)
  ) {
    return false;
  }
  // Reject pure experimental setup, training hyperparameter, architecture, or instrumentation descriptions lacking any problem/limitation cue
  const isPureSetupOrArchitecture =
    /\b(?:we\s+implemented|was\s+fed\s+with|were\s+recorded\s+at|illumination\s+source|batch\s+size\s+of|fixed\s+learning\s+rate|dropout\s+(?:layer|probability)|max\s+pooling\s+layer|fully[- ]connected\s+layers|containing\s+\d+[\s-]+\d+|as\s+shown\s+in\s+fig|open\s+circuit\s+potential)\b/i.test(s);
  const hasExplicitConstraintCue =
    /\b(?:limit\w*|challenge\w*|bottleneck\w*|drawback\w*|fail\w*|unable|cannot|insufficient\w*|scarce|scarcity|bias\w*|degrad\w*|poor\w*|expensive|prohibitive|unstable|instability|difficult\w*|unvalidated|remain\w*|future\s+(?:work|research|direction|studies)|should\s+be)\b/i.test(s);
  if (isPureSetupOrArchitecture && !hasExplicitConstraintCue) {
    return false;
  }
  // Reject pure domain/clinical symptom or background descriptions lacking study/method/data/evaluation constraints
  if (isDomainBackgroundOrSymptomSentence(s)) return false;
  const words = s.split(/\s+/).filter(Boolean);
  if (words.length < 4) return false;
  if (extractKeywords(s).length === 0) return false;
  return true;
}

/**
 * Validates Output 2 JSON payload imported from Module 2
 */
export function validateOutput2Payload(payload) {
  if (!payload) {
    return { valid: false, errors: ['Input is empty. Please provide Output 2 JSON from Module 2.'] };
  }

  let data = payload;
  if (typeof payload === 'string') {
    try {
      data = JSON.parse(payload);
    } catch (e) {
      return { valid: false, errors: [`JSON parse error: ${e.message}`] };
    }
  }

  if (typeof data !== 'object' || data === null) {
    return { valid: false, errors: ['Invalid Output 2 structure: Root must be a valid JSON object.'] };
  }

  const errors = [];

  if (data.schema_version !== '2.0.0') {
    errors.push(`Invalid schema_version: Expected "2.0.0", received "${data.schema_version || 'undefined'}".`);
  }
  if (!data.project_id) {
    errors.push('Missing "project_id".');
  }
  if (!data.research_topic) {
    errors.push('Missing "research_topic".');
  }
  if (!Array.isArray(data.analyses)) {
    errors.push('Missing "analyses" array.');
  } else if (data.analyses.length === 0) {
    errors.push('"analyses" array is empty. At least 1 analyzed paper is required.');
  } else {
    const seenIds = new Set();
    data.analyses.forEach((a, idx) => {
      const pId = a.paper_id || `#${idx + 1}`;
      if (!a.paper_id) {
        errors.push(`Analysis ${pId}: Missing "paper_id".`);
      } else if (seenIds.has(a.paper_id)) {
        errors.push(`Analysis ${pId}: Duplicate paper_id "${a.paper_id}". Paper IDs must be unique.`);
      } else {
        seenIds.add(a.paper_id);
      }
      if (!a.title) errors.push(`Analysis ${pId}: Missing "title".`);
      if (!a.methodology) errors.push(`Analysis ${pId}: Missing "methodology".`);
      if (!Array.isArray(a.evidence)) errors.push(`Analysis ${pId}: Missing "evidence" array.`);
    });
  }

  let fullTextCount = 0;
  let abstractOnlyCount = 0;
  let scannedCount = 0;
  let failedCount = 0;
  let unavailableCount = 0;
  let totalEvidence = 0;

  if (Array.isArray(data.analyses)) {
    data.analyses.forEach(a => {
      const status = (a.document_status || '').toLowerCase();
      if (status === 'full_text') fullTextCount++;
      else if (status === 'scanned_pdf') scannedCount++;
      else if (status === 'extraction_failed') failedCount++;
      else if (status === 'unavailable') unavailableCount++;
      else abstractOnlyCount++;

      if (Array.isArray(a.evidence)) {
        totalEvidence += a.evidence.length;
      }
    });
  }

  const coverage = {
    totalPapers: data.analyses ? data.analyses.length : 0,
    fullTextCount,
    abstractOnlyCount,
    scannedCount,
    failedCount,
    unavailableCount,
    totalEvidence,
    coverageRatio: data.analyses && data.analyses.length > 0
      ? Math.round((fullTextCount / data.analyses.length) * 100)
      : 0
  };

  return {
    valid: errors.length === 0,
    errors,
    data,
    coverage
  };
}

/**
 * Normalizes genuine observations across all imported paper analyses.
 * Strictly strips "Not reported" placeholders and preserves null pages for abstract-only items.
 */
export function normalizeObservations(analyses = []) {
  const observations = {
    objectives: [],
    problemStatements: [],
    methodologies: [],
    algorithms: new Set(),
    datasets: [],
    metrics: new Set(),
    reportedResults: [],
    reportedPerformance: [],
    limitations: [],
    futureWork: [],
    evidenceBank: [],
    paperAlgorithmMap: {},
    paperMetricMap: {},
    paperDatasetMap: {},
    unreportedSummary: {
      algorithmsMissingPapers: [],
      datasetMissingPapers: [],
      metricsMissingPapers: [],
      resultsMissingPapers: [],
      limitationsMissingPapers: [],
      futureWorkMissingPapers: []
    }
  };

  analyses.forEach(a => {
    const pId = a.paper_id;
    const title = a.title;
    const year = a.year || null;
    const docStatus = a.document_status || 'abstract_only';

    if (isReportedValue(a.objective)) {
      observations.objectives.push({ paper_id: pId, title, year, document_status: docStatus, text: a.objective.trim() });
    }
    if (isReportedValue(a.problem_statement)) {
      observations.problemStatements.push({ paper_id: pId, title, year, document_status: docStatus, text: a.problem_statement.trim() });
    }
    if (isReportedValue(a.methodology)) {
      observations.methodologies.push({ paper_id: pId, title, year, document_status: docStatus, text: a.methodology.trim() });
    }

    const algs = cleanArrayValues(a.algorithms);
    observations.paperAlgorithmMap[pId] = algs;
    if (algs.length > 0) {
      algs.forEach(alg => observations.algorithms.add(alg));
    } else {
      observations.unreportedSummary.algorithmsMissingPapers.push(pId);
    }

    // Support both Module 2 `dataset` object and `datasets` array
    const dsEntries = [];
    if (a.dataset && isReportedValue(a.dataset.name)) {
      dsEntries.push({
        paper_id: pId,
        paper_title: title,
        name: a.dataset.name.trim(),
        size: isReportedValue(a.dataset.size) ? a.dataset.size.trim() : 'Not reported',
        domain: isReportedValue(a.dataset.domain) ? a.dataset.domain.trim() : 'Not reported'
      });
    } else if (Array.isArray(a.datasets)) {
      cleanArrayValues(a.datasets).forEach(dsName => {
        dsEntries.push({
          paper_id: pId,
          paper_title: title,
          name: dsName,
          size: 'Not reported',
          domain: 'Not reported'
        });
      });
    }
    observations.paperDatasetMap[pId] = dsEntries.map(d => d.name);
    if (dsEntries.length > 0) {
      observations.datasets.push(...dsEntries);
    } else {
      observations.unreportedSummary.datasetMissingPapers.push(pId);
    }

    const paperMetrics = cleanArrayValues(a.evaluation_metrics || a.metrics);
    observations.paperMetricMap[pId] = paperMetrics;
    if (paperMetrics.length > 0) {
      paperMetrics.forEach(m => observations.metrics.add(m));
    } else {
      observations.unreportedSummary.metricsMissingPapers.push(pId);
    }

    const results = cleanArrayValues(a.reported_results);
    if (results.length > 0) {
      results.forEach(res => {
        observations.reportedResults.push({ paper_id: pId, title, year, document_status: docStatus, text: res });
      });
    } else {
      observations.unreportedSummary.resultsMissingPapers.push(pId);
    }

    if (isReportedValue(a.reported_performance)) {
      observations.reportedPerformance.push({ paper_id: pId, title, document_status: docStatus, text: a.reported_performance.trim() });
    }

    const lims = cleanArrayValues(a.limitations).filter(isSubstantiveGapStatement);
    if (lims.length > 0) {
      lims.forEach(lim => {
        observations.limitations.push({ paper_id: pId, title, year, document_status: docStatus, text: lim });
      });
    } else {
      observations.unreportedSummary.limitationsMissingPapers.push(pId);
    }

    const fws = cleanArrayValues(a.future_work).filter(isSubstantiveGapStatement);
    if (fws.length > 0) {
      fws.forEach(fw => {
        observations.futureWork.push({ paper_id: pId, title, year, document_status: docStatus, text: fw });
      });
    } else {
      observations.unreportedSummary.futureWorkMissingPapers.push(pId);
    }

    if (Array.isArray(a.evidence)) {
      a.evidence.forEach(ev => {
        if (!ev || !isReportedValue(ev.excerpt)) return;
        const validPage = typeof ev.page === 'number' && ev.page > 0 ? ev.page : null;
        observations.evidenceBank.push({
          paper_id: pId,
          paper_title: title,
          finding: ev.finding || 'Extracted Claim',
          page: validPage,
          section: ev.section || (validPage ? 'Body' : 'Abstract'),
          excerpt: ev.excerpt.trim(),
          evidence_status: ev.evidence_status || (validPage ? 'verbatim_full_text' : 'verbatim_abstract'),
          verification_status: ev.verification_status || (validPage ? 'verified' : 'abstract_only')
        });
      });
    }
  });

  return {
    ...observations,
    algorithms: Array.from(observations.algorithms),
    metrics: Array.from(observations.metrics)
  };
}

const DOMAIN_AGNOSTIC_THEMES = [
  {
    id: 'cluster-privacy-security-governance',
    name: 'Privacy, Security & Decentralized Governance Constraints',
    theme: 'Privacy & Data Governance',
    description: 'Reported constraints involving data centralization risks, patient privacy leakage, regulatory compliance, or secure aggregation.',
    keywords: [
      'privacy', 'confidential', 'encrypt', 'centraliz', 'hipaa', 'gdpr',
      'consent', 'governance', 'sensitive health', 'sensitive data',
      'raw data sharing', 'access control', 'cybersecurity',
      'data security', 'network security', 'information security',
      'security risk', 'security threat', 'security breach'
    ],
    matchRegex: /\b(?:(?:data|privacy|information|gradient|model|attribute|credential|secret|patient(?:\s+data)?|membership|inference)\s+leakage|leakage\s+of\s+(?:private|sensitive|personal|training|patient|confidential)\s+(?:data|information|records|attributes|gradients?))\b/i,
    excludeRegex: /\b(?:lead|pb|metal|heavy[- ]metal|chemical|ion|halide|electrolyte|current|charge|thermal|coolant|refrigerant|gas|liquid|fluid|solvent|encapsul\w*)\s+(?:ion\s+)?leakage\b|\bleakage\s+of\s+(?:lead|pb|heavy\s+metals?|ions?|chemicals?|electrolytes?|current)\b/i
  },
  {
    id: 'cluster-scalability-efficiency',
    name: 'Computational, Communication & Scalability Constraints',
    theme: 'Scalability & Efficiency',
    description: 'Reported constraints regarding computational cost, communication overhead, memory footprint, throughput, latency, or scaling behavior.',
    keywords: ['computational', 'communication', 'bandwidth', 'overhead', 'memory', 'quadratic', 'complexity', 'latency', 'scalab', 'throughput', 'cost', 'expensive', 'resource', 'energy', 'vram', 'runtime']
  },
  {
    id: 'cluster-generalization-robustness',
    name: 'Generalization, Heterogeneity & External Validity Boundaries',
    theme: 'Generalization & Robustness',
    description: 'Reported sensitivity to distribution shifts, non-IID heterogeneity, noisy real-world inputs, degradation mechanisms, or restricted validation scope.',
    keywords: ['generaliz', 'robust', 'distribution', 'non-iid', 'heterogen', 'noise', 'drift', 'shift', 'stability', 'degrad', 'in vivo', 'in vitro', 'external validity', 'overfit', 'adversarial', 'real-world', 'out-of-domain', 'single-center']
  },
  {
    id: 'cluster-data-sample-scarcity',
    name: 'Data Availability, Annotation Scarcity & Cohort Bias',
    theme: 'Data & Measurement Quality',
    description: 'Reported dependence on large labeled cohorts, annotation scarcity, small sample sizes, class imbalance, or incomplete measurement coverage.',
    keywords: ['labeled', 'unlabeled', 'annotat', 'ground truth', 'scarce', 'scarcity', 'small sample', 'sample size', 'imbalance', 'bias', 'missing data', 'cohort', 'dataset']
  },
  {
    id: 'cluster-methodological-design',
    name: 'Methodological, Architectural & Mechanistic Limitations',
    theme: 'Methodological Constraints',
    description: 'Explicit limitations in experimental protocol, control baselines, hyperparameter sensitivity, or underlying physical/algorithmic mechanisms.',
    keywords: ['hyperparameter', 'baseline', 'ablation', 'initialization', 'assumption', 'parameter', 'calibration', 'off-target', 'efficiency', 'yield', 'precision', 'selectivity', 'specificity', 'convergence']
  },
  {
    id: 'cluster-evaluation-interpretability',
    name: 'Evaluation Consistency, Reproducibility & Interpretability',
    theme: 'Evaluation & Theory',
    description: 'Challenges related to metric comparability, benchmark fragmentation, causal interpretability, or theoretical guarantees.',
    keywords: ['metric', 'benchmark', 'split', 'reproduc', 'interpret', 'explainab', 'causal', 'theoretical', 'faithfulness', 'standardiz', 'comparison']
  },
  {
    id: 'cluster-deployment-translation',
    name: 'Practical Deployment, Hardware & Translational Barriers',
    theme: 'Translation & Deployment',
    description: 'Barriers preventing laboratory or simulated methods from transferring to operational, clinical, industrial, or constrained environments.',
    keywords: ['deploy', 'clinical', 'patient', 'hardware', 'edge', 'fabrication', 'manufactur', 'regulatory', 'safety', 'toxicity', 'long-term', 'field', 'operational', 'viability']
  }
];

/**
 * Dynamically clusters ONLY genuine observations from the analyzed corpus.
 * Never returns unpopulated boilerplate clusters.
 */
export function clusterObservations(normalized, analyses = []) {
  const clustersMap = new Map();

  const addToCluster = (template, item, bucket) => {
    if (!clustersMap.has(template.id)) {
      clustersMap.set(template.id, {
        id: template.id,
        name: template.name,
        theme: template.theme,
        description: template.description,
        matchedLimitations: [],
        matchedProblemStatements: [],
        matchedFutureWork: [],
        paperIds: new Set()
      });
    }
    const c = clustersMap.get(template.id);
    c[bucket].push(item);
    if (item.paper_id) c.paperIds.add(item.paper_id);
  };

  const matchesThemeSpec = (theme, text) => {
    const raw = String(text || '');
    const lower = raw.toLowerCase();
    const keywordHit = theme.keywords.some(kw => lower.includes(kw));
    const regexHit = Boolean(theme.matchRegex && theme.matchRegex.test(raw));
    if (theme.excludeRegex && theme.excludeRegex.test(raw) && !keywordHit && !regexHit) {
      return false;
    }
    return keywordHit || regexHit;
  };

  const matchTheme = (text) => {
    for (const theme of DOMAIN_AGNOSTIC_THEMES) {
      if (matchesThemeSpec(theme, text)) {
        return theme;
      }
    }
    return {
      id: 'cluster-corpus-specific',
      name: 'Corpus-Specific Reported Constraints & Open Problems',
      theme: 'Domain-Specific Challenges',
      description: 'Specific domain constraints and open challenges directly stated in the analyzed literature.'
    };
  };

  (normalized.limitations || []).forEach(lim => {
    addToCluster(matchTheme(lim.text), lim, 'matchedLimitations');
  });

  // Include explicit problem statements ONLY if there are also limitations or future work,
  // or to contextualize papers where limitations were summarized in problem framing
  (normalized.problemStatements || []).forEach(prob => {
    for (const theme of DOMAIN_AGNOSTIC_THEMES) {
      if (matchesThemeSpec(theme, prob.text)) {
        addToCluster(theme, prob, 'matchedProblemStatements');
        break;
      }
    }
  });

  (normalized.futureWork || []).forEach(fw => {
    addToCluster(matchTheme(fw.text), fw, 'matchedFutureWork');
  });

  const expandedClusters = [];
  for (const c of clustersMap.values()) {
    const limSubclusters = clusterObservationsByTfIdf(c.matchedLimitations || [], 0.14);
    if (c.id === 'cluster-corpus-specific' && limSubclusters.length > 1) {
      limSubclusters.forEach((sub, subIdx) => {
        const subText = sub.items.map(it => it.text).join(' ');
        const subPaperSet = new Set(sub.paperIds);
        const subFuture = (c.matchedFutureWork || []).filter(
          fw => subPaperSet.has(fw.paper_id) || countSharedConcepts(subText, fw.text).sharedCount >= 1
        );
        expandedClusters.push({
          ...c,
          id: limSubclusters.length > 1 ? `cluster-corpus-specific-${subIdx + 1}` : c.id,
          matchedLimitations: sub.items,
          matchedFutureWork: subFuture,
          paperIds: Array.from(new Set([...sub.paperIds, ...subFuture.map(f => f.paper_id).filter(Boolean)])),
          semantic_subclusters: 1
        });
      });
    } else {
      expandedClusters.push({
        ...c,
        paperIds: Array.from(c.paperIds),
        semantic_subclusters: limSubclusters.length
      });
    }
  }

  return expandedClusters.sort((a, b) => {
    const scoreA = a.matchedLimitations.length * 3 + a.paperIds.length * 2 + a.matchedFutureWork.length;
    const scoreB = b.matchedLimitations.length * 3 + b.paperIds.length * 2 + b.matchedFutureWork.length;
    return scoreB - scoreA;
  });
}

function canonicalMetricFamily(metric) {
  const m = String(metric || '').trim().toLowerCase();
  if (!m) return '';
  if (/\baccuracy\b|\bacc\b/.test(m)) return 'Accuracy';
  if (/\bf1\b|f1[- ]?score/.test(m)) return 'F1-Score';
  if (/roc[- ]?auc|auroc|\bauc\b/.test(m)) return 'ROC-AUC';
  if (/auprc|pr[- ]?auc/.test(m)) return 'AUPRC';
  if (/sensitivity|recall|true positive rate|\btpr\b/.test(m)) return 'Sensitivity / Recall';
  if (/specificity|true negative rate|\btnr\b/.test(m)) return 'Specificity';
  if (/precision|\bppv\b/.test(m)) return 'Precision';
  if (/\bpce\b|power conversion efficiency/.test(m)) return 'Power Conversion Efficiency (PCE)';
  if (/\bt80\b|\bt90\b|\bt95\b|stability lifetime|retention/.test(m)) return 'Operational Stability Lifetime';
  if (/open[- ]?circuit voltage|\bvoc\b/.test(m)) return 'Open-Circuit Voltage (Voc)';
  if (/short[- ]?circuit current|\bjsc\b/.test(m)) return 'Short-Circuit Current (Jsc)';
  if (/fill factor|\bff\b/.test(m)) return 'Fill Factor';
  if (/\b(?:rmse|mae|mse|error rate)\b/.test(m)) return 'Regression Error';
  if (/perplexity/.test(m)) return 'Perplexity';
  if (/latency|flops|inference time|runtime/.test(m)) return 'Latency / Compute Cost';
  if (/viability/.test(m)) return 'Cell Viability';
  if (/knockout|editing efficiency/.test(m)) return 'Editing / Knockout Efficiency';
  if (/off[- ]?target|indel/.test(m)) return 'Off-Target Indel Frequency';
  return metric.trim();
}

function normalizeDatasetCore(dsName) {
  return String(dsName || '')
    .toLowerCase()
    .replace(/\([^)]*\)/g, ' ')
    .replace(/\b(?:dataset|corpus|database|benchmark|cohort|data|recordings?|samples?|images?)\b/g, ' ')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function getOverlappingDatasets(dsA = [], dsB = []) {
  const matches = [];
  for (const a of dsA) {
    const coreA = normalizeDatasetCore(a);
    if (!coreA || coreA.length < 3) continue;
    for (const b of dsB) {
      const coreB = normalizeDatasetCore(b);
      if (!coreB || coreB.length < 3) continue;
      if (coreA === coreB) {
        matches.push(a);
        continue;
      }
      const toksA = coreA.split(/\s+/).filter(Boolean);
      const toksB = coreB.split(/\s+/).filter(Boolean);
      const shorter = toksA.length <= toksB.length ? toksA : toksB;
      const longerSet = new Set(toksA.length <= toksB.length ? toksB : toksA);
      // Only match distinct named datasets (e.g. "MIMIC-IV" vs "MIMIC-IV ICU"), never "Parkinson Voice" vs "Parkinson MRI"
      if (shorter.length >= 1 && shorter.every(t => longerSet.has(t))) {
        matches.push(a);
      }
    }
  }
  return Array.from(new Set(matches));
}

function extractValidationProtocols(paper) {
  const text = [
    paper.methodology || '',
    ...(cleanArrayValues(paper.reported_results) || []),
    ...(cleanArrayValues(paper.limitations) || []),
    ...(Array.isArray(paper.evidence) ? paper.evidence.map(e => e?.excerpt || '') : [])
  ].join(' ');

  const protocols = [];
  if (/\b(?:\d+-?fold|k-fold|cross[- ]?validation|loocv|leave-one-\w+-out)\b/i.test(text)) {
    protocols.push('Cross-Validation / Internal Split');
  }
  if (/\b(?:external(?:\s+cohort)?\s+validation|multi[- ]?center|multi[- ]?hospital|multi[- ]?site|prospective|independent\s+cohort)\b/i.test(text)) {
    protocols.push('External / Multi-Center Validation');
  }
  if (/\b(?:single[- ]?center|single[- ]?site|single[- ]?ward|retrospective|internal\s+split|train[-/]test\s+split|hold[- ]?out)\b/i.test(text)) {
    protocols.push('Single-Center / Retrospective Split');
  }
  if (/\b(?:iec\s*61215|damp[- ]?heat|accelerated\s+(?:aging|degradation|stress)|thermal\s+cycling|isos[- ]?[a-z0-9]+)\b/i.test(text)) {
    protocols.push('Accelerated Laboratory Aging Protocol');
  }
  if (/\b(?:outdoor|field\s+test\w*|real[- ]?world\s+exposure)\b/i.test(text)) {
    protocols.push('Outdoor / Field Exposure Protocol');
  }
  return protocols;
}

function extractExperimentalConditions(paper) {
  const text = [
    paper.title || '',
    paper.methodology || '',
    ...(cleanArrayValues(paper.reported_results) || []),
    ...(cleanArrayValues(paper.limitations) || []),
    ...(Array.isArray(paper.evidence) ? paper.evidence.map(e => e?.excerpt || '') : [])
  ].join(' ');

  const conditions = [];
  if (/\b(?:ambient|room\s+temperature|indoor|inert|nitrogen|glovebox|dry\s+air)\b/i.test(text)) {
    conditions.push('Ambient / Controlled Laboratory Conditions');
  }
  if (/\b(?:damp[- ]?heat|high\s+humidity|humid|moisture|85\s*%\s*rh|wet|water\s+immersion|rain)\b/i.test(text)) {
    conditions.push('High-Humidity / Moisture Exposure');
  }
  if (/\b(?:high\s+temperature|thermal\s+stress|85\s*°?\s*c|130\s*°?\s*c|thermal\s+cycling|uv\s+(?:aging|irradiation|soaking|exposure))\b/i.test(text)) {
    conditions.push('Elevated Thermal / UV Stress');
  }
  if (/\b(?:noisy|consumer\s+headset|uncontrolled\s+microphone|smartphone|wearable|free[- ]?living)\b/i.test(text)) {
    conditions.push('Uncontrolled / Noisy Consumer Hardware');
  }
  if (/\b(?:clinical\s+microphone|laboratory\s+recording|soundproof|standardized\s+acquisition)\b/i.test(text)) {
    conditions.push('Controlled Clinical Acquisition');
  }
  if (/\b(?:in\s+vitro|ex\s+vivo)\b/i.test(text)) conditions.push('In Vitro / Ex Vivo');
  if (/\b(?:in\s+vivo)\b/i.test(text)) conditions.push('In Vivo');
  return conditions;
}

/**
 * Detects cross-paper tensions while strictly separating:
 *   1. Genuine contradictory experimental findings / empirical tensions (ONLY across comparable dataset + metric/method)
 *   2. Different evaluation metrics (e.g., Accuracy vs F1-score)
 *   3. Different datasets
 *   4. Different validation protocols
 *   5. Different experimental conditions
 *   6. Insufficiently comparable evidence
 */
export function detectContradictionsAndTensions(analyses = [], normalizedInput = null) {
  if (!Array.isArray(analyses) || analyses.length < 2) {
    return [];
  }

  const normalized = normalizedInput || normalizeObservations(analyses);
  const tensions = [];

  const getPaperContextText = (paper) =>
    [
      paper.title || '',
      paper.objective || '',
      paper.methodology || '',
      ...(cleanArrayValues(paper.algorithms) || []),
      paper.dataset?.name && isReportedValue(paper.dataset.name) ? paper.dataset.name : '',
      ...(cleanArrayValues(paper.evaluation_metrics || paper.metrics) || [])
    ].join(' ');

  const getValidLimitations = (paper) => cleanArrayValues(paper.limitations).filter(isSubstantiveGapStatement);

  // Per-paper structured dimensions for explicit comparability checking
  const studyMeta = new Map();
  analyses.forEach(a => {
    const ds = normalized.paperDatasetMap[a.paper_id] || [];
    const rawMetrics = normalized.paperMetricMap[a.paper_id] || [];
    const metricFamilies = Array.from(new Set(rawMetrics.map(canonicalMetricFamily).filter(Boolean)));
    const algs = normalized.paperAlgorithmMap[a.paper_id] || [];
    const protocols = extractValidationProtocols(a);
    const conditions = extractExperimentalConditions(a);
    studyMeta.set(a.paper_id, {
      paper: a,
      datasets: ds,
      rawMetrics,
      metricFamilies,
      algs,
      protocols,
      conditions
    });
  });

  const isCleanTensionResult = (paper, txt) => {
    const s = String(txt || '').trim();
    if (!s || s.length < 20) return false;
    if (isPublisherOrTemplateOrMastheadSentence(s)) return false;
    if (/\b[A-Z][a-z]{1,20}(?:-[A-Z][a-z]{1,20})?\s+[A-Z]\.$/.test(s)) return false;
    const normS = s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    const normT = String(paper?.title || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    if (normT.length >= 20 && normS.startsWith(normT) && normS.length - normT.length <= 65) return false;
    return true;
  };
  const getValidResults = (paper) => cleanArrayValues(paper?.reported_results).filter(r => isCleanTensionResult(paper, r));

  // 1. Positive empirical results vs explicitly reported operational limitations across comparable papers
  const papersWithResults = analyses.filter(a => getValidResults(a).length > 0);
  const papersWithLimitations = analyses.filter(a => getValidLimitations(a).length > 0);
  if (papersWithResults.length > 0 && papersWithLimitations.length > 0) {
    let bestResPaper = papersWithResults[0];
    let bestLimPaper = papersWithLimitations[0];
    let bestOverlap = -1;
    for (const rp of papersWithResults) {
      for (const lp of papersWithLimitations) {
        const samePaperBonus = rp.paper_id === lp.paper_id ? 3 : 0;
        const overlap = countSharedConcepts(getPaperContextText(rp), getPaperContextText(lp)).sharedCount + samePaperBonus;
        if (overlap > bestOverlap) {
          bestOverlap = overlap;
          bestResPaper = rp;
          bestLimPaper = lp;
        }
      }
    }
    if (bestOverlap >= 1 || bestResPaper.paper_id === bestLimPaper.paper_id) {
      const sampleRes = getValidResults(bestResPaper)[0];
      const sampleLim = getValidLimitations(bestLimPaper)[0];
      const involvedIds = Array.from(new Set([
        bestResPaper.paper_id,
        bestLimPaper.paper_id,
        ...papersWithResults.slice(0, 3).map(a => a.paper_id),
        ...papersWithLimitations.slice(0, 3).map(a => a.paper_id)
      ]));
      const truncateAtWordBoundary = (str, maxLen = 180) => {
        const clean = String(str || '').trim();
        if (clean.length <= maxLen) return clean;
        const slice = clean.slice(0, maxLen);
        const lastSpace = slice.lastIndexOf(' ');
        const trimmed = lastSpace > Math.floor(maxLen * 0.6) ? slice.slice(0, lastSpace) : slice;
        return `${trimmed.replace(/[,;:\s]+$/, '')}...`;
      };
      tensions.push({
        id: 'tension-efficacy-vs-constraints',
        topic: 'Reported Efficacy Gains vs Documented Practical Constraints (Trade-off, Not a Direct Contradiction)',
        observationA: `${papersWithResults.length} analyzed paper(s) report positive outcomes (e.g., ${bestResPaper.paper_id}: "${truncateAtWordBoundary(sampleRes, 180)}").`,
        observationB: `${papersWithLimitations.length} analyzed paper(s) simultaneously document operational or methodological constraints (e.g., ${bestLimPaper.paper_id}: "${truncateAtWordBoundary(sampleLim, 180)}").`,
        paperIds: involvedIds,
        conflictType: 'Performance vs Practicality Trade-off',
        comparabilityBasis: bestResPaper.paper_id === bestLimPaper.paper_id
          ? `Intra-study trade-off documented within ${bestResPaper.paper_id} (positive outcome alongside author-stated limitations)`
          : 'Cross-corpus scientific trade-off (positive outcomes and limitations in separate studies do not constitute a contradiction)',
        implication: 'Reported gains under controlled study settings remain bounded by documented practical constraints; positive outcomes and limitations across separate studies represent a trade-off rather than an empirical contradiction.'
      });
    }
  }

  // 2. Methodological / Algorithmic Divergence across papers
  const paperAlgsEntries = Object.entries(normalized.paperAlgorithmMap || {})
    .filter(([, algs]) => algs.length > 0);
  if (paperAlgsEntries.length >= 2) {
    const [pA, algsA] = paperAlgsEntries[0];
    const divergentEntry = paperAlgsEntries.find(([, algs]) =>
      algs.some(alg => !algsA.includes(alg)) || algsA.some(alg => !algs.includes(alg))
    );
    if (divergentEntry && divergentEntry[0] !== pA) {
      const [pB, algsB] = divergentEntry;
      tensions.push({
        id: 'tension-methodological-divergence',
        topic: 'Methodological & Algorithmic Divergence Without Direct Cross-Benchmarking',
        observationA: `${pA} employs ${algsA.join(', ')}.`,
        observationB: `${pB} instead utilizes ${algsB.join(', ')}.`,
        paperIds: [pA, pB],
        conflictType: 'Methodological Divergence',
        comparabilityBasis: 'Distinct modeling/experimental architectures across studies',
        implication: 'Studies pursue distinct modeling or experimental paradigms without evaluating competing approaches under identical controlled conditions.'
      });
    }
  }

  // 3. Explicit Distinction: Different Evaluation Metrics (NOT a contradiction)
  const papersWithMetrics = Array.from(studyMeta.values()).filter(m => m.metricFamilies.length > 0);
  const distinctMetricFamilies = Array.from(new Set(papersWithMetrics.flatMap(m => m.metricFamilies)));
  if (distinctMetricFamilies.length >= 2 && papersWithMetrics.length >= 2) {
    // Check whether papers actually diverge in the metrics they use
    const firstMetricSet = new Set(papersWithMetrics[0].metricFamilies);
    const hasMetricMismatch = papersWithMetrics.some(m =>
      m.metricFamilies.some(mf => !firstMetricSet.has(mf)) ||
      papersWithMetrics[0].metricFamilies.some(mf => !m.metricFamilies.includes(mf))
    );
    if (hasMetricMismatch) {
      const pFirst = papersWithMetrics[0];
      const pDivergent = papersWithMetrics.find(m =>
        m.metricFamilies.some(mf => !firstMetricSet.has(mf)) ||
        pFirst.metricFamilies.some(mf => !m.metricFamilies.includes(mf))
      ) || papersWithMetrics[1];
      const pairSummaries = [pFirst, pDivergent].map(m => `${m.paper.paper_id} (${m.metricFamilies.join(', ')})`);
      tensions.push({
        id: 'tension-different-metrics',
        topic: 'Different Evaluation Metrics Across Studies (Non-Contradictory Methodological Difference)',
        observationA: `Analyzed studies evaluate performance using non-identical metric suites: ${pairSummaries.join(' vs. ')}.`,
        observationB: `Distinct metric families (${distinctMetricFamilies.slice(0, 4).join(', ')}) quantify different aspects of model or system behavior.`,
        paperIds: [pFirst.paper.paper_id, pDivergent.paper.paper_id, ...papersWithMetrics.filter(m => m !== pFirst && m !== pDivergent).slice(0, 2).map(m => m.paper.paper_id)],
        conflictType: 'Different Evaluation Metrics',
        comparabilityBasis: `Metric mismatch across ${distinctMetricFamilies.slice(0, 4).join(', ')} (does not constitute a contradiction)`,
        implication: 'Different metrics (e.g., Accuracy vs. F1-Score or Viability vs. Editing Efficiency) are not directly interchangeable and do not establish an empirical contradiction by themselves.'
      });
    }
  }

  // 4. Explicit Distinction: Different Datasets (NOT a contradiction)
  const reportedDatasets = normalized.datasets || [];
  const uniqueDatasetNames = Array.from(new Set(reportedDatasets.map(d => d.name)));
  const uniqueDatasetCores = Array.from(new Set(uniqueDatasetNames.map(normalizeDatasetCore).filter(Boolean)));
  if (uniqueDatasetCores.length >= 2) {
    const dsPapers = Array.from(new Set(reportedDatasets.map(d => d.paper_id)));
    const dsSummaries = dsPapers.slice(0, 4).map(id => `${id} (${(normalized.paperDatasetMap[id] || []).join(', ')})`);
    tensions.push({
      id: 'tension-different-datasets',
      topic: 'Different Datasets Across Studies (Non-Contradictory Benchmark Divergence)',
      observationA: `Studies evaluate on distinct datasets: ${dsSummaries.join('; ')}.`,
      observationB: `Reported results cannot be directly ranked head-to-head because sample distributions, acquisition protocols, and class balances differ across datasets.`,
      paperIds: dsPapers.slice(0, 4),
      conflictType: 'Different Datasets',
      comparabilityBasis: 'Disjoint evaluation datasets (score differences do not establish a contradiction)',
      implication: 'Differing accuracies or performance values reported on different datasets do not constitute a contradiction without shared cohorts and controlled experimental conditions.'
    });
  }

  // 5. Explicit Distinction: Different Validation Protocols
  const papersWithProtocols = Array.from(studyMeta.values()).filter(m => m.protocols.length > 0);
  const distinctProtocols = Array.from(new Set(papersWithProtocols.flatMap(m => m.protocols)));
  if (distinctProtocols.length >= 2 && papersWithProtocols.length >= 2) {
    const protoSummaries = papersWithProtocols.slice(0, 4).map(m => `${m.paper.paper_id} (${m.protocols.join(' / ')})`);
    tensions.push({
      id: 'tension-different-protocols',
      topic: 'Different Validation Protocols Across Studies',
      observationA: `Studies apply non-equivalent validation procedures: ${protoSummaries.slice(0, 2).join(' vs. ')}.`,
      observationB: `Observed protocols span ${distinctProtocols.join(', ')}.`,
      paperIds: papersWithProtocols.slice(0, 4).map(m => m.paper.paper_id),
      conflictType: 'Different Validation Protocols',
      comparabilityBasis: `Validation protocol divergence (${distinctProtocols.slice(0, 3).join(' vs. ')})`,
      implication: 'Apparent outcome differences across internal cross-validation vs. external cohorts or accelerated vs. field protocols reflect evaluation stringency rather than direct empirical contradiction.'
    });
  }

  // 6. Explicit Distinction: Different Experimental Conditions
  const papersWithConditions = Array.from(studyMeta.values()).filter(m => m.conditions.length > 0);
  const distinctConditions = Array.from(new Set(papersWithConditions.flatMap(m => m.conditions)));
  if (distinctConditions.length >= 2 && papersWithConditions.length >= 2) {
    const pFirst = papersWithConditions[0];
    const pDiff = papersWithConditions.find(m =>
      m.paper.paper_id !== pFirst.paper.paper_id &&
      m.conditions.some(c => !pFirst.conditions.includes(c)) &&
      pFirst.conditions.some(c => !m.conditions.includes(c))
    );
    if (pDiff) {
      tensions.push({
        id: 'tension-different-conditions',
        topic: 'Different Experimental Conditions Across Studies',
        observationA: `${pFirst.paper.paper_id} evaluates under ${pFirst.conditions.join(', ')}.`,
        observationB: `${pDiff.paper.paper_id} tests under ${pDiff.conditions.join(', ')}.`,
        paperIds: [pFirst.paper.paper_id, pDiff.paper.paper_id],
        conflictType: 'Different Experimental Conditions',
        comparabilityBasis: 'Non-identical operating, environmental, or acquisition conditions',
        implication: 'Outcome shifts observed across different experimental conditions represent boundary-condition sensitivity rather than a contradiction under identical settings.'
      });
    }
  }

  // 7. Genuine Contradictory Experimental Findings vs Insufficiently Comparable Evidence
  const failurePapers = analyses.filter(a => {
    const text = [...getValidLimitations(a), ...cleanArrayValues(a.reported_results)].join(' ');
    return /\b(fail\w*|degrad\w*|worse|insufficient\w*|unstable|instability|collaps\w*|drops?|dropped|dropping|sensitiv\w*|poor\w*|lower\w*|no\s+(?:significant\s+)?gain|inferior)\b/i.test(text);
  });
  const successPapers = analyses.filter(a => {
    const text = cleanArrayValues(a.reported_results).join(' ');
    return /\b(outperform\w*|achiev\w*|improv\w*|superior\w*|higher|significant\w*|robust\w*|preserv\w*|exceed\w*)\b/i.test(text);
  });

  let bestComparablePair = null;
  let bestPairScore = 0;
  const nonComparableOpposingPairs = [];

  if (failurePapers.length > 0 && successPapers.length > 0) {
    for (const sPaper of successPapers) {
      for (const fPaper of failurePapers) {
        if (sPaper.paper_id === fPaper.paper_id) continue;
        const sQuote = cleanArrayValues(sPaper.reported_results)[0];
        const fQuote = getValidLimitations(fPaper)[0] || cleanArrayValues(fPaper.reported_results)[0];
        if (!sQuote || !fQuote) continue;

        const metaS = studyMeta.get(sPaper.paper_id);
        const metaF = studyMeta.get(fPaper.paper_id);
        const sharedCtx = countSharedConcepts(getPaperContextText(sPaper), getPaperContextText(fPaper));

        const matchedDatasets = getOverlappingDatasets(metaS.datasets, metaF.datasets);
        const sharedDatasets = matchedDatasets.length > 0;
        const matchedMetrics = metaS.metricFamilies.filter(m => metaF.metricFamilies.includes(m));
        const sharedMetrics = matchedMetrics.length > 0;
        const matchedAlgs = metaS.algs.filter(alg => metaF.algs.includes(alg));
        const sharedAlgs = matchedAlgs.length > 0;

        // STRICT Gate: Genuine empirical contradiction / tension REQUIRES shared dataset AND (shared metric OR shared method)!
        // Different datasets, different metrics alone, or missing metadata NEVER establish a contradiction.
        const isStrictlyComparable = sharedDatasets && (sharedMetrics || sharedAlgs);

        if (isStrictlyComparable) {
          const protocolMismatch =
            metaS.protocols.length > 0 &&
            metaF.protocols.length > 0 &&
            !metaS.protocols.some(p => metaF.protocols.includes(p));
          const conditionMismatch =
            metaS.conditions.length > 0 &&
            metaF.conditions.length > 0 &&
            !metaS.conditions.some(c => metaF.conditions.includes(c));

          if (protocolMismatch || conditionMismatch) {
            nonComparableOpposingPairs.push({
              sPaper,
              fPaper,
              reason: protocolMismatch
                ? `divergent validation protocols (${metaS.protocols.join('/')} vs ${metaF.protocols.join('/')})`
                : `divergent experimental conditions (${metaS.conditions.join('/')} vs ${metaF.conditions.join('/')})`
            });
            continue;
          }

          const score =
            sharedCtx.sharedCount +
            (sharedDatasets ? 4 : 0) +
            (sharedMetrics ? 3 : 0) +
            (sharedAlgs ? 2 : 0);
          if (score > bestPairScore) {
            bestPairScore = score;
            bestComparablePair = {
              sPaper,
              fPaper,
              sQuote,
              fQuote,
              matchedDatasets,
              matchedMetrics,
              matchedAlgs
            };
          }
        } else if (sharedCtx.sharedCount >= 1 || sharedMetrics || sharedAlgs) {
          const reasons = [];
          if (metaS.datasets.length === 0 || metaF.datasets.length === 0) reasons.push('missing dataset reporting');
          else if (!sharedDatasets) reasons.push(`different datasets (${metaS.datasets.join(', ')} vs ${metaF.datasets.join(', ')})`);
          if (metaS.metricFamilies.length === 0 || metaF.metricFamilies.length === 0) reasons.push('missing evaluation metric reporting');
          else if (!sharedMetrics) reasons.push(`different metrics (${metaS.metricFamilies.join(', ')} vs ${metaF.metricFamilies.join(', ')})`);

          nonComparableOpposingPairs.push({
            sPaper,
            fPaper,
            reason: reasons.join(' and ') || 'lack of matched experimental benchmarks'
          });
        }
      }
    }

    if (bestComparablePair) {
      const { sPaper, fPaper, sQuote, fQuote, matchedDatasets, matchedMetrics, matchedAlgs } = bestComparablePair;
      const basisParts = [
        `shared dataset (${matchedDatasets.join(', ')})`,
        matchedMetrics.length ? `matched metric (${matchedMetrics.join(', ')})` : null,
        matchedAlgs.length ? `shared method (${matchedAlgs.join(', ')})` : null
      ].filter(Boolean);
      const isDirectContradiction = matchedMetrics.length > 0 && matchedAlgs.length > 0;

      tensions.push({
        id: 'tension-contextual-disagreement',
        topic: isDirectContradiction
          ? 'Contradictory Experimental Findings Under Comparable Dataset & Metric'
          : 'Context-Dependent Outcome Divergence Across Comparable Studies',
        observationA: `${sPaper.paper_id} reports strong outcomes: "${sQuote.slice(0, 170)}".`,
        observationB: `${fPaper.paper_id} reports conflicting degradation or lower reliability: "${fQuote.slice(0, 170)}".`,
        paperIds: [sPaper.paper_id, fPaper.paper_id],
        conflictType: isDirectContradiction ? 'Genuine Empirical Contradiction' : 'Empirical Tension',
        comparabilityBasis: basisParts.join(', '),
        implication: 'Conflicting findings persist despite overlapping dataset and evaluation dimensions, requiring controlled ablation of boundary conditions and implementation details.'
      });
    }
  }

  // 8. Insufficiently Comparable Evidence (when opposing pairs or sparse reporting lack comparability)
  const incompletePapers = analyses.filter(a => {
    const m = studyMeta.get(a.paper_id);
    return m.datasets.length === 0 || m.metricFamilies.length === 0;
  });

  if (!bestComparablePair && (nonComparableOpposingPairs.length > 0 || (incompletePapers.length > 0 && papersWithResults.length >= 1))) {
    const samplePair = nonComparableOpposingPairs[0];
    const involvedIds = samplePair
      ? [samplePair.sPaper.paper_id, samplePair.fPaper.paper_id]
      : Array.from(new Set(analyses.slice(0, 4).map(a => a.paper_id)));

    const observationA = samplePair
      ? `Apparent outcome divergence between ${samplePair.sPaper.paper_id} and ${samplePair.fPaper.paper_id} cannot be verified as a contradiction due to ${samplePair.reason}.`
      : `${incompletePapers.length} of ${analyses.length} analyzed paper(s) omit standardized dataset or evaluation-metric specifications (${incompletePapers.map(p => p.paper_id).slice(0, 3).join(', ')}).`;

    const observationB = `Without matched datasets, harmonized metrics, and comparable experimental protocols, direct head-to-head ranking or contradiction claims are ungrounded.`;

    tensions.push({
      id: 'tension-insufficient-comparability',
      topic: 'Insufficiently Comparable Evidence Across Studies',
      observationA,
      observationB,
      paperIds: involvedIds,
      conflictType: 'Insufficiently Comparable Evidence',
      comparabilityBasis: samplePair ? samplePair.reason : 'Incomplete or non-overlapping dataset/metric metadata',
      implication: 'Apparent score differences are classified as insufficient comparability rather than empirical contradiction until matched-condition evaluations are conducted.'
    });
  }

  return tensions;
}

/**
 * Generates the complete 10-dimension Comparative Analysis across all analyzed papers.
 */
export function compareCorpusDimensions(analyses = [], normalizedInput = null, clusters = [], tensions = []) {
  const normalized = normalizedInput || normalizeObservations(analyses);

  const objectivesPerPaper = analyses.map(a => ({
    paper_id: a.paper_id,
    title: a.title,
    document_status: a.document_status,
    objective: isReportedValue(a.objective) ? a.objective : 'Not reported'
  }));

  const methPerPaper = analyses.map(a => ({
    paper_id: a.paper_id,
    title: a.title,
    methodology: isReportedValue(a.methodology) ? a.methodology : 'Not reported',
    algorithms: normalized.paperAlgorithmMap[a.paper_id]?.length
      ? normalized.paperAlgorithmMap[a.paper_id]
      : ['Not reported']
  }));

  const datasetsReported = normalized.datasets;
  const unreportedDsCount = normalized.unreportedSummary.datasetMissingPapers.length;
  const metricsPerPaper = analyses.map(a => ({
    paper_id: a.paper_id,
    title: a.title,
    metrics: normalized.paperMetricMap[a.paper_id]?.length
      ? normalized.paperMetricMap[a.paper_id]
      : ['Not reported']
  }));

  const resultsPerPaper = analyses.map(a => ({
    paper_id: a.paper_id,
    title: a.title,
    document_status: a.document_status,
    reported_results: cleanArrayValues(a.reported_results),
    reported_performance: isReportedValue(a.reported_performance) ? a.reported_performance : 'Not reported'
  }));

  const recurringLimitations = clusters
    .filter(c => c.matchedLimitations.length > 0)
    .map(c => ({
      theme: c.name,
      category: c.theme,
      paper_count: c.paperIds.length,
      affected_paper_ids: c.paperIds,
      statements: c.matchedLimitations.map(l => ({
        paper_id: l.paper_id,
        text: l.text
      }))
    }));

  const methodologicalLimitations = normalized.limitations.map(l => ({
    paper_id: l.paper_id,
    title: l.title,
    limitation: l.text
  }));

  const futureResearchOpportunities = normalized.futureWork.map(fw => ({
    paper_id: fw.paper_id,
    title: fw.title,
    opportunity: fw.text
  }));

  // Underexplored research areas derived ONLY from observed future work & disjoint benchmark coverage
  const underexploredAreas = [];
  if (normalized.futureWork.length > 0) {
    normalized.futureWork.slice(0, 4).forEach(fw => {
      underexploredAreas.push({
        area: fw.text,
        basis: 'Explicit Future Work Suggestion',
        supporting_paper_ids: [fw.paper_id]
      });
    });
  }
  if (normalized.algorithms.length >= 2 && Array.from(new Set(datasetsReported.map(d => d.name))).length <= 1 && datasetsReported.length > 0) {
    underexploredAreas.push({
      area: `Cross-benchmark generalization across multiple independent datasets beyond ${datasetsReported[0].name}`,
      basis: 'Observed Single-Dataset Concentration in Corpus',
      supporting_paper_ids: Array.from(new Set(datasetsReported.map(d => d.paper_id)))
    });
  }

  return {
    objectives_comparison: {
      summary: `${normalized.objectives.length} of ${analyses.length} papers reported explicit research objectives.`,
      per_paper: objectivesPerPaper
    },
    methodologies_and_algorithms_comparison: {
      summary: normalized.algorithms.length > 0
        ? `Identified ${normalized.algorithms.length} distinct algorithmic/modeling approaches across ${analyses.length} papers: ${normalized.algorithms.join(', ')}.`
        : `Explicit algorithm names were not reported across the retrieved records (${normalized.methodologies.length} reported methodology summaries).`,
      unique_algorithms: normalized.algorithms,
      per_paper: methPerPaper
    },
    datasets_comparison: {
      summary: datasetsReported.length > 0
        ? `${datasetsReported.length} explicit dataset reference(s) reported across ${new Set(datasetsReported.map(d => d.paper_id)).size} paper(s)${unreportedDsCount > 0 ? ` (${unreportedDsCount} paper(s) did not report datasets in available text — treated as missing data, not a research gap).` : '.'}`
        : `No specific named datasets were reported in the available extracted text across ${analyses.length} papers (missing metadata due to abstract-only scope or unstated datasets is NOT treated as a research gap).`,
      datasets_reported: datasetsReported,
      unreported_paper_ids: normalized.unreportedSummary.datasetMissingPapers
    },
    evaluation_metrics_comparison: {
      summary: normalized.metrics.length > 0
        ? `${normalized.metrics.length} evaluation metric(s) identified: ${normalized.metrics.join(', ')}.`
        : 'No explicit quantitative evaluation metrics were reported in the analyzed text.',
      unique_metrics: normalized.metrics,
      per_paper: metricsPerPaper
    },
    reported_results_comparison: {
      summary: normalized.reportedResults.length > 0
        ? `${normalized.reportedResults.length} experimental result statement(s) extracted across ${new Set(normalized.reportedResults.map(r => r.paper_id)).size} paper(s).`
        : 'No explicit experimental result statements were reported in the available paper text.',
      per_paper: resultsPerPaper
    },
    recurring_limitations: recurringLimitations,
    contradictory_findings: tensions,
    underexplored_research_areas: underexploredAreas,
    methodological_limitations: methodologicalLimitations,
    future_research_opportunities: futureResearchOpportunities
  };
}

/**
 * Evaluates whether the imported papers provide sufficient evidence
 * to support valid research-gap synthesis without speculation.
 */
export function assessEvidenceSufficiency(analyses = [], normalizedInput = null, gaps = []) {
  const normalized = normalizedInput || normalizeObservations(analyses);
  const totalPapers = analyses.length;
  const fullTextCount = analyses.filter(a => a.document_status === 'full_text').length;
  const abstractOnlyCount = totalPapers - fullTextCount;
  const papersWithLimitations = new Set(normalized.limitations.map(l => l.paper_id)).size;
  const papersWithResults = new Set(normalized.reportedResults.map(r => r.paper_id)).size;
  const evidenceSupportedGaps = gaps.filter(g => isEvidenceSupportedGap(g)).length;

  if (totalPapers === 0) {
    return {
      is_sufficient: false,
      can_generate_preliminary_report: false,
      report_eligibility: 'unavailable',
      sufficiency_level: 'insufficient',
      message: 'No analyzed papers provided. More research papers are needed.',
      recommendation: 'Discover and analyze at least 2–3 relevant research papers in Modules 1 & 2.',
      full_text_papers: 0,
      abstract_only_papers: 0,
      papers_with_limitations: 0
    };
  }

  const hasSubstantiveClaims =
    normalized.limitations.length > 0 ||
    normalized.problemStatements.length > 0 ||
    normalized.futureWork.length > 0;

  if (totalPapers < 2) {
    return {
      is_sufficient: false,
      can_generate_preliminary_report: hasSubstantiveClaims,
      report_eligibility: hasSubstantiveClaims ? 'preliminary_single_paper' : 'insufficient',
      sufficiency_level: 'insufficient',
      message: `Only ${totalPapers} paper was analyzed. More research papers are needed (at least 2–3 papers) to perform cross-paper comparison and validate recurring gaps.`,
      recommendation: 'Add additional peer-reviewed papers or upload full-text PDFs in Modules 1 & 2.',
      full_text_papers: fullTextCount,
      abstract_only_papers: abstractOnlyCount,
      papers_with_limitations: papersWithLimitations
    };
  }

  if (!hasSubstantiveClaims) {
    return {
      is_sufficient: false,
      can_generate_preliminary_report: false,
      report_eligibility: 'insufficient',
      sufficiency_level: 'insufficient',
      message: `Insufficient evidence in the ${totalPapers} analyzed papers: no explicit limitations, problem bottlenecks, or future directions were reported in the extracted text (${abstractOnlyCount} abstract-only). Missing information is NOT treated as proof of a research gap; more research papers or full-text PDFs are needed.`,
      recommendation: 'Upload full-text PDFs in Module 2 or retrieve additional open-access papers in Module 1.',
      full_text_papers: fullTextCount,
      abstract_only_papers: abstractOnlyCount,
      papers_with_limitations: 0
    };
  }

  if (fullTextCount === 0 || evidenceSupportedGaps === 0) {
    return {
      is_sufficient: false,
      can_generate_preliminary_report: true,
      report_eligibility: 'preliminary_abstract_only',
      sufficiency_level: 'limited',
      message: `Limited corpus depth (${fullTextCount} full-text PDFs, ${abstractOnlyCount} abstract-only records; ${papersWithLimitations} paper(s) state explicit limitations). Evidence is insufficient for definitive gap confirmation without full-text verification, though a preliminary report can be generated.`,
      recommendation: 'Upload full-text PDFs in Module 2 to strengthen evidence verification and page-level citations.',
      full_text_papers: fullTextCount,
      abstract_only_papers: abstractOnlyCount,
      papers_with_limitations: papersWithLimitations
    };
  }

  return {
    is_sufficient: true,
    can_generate_preliminary_report: true,
    report_eligibility: 'full',
    sufficiency_level: fullTextCount >= Math.ceil(totalPapers * 0.5) && papersWithLimitations >= 2 ? 'sufficient' : 'moderate',
    message: `Corpus provides grounded comparative coverage (${fullTextCount} of ${totalPapers} full-text papers; ${papersWithLimitations} ${papersWithLimitations === 1 ? 'paper' : 'papers'} reporting explicit limitations).`,
    recommendation: abstractOnlyCount > 0 ? `Uploading full-text PDFs for the remaining ${abstractOnlyCount} abstract-only paper(s) would further increase confidence.` : 'Corpus well-grounded with full-text evidence.',
    full_text_papers: fullTextCount,
    abstract_only_papers: abstractOnlyCount,
    papers_with_limitations: papersWithLimitations
  };
}

function stemToken(token) {
  const t = String(token || '').toLowerCase();
  if (t.length <= 5) return t;
  return t.replace(/(?:izations?|isation|abilities?|ability|alities?|ality|ations?|ation|ments?|ness|ities?|ity|ingly|edly|ians?|ing|ies|ied|ers?|ed|ly|es|s)$/i, '') || t.slice(0, 5);
}

function getRelevanceTokens(text) {
  return Array.from(new Set(
    String(text || '')
      .toLowerCase()
      .replace(/[^a-z0-9\s-]/g, ' ')
      .split(/\s+/)
      .map(w => w.replace(/^-+|-+$/g, ''))
      .filter(w => w.length >= 2 && !/^\d+$/.test(w) && !GENERIC_FILLER_WORDS.has(w))
  ));
}

function countSharedConcepts(textA, textB) {
  const tokA = getRelevanceTokens(textA);
  const tokB = getRelevanceTokens(textB);
  if (tokA.length === 0 || tokB.length === 0) return { sharedCount: 0, ratio: 0, matchedTokens: [] };

  const setB = new Set(tokB);
  const stemsB = new Set(tokB.map(stemToken));
  const matchedTokens = [];

  for (const t of tokA) {
    const s = stemToken(t);
    if (setB.has(t) || (s.length >= 4 && stemsB.has(s))) {
      matchedTokens.push(t);
    }
  }

  const denom = Math.min(tokA.length, tokB.length);
  return {
    sharedCount: matchedTokens.length,
    ratio: denom > 0 ? matchedTokens.length / denom : 0,
    matchedTokens
  };
}

export function isReviewOrIntroBackgroundSentence(text) {
  const s = String(text || '').trim();
  if (!s) return false;
  return (
    /^(?:this|the)\s+(?:paper|article|study|review|chapter|work)\s+(?:reviews?|summarizes?|surveys?|outlines?|discusses?|explores?|presents?)\s+(?:critically,?|the\s+state\s+of\s+the\s+art|current\s+(?:innovations|advances|literature)|thin-film|existing)\b/i.test(s) ||
    /^(?:additionally|moreover|furthermore),?\s+(?:this|the)\s+(?:paper|article|review|study)\s+(?:explores|reviews|discusses|presents|summarizes|highlights)\s+(?:current|recent|key|various)\b/i.test(s) ||
    /^under\s+the\s+scenario\s+of\s+(?:the\s+)?climate\s+crisis\b/i.test(s) ||
    /^(?:in\s+recent\s+years|over\s+the\s+past\s+decade|with\s+the\s+rapid\s+(?:development|growth))\b/i.test(s)
  );
}

/**
 * Verifies whether a candidate evidence excerpt genuinely supports a specific gap/limitation/topic
 * rather than being an unrelated excerpt from the same paper or cluster.
 */
export function isExcerptRelevantToGap(ev, queryText, { isSpeculative = false, allowResults = false } = {}) {
  if (!ev || !isReportedValue(ev.excerpt)) return false;
  const excerpt = String(ev.excerpt).trim();
  if (JOURNAL_CONTAMINATION_REGEX.test(excerpt)) return false;
  if (isPublisherOrTemplateOrMastheadSentence(excerpt)) return false;
  if (isReviewOrIntroBackgroundSentence(excerpt)) return false;
  if (/^[a-z]/.test(excerpt)) return false;

  const findingLower = String(ev.finding || '').toLowerCase();
  if (!allowResults && !isSpeculative && findingLower.includes('limitation') && isPositiveProtectiveOrMitigationStatement(excerpt)) {
    return false;
  }
  const isResultExcerpt = /result|performance/.test(findingLower);
  const isLimOrProblemOrFuture = /limitation|problem|future/.test(findingLower);
  const hasNegativeOrTensionCue = /\b(limit\w*|degrad\w*|corros\w*|fail\w*|drop\w*|bottleneck\w*|overhead|scarce|scarcity|restrict\w*|incomparab\w*|insufficient\w*|cannot|without|bias\w*|variance|risk\w*|cost\w*|viability|lower|challeng\w*|unstable|instability|reproduc\w*|scalab\w*|delaminat\w*|toxic\w*|imbalanc\w*|overfit\w*|hinder\w*|imped\w*|underperform\w*|vulnerab\w*|susceptib\w*|inconsisten\w*|discrepanc\w*|conflict\w*|mismatch\w*|trade[- ]?off\w*|compromis\w*|shortcom\w*|drawback\w*|lack\w*|absence|unable|poor\w*|weak\w*|untested|unvalidat\w*|pinhole\w*|ingress|leach\w*|oxidat\w*|crack\w*|remain\w*\s+(?:challenging|limited|unresolved|open))\b/i.test(excerpt);

  if (!allowResults && !isSpeculative && isResultExcerpt && !hasNegativeOrTensionCue) {
    return false;
  }

  // Non-limitation excerpts (e.g., Research Objective, Methodology, Core Paper Statement) must NOT serve as
  // standalone gap evidence merely because they share broad domain nouns; require an explicit constraint cue.
  if (!allowResults && !isSpeculative && !isLimOrProblemOrFuture && !hasNegativeOrTensionCue) {
    return false;
  }

  const q = String(queryText || '').trim();
  if (!q) return true;

  // Domain-topic compatibility vetoes prevent cross-topic bleed (e.g. labeled-data gap vs centralized-privacy or communication-overhead)
  const qLabeledData = /\b(label(?:ed|ing)?|annotat\w*|ground truth|unlabeled|supervis\w*|data scarcity|scarce data)\b/i.test(q);
  const eLabeledData = /\b(label\w*|annotat\w*|ground truth|unlabeled|supervis\w*|scarce|scarcity|imbalanc\w*|small (?:sample|cohort|dataset)|insufficient data|few-shot|weakly)\b/i.test(excerpt);
  if (qLabeledData && !eLabeledData) {
    return false;
  }

  const qPrivacy = /\b(privacy|centraliz\w*|confidential\w*|encrypt\w*|hipaa|gdpr|raw data sharing)\b|\b(?:data|privacy|information|gradient|model|attribute|credential|secret|patient(?:\s+data)?)\s+leakage\b/i.test(q);
  const ePrivacy = /\b(privacy|centraliz\w*|confidential\w*|encrypt\w*|hipaa|gdpr|sensitive|decentraliz\w*|federat\w*|local(?:ly)?)\b|\b(?:data|privacy|information|gradient|model|attribute|credential|secret|patient(?:\s+data)?)\s+leakage\b/i.test(excerpt);
  if (qPrivacy && !ePrivacy) {
    return false;
  }

  const qCommOrCompute = /\b(communication|bandwidth|latency|quadratic|memory|vram|computational overhead|throughput|flops)\b/i.test(q);
  const eCommOrCompute = /\b(communication|bandwidth|latency|quadratic|memory|vram|comput\w*|overhead|throughput|flops|footprint|resource|cost|scal\w*)\b/i.test(excerpt);
  if (qCommOrCompute && !eCommOrCompute && !allowResults) {
    return false;
  }

  const overlap = countSharedConcepts(q, excerpt);
  const qTokens = getRelevanceTokens(q);
  const isLimOrFutureFinding = /limitation|problem|future/.test(findingLower);

  if (qTokens.length <= 2) {
    return overlap.sharedCount >= 1;
  }
  if (overlap.sharedCount >= 2) {
    return true;
  }
  if (
    overlap.sharedCount === 1 &&
    (isLimOrFutureFinding || isSpeculative) &&
    (overlap.ratio >= 0.16 || (isSpeculative && overlap.matchedTokens.some(t => t.length >= 7)))
  ) {
    return true;
  }
  return false;
}

/**
 * Helper to gather ONLY verified, topic-relevant evidence excerpts from specific paper IDs.
 * Rejects unrelated or contradictory excerpts; returns [] when no directly matched excerpt exists.
 */
export function collectSupportingEvidenceForPapers(
  paperIds,
  analyses,
  preferredFindings = [],
  options = {}
) {
  const {
    queryText = '',
    isSpeculative = false,
    allowResults = false,
    requireRelevanceMatch = Boolean(queryText),
    maxCount = 6
  } = options || {};

  const candidates = [];
  const seen = new Set();

  paperIds.forEach(pId => {
    const paper = analyses.find(a => a.paper_id === pId);
    if (!paper || !Array.isArray(paper.evidence)) return;

    paper.evidence.forEach(ev => {
      if (!ev || !isReportedValue(ev.excerpt)) return;
      const key = `${pId}::${ev.excerpt.slice(0, 60)}`;
      if (seen.has(key)) return;

      if (requireRelevanceMatch && !isExcerptRelevantToGap(ev, queryText, { isSpeculative, allowResults })) {
        return;
      }

      seen.add(key);

      const validPage = paper.document_status === 'full_text' && typeof ev.page === 'number' && ev.page > 0
        ? ev.page
        : null;

      const findingLower = (ev.finding || '').toLowerCase();
      const prefIndex = preferredFindings.findIndex(f => findingLower.includes(f));
      const prefBoost = prefIndex >= 0 ? (preferredFindings.length - prefIndex) * 2 : 0;
      const overlap = queryText ? countSharedConcepts(queryText, ev.excerpt) : { sharedCount: 0, ratio: 0 };
      const score = prefBoost + overlap.sharedCount * 3 + overlap.ratio * 2 + (validPage ? 0.5 : 0);

      candidates.push({
        score,
        item: {
          paper_id: pId,
          paper_title: paper.title,
          finding: ev.finding || 'Supporting Claim',
          excerpt: ev.excerpt.trim(),
          page: validPage,
          section: ev.section || (validPage ? 'Body' : 'Abstract'),
          evidence_status: ev.evidence_status || (validPage ? 'verbatim_full_text' : 'verbatim_abstract'),
          verification_status: validPage ? 'verified' : 'abstract_only'
        }
      });
    });
  });

  candidates.sort((a, b) => b.score - a.score);
  return candidates.slice(0, maxCount).map(c => c.item);
}

/**
 * Grades evidence strength strictly from distinct papers contributing genuinely relevant evidence excerpts.
 *
 * Explicit Grading Criteria:
 *   - 'speculative' ("Speculative opportunity"): Synthesized from future work or unvalidated hypotheses.
 *   - 'strong' ("Strong evidence"): >= 3 distinct papers with gap-relevant evidence excerpts AND >= 2 distinct
 *     full-text papers providing page-grounded relevant excerpts. Multiple excerpts from the same paper do not inflate count.
 *   - 'moderate' ("Moderate evidence"): >= 2 distinct papers with gap-relevant evidence excerpts (at least 1 full-text
 *     paper or >= 2 distinct papers with verified abstract-only excerpts).
 *   - 'weak' ("Limited evidence"): 0 or 1 distinct papers with genuinely relevant evidence excerpts.
 */
export function gradeEvidenceStrength({ supportingPaperIds = [], supportingEvidence = [], analyses = [], isSpeculative = false }) {
  if (isSpeculative) {
    const distinctRefCount = Array.from(new Set(supportingPaperIds)).length;
    return {
      code: 'speculative',
      label: 'Speculative opportunity',
      rationale: `Speculative opportunity synthesized from future-work trajectories or cross-paper gaps across ${distinctRefCount} paper(s); not directly established as an empirical failure in the current corpus.`
    };
  }

  const referencedPapers = Array.from(new Set(supportingPaperIds.filter(Boolean)));
  const relevantExcerpts = (supportingEvidence || []).filter(ev => ev && isReportedValue(ev.excerpt));
  const relevantPaperIds = Array.from(new Set(relevantExcerpts.map(ev => ev.paper_id).filter(Boolean)));

  const fullTextRelevantPapers = relevantPaperIds.filter(id => {
    const p = analyses.find(a => a.paper_id === id);
    const hasPageGroundedExcerpt = relevantExcerpts.some(ev => ev.paper_id === id && typeof ev.page === 'number' && ev.page > 0);
    return p && p.document_status === 'full_text' && hasPageGroundedExcerpt;
  }).length;
  const abstractRelevantPapers = Math.max(0, relevantPaperIds.length - fullTextRelevantPapers);
  const fullTextEvidenceCount = relevantExcerpts.filter(e => typeof e.page === 'number' && e.page > 0).length;

  if (relevantPaperIds.length === 0) {
    return {
      code: 'weak',
      label: 'Limited evidence',
      rationale: `Limited evidence: 0 directly matched relevant evidence excerpts confirmed across ${referencedPapers.length} referenced paper(s). General paper references are preserved separately; human verification against source papers is required.`
    };
  }

  if (relevantPaperIds.length >= 3 && fullTextRelevantPapers >= 2 && fullTextEvidenceCount >= 2) {
    return {
      code: 'strong',
      label: 'Strong evidence',
      rationale: `Strong evidence: verified by ${relevantPaperIds.length} distinct papers with gap-relevant excerpts (${fullTextRelevantPapers} full-text PDF(s), ${abstractRelevantPapers} abstract-only) across ${fullTextEvidenceCount} page-grounded verbatim excerpt(s).`
    };
  }

  if (relevantPaperIds.length >= 2) {
    return {
      code: 'moderate',
      label: 'Moderate evidence',
      rationale: `Moderate evidence: verified by ${relevantPaperIds.length} distinct papers with gap-relevant excerpts (${fullTextRelevantPapers} full-text, ${abstractRelevantPapers} abstract-only). ${fullTextRelevantPapers < 2 ? 'At least 3 distinct papers including 2 full-text sources with relevant excerpts are required for Strong evidence.' : 'At least 3 distinct papers with relevant excerpts are required for Strong evidence.'}`
    };
  }

  return {
    code: 'weak',
    label: 'Limited evidence',
    rationale: `Limited evidence: only ${relevantPaperIds.length} distinct paper (${fullTextRelevantPapers} full-text, ${abstractRelevantPapers} abstract-only) contributes gap-relevant evidence (${relevantExcerpts.length} excerpt(s)); independent cross-study replication across additional papers is needed.`
  };
}

const LEADING_RQ_CONNECTIVE_REGEX =
  /^(?:(?:however|moreover|furthermore|additionally|in\s+addition|nevertheless|nonetheless|therefore|thus|hence|accordingly|consequently|subsequently|conversely|similarly|alternatively|unfortunately|meanwhile|notably|specifically|importantly|crucially|interestingly|indeed|still|yet|so|further|first|second|third|finally|overall|in\s+particular|in\s+contrast|by\s+contrast|on\s+the\s+other\s+hand|as\s+a\s+result|for\s+example|for\s+instance|to\s+this\s+end|despite\s+this|here)[,;:\s]+)+/i;

const LEADING_RQ_EXPLETIVE_REGEX =
  /^(?:it\s+(?:is|was)\s+(?:noted|observed|found|reported|evident|clear)\s+that\s+|note\s+that\s+|we\s+(?:note|observe|find|found)\s+that\s+|this\s+(?:indicates|suggests|shows|means)\s+that\s+)/i;

function isCleanGrammaticalThatClause(s) {
  if (!s || s.length < 18 || s.length > 145) return false;
  if (/^(?:for|in|on|at|by|with|without|because|since|while|although|though|due|owing|given|when|where|which|that|as|and|or|but|to|of|from)\b/i.test(s)) {
    return false;
  }
  if (/\b(?:sick person|old people|very bad|very good)\b/i.test(s)) return false;
  if (s.split(/\s+/).filter(Boolean).length < 4) return false;
  return true;
}

function buildCompleteResearchQuestion(rqIndex, researchTopic, primaryPaperId, rawStatement, focusConcepts, epistemicMeta = {}) {
  const {
    evidenceStrengthCode = 'moderate',
    supportingPaperCount = 1,
    hasDirectExcerpts = true,
    isAbstractOnly = false,
    domainProfile = inferResearchDomainProfile(researchTopic)
  } = epistemicMeta || {};

  // Prefer explicit constraint clause over leading positive framing ("This method has shown its efficiency, but it is limited to...")
  let statementForRq = String(rawStatement || '').trim();
  const butLimMatch = statementForRq.match(/^[^.]{10,120}\b(?:shown\s+(?:its|high)|achieved|demonstrated)\b[^.!?;]{0,80},\s*(?:but|yet|however)\s+(.+)$/i);
  if (butLimMatch && butLimMatch[1] && butLimMatch[1].length >= 22) {
    statementForRq = butLimMatch[1].trim();
  }
  // Strip trailing positive-target clause ("regarding the largest open-circuit voltage and hence the highest cell efficiencies.")
  statementForRq = statementForRq
    .replace(/,?\s*regarding\s+the\s+(?:largest|highest|best|maximum)\s+[^.]{10,140}[.!?]*$/i, '')
    .trim();

  let clean = statementForRq
    .replace(/\s*\[\d+(?:,\s*\d+)*\]\s*/g, ' ')
    .replace(LEADING_RQ_CONNECTIVE_REGEX, '')
    .replace(LEADING_RQ_EXPLETIVE_REGEX, '')
    .replace(LEADING_RQ_CONNECTIVE_REGEX, '')
    .replace(/\s+/g, ' ')
    .replace(/[.!?]+$/, '')
    .trim();

  // Strip "it is/remains" orphan pronoun if split after ", but" and preserve singular/plural verb agreement
  clean = clean.replace(/^it\s+(?:is|remains?)\s+/i, '');
  if (clean.startsWith('limited to ')) {
    clean = `current methods are ${clean}`.replace(/\band limits\b/gi, 'and restrict');
  }

  const safeFocus = (focusConcepts && !/^(?:domain constraints|examination|addition)$/i.test(focusConcepts.trim()))
    ? focusConcepts
    : `unresolved methodological constraints in ${researchTopic}`;

  const isLimitedEvidence = evidenceStrengthCode === 'weak' || supportingPaperCount <= 1 || !hasDirectExcerpts;

  // Ground the evaluation clause strictly in what the gap statement/evidence itself actually addresses;
  // never inject unrelated environmental-aging or clinical-cohort protocols into an extraction-layer or local gap.
  const gapBasis = `${rawStatement} ${focusConcepts}`.toLowerCase();
  let evalClause = 'under controlled comparative evaluation';
  if (domainProfile.id === 'photovoltaics_materials') {
    const hasEnvAgingBasis = /\b(?:environment\w*\s+(?:exposure|stability|degrad\w*|aging)|moisture|humidity|water\s+(?:ingress|vapor)|oxygen\s+ingress|accelerated\s+aging|outdoor|damp[- ]?heat|weather\w*|thermal\s+(?:stress|cycling|exposure)|uv\s+(?:aging|exposure))\b/i.test(gapBasis);
    evalClause = hasEnvAgingBasis
      ? domainProfile.independentEvalClause
      : 'under controlled comparative device evaluation';
  } else if (domainProfile.id === 'clinical_biomedical') {
    const hasClinicalCohortBasis = /\b(?:cohort\w*|multi[- ]?center|external|generaliz\w*|real[- ]?world|clinical|patient\w*|hospital|longitudinal|heterogene\w*)\b/i.test(gapBasis);
    evalClause = hasClinicalCohortBasis
      ? domainProfile.independentEvalClause
      : 'under controlled comparative evaluation';
  } else {
    evalClause = domainProfile.independentEvalClause;
  }

  if (isCleanGrammaticalThatClause(clean)) {
    const firstToken = clean.split(/\s+/)[0] || '';
    const preserveInitialCaps = /^[A-Z0-9-]{2,}$/.test(firstToken) || /^[A-Z][a-z]*[A-Z]/.test(firstToken);
    const loweredLead = preserveInitialCaps ? clean : (clean.charAt(0).toLowerCase() + clean.slice(1));

    if (!hasDirectExcerpts) {
      return `RQ${rqIndex}: Given preliminary constraint reporting in ${primaryPaperId} (unverified against page-grounded excerpts; human review recommended) that ${loweredLead}, what controlled experiments are needed to validate and address this issue in ${researchTopic}?`;
    }
    if (isLimitedEvidence) {
      return `RQ${rqIndex}: Based on preliminary ${isAbstractOnly ? 'abstract-only ' : ''}evidence in ${primaryPaperId} indicating that ${loweredLead}, how can ${researchTopic} approaches verify and mitigate this constraint ${evalClause}?`;
    }
    return `RQ${rqIndex}: How can ${researchTopic} approaches address the limitation reported in ${primaryPaperId} that ${loweredLead}, while maintaining empirical reliability?`;
  }

  if (!hasDirectExcerpts) {
    return `RQ${rqIndex}: Given preliminary constraint reporting in ${primaryPaperId} regarding ${safeFocus} (pending excerpt-level verification; human review recommended), what controlled studies are needed to evaluate and address this issue in ${researchTopic}?`;
  }
  if (isLimitedEvidence) {
    return `RQ${rqIndex}: Based on preliminary ${isAbstractOnly ? 'abstract-only ' : ''}evidence from ${primaryPaperId} regarding ${safeFocus}, how can ${researchTopic} approaches validate and mitigate this bottleneck ${evalClause}?`;
  }
  return `RQ${rqIndex}: How can ${researchTopic} approaches mitigate bottlenecks involving ${safeFocus} identified in ${primaryPaperId} while maintaining empirical reliability?`;
}

function selectCentralLimitation(validClusterLims = [], analyses = []) {
  if (validClusterLims.length <= 1) return validClusterLims[0] || null;
  const fullTextSet = new Set(analyses.filter(a => a.document_status === 'full_text').map(a => a.paper_id));
  const corpusTexts = validClusterLims.map(l => l.text);

  let bestItem = validClusterLims[0];
  let bestScore = -Infinity;

  for (const item of validClusterLims) {
    let score = fullTextSet.has(item.paper_id) ? 1.5 : 0;
    if (METHOD_CONCEPT_BONUS_REGEX.test(item.text)) score += 2.0;
    for (const other of validClusterLims) {
      if (other === item) continue;
      score += countSharedConcepts(item.text, other.text).sharedCount * 1.4;
    }
    const concepts = extractTechnicalConcepts(item.text, '', corpusTexts);
    if (concepts && concepts !== 'domain constraints') score += 0.5;
    if (score > bestScore) {
      bestScore = score;
      bestItem = item;
    }
  }
  return bestItem;
}

const CONTROL_OR_DBS_REGEX =
  /\b(?:model\s+predictive\s+control|\bmpc\b|deep\s+brain\s+stimulation|\bdbs\b|closed[- ]?loop\s+(?:dbs|control|stimulation)|open[- ]?loop\s+(?:dbs|stimulation)|recursive\s+feasibility|multi[- ]?step\s+predictor|control\s+(?:law|policy|horizon|loop|strategy|action|input|signal|system)|feedback\s+(?:control|controller|loop|signal)|reference\s+tracking|set[- ]?point|lyapunov|pid\s+controller|optimal\s+control|adaptive\s+control|neuromodulation\s+(?:control|optimization)|stimulation\s+(?:parameters?|amplitude|frequency|pulse|optimi[zs]ation))\b/i;

const EXPLICIT_DISEASE_PREDICTION_LINK_REGEX =
  /\b(?:disease\s+predict\w*|predict\w*\s+(?:parkinson|disease|onset|progression|diagnosis|severity|freezing[- ]of[- ]gait|motor\s+symptoms?|risk|stage)|(?:freezing[- ]of[- ]gait|onset|progression|symptom|disease|diagnosis|severity|parkinson(?:'s)?)\s+(?:onset\s+)?(?:predict\w*|detect\w*|classif\w*|diagnos\w*|screen\w*)|early\s+(?:detection|diagnosis|prediction|screening)|differential\s+diagnosis|diagnostic\s+(?:classif\w*|model|accuracy|decision|screening)|classif\w*\s+(?:parkinson|patients?|healthy|controls?|subjects?|pd|stages?)|detect\w*\s+(?:parkinson|pd|freezing[- ]of[- ]gait|tremor|bradykinesia)|prognos\w*|disease\s+detection|biomarker\s+classification)\b/i;

function isClinicalPredictionTopicString(topic) {
  return (
    /\b(?:parkinson|alzheimer|cancer|disease|disorder|clinical|diagnostic|diagnosis|patient|medical)\b/i.test(topic) &&
    /\b(?:predict\w*|classif\w*|detect\w*|deep learning|machine learning|neural|model|ai)\b/i.test(topic)
  );
}

const TOPIC_MATCH_STOPWORDS = new Set([
  'of', 'in', 'on', 'to', 'at', 'by', 'is', 'it', 'as', 'or', 'an', 'be', 'do', 'we',
  'are', 'can', 'has', 'had', 'was', 'may', 'via', 'per', 'new', 'one', 'two', 'use',
  'not', 'how', 'its', 'all', 'any', 'non', 'pre', 'pro', 'sub', 'the', 'and', 'for',
  'about', 'above', 'across', 'after', 'against', 'also', 'among', 'analysis', 'approach', 'approaches',
  'based', 'between', 'both', 'could', 'current', 'during', 'each', 'either', 'evaluation', 'from',
  'further', 'have', 'having', 'however', 'into', 'investigation', 'mechanism', 'mechanisms', 'method',
  'methods', 'model', 'models', 'more', 'most', 'other', 'over', 'paper', 'papers', 'potential',
  'research', 'results', 'review', 'several', 'should', 'since', 'some', 'studies', 'study', 'such',
  'survey', 'system', 'systems', 'than', 'that', 'their', 'them', 'these', 'they', 'this', 'those',
  'through', 'toward', 'towards', 'under', 'used', 'using', 'various', 'very', 'were', 'what',
  'when', 'where', 'which', 'while', 'with', 'within', 'without', 'work', 'would'
]);

function getTopicMatchTokens(text) {
  return Array.from(new Set(
    String(text || '')
      .toLowerCase()
      .replace(/[^a-z0-9\s-]/g, ' ')
      .split(/\s+/)
      .map(w => w.replace(/^-+|-+$/g, ''))
      .filter(w => w.length >= 2 && !/^\d+$/.test(w) && !TOPIC_MATCH_STOPWORDS.has(w))
  ));
}

function isPaperTopicRelevant(paper, researchTopic) {
  const topicStr = String(researchTopic || '').trim();
  const topicToks = getTopicMatchTokens(topicStr);
  const shortAcronyms = topicStr.match(/\b[A-Z0-9]{2,4}\b/g) || [];
  if (topicToks.length === 0 && shortAcronyms.length === 0) return true;

  const paperText = [
    paper.title || '',
    paper.objective || '',
    paper.methodology || '',
    ...(cleanArrayValues(paper.algorithms) || []),
    paper.dataset?.name && isReportedValue(paper.dataset.name) ? paper.dataset.name : ''
  ].join(' ');

  if (isClinicalPredictionTopicString(topicStr)) {
    const isControlPaper = CONTROL_OR_DBS_REGEX.test(`${paper.title || ''} ${paper.objective || ''} ${paper.methodology || ''}`);
    if (isControlPaper && !EXPLICIT_DISEASE_PREDICTION_LINK_REGEX.test(`${paper.title || ''} ${paper.objective || ''}`)) {
      return false;
    }
  }

  const isPvTopic =
    /\b(?:perovskite|solar|photovoltaic)\b/i.test(topicStr) &&
    /\b(?:encapsul\w*|stability|degrad\w*|barrier|moisture|aging|protection)\b/i.test(topicStr);
  if (isPvTopic && /\b(?:perovskite|photovoltaic|solar|encapsul\w*|moisture\s+barrier|damp[- ]?heat|cell\s+stability)\b/i.test(paperText)) {
    return true;
  }

  const paperToks = getTopicMatchTokens(paperText);
  const paperSet = new Set(paperToks);
  const paperStems = new Set(paperToks.map(stemToken));
  const sharedTopicMatch = topicToks.some(t => {
    const s = stemToken(t);
    return paperSet.has(t) || (s.length >= 4 && paperStems.has(s));
  });
  if (sharedTopicMatch) return true;

  if (shortAcronyms.length > 0) {
    const upperText = paperText.toUpperCase();
    if (shortAcronyms.some(acr => new RegExp(`\\b${acr}\\b`).test(upperText))) {
      return true;
    }
  }
  return false;
}

/**
 * Formulates evidence-grounded candidate research gaps and clearly labeled speculative opportunities.
 * Never fabricates generic domain gaps, accepts malformed fragments, or derives gaps from "Not reported" fields.
 */
/**
 * Conservative, domain-aware scope relevance classifier separating:
 *   - 'directly_relevant': Core problem directly matches the user's research topic (including synonyms).
 *   - 'potentially_relevant': Related technical mechanism only retained when evidence/paper context establishes a direct link.
 *   - 'adjacent': Tangential topic (e.g., general PV efficiency/low-T fabrication without encapsulation link, or PD treatment/symptoms without prediction).
 */
export function classifyResearchScopeRelevance(statementText, researchTopic = '', paperContext = {}) {
  const s = String(statementText || '').trim();
  const topic = String(researchTopic || '').trim();
  const title = String(paperContext?.title || '').trim();
  const objective = String(paperContext?.objective || '').trim();
  const methodology = String(paperContext?.methodology || '').trim();
  const evidenceText = Array.isArray(paperContext?.evidence)
    ? paperContext.evidence.map(e => e?.excerpt || '').join(' ')
    : '';
  const paperText = `${title} ${objective} ${methodology}`.trim();

  if (!s || !topic) {
    return { scope: 'directly_relevant', reason: 'Insufficient scope context; retained for inspection.', matchedAnchors: [] };
  }

  const isPvEncapTopic =
    /\b(?:perovskite|solar|photovoltaic)\b/i.test(topic) &&
    /\b(?:encapsul\w*|stability|degrad\w*|barrier|moisture|aging|protection)\b/i.test(topic);

  if (isPvEncapTopic) {
    const mentionsNonPerovskiteThinFilm = /\b(?:a-si|amorphous silicon|cdte|cadmium telluride|cigs|copper indium gallium selenide)\b/i.test(`${s} ${paperText}`);
    const mentionsPerovskite = /\b(?:perovskite|pscs?|mapbi3|fapbi3|cspbi3|halide)\b/i.test(`${s} ${title} ${objective}`);
    if (mentionsNonPerovskiteThinFilm && !mentionsPerovskite) {
      return {
        scope: 'adjacent',
        reason: 'General non-perovskite thin-film photovoltaic review (a-Si/CdTe/CIGS) without direct perovskite encapsulation-stability evidence.',
        matchedAnchors: []
      };
    }

    const directPvRegex =
      /\b(?:encapsul\w*|barrier(?:\s+(?:film|layer|coating|property|performance))?|seal(?:ing|ant|ed)?|moisture|humidity|oxygen|water\s+(?:ingress|vapor|penetration)|ingress|passivat\w*|environmental\s+(?:stability|conditions?|exposure|degradation|stress)|susceptib\w*\s+to\s+degrad\w*|outdoor\s+(?:exposure|sunlight|testing)|damp[- ]?heat|absorber\s+(?:material|layer)|perovskite\s+(?:decomposition|degradation)|decomposition\s+products|corrosion|long[- ]?term\s+stability|operational\s+stability|device\s+protection|accelerated\s+(?:testing|aging)|shelf[- ]?life)\b/i;
    const directMatches = s.match(new RegExp(directPvRegex.source, 'gi')) || [];
    if (directMatches.length > 0) {
      return {
        scope: 'directly_relevant',
        reason: 'Statement directly addresses perovskite stability, degradation, corrosion, passivation, or environmental/encapsulation protection.',
        matchedAnchors: Array.from(new Set(directMatches.map(m => m.toLowerCase())))
      };
    }

    const potentialPvRegex =
      /\b(?:extraction\s+(?:and\s+contact\s+)?layers?|transport\s+layers?|contact\s+layers?|thermal\s+(?:stress|cycling|stability)|interfacial\s+delamination|delamination|micro-?cracking|pinholes?|voids?)\b/i;
    const hasPotentialCue = potentialPvRegex.test(s);
    if (hasPotentialCue) {
      // Potentially relevant ONLY if a direct relationship to encapsulation/stability/degradation/corrosion is supported by the statement or paper's stability evidence
      const isPureEfficiencyChoice =
        /\b(?:largest\s+open-circuit\s+voltage|highest\s+cell\s+efficiencies|open-circuit\s+voltage|cell\s+efficiencies|voc)\b/i.test(s) &&
        !/\b(?:encapsul\w*|stability|stable|degrad\w*|corros\w*|moisture|oxygen|barrier|aging|delaminat\w*)\b/i.test(s);
      if (isPureEfficiencyChoice) {
        return {
          scope: 'adjacent',
          reason: 'Extraction-layer selection concerns open-circuit voltage and cell efficiency without a stated link to encapsulation stability, corrosion, or degradation.',
          matchedAnchors: []
        };
      }
      const hasPaperStabilityEvidence =
        /\b(?:encapsul\w*|moisture|humidity|oxygen|corros\w*|degrad\w*|barrier|aging|shelf[- ]?life|(?:long[- ]?term|operational|interface|environmental)\s+stability)\b/i.test(`${s} ${evidenceText}`);
      if (hasPaperStabilityEvidence) {
        return {
          scope: 'potentially_relevant',
          reason: 'Addresses extraction-layer/thermal-stress reliability with explicit paper-level evidence linking to degradation or encapsulation stability.',
          matchedAnchors: ['thermal/extraction-layer stability link']
        };
      }
      return {
        scope: 'adjacent',
        reason: 'Thermal/fabrication/layer constraint lacks supporting evidence connecting it to encapsulation stability.',
        matchedAnchors: []
      };
    }

    // Reject unrelated low-temperature processing, general photovoltaic efficiency, or general device fabrication
    return {
      scope: 'adjacent',
      reason: 'Addresses general photovoltaic efficiency, low-temperature processing, or device fabrication without a demonstrated connection to encapsulation stability.',
      matchedAnchors: []
    };
  }

  const isClinicalPredictionTopic = isClinicalPredictionTopicString(topic);

  if (isClinicalPredictionTopic) {
    const stmtHasControlOrDbs = CONTROL_OR_DBS_REGEX.test(s);
    const paperHasControlOrDbs = CONTROL_OR_DBS_REGEX.test(`${title} ${objective} ${methodology}`);
    const stmtHasExplicitDiseasePred = EXPLICIT_DISEASE_PREDICTION_LINK_REGEX.test(s);
    const paperHasExplicitDiseasePred = EXPLICIT_DISEASE_PREDICTION_LINK_REGEX.test(`${title} ${objective}`);

    // Reject control-theory / DBS optimization statements or papers unless they explicitly connect to diagnostic/clinical prediction
    if (stmtHasControlOrDbs && !stmtHasExplicitDiseasePred) {
      return {
        scope: 'adjacent',
        reason: 'Addresses control-theory or deep brain stimulation (DBS) optimization rather than diagnostic or clinical disease prediction.',
        matchedAnchors: []
      };
    }
    if (paperHasControlOrDbs && !paperHasExplicitDiseasePred && !stmtHasExplicitDiseasePred) {
      return {
        scope: 'adjacent',
        reason: 'Control-system or DBS optimization study without an explicit connection to diagnostic or clinical disease prediction.',
        matchedAnchors: []
      };
    }

    const directClinicalMlRegex =
      /\b(?:predict\w*|classif\w*|detect\w*|diagnos\w*|prognos\w*|screen\w*|deep\s+learning|machine\s+learning|neural\s+network|cnn|rnn|lstm|transformer|classifier|model(?:s|ing)?|algorithm\w*|overfit\w*|generaliz\w*|cross[- ]?validation|accuracy|f1[- ]?score|auc|roc|sensitivity|specificity|voice|speech|sound\s+samples?|phonation|acoustic|gait|mri|eeg|datscan|wearable|sensor\s+(?:fusion|data|modalit\w*)|freezing\s+of\s+gait|feature\s+selection|smote)\b/i;
    const directMatches = s.match(new RegExp(directClinicalMlRegex.source, 'gi')) || [];
    if (directMatches.length > 0) {
      return {
        scope: 'directly_relevant',
        reason: 'Directly addresses disease prediction/classification modeling, diagnostic features, or ML validation.',
        matchedAnchors: Array.from(new Set(directMatches.map(m => m.toLowerCase())))
      };
    }

    const potentialClinicalRegex =
      /\b(?:multimodal|sensor\s+modalities|longitudinal|external\s+validation|multi[- ]?center|cohort\w*|data\s*set|dataset|recordings?|samples?|real-time\s+deployment|imbalance|annotat\w*|labeled\s+data|small\s+sample|interpret\w*|explainab\w*)\b/i;
    if (potentialClinicalRegex.test(s)) {
      const hasPredictionLink = /\b(?:predict\w*|classif\w*|detect\w*|diagnos\w*|model\w*|deep\s+learning|machine\s+learning|neural|freezing\s+of\s+gait)\b/i.test(`${s} ${paperText} ${evidenceText}`);
      if (hasPredictionLink) {
        return {
          scope: 'potentially_relevant',
          reason: 'Evaluates sensing modalities, cohorts, or deployment factors explicitly linked to predictive modeling performance.',
          matchedAnchors: ['cohort/modality prediction link']
        };
      }
      return {
        scope: 'adjacent',
        reason: 'Mentions clinical/cohort/deployment factor without an established link to predictive modeling or diagnostic classification.',
        matchedAnchors: []
      };
    }

    return {
      scope: 'adjacent',
      reason: 'Addresses general disease symptoms, treatment, or pathology without a demonstrated connection to prediction or machine learning.',
      matchedAnchors: []
    };
  }

  // Domain-agnostic fallback for all other topics: tokenize without domain-noun stripping
  // so terms like "attention", "network", "mechanism", or "learning" are preserved for topic alignment.
  const SCOPE_STOPWORDS = new Set([
    'of', 'in', 'on', 'to', 'at', 'by', 'is', 'it', 'as', 'or', 'an', 'be', 'do', 'we',
    'are', 'can', 'has', 'had', 'may', 'via', 'per', 'new', 'use', 'not', 'how', 'its',
    'the', 'and', 'for', 'with', 'from', 'into', 'across', 'between', 'under', 'over', 'using', 'based',
    'study', 'studies', 'paper', 'papers', 'research', 'analysis', 'evaluation', 'approach', 'approaches',
    'method', 'methods', 'mechanism', 'mechanisms', 'toward', 'towards', 'within', 'without', 'about'
  ]);
  const getScopeTokens = (txt) => Array.from(new Set(
    String(txt || '')
      .toLowerCase()
      .replace(/[^a-z0-9\s-]/g, ' ')
      .split(/\s+/)
      .map(w => w.replace(/^-+|-+$/g, ''))
      .filter(w => w.length >= 2 && !/^\d+$/.test(w) && !SCOPE_STOPWORDS.has(w))
  ));
  const topicToks = getScopeTokens(topic);
  const shortAcronyms = topic.match(/\b[A-Z0-9]{2,4}\b/g) || [];
  if (topicToks.length >= 1 || shortAcronyms.length >= 1) {
    const combinedContext = `${s} ${title} ${objective} ${methodology}`;
    const contextTokens = getScopeTokens(combinedContext);
    const contextSet = new Set(contextTokens);
    const contextStems = new Set(contextTokens.map(stemToken));
    const hasTopicHit = topicToks.some(t => {
      const st = stemToken(t);
      return contextSet.has(t) || (st.length >= 4 && contextStems.has(st));
    });
    const hasAcronymHit = shortAcronyms.some(acr => new RegExp(`\\b${acr}\\b`).test(combinedContext.toUpperCase()));
    if (!hasTopicHit && !hasAcronymHit) {
      return {
        scope: 'adjacent',
        reason: `Lacks conceptual alignment with "${topic}" in both statement and paper framing.`,
        matchedAnchors: []
      };
    }
  }
  return {
    scope: 'directly_relevant',
    reason: 'Aligned with the specified research topic.',
    matchedAnchors: []
  };
}

function hasExplicitCostLimitation(text) {
  const s = String(text || '');
  if (!s) return false;
  // Strip generic positive/promotional cost-effectiveness claims so they never trigger "Cost" in gap titles
  const stripped = s
    .replace(/\b(?:cost[- ]?effective(?:ness)?|low[- ]?cost|reduced\s+cost|economical(?:ly)?\s+(?:favorable|attractive|viable)|affordable)\b/gi, ' ');
  return (
    /\b(?:high|prohibitive|elevated|significant|excessive|increasing|rising|material|fabrication|processing|manufacturing|deposition|encapsulation|production|capital|operational|equipment)\s+costs?\b/i.test(stripped) ||
    /\b(?:costly|expensive|unaffordable|economically\s+(?:unviable|infeasible)|cost\s+(?:barrier|constraint|limitation|bottleneck|prohibitive|challenge|overhead|burden|issue)s?)\b/i.test(stripped)
  );
}

function resolveEffectiveClusterMetadata(cluster, domainProfile, combinedText = '') {
  let effectiveClusterName = cluster.name;
  let effectiveClusterTheme = cluster.theme;
  if (
    cluster.id === 'cluster-scalability-efficiency' &&
    !/\b(?:computational|communication|bandwidth|latency|memory|overhead|vram|runtime|throughput)\b/i.test(combinedText)
  ) {
    const hasCostLim = hasExplicitCostLimitation(combinedText);
    const hasScalability = /\b(?:scalab\w*|large[- ]?area|large[- ]?scale|upscal\w*|mass\s+production|industrial\s+scale)\b/i.test(combinedText);
    const hasReproducibility = /\b(?:reproduc\w*|repeatab\w*|batch[- ]?to[- ]?batch|consistency)\b/i.test(combinedText);

    if (hasCostLim && hasScalability && hasReproducibility) {
      effectiveClusterName = 'Scalability, Reproducibility & Cost Constraints';
    } else if (hasCostLim && hasScalability) {
      effectiveClusterName = 'Scalability & Cost Constraints';
    } else if (hasCostLim && hasReproducibility) {
      effectiveClusterName = 'Reproducibility & Cost Constraints';
    } else if (hasCostLim && !hasScalability && !hasReproducibility) {
      effectiveClusterName = 'Cost & Economic Viability Constraints';
    } else if (hasScalability && hasReproducibility) {
      effectiveClusterName = 'Scalability & Reproducibility Constraints';
    } else if (hasReproducibility) {
      effectiveClusterName = 'Reproducibility Constraints';
    } else {
      effectiveClusterName = 'Scalability & Reproducibility Constraints';
    }
    effectiveClusterTheme = hasCostLim && !hasScalability && !hasReproducibility
      ? 'Cost & Economic Viability'
      : 'Scalability & Reproducibility';
  } else if (
    cluster.id === 'cluster-generalization-robustness' &&
    domainProfile?.id === 'photovoltaics_materials' &&
    !/\b(?:generaliz\w*|non[- ]iid|heterogen\w*|distribution\s+shift|out[- ]of[- ]domain|external\s+validity)\b/i.test(combinedText)
  ) {
    effectiveClusterName = 'Environmental Stability & Degradation Constraints';
    effectiveClusterTheme = 'Environmental Stability & Degradation';
  }
  return { effectiveClusterName, effectiveClusterTheme };
}

/**
 * Formulates evidence-grounded candidate research gaps and clearly labeled speculative opportunities.
 * Never fabricates generic domain gaps, accepts malformed fragments, or derives gaps from "Not reported" fields.
 */
export function formulateCandidateGaps(clusters = [], normalizedInput = null, analyses = [], researchTopic = 'Research Corpus', tensions = []) {
  const normalized = normalizedInput || normalizeObservations(analyses);
  if (!analyses || analyses.length === 0) return [];

  // Identify on-topic papers so off-topic papers (even in single-term queries or majority-off-topic batches) cannot hijack gap clusters
  const topicAlignedIds = new Set(
    analyses.filter(a => isPaperTopicRelevant(a, researchTopic)).map(a => a.paper_id)
  );
  const hasTopicTokens = getRelevanceTokens(researchTopic).length >= 1 || /\b[A-Z0-9]{2,4}\b/.test(researchTopic || '');
  const enforceTopicFilter = hasTopicTokens && topicAlignedIds.size < analyses.length;

  const gaps = [];
  const rejectedOutOfScopeCandidates = [];
  const seenRejectedKeys = new Set();
  const recordRejected = (item, scopeResult) => {
    const key = `${item.paper_id}::${String(item.text || '').slice(0, 80)}`;
    if (seenRejectedKeys.has(key)) return;
    seenRejectedKeys.add(key);
    rejectedOutOfScopeCandidates.push({
      paper_id: item.paper_id,
      statement: item.text,
      scope_classification: scopeResult.scope,
      reason: scopeResult.reason
    });
  };

  let gapCounter = 1;
  const allLimTexts = (normalized.limitations || []).map(l => l.text);

  // Audit limitations from papers excluded by topic/control filtering so scope audit remains transparent
  if (enforceTopicFilter) {
    (normalized.limitations || []).forEach(l => {
      if (!isSubstantiveGapStatement(l.text) || topicAlignedIds.has(l.paper_id)) return;
      const paperObj = analyses.find(a => a.paper_id === l.paper_id) || {};
      const scopeRes = classifyResearchScopeRelevance(l.text, researchTopic, paperObj);
      recordRejected(l, scopeRes.scope === 'adjacent' ? scopeRes : {
        scope: 'adjacent',
        reason: `Paper framing lacks direct alignment with "${researchTopic}".`
      });
    });
  }

  // 1. Evidence-Supported Gaps from clusters that have real, substantive, in-scope reported limitations
  const limitationClusters = (clusters || []).filter(c =>
    Array.isArray(c.matchedLimitations) &&
    c.matchedLimitations.some(l => isSubstantiveGapStatement(l.text) && (!enforceTopicFilter || topicAlignedIds.has(l.paper_id)))
  );

  limitationClusters.slice(0, 4).forEach(cluster => {
    const allSubstantiveLims = cluster.matchedLimitations.filter(l => isSubstantiveGapStatement(l.text));
    const validClusterLims = [];
    for (const l of allSubstantiveLims) {
      const paperObj = analyses.find(a => a.paper_id === l.paper_id) || {};
      const scopeRes = classifyResearchScopeRelevance(l.text, researchTopic, paperObj);
      if (enforceTopicFilter && !topicAlignedIds.has(l.paper_id)) {
        recordRejected(l, scopeRes.scope === 'adjacent' ? scopeRes : {
          scope: 'adjacent',
          reason: `Paper framing lacks direct alignment with "${researchTopic}".`
        });
        continue;
      }
      if (scopeRes.scope === 'adjacent') {
        recordRejected(l, scopeRes);
      } else {
        validClusterLims.push(l);
      }
    }
    if (validClusterLims.length === 0) return;

    const anchorObj = selectCentralLimitation(validClusterLims, analyses);
    const anchorLim = anchorObj.text;

    // Group coherent limitations within the cluster so disparate subtopics do not contaminate one gap
    const coherentLims = validClusterLims.filter(l => {
      if (l === anchorObj || l.text === anchorLim) return true;
      const overlap = countSharedConcepts(anchorLim, l.text);
      const strongMatched = overlap.matchedTokens.filter(t => !WEAK_SUBJECT_NOUNS.has(t.toLowerCase()));
      if (strongMatched.length >= 1) return true;
      // Fallback TF-IDF cosine check between anchor and candidate
      const anchorVec = Object.fromEntries(tokenizeText(anchorLim, { includeBigrams: true }).map(t => [t, 1]));
      const candVec = Object.fromEntries(tokenizeText(l.text, { includeBigrams: true }).map(t => [t, 1]));
      return sparseCosineSimilarity(anchorVec, candVec) >= 0.16;
    });
    const activeLims = coherentLims.length > 0 ? coherentLims : [anchorObj];

    const supportingPaperIds = Array.from(new Set(activeLims.map(l => l.paper_id)));
    const relevantLimitations = activeLims.map(l => `${l.paper_id}: ${l.text}`);
    const supportingPapers = supportingPaperIds
      .map(id => analyses.find(a => a.paper_id === id))
      .filter(Boolean)
      .map(a => ({
        paper_id: a.paper_id,
        title: a.title,
        authors: a.authors || [],
        year: a.year || null
      }));

    const gapQueryText = activeLims.map(l => l.text).join(' ');
    const supportingEvidence = collectSupportingEvidenceForPapers(
      supportingPaperIds,
      analyses,
      ['limitation', 'problem', 'future'],
      {
        queryText: gapQueryText,
        isSpeculative: false,
        allowResults: false,
        requireRelevanceMatch: true,
        maxCount: 4
      }
    );

    const relatedFuture = (cluster.matchedFutureWork || [])
      .filter(f =>
        isSubstantiveGapStatement(f.text) &&
        (!enforceTopicFilter || topicAlignedIds.has(f.paper_id)) &&
        classifyResearchScopeRelevance(f.text, researchTopic, analyses.find(a => a.paper_id === f.paper_id) || {}).scope !== 'adjacent' &&
        (supportingPaperIds.includes(f.paper_id) || countSharedConcepts(gapQueryText, f.text).sharedCount >= 1)
      )
      .map(f => f.text);

    const algsInvolved = Array.from(new Set(
      supportingPaperIds.flatMap(id => normalized.paperAlgorithmMap[id] || [])
    ));
    const datasetsInvolved = Array.from(new Set(
      supportingPaperIds.flatMap(id => normalized.paperDatasetMap[id] || [])
    ));

    const strength = gradeEvidenceStrength({
      supportingPaperIds,
      supportingEvidence,
      analyses,
      isSpeculative: false
    });

    const gapIdx = gapCounter++;
    const gapId = `gap-${String(gapIdx).padStart(3, '0')}`;
    const anchorLimForConcepts = anchorLim
      .replace(/,?\s*regarding\s+the\s+(?:largest|highest|best|maximum)\s+[^.]{10,140}[.!?]*$/i, '')
      .trim();
    const focusKeyword = extractTechnicalConcepts(anchorLimForConcepts, 'reported methodological constraints', allLimTexts, 'problem');
    const domainProfile = inferResearchDomainProfile(researchTopic, `${anchorLim} ${supportingEvidence.map(e => e.excerpt).join(' ')}`);
    const hasDirectExcerpts = supportingEvidence.length > 0;
    const isDemotedUnverified = !hasDirectExcerpts;
    const verificationWarning = isDemotedUnverified
      ? 'No directly matched supporting excerpt was confirmed in the analyzed evidence ledger; demoted from Evidence-Supported Gap to Unverified Candidate requiring human review.'
      : null;

    const { effectiveClusterName, effectiveClusterTheme } = resolveEffectiveClusterMetadata(
      cluster,
      domainProfile,
      `${gapQueryText} ${supportingEvidence.map(e => e.excerpt).join(' ')}`
    );

    const whyGapExistsText = `Analyzed studies (${supportingPaperIds.join(', ')})${algsInvolved.length ? ` applying ${algsInvolved.slice(0, 3).join(', ')}` : ''} document unresolved constraints involving ${focusKeyword}; within the inspected corpus, cross-study resolution across${datasetsInvolved.length ? ` ${datasetsInvolved.slice(0, 3).join(', ')}` : ` ${domainProfile.sharedEvalTarget}`} has not been reported.`;
    const isCorpusSpecific = cluster.id.startsWith('cluster-corpus-specific');
    const gapTitle = isCorpusSpecific
      ? formatAcademicGapTitle(
          {
            title: `Unresolved ${effectiveClusterName} in ${researchTopic}`,
            cluster_ref: 'cluster-corpus-specific',
            relevant_limitations: relevantLimitations,
            description: anchorLim,
            why_gap_exists: whyGapExistsText,
            supporting_evidence: supportingEvidence,
            evidence_strength: strength.code
          },
          researchTopic
        )
      : `Unresolved ${effectiveClusterName} in ${researchTopic}`;

    const isAbstractOnlySupport = supportingPapers.length > 0 && supportingPapers.every(sp => {
      const fullPaper = analyses.find(a => a.paper_id === sp.paper_id);
      return !fullPaper || fullPaper.document_status !== 'full_text';
    });

    const primaryRqPaperId = anchorObj.paper_id || supportingEvidence[0]?.paper_id || supportingPaperIds[0];

    gaps.push({
      gap_id: gapId,
      title: gapTitle,
      gap_type: effectiveClusterTheme,
      is_speculative: false,
      gap_category: hasDirectExcerpts ? 'Evidence-Supported Gap' : 'Unverified Candidate (Requires Review)',
      requires_human_review: true,
      domain: researchTopic,
      description: `Across ${supportingPaperIds.length} of ${analyses.length} analyzed paper(s), authors explicitly report constraints in ${effectiveClusterTheme.toLowerCase()}—specifically: "${anchorLim}".`,
      summary: `Across ${supportingPaperIds.length} of ${analyses.length} analyzed paper(s), authors explicitly report constraints in ${effectiveClusterTheme.toLowerCase()}—specifically: "${anchorLim}".`,
      cluster_ref: isCorpusSpecific ? 'cluster-corpus-specific' : cluster.id,
      recurring_frequency: `${supportingPaperIds.length} of ${analyses.length} paper(s) report related limitations`,
      supporting_papers: supportingPapers,
      affected_paper_ids: supportingPaperIds,
      supporting_evidence: supportingEvidence,
      contradictory_evidence: [],
      relevant_limitations: relevantLimitations,
      verification_warning: verificationWarning,
      why_gap_exists: whyGapExistsText,
      research_significance: `Addressing this limitation directly resolves an explicitly documented barrier affecting ${supportingPaperIds.length} ${supportingPaperIds.length === 1 ? 'study' : 'studies'} in ${researchTopic}, improving empirical reliability and practical applicability.`,
      methodological_weakness: relevantLimitations.join(' | '),
      evidence_strength: strength.code,
      evidence_strength_label: strength.label,
      evidence_strength_rationale: strength.rationale,
      potential_methodology: relatedFuture.length > 0
        ? `Design a controlled comparative study targeting ${focusKeyword} by building on author recommendations ("${relatedFuture[0]}") and benchmarking against baselines in ${supportingPaperIds.join(', ')}${algsInvolved.length ? ` (${algsInvolved.slice(0, 2).join(', ')})` : ''}.`
        : `Conduct controlled ablation and comparative experiments targeting ${focusKeyword} across ${domainProfile.sharedEvalTarget}${datasetsInvolved.length ? ` (${datasetsInvolved.slice(0, 2).join(', ')})` : ''} against existing baselines in ${supportingPaperIds.join(', ')}.`,
      future_research_direction: relatedFuture.length > 0
        ? relatedFuture[0]
        : `Investigate targeted mechanisms to mitigate constraints around ${focusKeyword}.`,
      future_directions: relatedFuture.length > 0
        ? relatedFuture.slice(0, 3)
        : [`Investigate targeted mechanisms to mitigate constraints around ${focusKeyword}.`],
      proposed_research_questions: [
        buildCompleteResearchQuestion(
          gapIdx,
          researchTopic,
          primaryRqPaperId,
          anchorLim,
          focusKeyword,
          {
            evidenceStrengthCode: strength.code,
            supportingPaperCount: supportingPaperIds.length,
            hasDirectExcerpts,
            isAbstractOnly: isAbstractOnlySupport,
            domainProfile
          }
        )
      ],
      proposed_objectives: [
        `RO${gapIdx}: Formulate and empirically evaluate a mitigation strategy addressing ${focusKeyword} across ${domainProfile.objectiveTarget}.`
      ]
    });
  });

  // 2. Evidence-Supported Gap from Empirical Tensions or Benchmark/Protocol Standardization Differences
  const evalTension =
    (tensions || []).find(t => t.id === 'tension-contextual-disagreement') ||
    (tensions || []).find(t =>
      t.id === 'tension-different-datasets' ||
      t.id === 'tension-different-protocols' ||
      t.id === 'tension-evaluation-incomparability'
    );
  if (evalTension && analyses.length >= 2 && gaps.length < 4) {
    const rawPIds = evalTension.paperIds || analyses.slice(0, 2).map(a => a.paper_id);
    const pIds = enforceTopicFilter ? rawPIds.filter(id => topicAlignedIds.has(id)) : rawPIds;
    if (pIds.length >= 2) {
      const supportingPapers = pIds
        .map(id => analyses.find(a => a.paper_id === id))
        .filter(Boolean)
        .map(a => ({ paper_id: a.paper_id, title: a.title, authors: a.authors || [], year: a.year || null }));
      const isGenuineEmpiricalTension = evalTension.id === 'tension-contextual-disagreement';
      const tensionQuery = `${evalTension.topic || ''} ${evalTension.observationA || ''} ${evalTension.observationB || ''} ${normalized.metrics.slice(0, 4).join(' ')}`;
      const supportingEvidence = collectSupportingEvidenceForPapers(
        pIds,
        analyses,
        ['result', 'limitation', 'method'],
        {
          queryText: tensionQuery,
          isSpeculative: false,
          allowResults: true,
          requireRelevanceMatch: true,
          maxCount: 6
        }
      );

      // Keep pure dataset/protocol comparability notes in Section 9 unless directly substantiated by corpus evidence
      if (!isGenuineEmpiricalTension && supportingEvidence.length === 0) {
        // Do not promote unsubstantiated comparability differences to Section 7 gaps
      } else {
        const strength = gradeEvidenceStrength({
          supportingPaperIds: pIds,
          supportingEvidence,
          analyses,
          isSpeculative: false
        });
        const hasTensionExcerpts = supportingEvidence.length > 0;
        const isTensionDemoted = !hasTensionExcerpts;
        const gapIdx = gapCounter++;
        const gapId = `gap-${String(gapIdx).padStart(3, '0')}`;
        const gapTitle = isGenuineEmpiricalTension
          ? (evalTension.conflictType === 'Genuine Empirical Contradiction'
              ? `Conflicting Empirical Outcomes Under Comparable Benchmarks in ${researchTopic}`
              : `Context-Dependent Outcome Divergence Across Comparable Studies in ${researchTopic}`)
          : `Cross-Study Evaluation & Protocol Standardization Gap in ${researchTopic}`;
        const gapDesc = isGenuineEmpiricalTension
          ? `${evalTension.observationA} Under ${evalTension.comparabilityBasis || 'comparable benchmark context'}, ${evalTension.observationB}`
          : `Methodological comparability difference (not an empirical contradiction): ${evalTension.observationA} ${evalTension.observationB}`;
        const evalDomainProfile = inferResearchDomainProfile(researchTopic, tensionQuery);
        const rqText = isGenuineEmpiricalTension
          ? `RQ${gapIdx}: Under matched ${researchTopic} protocols, what mechanisms account for the conflicting outcomes reported between ${pIds.join(' and ')} (${evalTension.comparabilityBasis || 'comparable evaluations'})?`
          : `RQ${gapIdx}: Under a standardized benchmark and harmonized metric suite, how do the methods evaluated in ${pIds.join(' and ')} compare quantitatively across ${evalDomainProfile.sharedEvalTarget}?`;

        gaps.push({
          gap_id: gapId,
          title: gapTitle,
          gap_type: 'Comparative / Evaluation',
          is_speculative: false,
          gap_category: hasTensionExcerpts ? 'Evidence-Supported Gap' : 'Unverified Candidate (Requires Review)',
          requires_human_review: true,
          domain: researchTopic,
          description: gapDesc,
          summary: gapDesc,
          cluster_ref: 'cross-paper-tension',
          recurring_frequency: isGenuineEmpiricalTension
            ? `${pIds.length} of ${analyses.length} paper(s) report conflicting outcomes on comparable benchmarks`
            : `${pIds.length} of ${analyses.length} paper(s) use non-identical datasets, metrics, or validation protocols`,
          supporting_papers: supportingPapers,
          affected_paper_ids: pIds,
          supporting_evidence: supportingEvidence,
          contradictory_evidence: [],
          relevant_limitations: [evalTension.implication],
          verification_warning: isTensionDemoted
            ? 'No directly matched supporting excerpt was confirmed in the analyzed evidence ledger; demoted from Evidence-Supported Gap to Unverified Candidate requiring human review.'
            : null,
          why_gap_exists: evalTension.implication,
          research_significance: `Unified evaluation protocols are essential so future researchers on ${researchTopic} can establish reliable, reproducible state-of-the-art comparisons.`,
          methodological_weakness: `${evalTension.observationA} ${evalTension.observationB}`,
          evidence_strength: strength.code,
          evidence_strength_label: strength.label,
          evidence_strength_rationale: strength.rationale,
          potential_methodology: `Establish a unified multi-dataset evaluation suite applying consistent metrics (${normalized.metrics.slice(0, 3).join(', ') || 'standardized task metrics'}) across the competing methods reported in ${pIds.join(', ')}.`,
          future_research_direction: 'Standardize shared evaluation protocols and unified benchmarks across competing approaches.',
          future_directions: ['Standardize shared evaluation protocols and unified benchmarks across competing approaches.'],
          proposed_research_questions: [rqText],
          proposed_objectives: [
            `RO${gapIdx}: Construct a reproducible head-to-head evaluation benchmark unifying the datasets and metrics identified in the corpus.`
          ]
        });
      }
    }
  }

  // 3. Clearly demarcated Speculative Opportunity from in-scope reported future_work or problem framing
  const validFutureWork = (normalized.futureWork || []).filter(fw => {
    if (!isSubstantiveGapStatement(fw.text)) return false;
    const scopeRes = classifyResearchScopeRelevance(fw.text, researchTopic, analyses.find(a => a.paper_id === fw.paper_id) || {});
    if (enforceTopicFilter && !topicAlignedIds.has(fw.paper_id)) {
      recordRejected(fw, scopeRes.scope === 'adjacent' ? scopeRes : {
        scope: 'adjacent',
        reason: `Paper framing lacks direct alignment with "${researchTopic}".`
      });
      return false;
    }
    if (scopeRes.scope === 'adjacent') {
      recordRejected(fw, scopeRes);
      return false;
    }
    return true;
  });
  const validProblemStatements = (normalized.problemStatements || []).filter(ps => {
    if (!isSubstantiveGapStatement(ps.text)) return false;
    const scopeRes = classifyResearchScopeRelevance(ps.text, researchTopic, analyses.find(a => a.paper_id === ps.paper_id) || {});
    if (enforceTopicFilter && !topicAlignedIds.has(ps.paper_id)) {
      recordRejected(ps, scopeRes.scope === 'adjacent' ? scopeRes : {
        scope: 'adjacent',
        reason: `Paper framing lacks direct alignment with "${researchTopic}".`
      });
      return false;
    }
    if (scopeRes.scope === 'adjacent') {
      recordRejected(ps, scopeRes);
      return false;
    }
    return true;
  });

  if (validFutureWork.length > 0 || (validProblemStatements.length > 0 && gaps.length === 0)) {
    const sourceItems = validFutureWork.length > 0 ? validFutureWork : validProblemStatements;
    const pIds = Array.from(new Set(sourceItems.map(i => i.paper_id))).slice(0, 3);
    const supportingPapers = pIds
      .map(id => analyses.find(a => a.paper_id === id))
      .filter(Boolean)
      .map(a => ({ paper_id: a.paper_id, title: a.title, authors: a.authors || [], year: a.year || null }));
    const specQueryText = sourceItems.slice(0, 3).map(s => s.text).join(' ');
    const supportingEvidence = collectSupportingEvidenceForPapers(
      pIds,
      analyses,
      ['future', 'limitation', 'problem'],
      {
        queryText: specQueryText,
        isSpeculative: true,
        allowResults: false,
        requireRelevanceMatch: true,
        maxCount: 4
      }
    );
    const strength = gradeEvidenceStrength({
      supportingPaperIds: pIds,
      supportingEvidence,
      analyses,
      isSpeculative: true
    });
    const gapIdx = gapCounter++;
    const gapId = `gap-${String(gapIdx).padStart(3, '0')}`;
    const leadItem = sourceItems[0];
    const cleanLeadPhrases = extractCleanTechnicalPhrases(leadItem.text, {
      maxPhrases: 2,
      corpusTexts: sourceItems.map(s => s.text)
    });
    const highConfLead = cleanLeadPhrases.filter(p => p.wordCount >= 2 || p.score >= 3.0).map(p => p.text);
    const titleFocus = highConfLead.length >= 1
      ? `${highConfLead.slice(0, 2).map(k => k.replace(/\b\w/g, c => c.toUpperCase())).join(' & ')} (${researchTopic})`
      : `${researchTopic} (Proposed Extension Requiring Review)`;
    const rqFocus = highConfLead.length >= 1
      ? highConfLead.slice(0, 2).join(', ')
      : `the proposed extension in ${researchTopic}`;

    gaps.push({
      gap_id: gapId,
      title: `Exploratory Future Direction: ${titleFocus}`,
      gap_type: 'Future Trajectory / Exploratory',
      is_speculative: true,
      gap_category: 'Speculative Opportunity',
      domain: researchTopic,
      description: `Authors in ${pIds.join(', ')} suggest exploring future avenues beyond current experiments (e.g., "${leadItem.text}"). Because empirical validation has not been conducted yet, this is categorized as a speculative opportunity rather than an empirically proven flaw.`,
      summary: `Authors in ${pIds.join(', ')} suggest exploring future avenues beyond current experiments ("${leadItem.text}").`,
      cluster_ref: 'future-work-synthesis',
      recurring_frequency: `${pIds.length} paper(s) highlight future directions`,
      supporting_papers: supportingPapers,
      affected_paper_ids: pIds,
      supporting_evidence: supportingEvidence,
      contradictory_evidence: [],
      relevant_limitations: sourceItems.slice(0, 3).map(s => `${s.paper_id}: ${s.text}`),
      verification_warning: supportingEvidence.length === 0
        ? 'No directly matched supporting excerpt was confirmed in the analyzed evidence ledger; general paper references are preserved separately and human verification is required.'
        : null,
      why_gap_exists: `Current papers focus on foundational baselines and defer this direction ("${leadItem.text}") to future investigation.`,
      research_significance: `Pursuing author-proposed future directions opens novel methodological extensions in ${researchTopic}.`,
      methodological_weakness: 'Deferred to future work by original authors; empirical feasibility remains untested in the corpus.',
      evidence_strength: strength.code,
      evidence_strength_label: strength.label,
      evidence_strength_rationale: strength.rationale,
      potential_methodology: `Pilot an exploratory prototype testing "${leadItem.text}" and measure incremental improvements against the baselines in ${pIds.join(', ')}.`,
      future_research_direction: leadItem.text,
      future_directions: sourceItems.slice(0, 3).map(s => s.text),
      proposed_research_questions: [
        `RQ${gapIdx}: Given that empirical feasibility remains untested, to what extent could pursuing ${rqFocus} as suggested by ${leadItem.paper_id} improve outcomes over current ${researchTopic} baselines?`
      ],
      proposed_objectives: [
        `RO${gapIdx}: Prototype and evaluate an exploratory extension guided by the future work statements in ${pIds.join(', ')}.`
      ]
    });
  }

  Object.defineProperty(gaps, '_scopeAudit', {
    value: {
      rejected_out_of_scope_candidates: rejectedOutOfScopeCandidates
    },
    enumerable: false,
    configurable: true
  });

  return gaps;
}

/**
 * Compiles Output 3: The Comprehensive Final Research Gap Report (schema_version 3.0.0)
 */
export function buildFinalGapReport(output2Data, gaps = [], clusters = [], tensions = [], normalizedInput = null, preferences = {}) {
  const timestamp = new Date().toISOString();
  const projectId = output2Data.project_id || `rs-proj-${Date.now()}`;
  const topic = output2Data.research_topic || 'Academic Research Corpus';
  const question = output2Data.research_question || `What are the evidence-supported research gaps in ${topic}?`;
  const analyses = output2Data.analyses || [];
  const normalized = normalizedInput || normalizeObservations(analyses);

  const years = analyses.map(a => a.year).filter(y => typeof y === 'number' && y > 1900);
  const yearSpan = years.length > 0 ? `${Math.min(...years)} – ${Math.max(...years)}` : 'n.d.';

  const domainsRepresented = Array.from(
    new Set(normalized.datasets.map(d => d.domain).filter(isReportedValue))
  );

  const coverage = {
    totalPapers: analyses.length,
    fullTextCount: analyses.filter(a => a.document_status === 'full_text').length,
    abstractOnlyCount: analyses.filter(a => a.document_status !== 'full_text').length,
    totalEvidenceClaims: normalized.evidenceBank.length,
    publicationYearSpan: yearSpan,
    domainsRepresented: domainsRepresented.length > 0 ? domainsRepresented : ['Derived from corpus metadata']
  };

  const domainProfile = inferResearchDomainProfile(topic, normalized.limitations.map(l => l.text).join(' '));
  const adaptedClusters = (clusters || []).map(c => {
    const combinedText = (c.matchedLimitations || []).map(l => l.text).join(' ');
    const { effectiveClusterName, effectiveClusterTheme } = resolveEffectiveClusterMetadata(c, domainProfile, combinedText);
    return {
      ...c,
      name: effectiveClusterName,
      theme: effectiveClusterTheme
    };
  });

  const comparativeFindings = compareCorpusDimensions(analyses, normalized, adaptedClusters, tensions);
  const evidenceSufficiency = assessEvidenceSufficiency(analyses, normalized, gaps);

  const evidenceSupportedGaps = gaps.filter(isEvidenceSupportedGap);
  const unverifiedCandidates = gaps.filter(isUnverifiedCandidateGap);
  const speculativeOpportunities = gaps.filter(isSpeculativeGap);

  // Deduplicated supporting evidence across all formulated gaps (preserving ALL linked gap IDs)
  const supportingEvidenceLedger = [];
  const ledgerMap = new Map();
  gaps.forEach(g => {
    (g.supporting_evidence || []).forEach(ev => {
      const k = `${ev.paper_id}::${ev.excerpt.slice(0, 60)}`;
      if (!ledgerMap.has(k)) {
        const entry = {
          ...ev,
          linked_gap_ids: [g.gap_id]
        };
        ledgerMap.set(k, entry);
        supportingEvidenceLedger.push(entry);
      } else {
        const existing = ledgerMap.get(k);
        if (!existing.linked_gap_ids.includes(g.gap_id)) {
          existing.linked_gap_ids.push(g.gap_id);
        }
      }
    });
  });

  const evidenceStrengthRatings = gaps.map(g => ({
    gap_id: g.gap_id,
    title: g.title,
    rating: g.evidence_strength_label || g.evidence_strength,
    code: g.evidence_strength,
    is_speculative: isSpeculativeGap(g),
    supporting_paper_count: (g.affected_paper_ids || g.supporting_papers || []).length,
    full_text_evidence_count: (g.supporting_evidence || []).filter(e => e.page !== null && e.page > 0).length,
    rationale: g.evidence_strength_rationale
  }));

  const isPreliminaryLimitedReport = !evidenceSufficiency.is_sufficient && evidenceSufficiency.can_generate_preliminary_report;
  const executiveSummary = !evidenceSufficiency.is_sufficient
    ? (isPreliminaryLimitedReport
        ? `This Preliminary Research Gap Analysis examined ${coverage.totalPapers} paper(s) on "${topic}" (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only). ${evidenceSufficiency.message} Synthesis identified ${evidenceSupportedGaps.length} evidence-supported gap(s), ${unverifiedCandidates.length} unverified candidate(s) requiring review, and ${speculativeOpportunities.length} speculative opportunity/opportunities; missing or unreported fields were excluded rather than treated as proof of domain gaps.`
        : `This Research Gap Analysis examined ${coverage.totalPapers} paper(s) on "${topic}" (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only). ${evidenceSufficiency.message} In accordance with strict anti-fabrication rules, missing or unreported fields were excluded rather than treated as proof of domain gaps.`)
    : `This evidence-grounded Research Gap Analysis synthesizes findings across ${coverage.totalPapers} paper(s) investigating "${topic}" (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only; ${coverage.totalEvidenceClaims} verified verbatim claims). Cross-paper comparison identified ${evidenceSupportedGaps.length} evidence-supported research gap(s), ${unverifiedCandidates.length} unverified candidate(s) requiring human review, and ${speculativeOpportunities.length} clearly demarcated speculative opportunity/opportunities derived strictly from reported methodologies, results, limitations, and future work.`;

  const overallConclusion = !evidenceSufficiency.is_sufficient
    ? (isPreliminaryLimitedReport && gaps.length > 0
        ? `Preliminary synthesis across ${coverage.totalPapers} paper(s) (${coverage.fullTextCount} full-text PDFs) on "${topic}" indicates tentative candidate directions (${gaps.map(g => g.title).slice(0, 2).join('; ')}), but corpus evidence depth remains limited without full-text verification. ${evidenceSufficiency.recommendation}`
        : `Current corpus evidence (${coverage.totalPapers} paper(s), ${coverage.fullTextCount} full-text) is insufficient to confirm broad cross-study research gaps in "${topic}". ${evidenceSufficiency.recommendation}`)
    : `Synthesis of the ${coverage.totalPapers} analyzed papers on "${topic}" indicates that while studies report promising outcomes (${normalized.algorithms.slice(0, 3).join(', ') || 'domain-specific methodologies'}), verified limitations highlight ${evidenceSupportedGaps.map(g => g.title).slice(0, 2).join('; ') || 'methodological and evaluation constraints'}. Addressing the prioritized research questions with standardized comparative baselines represents the clearest grounded path forward.`;

  const researchQuestions = gaps.flatMap(g => g.proposed_research_questions || []);
  const objectives = gaps.flatMap(g => g.proposed_objectives || []);
  const proposedFutureMethodology = gaps.map(g => ({
    gap_id: g.gap_id,
    gap_title: g.title,
    potential_methodology: g.potential_methodology
  }));

  const papersAnalysed = analyses.map(a => {
    const algs = cleanArrayValues(a.algorithms);
    const metricsList = cleanArrayValues(a.evaluation_metrics || a.metrics);
    const methText = a.methodology || 'Not reported';
    return {
      paper_id: a.paper_id,
      title: a.title,
      authors: a.authors || [],
      year: a.year || null,
      doi: a.doi || null,
      document_status: a.document_status,
      analysis_scope_label: a.analysis_scope_label || (a.document_status === 'full_text' ? 'Full-Text PDF' : 'Abstract-Only'),
      objective: a.objective || 'Not reported',
      methodology: methText,
      methodology_summary: methText,
      key_algorithms: algs,
      algorithms: algs,
      primary_dataset: (a.dataset && isReportedValue(a.dataset.name)) ? a.dataset.name : (cleanArrayValues(a.datasets)[0] || 'Not reported'),
      evaluation_metrics: metricsList,
      metrics: metricsList,
      reported_performance: isReportedValue(a.reported_performance) ? a.reported_performance : 'Not reported',
      evidence_count: Array.isArray(a.evidence) ? a.evidence.length : 0,
      reported_limitations_count: cleanArrayValues(a.limitations).length
    };
  });

  const scopeAudit = gaps?._scopeAudit || { rejected_out_of_scope_candidates: [] };

  const report = {
    schema_version: '3.0.0',
    module_source: 'ResearchScholar AI - Module 3: Research Gap Identification',
    project_id: projectId,
    report_timestamp: timestamp,
    report_title: `Evidence-Grounded Research Gap Analysis: ${topic}`,
    research_topic: topic,
    research_question: question,
    target_venue: preferences.targetVenue || 'Peer-Reviewed Academic Synthesis Standard',
    report_preferences: preferences,

    // Explicit Output 3 Required Top-Level Keys
    evidence_sufficiency: evidenceSufficiency,
    papers_analysed: papersAnalysed,
    comparative_findings: comparativeFindings,
    identified_research_gaps: gaps,
    supporting_evidence: supportingEvidenceLedger,
    evidence_strength_ratings: evidenceStrengthRatings,
    research_questions: researchQuestions,
    objectives: objectives,
    proposed_future_methodology: proposedFutureMethodology,
    overall_conclusion: overallConclusion,

    // Backward-compatible & Report Export Fields
    executive_summary: executiveSummary,
    research_scope: {
      primary_inquiry: question,
      thematic_focus: topic,
      corpus_boundaries: `Analysis strictly constrained to the ${coverage.totalPapers} validated records imported from Module 2 Output 2.`,
      anti_hallucination_guarantee: 'Every evidence-supported gap links to real analyzed paper IDs and verified excerpts. Missing fields ("Not reported") are never treated as proof of a research gap, and speculative opportunities are explicitly separated from evidence-supported gaps.',
      rejected_out_of_scope_candidates: scopeAudit.rejected_out_of_scope_candidates || []
    },
    corpus_coverage: coverage,
    literature_synthesis: {
      consensus_findings: output2Data.cross_paper_synthesis?.synthesized_consensus ||
        `Cross-paper review of ${coverage.totalPapers} papers examining ${topic}.`,
      primary_algorithmic_paradigms: normalized.algorithms,
      dominant_evaluation_metrics: normalized.metrics,
      datasets_surveyed: normalized.datasets
    },
    paper_comparison_matrix: papersAnalysed,
    observation_clusters: adaptedClusters.map(c => ({
      cluster_id: c.id,
      theme: c.theme,
      name: c.name,
      description: c.description,
      limitation_count: c.matchedLimitations.length,
      future_work_count: c.matchedFutureWork.length,
      affected_paper_ids: c.paperIds
    })),
    cross_paper_tensions: tensions,
    candidate_research_gaps: gaps,
    gap_breakdown: {
      total_gaps: gaps.length,
      evidence_supported_count: evidenceSupportedGaps.length,
      unverified_candidates_count: unverifiedCandidates.length,
      speculative_count: speculativeOpportunities.length,
      speculative_opportunities_count: speculativeOpportunities.length
    },
    future_research_roadmap: {
      research_directions: gaps.flatMap(g => g.future_directions || [g.future_research_direction].filter(Boolean)),
      proposed_research_questions: researchQuestions,
      proposed_objectives: objectives,
      proposed_methodologies: proposedFutureMethodology
    },
    review_limitations: {
      epistemic_boundary: `This synthesis is strictly bounded to the ${coverage.totalPapers} paper(s) analyzed in Module 2. It makes no claims about uninspected literature.`,
      full_text_availability: `${coverage.fullTextCount} of ${coverage.totalPapers} papers had full-text PDFs (${coverage.abstractOnlyCount} relied on abstract metadata or failed full-text extraction).`,
      distinction_policy: 'Evidence-supported gaps, speculative opportunities, and in-house statistical TF-IDF comparative synthesis are explicitly separated; unreported fields are never counted as gaps.'
    },
    conclusion: overallConclusion,
    references: analyses.map((a, idx) => {
      const validAuthors = Array.isArray(a.authors)
        ? a.authors.map(au => String(au || '').trim()).filter(au => au && !/^(?:Anonymous Scholar|Unknown Author|arXiv Contributor|IEEE Author)$/i.test(au))
        : [];
      const authorLabel = validAuthors.length > 0 ? validAuthors.join(', ') : 'Author(s) not listed';
      const sourcePart = a.source && !/^(?:Academic Repository|Scholarly Registry)$/i.test(a.source) ? ` ${a.source}.` : '';
      return {
        index: idx + 1,
        paper_id: a.paper_id,
        citation_text: `${authorLabel} (${a.year || 'n.d.'}). ${a.title}.${sourcePart}`,
        doi: a.doi || null,
        source_url: a.source_url || (a.doi ? `https://doi.org/${a.doi}` : null),
        document_status: a.document_status,
        verified_evidence_citations: Array.isArray(a.evidence) ? a.evidence.length : 0
      };
    })
  };

  return report;
}

/**
 * Sample Output 2 Demo Fixture (clearly labeled for optional 1-click demo only)
 */
export const SAMPLE_OUTPUT_2 = {
  schema_version: '2.0.0',
  module_source: 'ResearchScholar AI - Module 2: Demo Fixture',
  target_module: 'ResearchScholar AI - Module 3: Research Gap Identification',
  project_id: 'rs-demo-output2',
  research_topic: 'Attention Mechanisms in Deep Learning',
  research_question: 'How do linear attention mechanisms scale context length without quadratic complexity?',
  analysis_timestamp: '2026-11-12T04:57:25.086Z',
  analysis_metadata: {
    pipeline_version: '2.1.0',
    total_papers_analyzed: 3,
    full_text_count: 2,
    abstract_only_count: 1,
    evidence_claim_count: 6
  },
  analyses: [
    {
      paper_id: 'demo-paper-001',
      doi: '10.1109/tkde.2021.3126456',
      title: 'A General Survey on Attention Mechanisms in Deep Learning',
      authors: ['Gianni Brauwers', 'Flavius Frasincar'],
      year: 2021,
      source: 'OpenAlex',
      source_url: 'https://doi.org/10.1109/tkde.2021.3126456',
      document_status: 'full_text',
      analysis_status: 'complete',
      objective: 'Survey major attention architectures and taxonomy across NLP and vision tasks.',
      problem_statement: 'Standard dot-product self-attention incurs O(N^2) memory and compute scaling with sequence length.',
      methodology: 'Systematic comparative taxonomy of additive, multiplicative, and self-attention variants.',
      algorithms: ['Self-Attention / Multi-Head Attention'],
      dataset: { name: 'Not reported', size: 'Not reported', domain: 'Computer Science' },
      metrics: ['Accuracy', 'Latency / FLOPs'],
      reported_results: ['Synthesizes benchmark comparisons reported across prior attention formulations.'],
      reported_performance: 'Not reported',
      limitations: ['Standard self-attention exhibits quadratic computational and memory overhead for long sequences.'],
      future_work: ['Explore sparse and linear-complexity kernel approximations for long-context modeling.'],
      conclusion: 'Attention improves feature selection while motivating lower-complexity variants.',
      evidence: [
        {
          paper_id: 'demo-paper-001',
          finding: 'Limitations',
          page: 12,
          section: 'Limitations & Future Work',
          excerpt: 'Standard dot-product self-attention incurs quadratic memory complexity with sequence length.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    },
    {
      paper_id: 'demo-paper-002',
      doi: null,
      title: 'Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention',
      authors: ['Angelos Katharopoulos', 'Apoorv Vyas', 'Nikolaos Pappas', 'Francois Fleuret'],
      year: 2020,
      source: 'arXiv',
      source_url: 'https://arxiv.org/abs/2006.16236',
      document_status: 'full_text',
      analysis_status: 'complete',
      objective: 'Express self-attention as a linear dot-product of kernel feature maps to achieve O(N) time and memory complexity.',
      problem_statement: 'Quadratic complexity limits Transformer training and inference on long sequences.',
      methodology: 'Kernelized causal linear attention formulated as a causal recurrent neural network.',
      algorithms: ['Linear Attention', 'Transformer'],
      dataset: { name: 'CIFAR-10 / Image Generation', size: 'Not reported', domain: 'Computer Vision & Sequence Modeling' },
      metrics: ['Perplexity', 'Inference Latency'],
      reported_results: ['Matches standard softmax transformer perplexity on autoregressive tasks with up to 4000x faster autoregressive inference on very long sequences.'],
      reported_performance: 'Linear O(N) scaling with comparable perplexity on CIFAR-10 and speech recognition.',
      limitations: ['Kernel approximation choice (elu+1) can underperform full softmax attention on associative recall tasks.'],
      future_work: ['Investigate learnable positive feature maps tailored to causal autoregressive sequences.'],
      conclusion: 'Linearized attention turns Transformers into fast RNNs during inference.',
      evidence: [
        {
          paper_id: 'demo-paper-002',
          finding: 'Experimental Results',
          page: 6,
          section: 'Experiments',
          excerpt: 'Linear Transformer achieves linear O(N) complexity and orders-of-magnitude faster autoregressive inference on long sequences.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        },
        {
          paper_id: 'demo-paper-002',
          finding: 'Limitations',
          page: 8,
          section: 'Discussion',
          excerpt: 'Kernel approximation choice (elu+1) can underperform full softmax attention on associative recall tasks.',
          evidence_status: 'verbatim_full_text',
          verification_status: 'verified'
        }
      ]
    },
    {
      paper_id: 'demo-paper-003',
      doi: null,
      title: 'Attention Mechanisms on Embedded Sensor Streams',
      authors: ['Demo Abstract Record'],
      year: 2024,
      source: 'Semantic Scholar',
      source_url: 'https://www.semanticscholar.org/',
      document_status: 'abstract_only',
      analysis_status: 'abstract_only',
      objective: 'Evaluate compact attention heads for real-time time-series telemetry.',
      problem_statement: 'High memory footprint restricts deployment of multi-head attention on embedded hardware.',
      methodology: 'Empirical ablation of compact attention layers on sensor streams (abstract-only summary).',
      algorithms: ['Self-Attention / Multi-Head Attention'],
      dataset: { name: 'Not reported', size: 'Not reported', domain: 'Embedded Systems' },
      metrics: ['Not reported'],
      reported_results: ['Not reported'],
      reported_performance: 'Not reported',
      limitations: ['High memory footprint and lack of out-of-distribution robustness tests on noisy sensor hardware.'],
      future_work: ['Standardize noise-shift benchmarks for compact attention models.'],
      conclusion: 'Not reported',
      evidence: [
        {
          paper_id: 'demo-paper-003',
          finding: 'Limitations',
          page: null,
          section: 'Abstract',
          excerpt: 'High memory footprint restricts deployment of multi-head attention on embedded hardware without robustness guarantees.',
          evidence_status: 'verbatim_abstract',
          verification_status: 'abstract_only'
        }
      ]
    }
  ]
};

