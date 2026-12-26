/**
 * ResearchScholar AI — Shared Output 3 Cross-Module Normalizer
 *
 * Bridges Python FastAPI Agent 3 (Output 3 v3.0.0) and JavaScript Module 3 (Output 3 v3.0.0)
 * schemas into a single canonical representation without fabricating missing metadata or conflating
 * 3-way gap classifications:
 *   1. Evidence-Supported Gap      (is_speculative = false, supporting_evidence.length > 0)
 *   2. Unverified Candidate        (is_speculative = false, supporting_evidence.length === 0)
 *   3. Speculative Opportunity     (is_speculative = true,  author-deferred future work)
 */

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

function isNonEmptyReported(value) {
  if (value === null || value === undefined) return false;
  if (typeof value !== 'string') return Boolean(value);
  const norm = value.trim().toLowerCase();
  if (!norm || SENTINEL_VALUES.has(norm)) return false;
  if (norm.startsWith('not reported')) return false;
  return true;
}

function cleanStringList(arr) {
  if (!Array.isArray(arr)) return [];
  return arr
    .map(item => (typeof item === 'string' ? item.trim() : ''))
    .filter(isNonEmptyReported);
}

function normalizeYearValue(yearVal) {
  if (typeof yearVal === 'number' && Number.isFinite(yearVal) && yearVal > 1900) {
    return Math.trunc(yearVal);
  }
  if (typeof yearVal === 'string' && /^\d{4}$/.test(yearVal.trim())) {
    const parsed = Number(yearVal.trim());
    if (parsed > 1900) return parsed;
  }
  return null;
}

export function isSpeculativeGap(gap) {
  if (!gap || typeof gap !== 'object') return false;
  if (gap.gap_category === 'Unverified Candidate (Requires Review)') return false;
  if (gap.gap_category === 'Speculative Opportunity') return true;
  if (gap.is_speculative === true) return true;
  if (gap.evidence_strength === 'speculative') return true;
  return false;
}

export function isUnverifiedCandidateGap(gap) {
  if (!gap || typeof gap !== 'object') return false;
  if (isSpeculativeGap(gap)) return false;
  if (gap.gap_category === 'Unverified Candidate (Requires Review)') return true;
  const evList = Array.isArray(gap.supporting_evidence) ? gap.supporting_evidence : [];
  return evList.length === 0;
}

export function isEvidenceSupportedGap(gap) {
  if (!gap || typeof gap !== 'object') return false;
  return !isSpeculativeGap(gap) && !isUnverifiedCandidateGap(gap);
}

export function normalizeGapRecord(gap, index = 0, paperTitleMap = new Map()) {
  const g = gap && typeof gap === 'object' ? gap : {};
  const gapId = g.gap_id || `gap-${String(index + 1).padStart(3, '0')}`;
  const rawEvidence = Array.isArray(g.supporting_evidence)
    ? g.supporting_evidence.filter(ev => ev && isNonEmptyReported(ev.excerpt))
    : [];

  const spec = isSpeculativeGap(g);
  const unverified = g.gap_category === 'Unverified Candidate (Requires Review)' || (!spec && rawEvidence.length === 0);
  const gapCategory = spec
    ? 'Speculative Opportunity'
    : (unverified ? 'Unverified Candidate (Requires Review)' : 'Evidence-Supported Gap');

  const rawPaperIds = Array.isArray(g.affected_paper_ids) && g.affected_paper_ids.length > 0
    ? g.affected_paper_ids
    : (Array.isArray(g.supporting_papers) ? g.supporting_papers.map(sp => (typeof sp === 'string' ? sp : sp?.paper_id)) : []);
  const affectedPaperIds = Array.from(new Set(rawPaperIds.filter(Boolean)));

  const supportingPapers = (Array.isArray(g.supporting_papers) ? g.supporting_papers : [])
    .map(sp => {
      if (typeof sp === 'string') {
        return { paper_id: sp, title: paperTitleMap.get(sp) || sp, year: null };
      }
      if (!sp || !sp.paper_id) return null;
      return {
        ...sp,
        title: sp.title || paperTitleMap.get(sp.paper_id) || sp.paper_id,
        year: normalizeYearValue(sp.year)
      };
    })
    .filter(Boolean);

  const normalizedSupportingPapers = supportingPapers.length > 0
    ? supportingPapers
    : affectedPaperIds.map(pid => ({
        paper_id: pid,
        title: paperTitleMap.get(pid) || pid,
        year: null
      }));

  const normalizedEvidence = rawEvidence.map(ev => ({
    ...ev,
    paper_id: ev.paper_id || affectedPaperIds[0] || 'unknown',
    paper_title: ev.paper_title || paperTitleMap.get(ev.paper_id) || ev.paper_id || 'Unknown Paper',
    finding: ev.finding || 'Limitations',
    excerpt: String(ev.excerpt).trim(),
    page: typeof ev.page === 'number' && ev.page > 0 ? ev.page : null,
    section: ev.section || (typeof ev.page === 'number' && ev.page > 0 ? 'Body' : 'Abstract'),
    verification_status: ev.verification_status || (typeof ev.page === 'number' && ev.page > 0 ? 'full_text_verified' : 'abstract_only')
  }));

  const strengthCode = spec
    ? 'speculative'
    : (unverified ? 'weak' : (g.evidence_strength || 'moderate'));
  const defaultStrengthLabelMap = {
    strong: 'Strong evidence',
    moderate: 'Moderate evidence',
    weak: 'Limited evidence',
    speculative: 'Speculative opportunity'
  };
  const strengthLabel = g.evidence_strength_label || defaultStrengthLabelMap[strengthCode] || 'Limited evidence';

  const verificationWarning = g.verification_warning || (
    unverified
      ? 'No directly matched supporting excerpt was confirmed in the analyzed evidence ledger; demoted from Evidence-Supported Gap to Unverified Candidate requiring human review.'
      : null
  );

  const potentialMethodology = g.potential_methodology || g.future_research_direction || 'Not reported';
  const futureDirections = Array.isArray(g.future_directions) && g.future_directions.length > 0
    ? g.future_directions
    : (isNonEmptyReported(g.future_research_direction) ? [g.future_research_direction] : []);

  return {
    ...g,
    gap_id: gapId,
    title: g.title || `Research Gap ${index + 1}`,
    gap_type: g.gap_type || (spec ? 'Future Trajectory / Exploratory' : 'Empirical / Methodological'),
    is_speculative: spec,
    gap_category: gapCategory,
    requires_human_review: g.requires_human_review !== undefined ? Boolean(g.requires_human_review) : true,
    description: g.description || g.summary || '',
    summary: g.summary || g.description || '',
    affected_paper_ids: affectedPaperIds,
    supporting_papers: normalizedSupportingPapers,
    supporting_evidence: normalizedEvidence,
    relevant_limitations: Array.isArray(g.relevant_limitations) ? g.relevant_limitations : [],
    evidence_strength: strengthCode,
    evidence_strength_label: strengthLabel,
    evidence_strength_rationale: g.evidence_strength_rationale || (
      spec
        ? 'Synthesized from author-proposed future directions; empirical validation has not been conducted.'
        : (unverified ? '0 directly matched relevant evidence excerpts verified.' : 'Grounded in corpus evidence.')
    ),
    potential_methodology: potentialMethodology,
    future_research_direction: g.future_research_direction || futureDirections[0] || potentialMethodology,
    future_directions: futureDirections,
    proposed_research_questions: Array.isArray(g.proposed_research_questions) ? g.proposed_research_questions : [],
    proposed_objectives: Array.isArray(g.proposed_objectives) ? g.proposed_objectives : [],
    verification_warning: verificationWarning
  };
}

function normalizeTensionEntry(t, index = 0) {
  if (typeof t === 'string') {
    return {
      id: `tension-${index + 1}`,
      conflictType: 'Cross-Paper Tension',
      conflict_type: 'Cross-Paper Tension',
      topic: 'Cross-Paper Finding',
      paperIds: [],
      paper_ids: [],
      observationA: t,
      observation_a: t,
      observationB: '',
      observation_b: '',
      comparabilityBasis: '',
      comparability_basis: '',
      implication: t
    };
  }
  const obj = t && typeof t === 'object' ? t : {};
  const paperIds = Array.from(new Set((obj.paperIds || obj.paper_ids || []).filter(Boolean)));
  const conflictType = obj.conflictType || obj.conflict_type || 'Cross-Paper Tension';
  const observationA = obj.observationA || obj.observation_a || '';
  const observationB = obj.observationB || obj.observation_b || '';
  const comparabilityBasis = obj.comparabilityBasis || obj.comparability_basis || '';
  return {
    ...obj,
    id: obj.id || `tension-${index + 1}`,
    conflictType,
    conflict_type: conflictType,
    topic: obj.topic || 'Cross-Paper Comparison',
    paperIds,
    paper_ids: paperIds,
    observationA,
    observation_a: observationA,
    observationB,
    observation_b: observationB,
    comparabilityBasis,
    comparability_basis: comparabilityBasis,
    implication: obj.implication || ''
  };
}

export function normalizeOutput3Report(rawReport, output2Data = null) {
  if (!rawReport || typeof rawReport !== 'object') return null;

  const out2Analyses = Array.isArray(output2Data?.analyses)
    ? output2Data.analyses
    : (Array.isArray(output2Data?.papers) ? output2Data.papers : []);
  const out2Map = new Map(out2Analyses.filter(p => p?.paper_id).map(p => [p.paper_id, p]));

  const rawPapers = Array.isArray(rawReport.papers_analysed) && rawReport.papers_analysed.length > 0
    ? rawReport.papers_analysed
    : (Array.isArray(rawReport.paper_comparison_matrix) ? rawReport.paper_comparison_matrix : []);

  const papersAnalysed = rawPapers.map(p => {
    const o2 = out2Map.get(p?.paper_id);
    const methodologyText = isNonEmptyReported(p?.methodology_summary)
      ? p.methodology_summary
      : (isNonEmptyReported(p?.methodology) ? p.methodology : (isNonEmptyReported(o2?.methodology) ? o2.methodology : 'Not reported'));
    const algs = cleanStringList(p?.key_algorithms || p?.algorithms || o2?.algorithms);
    const metrics = cleanStringList(p?.evaluation_metrics || p?.metrics || o2?.evaluation_metrics || o2?.metrics);
    const primaryDataset = isNonEmptyReported(p?.primary_dataset)
      ? p.primary_dataset
      : (isNonEmptyReported(o2?.dataset?.name) ? o2.dataset.name : (cleanStringList(o2?.datasets)[0] || 'Not reported'));
    const yearVal = normalizeYearValue(p?.year ?? o2?.year);
    const limsCount = p?.reported_limitations_count !== undefined && p?.reported_limitations_count !== null
      ? p.reported_limitations_count
      : cleanStringList(o2?.limitations).length;

    return {
      ...p,
      paper_id: p?.paper_id,
      title: p?.title || o2?.title || 'Untitled Paper',
      authors: Array.isArray(p?.authors) ? p.authors : (Array.isArray(o2?.authors) ? o2.authors : []),
      year: yearVal,
      venue: p?.venue || o2?.venue || null,
      doi: p?.doi || o2?.doi || null,
      document_status: p?.document_status || o2?.document_status || 'unknown',
      objective: isNonEmptyReported(p?.objective) ? p.objective : (isNonEmptyReported(o2?.objective) ? o2.objective : 'Not reported'),
      methodology: methodologyText,
      methodology_summary: methodologyText,
      key_algorithms: algs,
      algorithms: algs,
      primary_dataset: primaryDataset,
      evaluation_metrics: metrics,
      metrics,
      reported_performance: isNonEmptyReported(p?.reported_performance)
        ? p.reported_performance
        : (isNonEmptyReported(o2?.reported_performance) ? o2.reported_performance : 'Not reported'),
      reported_limitations_count: limsCount
    };
  });

  const paperTitleMap = new Map(papersAnalysed.filter(p => p.paper_id).map(p => [p.paper_id, p.title]));

  const rawGapSource = Array.isArray(rawReport.candidate_research_gaps)
    ? rawReport.candidate_research_gaps
    : (Array.isArray(rawReport.identified_research_gaps)
        ? rawReport.identified_research_gaps
        : (Array.isArray(rawReport.candidate_gaps) ? rawReport.candidate_gaps : []));

  const seenGapIds = new Set();
  const normalizedGaps = [];
  rawGapSource.forEach((g, idx) => {
    const normG = normalizeGapRecord(g, idx, paperTitleMap);
    if (!seenGapIds.has(normG.gap_id)) {
      seenGapIds.add(normG.gap_id);
      normalizedGaps.push(normG);
    }
  });

  const evidenceSupportedGaps = normalizedGaps.filter(isEvidenceSupportedGap);
  const unverifiedCandidates = normalizedGaps.filter(isUnverifiedCandidateGap);
  const speculativeOpportunities = normalizedGaps.filter(isSpeculativeGap);

  const strengthCounts = { strong: 0, moderate: 0, weak: 0, speculative: 0 };
  normalizedGaps.forEach(g => {
    const code = g.evidence_strength || (g.is_speculative ? 'speculative' : 'weak');
    strengthCounts[code] = (strengthCounts[code] || 0) + 1;
  });

  // Deduplicated supporting evidence ledger preserving ALL linked_gap_ids
  const ledgerMap = new Map();
  const supportingEvidenceLedger = [];
  const registerEvidence = (ev, fallbackGapId = null) => {
    if (!ev || !isNonEmptyReported(ev.excerpt)) return;
    const pid = ev.paper_id || 'unknown';
    const key = `${pid}::${String(ev.excerpt).trim().slice(0, 80).toLowerCase()}`;
    const gapIdsToAdd = [];
    if (Array.isArray(ev.linked_gap_ids)) gapIdsToAdd.push(...ev.linked_gap_ids.filter(Boolean));
    if (ev.gap_id) gapIdsToAdd.push(ev.gap_id);
    if (fallbackGapId) gapIdsToAdd.push(fallbackGapId);

    if (!ledgerMap.has(key)) {
      const uniqueGapIds = Array.from(new Set(gapIdsToAdd));
      const entry = {
        ...ev,
        paper_id: pid,
        paper_title: ev.paper_title || paperTitleMap.get(pid) || pid,
        gap_id: ev.gap_id || uniqueGapIds[0] || null,
        linked_gap_ids: uniqueGapIds
      };
      ledgerMap.set(key, entry);
      supportingEvidenceLedger.push(entry);
    } else {
      const existing = ledgerMap.get(key);
      gapIdsToAdd.forEach(gid => {
        if (gid && !existing.linked_gap_ids.includes(gid)) {
          existing.linked_gap_ids.push(gid);
        }
      });
    }
  };
  normalizedGaps.forEach(g => {
    (g.supporting_evidence || []).forEach(ev => registerEvidence(ev, g.gap_id));
  });
  (Array.isArray(rawReport.supporting_evidence) ? rawReport.supporting_evidence : []).forEach(ev => registerEvidence(ev));

  // Normalize evidence_strength_ratings (Python Dict -> JS Array)
  let evidenceStrengthRatings = [];
  if (Array.isArray(rawReport.evidence_strength_ratings)) {
    evidenceStrengthRatings = rawReport.evidence_strength_ratings;
  } else if (rawReport.evidence_strength_ratings && typeof rawReport.evidence_strength_ratings === 'object') {
    evidenceStrengthRatings = normalizedGaps.map(g => {
      const dictEntry = rawReport.evidence_strength_ratings[g.gap_id] || {};
      return {
        gap_id: g.gap_id,
        title: g.title,
        rating: g.evidence_strength_label || dictEntry.strength || g.evidence_strength,
        code: dictEntry.strength || g.evidence_strength,
        is_speculative: Boolean(g.is_speculative),
        supporting_paper_count: dictEntry.supporting_paper_count ?? (g.affected_paper_ids || []).length,
        full_text_evidence_count: (g.supporting_evidence || []).filter(e => typeof e.page === 'number' && e.page > 0).length,
        excerpt_count: dictEntry.excerpt_count ?? (g.supporting_evidence || []).length,
        rationale: dictEntry.rationale || g.evidence_strength_rationale
      };
    });
  } else {
    evidenceStrengthRatings = normalizedGaps.map(g => ({
      gap_id: g.gap_id,
      title: g.title,
      rating: g.evidence_strength_label || g.evidence_strength,
      code: g.evidence_strength,
      is_speculative: Boolean(g.is_speculative),
      supporting_paper_count: (g.affected_paper_ids || []).length,
      full_text_evidence_count: (g.supporting_evidence || []).filter(e => typeof e.page === 'number' && e.page > 0).length,
      rationale: g.evidence_strength_rationale
    }));
  }

  // Normalize tensions
  const rawCf = rawReport.comparative_findings && typeof rawReport.comparative_findings === 'object'
    ? rawReport.comparative_findings
    : {};
  const rawTensions = Array.isArray(rawReport.cross_paper_tensions) && rawReport.cross_paper_tensions.length > 0
    ? rawReport.cross_paper_tensions
    : (Array.isArray(rawCf.contradictory_findings) ? rawCf.contradictory_findings : []);
  const normalizedTensions = rawTensions.map(normalizeTensionEntry);

  // Normalize 10-dimension comparative_findings safely without inventing claims
  const allAlgs = Array.from(new Set(papersAnalysed.flatMap(p => p.key_algorithms || [])));
  const allMetrics = Array.from(new Set(papersAnalysed.flatMap(p => p.evaluation_metrics || [])));
  const datasetsReported = papersAnalysed
    .filter(p => isNonEmptyReported(p.primary_dataset))
    .map(p => ({
      paper_id: p.paper_id,
      name: p.primary_dataset,
      domain: out2Map.get(p.paper_id)?.dataset?.domain || 'Not reported'
    }));
  const unreportedDsPapers = papersAnalysed
    .filter(p => !isNonEmptyReported(p.primary_dataset))
    .map(p => p.paper_id);

  const recurringLimitations = (Array.isArray(rawCf.recurring_limitations) ? rawCf.recurring_limitations : []).map(rl => {
    const affected = Array.isArray(rl?.affected_paper_ids) ? rl.affected_paper_ids : [];
    const statements = Array.isArray(rl?.statements) && rl.statements.length > 0
      ? rl.statements
      : affected
          .map(pid => {
            const firstLim = cleanStringList(out2Map.get(pid)?.limitations)[0];
            return firstLim ? { paper_id: pid, text: firstLim } : null;
          })
          .filter(Boolean);
    return {
      ...rl,
      theme: rl?.theme || rl?.name || 'Recurring Limitation',
      paper_count: rl?.paper_count ?? affected.length,
      affected_paper_ids: affected,
      statements
    };
  });

  const methodologicalLimitations = Array.isArray(rawCf.methodological_limitations)
    ? rawCf.methodological_limitations
    : out2Analyses.flatMap(a =>
        cleanStringList(a?.limitations).map(lim => ({
          paper_id: a.paper_id,
          title: a.title,
          limitation: lim
        }))
      );

  const futureResearchOpportunities = Array.isArray(rawCf.future_research_opportunities)
    ? rawCf.future_research_opportunities
    : out2Analyses.flatMap(a =>
        cleanStringList(a?.future_work).map(fw => ({
          paper_id: a.paper_id,
          title: a.title,
          opportunity: fw
        }))
      );

  const comparativeFindings = {
    ...rawCf,
    objectives_comparison: {
      summary: rawCf.objectives_comparison?.summary || 'Not reported',
      per_paper: Array.isArray(rawCf.objectives_comparison?.per_paper)
        ? rawCf.objectives_comparison.per_paper
        : papersAnalysed.map(p => ({ paper_id: p.paper_id, title: p.title, objective: p.objective }))
    },
    methodologies_and_algorithms_comparison: {
      summary: rawCf.methodologies_and_algorithms_comparison?.summary || 'Not reported',
      unique_algorithms: Array.isArray(rawCf.methodologies_and_algorithms_comparison?.unique_algorithms)
        ? rawCf.methodologies_and_algorithms_comparison.unique_algorithms
        : allAlgs,
      per_paper: Array.isArray(rawCf.methodologies_and_algorithms_comparison?.per_paper)
        ? rawCf.methodologies_and_algorithms_comparison.per_paper
        : papersAnalysed.map(p => ({
            paper_id: p.paper_id,
            title: p.title,
            methodology: p.methodology_summary,
            algorithms: p.key_algorithms
          }))
    },
    datasets_comparison: {
      summary: rawCf.datasets_comparison?.summary || 'Not reported',
      datasets_reported: Array.isArray(rawCf.datasets_comparison?.datasets_reported)
        ? rawCf.datasets_comparison.datasets_reported
        : datasetsReported,
      unreported_paper_ids: Array.isArray(rawCf.datasets_comparison?.unreported_paper_ids)
        ? rawCf.datasets_comparison.unreported_paper_ids
        : unreportedDsPapers
    },
    evaluation_metrics_comparison: {
      summary: rawCf.evaluation_metrics_comparison?.summary || 'Not reported',
      unique_metrics: Array.isArray(rawCf.evaluation_metrics_comparison?.unique_metrics)
        ? rawCf.evaluation_metrics_comparison.unique_metrics
        : allMetrics,
      per_paper: Array.isArray(rawCf.evaluation_metrics_comparison?.per_paper)
        ? rawCf.evaluation_metrics_comparison.per_paper
        : papersAnalysed.map(p => ({ paper_id: p.paper_id, title: p.title, metrics: p.evaluation_metrics }))
    },
    reported_results_comparison: {
      summary: rawCf.reported_results_comparison?.summary || 'Not reported',
      per_paper: Array.isArray(rawCf.reported_results_comparison?.per_paper)
        ? rawCf.reported_results_comparison.per_paper
        : papersAnalysed.map(p => ({
            paper_id: p.paper_id,
            title: p.title,
            document_status: p.document_status,
            reported_performance: p.reported_performance,
            reported_results: cleanStringList(out2Map.get(p.paper_id)?.reported_results)
          }))
    },
    recurring_limitations: recurringLimitations,
    contradictory_findings: normalizedTensions,
    underexplored_research_areas: Array.isArray(rawCf.underexplored_research_areas)
      ? rawCf.underexplored_research_areas
      : [],
    methodological_limitations: methodologicalLimitations,
    future_research_opportunities: futureResearchOpportunities
  };

  // Normalize year span ('Not reported' / 'Unspecified' -> 'n.d.')
  const years = papersAnalysed.map(p => p.year).filter(y => typeof y === 'number' && y > 1900);
  const rawSpan = rawReport.corpus_coverage?.publicationYearSpan;
  const spanIsMissing = !rawSpan || /^(?:not reported|unspecified|n\/a|unknown)$/i.test(String(rawSpan).trim());
  const normalizedSpan = spanIsMissing
    ? (years.length > 0 ? `${Math.min(...years)} – ${Math.max(...years)}` : 'n.d.')
    : String(rawSpan).trim();

  const corpusCoverage = {
    totalPapers: rawReport.corpus_coverage?.totalPapers ?? papersAnalysed.length,
    fullTextCount: rawReport.corpus_coverage?.fullTextCount ?? papersAnalysed.filter(p => p.document_status === 'full_text').length,
    abstractOnlyCount: rawReport.corpus_coverage?.abstractOnlyCount ?? papersAnalysed.filter(p => p.document_status !== 'full_text').length,
    totalEvidenceClaims: rawReport.corpus_coverage?.totalEvidenceClaims ?? supportingEvidenceLedger.length,
    publicationYearSpan: normalizedSpan,
    domainsRepresented: Array.isArray(rawReport.corpus_coverage?.domainsRepresented)
      ? rawReport.corpus_coverage.domainsRepresented
      : ['Derived from corpus metadata']
  };

  const proposedFutureMethodology = normalizedGaps.map(g => ({
    gap_id: g.gap_id,
    gap_title: g.title,
    title: g.title,
    potential_methodology: g.potential_methodology,
    methodology: g.potential_methodology
  }));

  const rawScope = rawReport.research_scope && typeof rawReport.research_scope === 'object'
    ? rawReport.research_scope
    : {};
  const rejectedScope = Array.isArray(rawScope.rejected_out_of_scope_candidates)
    ? rawScope.rejected_out_of_scope_candidates
    : (Array.isArray(rawScope.rejected_out_of_scope) ? rawScope.rejected_out_of_scope : []);

  const rqs = normalizedGaps.flatMap(g => g.proposed_research_questions || []);
  const ros = normalizedGaps.flatMap(g => g.proposed_objectives || []);

  return {
    ...rawReport,
    schema_version: rawReport.schema_version || '3.0.0',
    research_topic: rawReport.research_topic || output2Data?.research_topic || 'Academic Research Corpus',
    research_question: rawReport.research_question || output2Data?.research_question || `What evidence-supported research gaps exist in ${rawReport.research_topic || 'this corpus'}?`,
    corpus_coverage: corpusCoverage,
    papers_analysed: papersAnalysed,
    paper_comparison_matrix: papersAnalysed,
    comparative_findings: comparativeFindings,
    cross_paper_tensions: normalizedTensions,
    identified_research_gaps: normalizedGaps,
    candidate_research_gaps: normalizedGaps,
    candidate_gaps: normalizedGaps,
    gap_breakdown: {
      total_gaps: normalizedGaps.length,
      evidence_supported_count: evidenceSupportedGaps.length,
      unverified_candidates_count: unverifiedCandidates.length,
      speculative_count: speculativeOpportunities.length,
      speculative_opportunities_count: speculativeOpportunities.length,
      evidence_strength_counts: strengthCounts
    },
    supporting_evidence: supportingEvidenceLedger,
    evidence_strength_ratings: evidenceStrengthRatings,
    research_questions: rqs.length > 0 ? rqs : (Array.isArray(rawReport.research_questions) ? rawReport.research_questions : []),
    objectives: ros.length > 0 ? ros : (Array.isArray(rawReport.objectives) ? rawReport.objectives : []),
    proposed_future_methodology: proposedFutureMethodology,
    research_scope: {
      ...rawScope,
      rejected_out_of_scope_candidates: rejectedScope,
      rejected_out_of_scope: rejectedScope
    }
  };
}
