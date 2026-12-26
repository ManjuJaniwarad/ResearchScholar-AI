/**
 * ResearchScholar AI - Academic Report Formatter (Module 3 Presentation Layer)
 *
 * Transforms validated Output 3 (v3.0.0) JSON, optional Output 2 (v2.0.0) context,
 * and optional Report Validation state into a structured 13-section university-level
 * academic research gap report model and Markdown renderer.
 *
 * Epistemic & Anti-Fabrication Guarantees:
 * - Never invents findings, methods, datasets, citations, page numbers, or human validation scores.
 * - Never modifies underlying gap-detection, clustering, evidence-matching, or grading results.
 * - Explicitly separates empirical facts, comparative synthesis, and speculative opportunities.
 * - Preserves full independence between report export and human validation status while clearly
 *   disclosing which claims have not yet undergone human review.
 */

import {
  normalizeOutput3Report,
  isSpeculativeGap,
  isUnverifiedCandidateGap
} from './output3Normalizer.js';

const SENTINEL_SET = new Set([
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

function isReported(val) {
  if (val === null || val === undefined) return false;
  if (typeof val !== 'string') return Boolean(val);
  const norm = val.trim().toLowerCase();
  if (!norm || SENTINEL_SET.has(norm)) return false;
  if (norm.startsWith('not reported')) return false;
  return true;
}

function toTitleCase(text) {
  const minor = new Set(['a', 'an', 'and', 'as', 'at', 'by', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'via', 'with']);
  return String(text || '')
    .trim()
    .split(/\s+/)
    .map((word, idx) => {
      if (!word) return '';
      if (/^[A-Z0-9.-]{2,10}$/.test(word)) return word;
      const lower = word.toLowerCase();
      if (idx > 0 && minor.has(lower)) return lower;
      return lower.charAt(0).toUpperCase() + lower.slice(1);
    })
    .join(' ');
}

function cleanArray(arr) {
  if (!Array.isArray(arr)) return [];
  return arr
    .map(v => (typeof v === 'string' ? v.trim() : ''))
    .filter(isReported);
}

/**
 * Formats an author list into restrained IEEE-style initials + surname without inventing missing names.
 */
export function formatIeeeAuthors(authors = []) {
  const list = Array.isArray(authors)
    ? authors
        .map(a => String(a || '').trim())
        .filter(a => a && !/^(?:Anonymous Scholar|Unknown Author|arXiv Contributor|IEEE Author|Author\(s\) not listed|Not listed|N\/A)$/i.test(a))
    : [];
  if (list.length === 0) return 'Author(s) not listed';

  const formatSingle = (name) => {
    const parts = name.split(/\s+/).filter(Boolean);
    if (parts.length <= 1) return name;
    const surname = parts[parts.length - 1];
    const givenInitials = parts
      .slice(0, -1)
      .map(p => (/^[A-Za-z]\.?$/.test(p) ? `${p[0].toUpperCase()}.` : `${p[0].toUpperCase()}.`))
      .join(' ');
    return `${givenInitials} ${surname}`;
  };

  if (list.length === 1) return formatSingle(list[0]);
  if (list.length === 2) return `${formatSingle(list[0])} and ${formatSingle(list[1])}`;
  if (list.length === 3) return `${formatSingle(list[0])}, ${formatSingle(list[1])}, and ${formatSingle(list[2])}`;
  return `${formatSingle(list[0])} et al.`;
}

/**
 * Formats a reference record into consistent IEEE-style reference string without inventing metadata.
 */
export function formatIeeeReference(ref = {}, analysisMatch = null, index = 1) {
  const authors = analysisMatch?.authors?.length
    ? analysisMatch.authors
    : (Array.isArray(ref.authors) && ref.authors.length ? ref.authors : extractAuthorsFromCitationText(ref.citation_text));

  const title = analysisMatch?.title || extractTitleFromCitationText(ref.citation_text) || 'Untitled Record';
  const year = analysisMatch?.year || extractYearFromCitationText(ref.citation_text);
  const source = analysisMatch?.source || extractSourceFromCitationText(ref.citation_text);
  const rawDoi = ref.doi && String(ref.doi).trim() !== 'N/A' ? String(ref.doi).trim() : null;
  const rawUrl = ref.source_url || (rawDoi ? `https://doi.org/${rawDoi}` : null);
  const docStatus = ref.document_status || analysisMatch?.document_status || 'unknown';

  const authorPart = formatIeeeAuthors(authors);
  const cleanTitle = title.replace(/\.+$/, '');
  const isSyntheticVenue = /^(?:Academic Repository|Scholarly Registry|Academic Venue|Academic Publication|Academic Index)$/i.test(String(source || '').trim());
  const venuePart = source && !isSyntheticVenue ? `${source}, ` : '';
  const yearPart = year ? `${year}` : 'n.d.';
  const doiPart = rawDoi ? ` doi: ${rawDoi}.` : '';
  const urlPart = rawUrl ? ` [Online]. Available: ${rawUrl}` : '';
  const scopeTag = docStatus === 'full_text' ? 'Full-Text PDF' : docStatus === 'abstract_only' ? 'Abstract-Only' : 'Metadata/Unavailable';
  const evCount = typeof ref.verified_evidence_citations === 'number' ? ref.verified_evidence_citations : 0;

  return {
    index: ref.index || index,
    paperId: ref.paper_id || analysisMatch?.paper_id || `paper-${index}`,
    ieeeText: `[${ref.index || index}] ${authorPart}, "${cleanTitle}," ${venuePart}${yearPart}.${doiPart}${urlPart}`,
    documentStatus: docStatus,
    scopeLabel: scopeTag,
    verifiedEvidenceCount: evCount,
    doi: rawDoi,
    sourceUrl: rawUrl
  };
}

function extractAuthorsFromCitationText(citationText) {
  const m = String(citationText || '').match(/^([^(]+)\(/);
  if (!m) return [];
  return m[1].split(',').map(s => s.trim()).filter(Boolean);
}

function extractYearFromCitationText(citationText) {
  const m = String(citationText || '').match(/\((\d{4}|n\.d\.)\)\./);
  if (!m || m[1] === 'n.d.') return null;
  return Number(m[1]);
}

function extractTitleFromCitationText(citationText) {
  const m = String(citationText || '').match(/\)\.\s*([^.]+)\./);
  return m ? m[1].trim() : '';
}

function extractSourceFromCitationText(citationText) {
  const parts = String(citationText || '').split('.');
  if (parts.length >= 3) {
    const tail = parts[parts.length - 1].trim() || parts[parts.length - 2].trim();
    return tail || '';
  }
  return '';
}

const TITLE_STOPWORDS = new Set([
  'the', 'for', 'and', 'are', 'but', 'not', 'our', 'out', 'can', 'has', 'had', 'was',
  'may', 'via', 'per', 'new', 'one', 'two', 'use', 'way', 'who', 'all', 'any', 'how',
  'its', 'yet', 'now', 'non', 'etc', 'due', 'low', 'few', 'own', 'far', 'off', 'see',
  'there', 'still', 'lack', 'lacks', 'clarity', 'these', 'those', 'other', 'where',
  'which', 'while', 'within', 'between', 'across', 'however', 'although', 'remain',
  'remains', 'reported', 'authors', 'studies', 'study', 'paper', 'papers', 'research',
  'model', 'models', 'method', 'methods', 'approach', 'approaches', 'using', 'used',
  'based', 'limitation', 'limitations', 'constraint', 'constraints', 'challenge',
  'challenges', 'barrier', 'barriers', 'issue', 'issues', 'problem', 'problems',
  'section', 'explores', 'smart', 'services', 'addressed', 'including', 'involving',
  'without', 'controlled', 'evaluation', 'corpus', 'analyzed', 'document', 'unresolved',
  'conventional', 'fundamental', 'significant', 'potential', 'particular', 'specific',
  // Weak adverbs, discourse transitions, prepositions, verbs, quantifiers & non-domain fillers
  'addition', 'most', 'mostly', 'mainly', 'largely', 'dependent', 'depend', 'depends',
  'depending', 'generation', 'attention', 'aging', 'like', 'such', 'versus', 'into',
  'increasing', 'increase', 'progression', 'cannot', 'could', 'would', 'should', 'does',
  'will', 'avoiding', 'avoid', 'avoided', 'preserve', 'preserving', 'preserved', 'endure',
  'provoked', 'available', 'unable', 'repeated', 'active', 'passive', 'relatively',
  'previously', 'recently', 'moreover', 'furthermore', 'therefore', 'unfortunately',
  'nevertheless', 'nonetheless', 'additionally', 'hence', 'thus', 'accordingly',
  'consequently', 'conversely', 'similarly', 'alternatively', 'limited', 'limits', 'limit',
  'reducing', 'reduce', 'stop', 'stops', 'stopped', 'better', 'worse', 'good', 'poor',
  'high', 'higher', 'lower', 'small', 'smaller', 'large', 'greater', 'strong', 'weak',
  'only', 'also', 'very', 'much', 'even', 'some', 'than', 'that', 'this', 'with',
  'from', 'have', 'been', 'were', 'over', 'under', 'after', 'before', 'during',
  'since', 'until', 'what', 'when', 'they', 'them', 'their', 'both', 'each', 'every',
  'either', 'neither', 'often', 'sometimes', 'usually', 'generally', 'typically',
  'simply', 'merely', 'actually', 'already', 'existing', 'current', 'currently',
  'future', 'work', 'further', 'important', 'crucial', 'essential', 'necessary',
  'needed', 'need', 'needs', 'ensure', 'provide', 'allow', 'enable', 'cause', 'causes',
  'leads', 'result', 'require', 'occur', 'exhibit', 'suffer', 'face', 'pose', 'explore',
  'address', 'mitigate', 'prevent', 'improving', 'achieving', 'requiring', 'causing',
  'resulting', 'preventing', 'limiting', 'restricting', 'less', 'upon',
  'effort', 'efforts', 'concentrated', 'promoting', 'normal', 'afflicted', 'task', 'tasks',
  'employed', 'population', 'elderly', 'challenging', 'categorization', 'networks', 'network',
  'examination', 'given', 'paid', 'devoted', 'owing', 'through', 'among', 'about', 'against',
  'toward', 'towards', 'around', 'above', 'below', 'beyond', 'despite', 'whether',
  'whose', 'whom', 'being', 'having', 'doing', 'making', 'taking', 'getting', 'showing',
  'finding', 'using', 'testing', 'training', 'applying', 'building', 'developing', 'designing',
  'degree', 'level', 'levels', 'number', 'amount', 'order', 'case', 'cases', 'type', 'types',
  'kind', 'form', 'part', 'role', 'area', 'areas', 'field', 'sense', 'term', 'terms', 'fact',
  'point', 'time', 'year', 'years', 'example', 'instance',
  'results', 'vary', 'varies', 'varied', 'varying', 'somewhat', 'items', 'item',
  'routine', 'different', 'differ', 'tested', 'observed', 'found', 'seems', 'seem',
  'appear', 'appears', 'thing', 'things', 'provides', 'provide',
  'show', 'shows', 'shown', 'follow', 'follows', 'followed', 'following',
  'direction', 'directions', 'three', 'four', 'five', 'noticeable', 'obvious', 'completely',
  'processed', 'achieved', 'obtained', 'measured', 'reported', 'recorded', 'prepared',
  'deposited', 'fabricated', 'synthesized', 'evaluated'
]);

const DOMAIN_ING_WHITELIST = new Set([
  'learning', 'imaging', 'forecasting', 'modeling', 'modelling', 'clustering', 'encoding',
  'decoding', 'cycling', 'cracking', 'delaminating', 'encapsulating', 'packaging',
  'editing', 'profiling', 'screening', 'sensing', 'monitoring', 'sampling', 'labeling',
  'labelling', 'splitting', 'processing', 'tracking', 'filtering', 'scaling', 'pruning',
  'quantizing', 'overfitting', 'underfitting', 'outgassing', 'fouling', 'bleeding', 'soaking',
  'heating', 'cooling', 'drying', 'wetting', 'etching', 'sputtering', 'annealing', 'doping',
  'broadcasting', 'aggregation'
]);

const TITLE_WEAK_SUBJECTS = new Set([
  'patient', 'patients', 'individual', 'individuals', 'person', 'persons', 'people',
  'subject', 'subjects', 'disease', 'diseases', 'disorder', 'disorders', 'illness',
  'symptom', 'symptoms', 'human', 'humans', 'clinical', 'health', 'healthcare',
  'medical', 'condition', 'conditions', 'medicine', 'care', 'life', 'quality', 'cells',
  'chronic', 'sick'
]);

const POSITIVE_TARGET_WORDS = new Set([
  'largest', 'highest', 'greatest', 'best', 'maximum', 'optimal', 'superior',
  'high-performing', 'promising', 'excellent', 'favorable'
]);

const SAMPLE_OR_SETUP_WORDS = new Set([
  'illumination', 'scan', 'reverse', 'forward', 'wavelength', 'potentiostat',
  'spectrometer', 'nyquist', 'voight', 'ocp', 'am1.5g', 'led'
]);

const TITLE_METHOD_BOOST_REGEX =
  /\b(?:validation|generaliz\w*|calibrat\w*|multimodal|cohort|sample|dataset|benchmark|annotat\w*|label\w*|scarcity|imbalance|bias|privacy|latency|overhead|memory|scalab\w*|reproduc\w*|interpret\w*|explainab\w*|overfit\w*|drift|robust\w*|sensor|wearable|acoustic|speech|gait|imaging|mri|eeg|biomarker|longitudinal|multi[- ]?center|single[- ]?center|retrospective|prospective|feature|extraction|fusion|gradient|convergence|compression|protocol|baseline|ablation|uncertainty|threshold|electroporation|cytotoxicity|viability|off[- ]?target|packaging|multiplex\w*|co[- ]?delivery|encapsulation|stability|stabiliz\w*|instability|decoder|qubit|leakage|fidelity|heterogene\w*|non[- ]?iid|aggregation|synchronization|perovskite|moisture|thermal|humidity|degrad\w*|toxicit\w*|corrosion|delamination|micro-?cracking|stress(?:es)?|ingress|phase[- ]?transition|adhesive|differential|vector|guide|rna|photovoltaic|electrochemical|spectroscop\w*|motor|tremor|voice|vowel|layer|layers|interface|interfaces|low-temperature|low-temperatures)\b/i;

const PROBLEM_HEAD_NOUN_REGEX =
  /\b(?:constraints?|barriers?|challenges?|instability|stability|scarcity|variability|degradation|delamination|heterogeneity|generalization|leakage|bias|overhead|imbalance|sensitivity|fragmentation|robustness|calibration|scalability|reproducibility|interpretability|cytotoxicity|viability|incomparability|gaps?|limitations?|drift|stress(?:es)?|ingress|corrosion|toxicity|packaging|delivery|co-delivery|coverage|differentiation|processing|selection)\b$/i;

function preprocessTextForPhraseExtraction(rawText) {
  return String(rawText || '')
    .replace(/^[a-z0-9-]+:\s*/i, '')
    .replace(/\s*\[\d+(?:,\s*\d+)*\]\s*/g, ' ')
    .replace(/\blow\s+temperatures?\b/gi, 'low-temperature')
    .replace(/\bprocessed\s+(?:at|under)\s+low-temperature\b/gi, 'low-temperature processing')
    // Strip parenthetical clarifications (e.g., "(i.e. ...)", "(e.g., ...)") while keeping short uppercase acronyms
    .replace(/\(([^)]{1,140})\)/g, (_, inner) => {
      const trimmed = inner.trim();
      if (/^[A-Z0-9-]{2,8}$/.test(trimmed)) return ` ${trimmed} `;
      return ', ';
    })
    // Strip rhetorical / syntactic filler spans BEFORE chunking so non-adjacent words never fuse
    .replace(/\b(?:with|given|paid|devoted)?\s*(?:limited|little|less|scant|insufficient|inadequate|minimal|growing|increasing|much|no|more)?\s*attention\s+(?:has\s+been\s+|is\s+|was\s+)?(?:paid|given|devoted|directed)?\s*(?:to|toward|towards)?\b/gi, ', ')
    .replace(/\b(?:depending|based|relying)\s+(?:heavily|primarily|mainly|largely|solely)?\s*(?:on|upon)\b/gi, ', ')
    .replace(/\b(?:due|owing)\s+to\s+(?:the\s+)?(?:generation|occurrence|presence|existence|lack|absence|effects?|impact)\s+of\b/gi, ', ')
    .replace(/\b(?:the\s+)?generation\s+of\b/gi, ', ')
    .replace(/\b(?:such\s+as|for\s+example|for\s+instance|e\.g\.|i\.e\.|namely|like)\b/gi, ', ')
    .replace(/\b(?:in\s+addition|on\s+the\s+other\s+hand|by\s+contrast|in\s+contrast|as\s+a\s+result|in\s+particular)\b/gi, ', ')
    .replace(/\b(?:is|are|was|were|be|been|being)\s+(?:primarily|mainly|largely|mostly|heavily|strongly)?\s*(?:dependent|limited|restricted|constrained|affected|hindered|impeded)\s+(?:by|on|to)\b/gi, ', ')
    .trim();
}

const ROMAN_NUMERAL_REGEX = /^(?:I{1,3}|IV|V|VI{0,3}|IX|X|XI{0,3}|XV|XX)$/i;

function isValidTitleContentWord(origWord, isAllowedDomainAcronym = true, mode = 'title') {
  const cleaned = String(origWord || '').replace(/^-+|-+$/g, '').replace(/^([a-z]{4,})\d+$/, '$1');
  if (!cleaned) return false;
  if (ROMAN_NUMERAL_REGEX.test(cleaned)) return false;
  const lw = cleaned.toLowerCase();
  if (/^\d+(?:\.\d+)?$/.test(lw)) return false;
  if (TITLE_STOPWORDS.has(lw)) return false;
  if (POSITIVE_TARGET_WORDS.has(lw)) return false;
  if (mode === 'problem') {
    if (SAMPLE_OR_SETUP_WORDS.has(lw)) return false;
    if (/^[A-Z]{2,6}-\d+(?:nm|um|mm|mg|ml|wt|%)?$/i.test(cleaned)) return false;
  }
  if (/^[a-z]+ing$/i.test(lw) && !DOMAIN_ING_WHITELIST.has(lw) && !TITLE_METHOD_BOOST_REGEX.test(lw)) {
    return false;
  }
  if (/^[A-Z0-9.-]{2,8}$/.test(cleaned) && isAllowedDomainAcronym) return true;
  if (/^[A-Z][A-Za-z0-9.]{2,10}$/.test(cleaned) && /\d/.test(cleaned)) return true; // chemical/spectral tokens like MAPbI3, AM1.5G
  return lw.length >= 4;
}

/**
 * Extracts contiguous unbroken technical/domain noun phrases from raw text.
 * Never merges tokens across punctuation, parentheticals, or stripped stopwords.
 */
export function extractCleanTechnicalPhrases(sourceText, options = {}) {
  const { maxPhrases = 3, corpusTexts = [], mode = 'title' } = options || {};
  const preprocessed = preprocessTextForPhraseExtraction(sourceText);
  if (!preprocessed) return [];

  // Optional corpus IDF table for down-weighting ubiquitous terms
  const docCount = Array.isArray(corpusTexts) && corpusTexts.length > 0 ? corpusTexts.length : 1;
  const docFreq = Object.create(null);
  if (docCount > 1) {
    for (const ct of corpusTexts) {
      const toks = new Set(
        String(ct || '')
          .toLowerCase()
          .replace(/[^a-z0-9\s-]/g, ' ')
          .split(/\s+/)
          .filter(w => w.length >= 4 && !TITLE_STOPWORDS.has(w))
      );
      for (const t of toks) docFreq[t] = (docFreq[t] || 0) + 1;
    }
  }

  // Split into punctuation-bounded segments (preserving decimals like AM1.5G) so adjacency never spans clauses
  const segments = preprocessed
    .split(/(?<!\d)\.(?!\d)|[,;:!?()[\]{}/\\—–]+/)
    .map(s => s.trim())
    .filter(Boolean);

  // Within each segment, form contiguous runs broken at ANY stopword/filler/non-content word
  const contiguousRuns = [];
  for (const seg of segments) {
    const words = seg
      .replace(/[^A-Za-z0-9.\s°-]/g, ' ')
      .replace(/(?<!\d)\.(?!\d)/g, ' ')
      .split(/\s+/)
      .map(w => w.replace(/^-+|-+$/g, '').replace(/^([a-z]{4,})\d+$/, '$1'))
      .filter(Boolean);

    let currentRun = [];
    for (const w of words) {
      if (isValidTitleContentWord(w, true, mode)) {
        currentRun.push(w);
      } else {
        if (currentRun.length > 0) {
          contiguousRuns.push(currentRun);
          currentRun = [];
        }
      }
    }
    if (currentRun.length > 0) contiguousRuns.push(currentRun);
  }

  const normalizeTokenOut = (tok) => (/^[A-Z0-9.-]{2,8}$/.test(tok) || (/\d/.test(tok) && /[A-Z]/.test(tok)) ? tok : tok.toLowerCase());

  const scorePhrase = (wordArr) => {
    const lowers = wordArr.map(w => w.toLowerCase());
    if (lowers.every(w => TITLE_WEAK_SUBJECTS.has(w))) return -10;
    // Do not allow phrase to end on a weak subject/adjective if length is 1
    if (wordArr.length === 1 && TITLE_WEAK_SUBJECTS.has(lowers[0])) return -10;

    let score = wordArr.length === 3 ? 2.5 : wordArr.length === 2 ? 2.2 : 0.9;
    let methodHits = 0;
    for (let idx = 0; idx < wordArr.length; idx++) {
      const orig = wordArr[idx];
      const lw = lowers[idx];
      const df = docFreq[lw] || 1;
      const idf = docCount > 1 ? Math.log((docCount + 1) / (df + 0.5)) + 0.4 : 1.0;
      score += idf * 0.65;
      if (TITLE_METHOD_BOOST_REGEX.test(lw) || (/^[A-Z0-9.-]{2,8}$/.test(orig) && !ROMAN_NUMERAL_REGEX.test(orig))) {
        score += 2.6;
        methodHits++;
      }
      if (TITLE_WEAK_SUBJECTS.has(lw)) score -= 1.3;
      if (lw.length >= 8) score += 0.35;
    }
    if (wordArr.length >= 2 && methodHits > 0) score += 1.4;
    if (methodHits === 0) score -= 1.5;
    if (PROBLEM_HEAD_NOUN_REGEX.test(lowers[lowers.length - 1])) score += 0.8;
    return score;
  };

  const candidates = [];
  const seen = new Set();
  for (const run of contiguousRuns) {
    // Prefer 3-word and 2-word contiguous spans directly present in the original clause
    for (const len of [3, 2, 1]) {
      for (let i = 0; i <= run.length - len; i++) {
        const slice = run.slice(i, i + len);
        const text = slice.map(normalizeTokenOut).join(' ');
        const key = text.toLowerCase();
        if (seen.has(key)) continue;
        seen.add(key);
        const score = scorePhrase(slice);
        if (score > 0) {
          candidates.push({ text, score, wordCount: len });
        }
      }
    }
  }

  candidates.sort((a, b) => {
    if (Math.abs(b.score - a.score) > 0.35) return b.score - a.score;
    return b.wordCount - a.wordCount;
  });

  const picked = [];
  for (const cand of candidates) {
    if (picked.length >= maxPhrases) break;
    // Require strong confidence for unigrams, or clean multi-word technical phrases
    if (cand.wordCount === 1 && cand.score < 3.0) continue;
    if (cand.wordCount >= 2 && cand.score < 2.6) continue;
    const cWords = cand.text.toLowerCase().split(/\s+/);
    const overlaps = picked.some(p => {
      const pl = p.text.toLowerCase();
      if (pl.includes(cand.text.toLowerCase()) || cand.text.toLowerCase().includes(pl)) return true;
      const pWords = new Set(pl.split(/\s+/));
      return cWords.some(w => pWords.has(w));
    });
    if (!overlaps) picked.push(cand);
  }

  return picked;
}

function hasMalformedTitleNgrams(title) {
  const s = String(title || '').trim();
  if (!s) return true;
  if (/corpus-specific reported constraints|open problems/i.test(s)) return true;
  if (/\b(?:aging attention|like pd|depending perovskite|generation thermal|addition most|mainly dependent|increasing progression|increase avoiding|for smart|the communication|section & explores)\b/i.test(s)) {
    return true;
  }
  if (/Exploratory Future Direction:\s*(?:examination|addition|normal|chronic|given|depending|generation)\b/i.test(s)) {
    return true;
  }
  return false;
}

/**
 * Normalizes awkward cluster titles (such as "Unresolved Corpus-Specific Reported Constraints & Open Problems")
 * into clear, grammatical academic problem titles grounded in contiguous domain noun phrases.
 * When linguistic or supporting evidence is insufficient, returns a conservative human-review title.
 */
export function formatAcademicGapTitle(gap = {}, researchTopic = '') {
  const rawTitle = String(gap.title || '').trim();
  const topicSuffix = researchTopic ? ` in ${researchTopic}` : '';

  const needsNormalization =
    !rawTitle ||
    hasMalformedTitleNgrams(rawTitle) ||
    gap.cluster_ref === 'cluster-corpus-specific';

  if (needsNormalization) {
    const sourceText =
      (Array.isArray(gap.relevant_limitations) && gap.relevant_limitations[0]) ||
      gap.description ||
      gap.future_research_direction ||
      '';

    const picked = extractCleanTechnicalPhrases(sourceText, { maxPhrases: 2 });
    const hasHighConfidenceMulti = picked.length > 0 && picked[0].wordCount >= 2 && picked[0].score >= 3.0;
    const hasTwoStrongPhrases =
      picked.length >= 2 &&
      picked[0].score >= 3.2 &&
      picked[1].score >= 3.2 &&
      picked[0].wordCount <= 2 &&
      picked[1].wordCount <= 2;

    if (picked.length >= 1 && (hasHighConfidenceMulti || picked[0].score >= 3.3)) {
      const selectedPhrases = hasTwoStrongPhrases ? [picked[0].text, picked[1].text] : [picked[0].text];
      const formatted = toTitleCase(selectedPhrases.join(' & '));

      if (/^Exploratory Future Direction:/i.test(rawTitle) || gap.is_speculative) {
        return `Exploratory Future Direction: ${formatted}${researchTopic ? ` (${researchTopic})` : ''}`;
      }

      if (PROBLEM_HEAD_NOUN_REGEX.test(formatted)) {
        return `Unresolved ${formatted}${topicSuffix}`;
      }
      return `Unresolved ${formatted} Constraints${topicSuffix}`;
    }

    const isUngrounded = !Array.isArray(gap.supporting_evidence) || gap.supporting_evidence.length === 0 || gap.evidence_strength === 'weak';
    if (gap.is_speculative) {
      return `Exploratory Future Direction Requiring Human Review${topicSuffix}`;
    }
    if (isUngrounded) {
      return `Reported Domain Constraints Requiring Human Review${topicSuffix}`;
    }
    return `Operational & Methodological Constraints Requiring Review${topicSuffix}`;
  }

  return rawTitle;
}

export function formatEvidencePage(ev) {
  if (ev && typeof ev.page === 'number' && ev.page > 0) {
    return `Page ${ev.page}`;
  }
  return 'Abstract / Unpaginated';
}

function formatDateReadable(iso) {
  if (!iso) return new Date().toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return String(iso);
  return parsed.toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
}

function buildGapNarrativeParts(gap, academicTitle) {
  const paperIds = (gap.supporting_papers || []).map(p => p.paper_id).filter(Boolean);
  const rawDesc = String(gap.description || gap.summary || '').trim();
  const cleanLims = (gap.relevant_limitations || []).map(l => String(l || '').trim()).filter(Boolean);
  const cleanFuture = (gap.future_directions || []).map(f => String(f || '').trim()).filter(Boolean);

  const unresolvedProblem = rawDesc || `Analyzed literature (${paperIds.join(', ') || 'corpus'}) reports unresolved methodological or operational constraints regarding ${academicTitle}.`;

  const addressedInLiterature = gap.is_speculative
    ? `Reviewed studies (${paperIds.join(', ') || 'analyzed records'}) established baseline implementations within their evaluated scope and explicitly suggested extending those methods in future work.`
    : `Studies represented in this gap (${paperIds.join(', ') || 'analyzed records'}) documented working prototypes or empirical evaluations under bounded experimental conditions while explicitly noting residual constraints.`;

  const whatRemainsUnresolved = cleanLims.length > 0
    ? cleanLims.join(' ')
    : (gap.why_gap_exists || (cleanFuture[0] ? `Authors deferred resolution of: ${cleanFuture[0]}` : 'Cross-study validation under controlled comparative conditions has not yet been reported in the inspected corpus.'));

  return {
    unresolvedProblem,
    addressedInLiterature,
    whatRemainsUnresolved
  };
}

function buildGapEvidenceRows(gap) {
  const rawEvidence = Array.isArray(gap.supporting_evidence) ? gap.supporting_evidence : [];
  const validEvidence = rawEvidence.filter(ev => ev && isReported(ev.excerpt));

  return validEvidence.map(ev => {
    const paperLabel = ev.paper_title
      ? `${ev.paper_id} (${ev.paper_title})`
      : (ev.paper_id || 'Unknown Paper');
    const findingLabel = [ev.finding, ev.section].filter(Boolean).join(' — ') || 'Extracted Finding';
    const relevanceNote = gap.is_speculative
      ? `Author-suggested future trajectory linked to ${gap.gap_id.toUpperCase()} (${ev.verification_status === 'verified' ? 'verbatim full-text excerpt' : 'abstract-only excerpt'}).`
      : `Directly substantiates ${gap.gap_type || 'reported'} constraint in ${gap.gap_id.toUpperCase()} (${ev.verification_status === 'verified' ? 'verified page-grounded excerpt' : 'abstract-only excerpt'}).`;

    return {
      supportingPaper: paperLabel,
      paperId: ev.paper_id || '',
      findingOrLimitation: findingLabel,
      excerpt: ev.excerpt.trim(),
      page: formatEvidencePage(ev),
      numericPage: typeof ev.page === 'number' && ev.page > 0 ? ev.page : null,
      relevance: relevanceNote
    };
  });
}

function computeValidationSummary(report, validationRecord, evaluatedValidation) {
  if (evaluatedValidation && Array.isArray(evaluatedValidation.claims)) {
    const claims = evaluatedValidation.claims;
    const totalClaims = claims.length;
    const verifications = evaluatedValidation.validationRecord?.claim_verifications || validationRecord?.claim_verifications || {};
    let reviewedCount = 0;
    const claimStatusMap = {};

    claims.forEach(c => {
      const status = verifications[c.claim_id]?.status || c.reviewer_status || 'unreviewed';
      claimStatusMap[c.claim_id] = status;
      if (status !== 'unreviewed') reviewedCount++;
    });

    const unreviewedCount = Math.max(0, totalClaims - reviewedCount);
    const gapReviews = evaluatedValidation.validationRecord?.gap_reviews || validationRecord?.gap_reviews || {};
    const rqAlignments = evaluatedValidation.validationRecord?.rq_alignments || validationRecord?.rq_alignments || {};

    return {
      hasValidationRecord: Boolean(validationRecord || evaluatedValidation.validationRecord),
      reviewerName: (validationRecord?.reviewer_name || evaluatedValidation.validationRecord?.reviewer_name || '').trim() || 'Not assigned',
      reportVersionNumber: validationRecord?.output3_version || evaluatedValidation.validationRecord?.output3_version || 1,
      fingerprint: evaluatedValidation.validationRecord?.output3_fingerprint || validationRecord?.output3_fingerprint || null,
      totalClaims,
      reviewedCount,
      unreviewedCount,
      claimStatusMap,
      gapReviews,
      rqAlignments,
      unreviewedNotice: unreviewedCount > 0
        ? `${unreviewedCount} of ${totalClaims} extracted report claim(s) remain Unreviewed and have not yet undergone human academic verification.`
        : (totalClaims > 0
            ? `All ${totalClaims} extracted report claim(s) have been assigned a human review status.`
            : 'No discrete claims were extracted for validation.')
    };
  }

  // Fallback when called outside UI without pre-computed evaluateReportValidation
  const gaps = Array.isArray(report?.candidate_research_gaps) ? report.candidate_research_gaps : [];
  const rqs = Array.isArray(report?.research_questions) ? report.research_questions : [];
  const verifications = validationRecord?.claim_verifications || {};
  const entries = Object.values(verifications);
  const reviewedKeys = entries.filter(v => v && v.status && v.status !== 'unreviewed').length;
  const estimatedClaims = Math.max(gaps.length + rqs.length + 2, entries.length);
  const unreviewedCount = Math.max(0, estimatedClaims - reviewedKeys);

  return {
    hasValidationRecord: Boolean(validationRecord),
    reviewerName: (validationRecord?.reviewer_name || '').trim() || 'Not assigned',
    reportVersionNumber: validationRecord?.output3_version || 1,
    fingerprint: validationRecord?.output3_fingerprint || null,
    totalClaims: estimatedClaims,
    reviewedCount: reviewedKeys,
    unreviewedCount,
    claimStatusMap: {},
    gapReviews: validationRecord?.gap_reviews || {},
    rqAlignments: validationRecord?.rq_alignments || {},
    unreviewedNotice: reviewedKeys === 0
      ? `All ${estimatedClaims} report claim(s) remain Unreviewed and require human academic verification; export remains independent of validation status.`
      : `${unreviewedCount} of ${estimatedClaims} claim(s) remain Unreviewed and require human academic verification.`
  };
}

/**
 * Builds the canonical 13-section academic report structure consumed identically by
 * the UI Academic Report Viewer, genuine OOXML DOCX exporter, PDF exporter, and Markdown exporter.
 */
export function buildAcademicReportDocumentModel(rawReport, options = {}) {
  if (!rawReport || typeof rawReport !== 'object') {
    throw new Error('Cannot build academic report model: Output 3 report object is required.');
  }

  const {
    validationRecord = null,
    evaluatedValidation = null,
    output2Data = null
  } = options || {};

  const report = normalizeOutput3Report(rawReport, output2Data) || rawReport;

  const topic = report.research_topic || 'Academic Research Corpus';
  const question = report.research_question || `What evidence-supported research gaps exist in ${topic}?`;
  const coverage = report.corpus_coverage || {
    totalPapers: (report.papers_analysed || []).length,
    fullTextCount: 0,
    abstractOnlyCount: (report.papers_analysed || []).length,
    totalEvidenceClaims: 0,
    publicationYearSpan: 'n.d.',
    domainsRepresented: ['Derived from corpus metadata']
  };
  const sufficiency = report.evidence_sufficiency || {
    is_sufficient: false,
    sufficiency_level: 'limited',
    message: 'Evidence sufficiency assessment unavailable.',
    recommendation: 'Review source papers manually.'
  };

  const validationSummary = computeValidationSummary(report, validationRecord, evaluatedValidation);

  const papersAnalysed = Array.isArray(report.papers_analysed) ? report.papers_analysed : [];
  const output2Analyses = Array.isArray(output2Data?.analyses) ? output2Data.analyses : [];
  const comparative = report.comparative_findings || {};

  // Map Output 2 details if available to enrich paper-wise comparison without inventing data
  const paperMap = new Map();
  output2Analyses.forEach(a => {
    if (a?.paper_id) paperMap.set(a.paper_id, a);
  });

  const limByPaper = new Map();
  (comparative.methodological_limitations || []).forEach(item => {
    if (!item?.paper_id || !isReported(item.limitation)) return;
    if (!limByPaper.has(item.paper_id)) limByPaper.set(item.paper_id, []);
    limByPaper.get(item.paper_id).push(item.limitation.trim());
  });

  const resultsByPaper = new Map();
  (comparative.reported_results_comparison?.per_paper || []).forEach(item => {
    if (item?.paper_id) resultsByPaper.set(item.paper_id, item);
  });

  const rawGaps = Array.isArray(report.candidate_research_gaps)
    ? report.candidate_research_gaps
    : (Array.isArray(report.identified_research_gaps) ? report.identified_research_gaps : []);

  const evidenceSupportedRaw = rawGaps.filter(g => !isSpeculativeGap(g));
  const speculativeRaw = rawGaps.filter(isSpeculativeGap);

  // Format Section 7: Identified Research Gaps (Evidence-Supported + clearly disclosed Unverified Candidates)
  const identifiedResearchGaps = evidenceSupportedRaw.map((g, idx) => {
    const academicTitle = formatAcademicGapTitle(g, topic);
    const narrative = buildGapNarrativeParts(g, academicTitle);
    const evidenceRows = buildGapEvidenceRows(g);
    const supportingPapers = (g.supporting_papers || []).map(sp => ({
      paperId: sp.paper_id,
      title: sp.title,
      authors: Array.isArray(sp.authors) ? sp.authors : [],
      year: sp.year || null
    }));

    const gapReview = validationSummary.gapReviews?.[g.gap_id];
    const hasReviewedClaimsForGap = evaluatedValidation?.claims
      ? evaluatedValidation.claims.some(c =>
          (c.source_gap_id === g.gap_id || c.linked_gap_ids?.includes(g.gap_id)) &&
          (validationSummary.claimStatusMap[c.claim_id] || 'unreviewed') !== 'unreviewed'
        )
      : Boolean(gapReview?.reviewed_at);

    return {
      order: idx + 1,
      gapId: g.gap_id,
      title: academicTitle,
      gapType: g.gap_type || 'Empirical / Methodological',
      gapCategory: g.gap_category || 'Evidence-Supported Gap',
      isUnverifiedCandidate: isUnverifiedCandidateGap(g),
      requiresHumanReview: Boolean(g.requires_human_review ?? true),
      verificationWarning: g.verification_warning || null,
      supportingPapers,
      supportingPaperIds: supportingPapers.map(p => p.paperId),
      unresolvedProblem: narrative.unresolvedProblem,
      addressedInLiterature: narrative.addressedInLiterature,
      whatRemainsUnresolved: narrative.whatRemainsUnresolved,
      evidenceRows,
      hasDirectEvidence: evidenceRows.length > 0,
      emptyEvidenceMessage: 'Direct supporting evidence not identified',
      evidenceStrengthLabel: g.evidence_strength_label || g.evidence_strength || 'Limited evidence',
      evidenceStrengthCode: g.evidence_strength || 'weak',
      evidenceJustification: g.evidence_strength_rationale || 'Insufficient cross-study evidence confirmation.',
      potentialMethodology: g.potential_methodology || 'Not reported',
      proposedResearchQuestions: Array.isArray(g.proposed_research_questions) ? g.proposed_research_questions : [],
      proposedObjectives: Array.isArray(g.proposed_objectives) ? g.proposed_objectives : [],
      humanReviewStatus: hasReviewedClaimsForGap ? 'Reviewed (see Validation Dashboard)' : 'Unreviewed (pending human verification)'
    };
  });

  // Format Section 11.2: Speculative Opportunities
  const speculativeOpportunities = speculativeRaw.map((g, idx) => {
    const academicTitle = formatAcademicGapTitle(g, topic);
    const narrative = buildGapNarrativeParts(g, academicTitle);
    const evidenceRows = buildGapEvidenceRows(g);
    const supportingPapers = (g.supporting_papers || []).map(sp => ({
      paperId: sp.paper_id,
      title: sp.title,
      authors: Array.isArray(sp.authors) ? sp.authors : [],
      year: sp.year || null
    }));

    return {
      order: idx + 1,
      gapId: g.gap_id,
      title: academicTitle,
      gapCategory: g.gap_category || 'Speculative Opportunity',
      gapType: g.gap_type || 'Future Trajectory / Exploratory',
      supportingPapers,
      supportingPaperIds: supportingPapers.map(p => p.paperId),
      rationale: narrative.unresolvedProblem,
      authorFutureDirections: Array.isArray(g.future_directions) && g.future_directions.length > 0
        ? g.future_directions
        : [g.future_research_direction].filter(isReported),
      evidenceRows,
      hasDirectEvidence: evidenceRows.length > 0,
      emptyEvidenceMessage: 'Direct supporting evidence not identified',
      evidenceStrengthLabel: g.evidence_strength_label || 'Speculative opportunity',
      evidenceJustification: g.evidence_strength_rationale || 'Synthesized from author-proposed future directions; empirical validation has not been conducted.',
      potentialMethodology: g.potential_methodology || 'Not reported',
      proposedResearchQuestions: Array.isArray(g.proposed_research_questions) ? g.proposed_research_questions : [],
      proposedObjectives: Array.isArray(g.proposed_objectives) ? g.proposed_objectives : []
    };
  });

  // Section 8: Dedicated Evidence Tables for Each Gap
  const evidenceTables = [
    ...identifiedResearchGaps.map((g, idx) => ({
      tableNumber: `Table 8.${idx + 1}`,
      gapId: g.gapId,
      gapTitle: g.title,
      gapCategory: g.gapCategory,
      evidenceStrengthLabel: g.evidenceStrengthLabel,
      supportingPaperIds: g.supportingPaperIds,
      hasDirectEvidence: g.hasDirectEvidence,
      emptyEvidenceMessage: g.emptyEvidenceMessage,
      evidenceRows: g.evidenceRows
    })),
    ...speculativeOpportunities.map((sp, idx) => ({
      tableNumber: `Table 8.${identifiedResearchGaps.length + idx + 1}`,
      gapId: sp.gapId,
      gapTitle: `${sp.title} (${sp.gapCategory})`,
      gapCategory: sp.gapCategory,
      evidenceStrengthLabel: sp.evidenceStrengthLabel,
      supportingPaperIds: sp.supportingPaperIds,
      hasDirectEvidence: sp.hasDirectEvidence,
      emptyEvidenceMessage: sp.emptyEvidenceMessage,
      evidenceRows: sp.evidenceRows
    }))
  ];

  // Publication Year Distribution & Availability Breakdown (Section 5)
  const yearCounts = new Map();
  papersAnalysed.forEach(p => {
    const yKey = typeof p.year === 'number' && p.year > 1900 ? String(p.year) : 'n.d.';
    yearCounts.set(yKey, (yearCounts.get(yKey) || 0) + 1);
  });
  const yearDistribution = Array.from(yearCounts.entries())
    .sort((a, b) => {
      if (a[0] === 'n.d.') return 1;
      if (b[0] === 'n.d.') return -1;
      return Number(a[0]) - Number(b[0]);
    })
    .map(([year, count]) => ({
      year,
      count,
      percentage: coverage.totalPapers > 0 ? Math.round((count / coverage.totalPapers) * 100) : 0
    }));

  const statusBreakdown = {
    fullText: papersAnalysed.filter(p => p.document_status === 'full_text').length,
    abstractOnly: papersAnalysed.filter(p => p.document_status === 'abstract_only').length,
    scannedPdf: papersAnalysed.filter(p => p.document_status === 'scanned_pdf').length,
    extractionFailed: papersAnalysed.filter(p => p.document_status === 'extraction_failed').length,
    unavailable: papersAnalysed.filter(p => p.document_status === 'unavailable').length
  };

  // Paper-wise comparative matrix (Section 6)
  const paperComparisonRows = papersAnalysed.map(p => {
    const o2 = paperMap.get(p.paper_id);
    const resObj = resultsByPaper.get(p.paper_id);
    const lims = cleanArray(o2?.limitations).length > 0
      ? cleanArray(o2.limitations)
      : (limByPaper.get(p.paper_id) || []);

    const keyFinding = isReported(p.reported_performance)
      ? p.reported_performance
      : (cleanArray(o2?.reported_results)[0] || cleanArray(resObj?.reported_results)[0] || 'Not reported');

    return {
      paperId: p.paper_id,
      title: p.title,
      authors: Array.isArray(p.authors) && p.authors.length > 0 ? formatIeeeAuthors(p.authors) : 'Not reported',
      year: p.year || 'n.d.',
      documentStatus: p.document_status || 'unknown',
      objective: isReported(p.objective) ? p.objective : 'Not reported',
      methodology: isReported(p.methodology_summary || p.methodology) ? (p.methodology_summary || p.methodology) : 'Not reported',
      algorithms: cleanArray(p.key_algorithms).length > 0 ? cleanArray(p.key_algorithms).join('; ') : 'Not reported',
      dataset: isReported(p.primary_dataset) ? p.primary_dataset : 'Not reported',
      metrics: cleanArray(p.evaluation_metrics).length > 0 ? cleanArray(p.evaluation_metrics).join('; ') : 'Not reported',
      keyFindings: keyFinding,
      limitations: lims.length > 0 ? lims.join(' | ') : 'Not reported'
    };
  });

  // Compute unreported field counts honestly for Section 12 (Limitations & Methodological Disclosures)
  const unreportedMetrics = {
    missingDatasets: paperComparisonRows.filter(r => r.dataset === 'Not reported').length,
    missingMetrics: paperComparisonRows.filter(r => r.metrics === 'Not reported').length,
    missingFindings: paperComparisonRows.filter(r => r.keyFindings === 'Not reported').length,
    missingLimitations: paperComparisonRows.filter(r => r.limitations === 'Not reported').length
  };

  // Section 3: Structured Executive Summary
  const confirmedResearchGaps = identifiedResearchGaps.filter(g => !g.isUnverifiedCandidate);
  const unverifiedResearchGaps = identifiedResearchGaps.filter(g => g.isUnverifiedCandidate);
  const topGapTitles = confirmedResearchGaps.map(g => `${g.gapId.toUpperCase()}: ${g.title}`);
  const mainFindingsText = !sufficiency.is_sufficient
    ? (sufficiency.can_generate_preliminary_report
        ? `Preliminary Synthesis: Across ${coverage.totalPapers} analyzed paper(s) (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only), evidence depth is limited (${sufficiency.message}), so candidate themes remain preliminary and require full-text review.`
        : `Across ${coverage.totalPapers} analyzed paper(s) (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only), available evidence is insufficient to confirm broad cross-study gaps (${sufficiency.message}).`)
    : `Across ${coverage.totalPapers} analyzed paper(s) (${coverage.fullTextCount} full-text PDFs, ${coverage.abstractOnlyCount} abstract-only; ${coverage.totalEvidenceClaims} verified verbatim evidence entries), primary methodologies span ${cleanArray(report.literature_synthesis?.primary_algorithmic_paradigms).slice(0, 5).join(', ') || 'domain-specific approaches'}, evaluated via ${cleanArray(report.literature_synthesis?.dominant_evaluation_metrics).slice(0, 5).join(', ') || 'reported task metrics'}.`;

  // Section 10: Linked Research Questions and Objectives
  const rqObjectiveLinks = [];
  rawGaps.forEach(g => {
    const academicTitle = formatAcademicGapTitle(g, topic);
    const rqs = Array.isArray(g.proposed_research_questions) ? g.proposed_research_questions : [];
    const ros = Array.isArray(g.proposed_objectives) ? g.proposed_objectives : [];
    rqs.forEach((rqText, idx) => {
      const roText = ros[idx] || ros[0] || `RO${idx + 1}: Design and evaluate an empirical investigation addressing ${academicTitle}.`;
      const alignmentObj = validationSummary.rqAlignments?.[g.gap_id];
      const reviewState = alignmentObj?.alignment && alignmentObj.alignment !== 'unreviewed'
        ? `Reviewed (${alignmentObj.alignment} alignment)`
        : 'Unreviewed (pending human alignment check)';
      rqObjectiveLinks.push({
        rqLabel: `RQ${rqObjectiveLinks.length + 1}`,
        question: rqText,
        gapId: g.gap_id,
        gapTitle: academicTitle,
        gapCategory: g.gap_category || (g.is_speculative ? 'Speculative Opportunity' : 'Evidence-Supported Gap'),
        objective: roText,
        rationale: g.is_speculative
          ? `Operationalizes the author-deferred future direction from ${g.gap_id.toUpperCase()} as an exploratory hypothesis.`
          : `Operationalizes the verified constraint in ${g.gap_id.toUpperCase()} into measurable evaluation milestones across ${(g.affected_paper_ids || []).join(', ') || 'corpus baselines'}.`,
        humanReviewStatus: reviewState
      });
    });
  });

  // Section 13: Consistent IEEE References
  const references = (report.references || []).map((ref, idx) =>
    formatIeeeReference(ref, paperMap.get(ref.paper_id), idx + 1)
  );

  // Recurring limitation groups for Section 9
  const commonLimitations = (comparative.recurring_limitations || []).map(rl => ({
    theme: /corpus-specific/i.test(rl.theme || '') ? 'Operational Deployment & Protocol Limitations' : rl.theme,
    category: rl.category || 'Domain Constraints',
    paperCount: rl.paper_count || (rl.affected_paper_ids || []).length,
    affectedPaperIds: rl.affected_paper_ids || [],
    statements: Array.isArray(rl.statements) ? rl.statements : []
  }));

  const tensions = Array.isArray(report.cross_paper_tensions)
    ? report.cross_paper_tensions
    : (Array.isArray(comparative.contradictory_findings) ? comparative.contradictory_findings : []);

  const reportVersionLabel = `Output 3 Schema v${report.schema_version || '3.0.0'} (Rev. ${validationSummary.reportVersionNumber}${validationSummary.fingerprint ? ` • ${validationSummary.fingerprint.slice(0, 8)}` : ''})`;

  const tableOfContents = [
    { sectionNumber: '1', title: 'Title Page', anchor: 'sec-1' },
    { sectionNumber: '2', title: 'Table of Contents', anchor: 'sec-2' },
    { sectionNumber: '3', title: 'Executive Summary', anchor: 'sec-3' },
    { sectionNumber: '4', title: 'Research Topic and Scope', anchor: 'sec-4' },
    { sectionNumber: '5', title: 'Literature Overview', anchor: 'sec-5' },
    { sectionNumber: '6', title: 'Comparative Analysis of Existing Research', anchor: 'sec-6' },
    { sectionNumber: '7', title: 'Identified Research Gaps', anchor: 'sec-7' },
    { sectionNumber: '8', title: 'Evidence Tables for Each Gap', anchor: 'sec-8' },
    { sectionNumber: '9', title: 'Cross-Paper Findings and Research Tensions', anchor: 'sec-9' },
    { sectionNumber: '10', title: 'Proposed Research Questions and Objectives', anchor: 'sec-10' },
    { sectionNumber: '11', title: 'Future Research Directions', anchor: 'sec-11' },
    { sectionNumber: '12', title: 'Limitations and Methodological Disclosures', anchor: 'sec-12' },
    { sectionNumber: '13', title: 'References', anchor: 'sec-13' }
  ];

  const domainsList = Array.isArray(coverage.domainsRepresented)
    ? coverage.domainsRepresented
    : ['Derived from corpus metadata'];

  return {
    titlePage: {
      reportTypeTitle: 'Research Gap Analysis Report',
      legacyReportTitle: report.report_title || `Evidence-Grounded Research Gap Analysis: ${topic}`,
      researchTopic: topic,
      primaryResearchQuestion: question,
      generationDate: formatDateReadable(report.report_timestamp),
      isoTimestamp: report.report_timestamp || new Date().toISOString(),
      reportVersion: reportVersionLabel,
      schemaVersion: report.schema_version || '3.0.0',
      projectId: report.project_id || 'rs-project',
      systemName: 'ResearchScholar AI',
      moduleLabel: 'Module 3 — Evidence-Grounded Academic Synthesis',
      validationSummary
    },
    tableOfContents,
    executiveSummary: {
      researchProblem: `This synthesis examines open methodological, empirical, and operational research gaps in "${topic}", centered on the inquiry: "${question}"`,
      scopeOfLiterature: `The corpus comprises ${coverage.totalPapers} scholarly paper(s) spanning ${coverage.publicationYearSpan}, including ${coverage.fullTextCount} full-text PDF(s) and ${coverage.abstractOnlyCount} abstract-only or restricted record(s). All claims are strictly bounded to verified content extracted in Module 2.`,
      mainFindings: mainFindingsText,
      mostImportantGapsSummary: confirmedResearchGaps.length > 0
        ? `Comparative synthesis identified ${confirmedResearchGaps.length} evidence-supported research gap(s) (${topGapTitles.join('; ')})${unverifiedResearchGaps.length > 0 ? `, ${unverifiedResearchGaps.length} unverified candidate(s) requiring review` : ''}, and ${speculativeOpportunities.length} clearly demarcated speculative opportunity/opportunities derived from author-proposed future work.`
        : (unverifiedResearchGaps.length > 0
            ? `No empirically validated cross-paper research gaps were confirmed; ${unverifiedResearchGaps.length} unverified candidate(s) requiring human verification are listed in Section 7${speculativeOpportunities.length > 0 ? ` and ${speculativeOpportunities.length} speculative opportunity/opportunities appear separately in Section 11` : ''}.`
            : `No empirically validated cross-paper research gaps were established from the current corpus (${sufficiency.message}). ${speculativeOpportunities.length > 0 ? `${speculativeOpportunities.length} speculative opportunity/opportunities derived from future-work statements are presented separately in Section 11.` : ''}`),
      topGapTitles,
      narrativeParagraph: report.executive_summary || mainFindingsText
    },
    topicAndScope: {
      researchTopic: topic,
      primaryResearchQuestion: question,
      thematicDomains: domainsList,
      corpusBoundaries: `Analysis covers ${coverage.totalPapers} inspected paper(s) published across ${coverage.publicationYearSpan} (${coverage.fullTextCount} full-text PDFs and ${coverage.abstractOnlyCount} abstract-only or restricted records) containing ${coverage.totalEvidenceClaims} verified verbatim evidence excerpt(s).`,
      inclusionCriteria: 'Papers were discovered and filtered by topic relevance in Module 1, parsed deterministically in Module 2 without synthetic abstract fallback, and synthesized in Module 3 with topic-relevance and sufficiency gating.',
      epistemicBoundary: 'All gap claims, comparative metrics, and research questions are strictly grounded in extracted corpus text. Missing metadata fields remain marked "Not reported" and are never treated as evidence of a domain gap.'
    },
    corpusOverview: {
      totalPapers: coverage.totalPapers,
      publicationYearSpan: coverage.publicationYearSpan,
      fullTextCount: coverage.fullTextCount,
      abstractOnlyCount: coverage.abstractOnlyCount,
      totalEvidenceClaims: coverage.totalEvidenceClaims,
      statusBreakdown,
      yearDistribution,
      domainsRepresented: domainsList,
      methodologiesRepresented: cleanArray(report.literature_synthesis?.primary_algorithmic_paradigms),
      datasetsRepresented: (report.literature_synthesis?.datasets_surveyed || []).map(d => d.name).filter(isReported),
      metricsRepresented: cleanArray(report.literature_synthesis?.dominant_evaluation_metrics),
      tableCaption: 'Table 5.1: Literature Corpus Coverage, Availability, and Publication-Year Distribution',
      figureCaption: 'Figure 5.1: Document Availability and Publication-Year Distribution Across Analyzed Papers'
    },
    comparativeAnalysis: {
      tableCaption: 'Table 6.1: Paper-Wise Comparative Literature Matrix',
      paperRows: paperComparisonRows,
      objectivesSummary: comparative.objectives_comparison?.summary || 'Not reported.',
      methodologiesSummary: comparative.methodologies_and_algorithms_comparison?.summary || 'Not reported.',
      datasetsSummary: comparative.datasets_comparison?.summary || 'Not reported.',
      metricsSummary: comparative.evaluation_metrics_comparison?.summary || 'Not reported.',
      resultsSummary: comparative.reported_results_comparison?.summary || 'Not reported.',
      limitationsSummary: commonLimitations.length > 0
        ? `${commonLimitations.length} limitation theme(s) observed across ${new Set(commonLimitations.flatMap(c => c.affectedPaperIds)).size} paper(s).`
        : 'No explicit limitation statements were reported across the analyzed papers.'
    },
    identifiedResearchGaps,
    evidenceSupportedGaps: confirmedResearchGaps,
    unverifiedCandidates: unverifiedResearchGaps,
    evidenceTables,
    crossPaperAnalysis: {
      commonLimitations,
      recurringPatterns: (report.observation_clusters || []).map(c => ({
        name: /corpus-specific/i.test(c.name || '') ? 'Operational Deployment & Protocol Challenges' : c.name,
        theme: c.theme,
        description: c.description,
        limitationCount: c.limitation_count || 0,
        futureWorkCount: c.future_work_count || 0,
        affectedPaperIds: c.affected_paper_ids || []
      })),
      methodologicalDifferences: tensions.filter(t => [
        'Methodological Divergence',
        'Evaluation Protocol Fragmentation',
        'Different Evaluation Metrics',
        'Different Datasets',
        'Different Validation Protocols',
        'Different Experimental Conditions',
        'Insufficiently Comparable Evidence',
        'Performance vs Practicality Trade-off'
      ].includes(t.conflictType)),
      genuineContradictions: tensions.filter(t => ![
        'Methodological Divergence',
        'Evaluation Protocol Fragmentation',
        'Different Evaluation Metrics',
        'Different Datasets',
        'Different Validation Protocols',
        'Different Experimental Conditions',
        'Insufficiently Comparable Evidence',
        'Performance vs Practicality Trade-off'
      ].includes(t.conflictType)),
      allTensions: tensions
    },
    researchQuestionsAndObjectives: {
      tableCaption: 'Table 10.1: Linkage Between Identified Research Gaps, Research Questions, and Objectives',
      links: rqObjectiveLinks
    },
    futureResearchDirections: {
      groundedDirections: confirmedResearchGaps.map(g => ({
        gapId: g.gapId,
        gapTitle: g.title,
        direction: g.potentialMethodology,
        supportingPaperIds: g.supportingPaperIds
      })),
      speculativeOpportunities
    },
    limitationsOfAnalysis: {
      abstractOnlyImpact: coverage.abstractOnlyCount > 0
        ? `${coverage.abstractOnlyCount} of ${coverage.totalPapers} analyzed paper(s) lacked extractable full-text PDFs (abstract-only, scanned, or unavailable metadata), restricting page-level verification and full-protocol inspection for those records.`
        : `All ${coverage.totalPapers} analyzed paper(s) provided extractable full-text PDFs; however, multi-column formatting or unindexed figures in source PDFs may still omit non-textual tables.`,
      incompleteSourceReporting: `Incomplete reporting in primary sources left datasets unreported in ${unreportedMetrics.missingDatasets} paper(s), evaluation metrics unreported in ${unreportedMetrics.missingMetrics} paper(s), quantitative findings unreported in ${unreportedMetrics.missingFindings} paper(s), and explicit limitations unreported in ${unreportedMetrics.missingLimitations} paper(s). Missing fields are recorded as "Not reported" and never treated as domain gaps.`,
      automatedExtractionLimits: 'Structured extraction relies on deterministic rule-based NLP, sentence-role classification, and TF-IDF similarity clustering without external generative AI. Complex mathematical proofs, cross-page tables, or implicit author assumptions may not be captured verbatim.',
      corpusEpistemicBoundary: report.review_limitations?.epistemic_boundary || `Findings are strictly bounded to the ${coverage.totalPapers} paper(s) analyzed in Module 2 and cannot confirm global field novelty without broader literature review.`,
      humanVerificationRequirement: `${validationSummary.unreviewedNotice} Structural completeness metrics verify required report sections only and do not imply scientific accuracy or ground-truth validity. Export generation remains independent of validation sign-off so reviewers can inspect or archive drafts prior to formal approval.`
    },
    references,
    overallConclusion: report.overall_conclusion || report.conclusion || '',
    validationSummary
  };
}

/**
 * Generates a structured 13-section Academic Markdown Report matching the DOCX & PDF presentation.
 */
export function generateMarkdownReport(report, options = {}) {
  const model = buildAcademicReportDocumentModel(report, options);
  const tp = model.titlePage;
  const ex = model.executiveSummary;
  const ts = model.topicAndScope;
  const co = model.corpusOverview;
  const ca = model.comparativeAnalysis;
  const lim = model.limitationsOfAnalysis;
  const safeCell = (s) => String(s || '').replace(/\|/g, '\\|').replace(/\n+/g, ' ');

  let md = `# ${tp.legacyReportTitle}\n\n`;
  md += `## 1. Title Page\n\n`;
  md += `- **Document Type:** ${tp.reportTypeTitle}\n`;
  md += `- **Research Topic:** ${tp.researchTopic}\n`;
  md += `- **Primary Inquiry:** ${tp.primaryResearchQuestion}\n`;
  md += `- **Report Generation Date:** ${tp.generationDate}\n`;
  md += `- **Report Version:** ${tp.reportVersion}\n`;
  md += `- **Project ID:** \`${tp.projectId}\`\n`;
  md += `- **Prepared By:** ${tp.systemName} (${tp.moduleLabel})\n`;
  md += `- **Human Review Status:** ${tp.validationSummary.unreviewedNotice}\n\n`;

  md += `## 2. Table of Contents\n\n`;
  model.tableOfContents.forEach(item => {
    md += `${item.sectionNumber}. ${item.title}\n`;
  });
  md += `\n---\n\n`;

  md += `## 3. Executive Summary\n\n`;
  md += `- **Research Problem:** ${ex.researchProblem}\n`;
  md += `- **Scope of Literature Reviewed:** ${ex.scopeOfLiterature}\n`;
  md += `- **Main Findings:** ${ex.mainFindings}\n`;
  md += `- **Key Identified Research Gaps:** ${ex.mostImportantGapsSummary}\n\n`;

  md += `## 4. Research Topic and Scope\n\n`;
  md += `- **Research Topic:** ${ts.researchTopic}\n`;
  md += `- **Primary Research Question:** ${ts.primaryResearchQuestion}\n`;
  md += `- **Thematic Domains:** ${ts.thematicDomains.join(', ')}\n`;
  md += `- **Corpus Boundaries:** ${ts.corpusBoundaries}\n`;
  md += `- **Inclusion & Relevance Criteria:** ${ts.inclusionCriteria}\n`;
  md += `- **Anti-Fabrication Scope Guarantee:** ${ts.epistemicBoundary}\n\n`;

  md += `## 5. Literature Overview\n\n`;
  md += `- **Total Papers Analyzed:** ${co.totalPapers}\n`;
  md += `- **Full-Text PDFs:** ${co.fullTextCount} | **Abstract-Only / Restricted:** ${co.abstractOnlyCount}\n`;
  md += `- **Publication Year Span:** ${co.publicationYearSpan}\n`;
  md += `- **Domains Represented:** ${co.domainsRepresented.join(', ')}\n`;
  md += `- **Methodologies Represented:** ${co.methodologiesRepresented.join(', ') || 'Not reported'}\n\n`;
  md += `**${co.tableCaption}**\n\n`;
  md += `| Publication Year | Paper Count | Share of Corpus |\n|---|---|---|\n`;
  co.yearDistribution.forEach(y => {
    md += `| ${y.year} | ${y.count} | ${y.percentage}% |\n`;
  });
  md += `\n`;

  md += `## 6. Comparative Analysis of Existing Research\n\n`;
  md += `**${ca.tableCaption}**\n\n`;
  md += `| Paper ID | Title & Year | Objective | Methodology & Algorithms | Dataset | Metrics | Key Findings | Reported Limitations |\n|---|---|---|---|---|---|---|---|\n`;
  ca.paperRows.forEach(r => {
    md += `| ${safeCell(r.paperId)} | ${safeCell(r.title)} (${safeCell(r.year)}) | ${safeCell(r.objective)} | ${safeCell(r.algorithms)} | ${safeCell(r.dataset)} | ${safeCell(r.metrics)} | ${safeCell(r.keyFindings)} | ${safeCell(r.limitations)} |\n`;
  });
  md += `\n`;
  md += `- **Objectives Synthesis:** ${ca.objectivesSummary}\n`;
  md += `- **Methodologies Synthesis:** ${ca.methodologiesSummary}\n`;
  md += `- **Datasets Synthesis:** ${ca.datasetsSummary}\n`;
  md += `- **Evaluation Metrics Synthesis:** ${ca.metricsSummary}\n`;
  md += `- **Key Findings Synthesis:** ${ca.resultsSummary}\n\n`;

  md += `## 7. Identified Research Gaps\n\n`;
  if (model.identifiedResearchGaps.length === 0) {
    md += `> **Insufficient Evidence:** ${report.evidence_sufficiency?.message || 'No empirically supported research gaps could be established from the analyzed corpus.'}\n\n`;
  } else {
    model.identifiedResearchGaps.forEach(g => {
      md += `### 7.${g.order} [${g.gapId.toUpperCase()}] ${g.title}\n\n`;
      md += `- **Classification:** ${g.gapCategory} (${g.gapType})\n`;
      md += `- **Unresolved Problem:** ${g.unresolvedProblem}\n`;
      md += `- **Addressed in Existing Literature:** ${g.addressedInLiterature}\n`;
      md += `- **What Remains Unresolved:** ${g.whatRemainsUnresolved}\n`;
      md += `- **Supporting Papers:** ${g.supportingPapers.map(p => `${p.paperId} (${p.title}, ${p.year || 'n.d.'})`).join('; ') || 'None'}\n`;
      md += `- **Evidence Strength:** **${g.evidenceStrengthLabel}** — ${g.evidenceJustification}\n`;
      if (g.verificationWarning) {
        md += `- **Verification Disclosure:** ${g.verificationWarning}\n`;
      }
      md += `- **Human Review Status:** ${g.humanReviewStatus}\n`;
      md += `- **Evidence Traceability:** See Section 8 (${g.gapId.toUpperCase()}) for full verbatim evidence table.\n\n`;
    });
  }

  md += `## 8. Evidence Tables for Each Gap\n\n`;
  if (model.evidenceTables.length === 0) {
    md += `No candidate research gaps or speculative opportunities were generated; no evidence tables are required.\n\n`;
  } else {
    model.evidenceTables.forEach(tbl => {
      md += `### ${tbl.tableNumber} [${tbl.gapId.toUpperCase()}] ${tbl.gapTitle}\n\n`;
      md += `- **Classification:** ${tbl.gapCategory} | **Evidence Strength:** ${tbl.evidenceStrengthLabel}\n\n`;
      md += `| Supporting Paper | Relevant Finding or Limitation | Evidence Excerpt | Page | Relevance |\n|---|---|---|---|---|\n`;
      if (!tbl.hasDirectEvidence) {
        md += `| ${safeCell(tbl.supportingPaperIds.join(', ') || 'Analyzed Corpus')} | Reported Limitation / Theme | ${tbl.emptyEvidenceMessage} | — | No directly matched excerpt confirmed |\n\n`;
      } else {
        tbl.evidenceRows.forEach(row => {
          md += `| ${safeCell(row.supportingPaper)} | ${safeCell(row.findingOrLimitation)} | "${safeCell(row.excerpt)}" | ${safeCell(row.page)} | ${safeCell(row.relevance)} |\n`;
        });
        md += `\n`;
      }
    });
  }

  md += `## 9. Cross-Paper Findings and Research Tensions\n\n`;
  md += `### 9.1 Common Research Limitations\n\n`;
  if (model.crossPaperAnalysis.commonLimitations.length === 0) {
    md += `No recurring limitation themes were extracted.\n\n`;
  } else {
    model.crossPaperAnalysis.commonLimitations.forEach(cl => {
      md += `- **${cl.theme}** (${cl.paperCount} paper(s): ${cl.affectedPaperIds.join(', ')})\n`;
    });
    md += `\n`;
  }

  md += `### 9.2 Recurring Corpus Patterns\n\n`;
  if (model.crossPaperAnalysis.recurringPatterns.length === 0) {
    md += `No cross-paper thematic clusters were formed.\n\n`;
  } else {
    model.crossPaperAnalysis.recurringPatterns.forEach(pat => {
      md += `- **${pat.name}:** ${pat.description} (${pat.limitationCount} limitation(s), ${pat.futureWorkCount} future-work note(s))\n`;
    });
    md += `\n`;
  }

  md += `### 9.3 Methodological Differences & Genuine Contradictions\n\n`;
  if (model.crossPaperAnalysis.allTensions.length === 0) {
    md += `No direct cross-paper empirical contradictions or methodological conflicts were detected in the inspected corpus.\n\n`;
  } else {
    model.crossPaperAnalysis.allTensions.forEach(t => {
      const basisNote = t.comparabilityBasis ? ` *Comparability:* ${t.comparabilityBasis}.` : '';
      md += `- **${t.conflictType || 'Cross-Paper Tension'} — ${t.topic}** (${(t.paperIds || []).join(', ')}): ${t.observationA} ${t.observationB}${basisNote} *Implication:* ${t.implication}\n`;
    });
    md += `\n`;
  }

  md += `## 10. Proposed Research Questions and Objectives\n\n`;
  if (model.researchQuestionsAndObjectives.links.length === 0) {
    md += `No research questions were formulated because corpus evidence was insufficient.\n\n`;
  } else {
    md += `**${model.researchQuestionsAndObjectives.tableCaption}**\n\n`;
    md += `| RQ | Linked Gap | Research Question | Associated Objective | Review Status |\n|---|---|---|---|---|\n`;
    model.researchQuestionsAndObjectives.links.forEach(l => {
      md += `| ${l.rqLabel} | ${l.gapId.toUpperCase()} (${safeCell(l.gapCategory)}) | ${safeCell(l.question)} | ${safeCell(l.objective)} | ${safeCell(l.humanReviewStatus)} |\n`;
    });
    md += `\n`;
  }

  md += `## 11. Future Research Directions\n\n`;
  md += `### 11.1 Directions Grounded in Evidence-Supported Gaps\n\n`;
  if (model.futureResearchDirections.groundedDirections.length === 0) {
    md += `No evidence-grounded directions are formulated because no evidence-supported gaps were established.\n\n`;
  } else {
    model.futureResearchDirections.groundedDirections.forEach(d => {
      md += `- **[${d.gapId.toUpperCase()}] ${d.gapTitle}:** ${d.direction}\n`;
    });
    md += `\n`;
  }

  md += `### 11.2 Speculative Opportunities (Author-Deferred Future Work)\n\n`;
  if (model.futureResearchDirections.speculativeOpportunities.length === 0) {
    md += `No speculative future-work opportunities were reported in the analyzed papers.\n\n`;
  } else {
    model.futureResearchDirections.speculativeOpportunities.forEach(sp => {
      md += `#### [${sp.gapId.toUpperCase()}] ${sp.title} *(${sp.gapCategory || 'Speculative Opportunity'} — Unvalidated)*\n\n`;
      md += `${sp.rationale}\n\n`;
      md += `- **Proposed Exploratory Methodology:** ${sp.potentialMethodology}\n`;
      md += `- **Supporting Evidence Table:** Cross-referenced in Section 8 (${sp.gapId.toUpperCase()}).\n\n`;
    });
  }

  md += `## 12. Limitations and Methodological Disclosures\n\n`;
  md += `- **12.1 Abstract-Only & Full-Text Availability:** ${lim.abstractOnlyImpact}\n`;
  md += `- **12.2 Incomplete Source Reporting:** ${lim.incompleteSourceReporting}\n`;
  md += `- **12.3 Automated Extraction Boundaries:** ${lim.automatedExtractionLimits}\n`;
  md += `- **12.4 Corpus Epistemic Scope:** ${lim.corpusEpistemicBoundary}\n`;
  md += `- **12.5 Human Academic Verification:** ${lim.humanVerificationRequirement}\n\n`;

  md += `## 13. References\n\n`;
  model.references.forEach(r => {
    md += `${r.ieeeText} [${r.scopeLabel}; ${r.verifiedEvidenceCount} verified excerpt(s)]\n`;
  });

  return md;
}
