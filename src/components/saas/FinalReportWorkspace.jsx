import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  Download,
  FileText,
  Loader2,
  Printer,
  RefreshCw
} from 'lucide-react';
import { filesApi, reportsApi } from '../../services/apiClient.js';
import { isSpeculativeGap, isUnverifiedCandidateGap } from '../../utils/output3Normalizer.js';

function parsePageNumber(rawPage) {
  if (typeof rawPage === 'number' && Number.isFinite(rawPage) && rawPage > 0) return rawPage;
  const m = String(rawPage || '').match(/(\d+)/);
  return m ? Number(m[1]) : 1;
}

function resolvePaperId(ev) {
  if (ev?.paper_id) return String(ev.paper_id).trim();
  const label = String(ev?.supportingPaper || '').trim();
  const m = label.match(/^(P\d+)/i);
  return m ? m[1] : label;
}

export default function FinalReportWorkspace({
  reportId,
  uploadedPdfs = {},
  onPreviewPdf = null,
  onBack,
  showToast = () => {}
}) {
  const [report, setReport] = useState(null);
  const [projectFilesMap, setProjectFilesMap] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [exportingFmt, setExportingFmt] = useState(null);
  const [viewSnapshot, setViewSnapshot] = useState(false);
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    if (!reportId) return;
    let active = true;
    setLoading(true);
    setError(null);
    (async () => {
      try {
        const res = await reportsApi.getReport(reportId, viewSnapshot);
        if (active) {
          setReport(res.report);
          if (res?.report?.project_id) {
            filesApi
              .listFiles(res.report.project_id)
              .then((filesRes) => {
                if (!active) return;
                const nextMap = {};
                for (const f of filesRes?.files || []) {
                  nextMap[f.paper_id] = {
                    id: f.id,
                    paperId: f.paper_id,
                    filename: f.original_filename
                  };
                }
                setProjectFilesMap(nextMap);
              })
              .catch(() => {});
          }
        }
      } catch (err) {
        if (active) setError(err.message || 'Report could not be loaded.');
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [reportId, viewSnapshot, reloadTick]);

  const handleExport = async (fmt) => {
    if (!report) return;
    setExportingFmt(fmt);
    try {
      const ext = fmt === 'bibtex' ? 'bib' : fmt === 'markdown' ? 'md' : fmt;
      await reportsApi.exportReport(
        report.id,
        fmt,
        `ResearchScholar_Report_${report.project_id}.${ext}`,
        viewSnapshot
      );
      showToast(`Downloaded ${ext.toUpperCase()} report.`, 'success');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setExportingFmt(null);
    }
  };

  if (loading) {
    return (
      <div className="max-w-5xl mx-auto px-4 py-16 flex items-center justify-center gap-2 text-xs text-[#4A5D54]">
        <Loader2 className="w-4 h-4 animate-spin text-[#176B50]" />
        <span>Loading 13-section academic report...</span>
      </div>
    );
  }

  if (error || !report) {
    return (
      <div className="max-w-4xl mx-auto px-4 py-10 space-y-4">
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <span>{error || 'Report could not be loaded.'}</span>
          <button
            type="button"
            onClick={() => setReloadTick((t) => t + 1)}
            className="bg-white hover:bg-red-100 border border-red-300 text-red-900 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
        {onBack && (
          <button type="button" onClick={onBack} className="text-xs font-semibold text-[#123D32] hover:underline cursor-pointer">
            Return to Reports
          </button>
        )}
      </div>
    );
  }

  const m = report.document_model || {};
  const tp = m.titlePage || {};
  const toc = m.tableOfContents || [];
  const ex = m.executiveSummary || {};
  const ts = m.topicAndScope || {};
  const co = m.corpusOverview || {};
  const ca = m.comparativeAnalysis || {};
  const gaps = m.identifiedResearchGaps || [];
  const evTables = m.evidenceTables || [];
  const xp = m.crossPaperAnalysis || {};
  const rqo = m.researchQuestionsAndObjectives || {};
  const fd = m.futureResearchDirections || {};
  const lim = m.limitationsOfAnalysis || {};
  const refs = m.references || [];

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Toolbar */}
      <div className="no-print bg-white border border-[#D1DFD6] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {onBack && (
            <button
              type="button"
              onClick={onBack}
              className="text-xs font-semibold text-[#123D32] hover:bg-[#E8F1EA] px-3 py-1.5 rounded-lg flex items-center gap-1 cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>All Reports</span>
            </button>
          )}
          <div>
            <div className="text-xs font-bold text-[#123D32]">13-Section Academic Synthesis Report</div>
            <div className="text-[11px] font-mono text-[#557063] tabular-nums">
              {tp.reportVersion} · Review: {report.review_status}
              {report.snapshot_review_status && report.snapshot_review_status !== report.review_status
                ? ` (snapshot: ${report.snapshot_review_status})`
                : ''}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-[#D1DFD6] p-0.5 bg-[#F8FAF9] text-[11px]">
            <button
              type="button"
              onClick={() => setViewSnapshot(false)}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer ${
                !viewSnapshot ? 'bg-[#123D32] text-white' : 'text-[#395147] hover:bg-[#E8F1EA]'
              }`}
            >
              Latest Validation
            </button>
            <button
              type="button"
              onClick={() => setViewSnapshot(true)}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer ${
                viewSnapshot ? 'bg-[#123D32] text-white' : 'text-[#395147] hover:bg-[#E8F1EA]'
              }`}
            >
              Generation Snapshot
            </button>
          </div>
          {[
            { id: 'pdf', label: 'Download PDF' },
            { id: 'docx', label: 'Download DOCX' },
            { id: 'markdown', label: 'Download Markdown' },
            { id: 'json', label: 'Output 3 JSON' },
            { id: 'bibtex', label: 'Download BibTeX' }
          ].map((btn) => (
            <button
              key={btn.id}
              type="button"
              disabled={exportingFmt === btn.id}
              onClick={() => handleExport(btn.id)}
              className={`text-xs font-semibold px-3.5 py-2 rounded-lg flex items-center gap-1.5 cursor-pointer ${
                btn.id === 'pdf'
                  ? 'bg-[#123D32] hover:bg-[#176B50] text-white'
                  : 'bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32]'
              }`}
            >
              <Download className="w-3.5 h-3.5" />
              <span>{exportingFmt === btn.id ? 'Exporting...' : btn.label}</span>
            </button>
          ))}
          <button
            type="button"
            onClick={() => window.print()}
            className="bg-white border border-[#D1DFD6] hover:bg-[#F8FAF9] text-xs font-medium px-3 py-2 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>Print</span>
          </button>
        </div>
      </div>

      {/* Formal 13-Section Document */}
      <article className="academic-report-document bg-white rounded-xl border border-[#D1DFD6] p-6 sm:p-12 space-y-10 text-[#1A2822] leading-relaxed">
        {/* 1. Title Page */}
        <section id="sec-1" className="border-b-2 border-[#123D32] pb-8 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#4A5D54] border-b border-[#D1DFD6] pb-3">
            <span className="font-semibold text-[#123D32]">{tp.systemName || 'ResearchScholar AI'}</span>
            <span>{tp.moduleLabel}</span>
            <span className="font-mono tabular-nums">{tp.generationDate}</span>
          </div>
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-widest text-[#176B50]">
              1. {tp.reportTypeTitle || 'Research Gap Analysis Report'}
            </p>
            <h1 className="font-serif text-2xl sm:text-4xl font-bold text-[#123D32] leading-tight">
              {tp.researchTopic}
            </h1>
            <p className="text-sm italic font-serif text-[#4A5D54]">{tp.primaryResearchQuestion}</p>
          </div>
          <div className="bg-[#FEF9E7] border border-[#E5C97B] rounded-lg p-4 text-xs text-[#6B4E00] space-y-1">
            <div className="font-semibold text-[#123D32]">
              Human Verification Status ({viewSnapshot ? 'Generation Snapshot' : 'Latest Project Validation'}: {report.review_status})
            </div>
            <p>{tp.validationSummary?.notice || 'Pending formal human review.'}</p>
            {tp.validationSummary?.reviewerName && (
              <p className="text-[11px] text-[#5F5023]">
                Assigned Reviewer: {tp.validationSummary.reviewerName}
              </p>
            )}
          </div>
        </section>

        {/* 2. Table of Contents */}
        <section id="sec-2" className="bg-[#F8FAF9] border border-[#D1DFD6] rounded-lg p-5">
          <h2 className="font-serif text-lg font-bold text-[#123D32] mb-3">2. Table of Contents</h2>
          <ol className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-xs">
            {toc.map((item) => (
              <li key={item.anchor}>
                <a href={`#${item.anchor}`} className="text-[#176B50] hover:underline font-medium">
                  {item.sectionNumber}. {item.title}
                </a>
              </li>
            ))}
          </ol>
        </section>

        {/* 3. Executive Summary */}
        <section id="sec-3" className="space-y-2">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">3. Executive Summary</h2>
          <p className="text-xs leading-relaxed"><strong>Research Problem:</strong> {ex.researchProblem}</p>
          <p className="text-xs leading-relaxed"><strong>Corpus Scope:</strong> {ex.scopeOfLiterature}</p>
          <p className="text-xs leading-relaxed">{ex.mainFindings}</p>
          <p className="text-xs leading-relaxed font-medium text-[#123D32]">{ex.mostImportantGapsSummary}</p>
        </section>

        {/* 4. Topic & Scope */}
        <section id="sec-4" className="space-y-2">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">4. Research Topic and Scope</h2>
          <p className="text-xs"><strong>Thematic Domains:</strong> {(ts.thematicDomains || []).join(', ') || 'Not reported'}</p>
          <p className="text-xs"><strong>Corpus Boundaries:</strong> {ts.corpusBoundaries}</p>
          <p className="text-xs"><strong>Inclusion Criteria:</strong> {ts.inclusionCriteria}</p>
          <p className="text-xs"><strong>Epistemic Safety Guarantee:</strong> {ts.epistemicBoundary}</p>
        </section>

        {/* 5. Literature Overview */}
        <section id="sec-5" className="space-y-3">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">5. Literature Overview</h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-3">
              <div className="text-[#557063]">Total Papers</div>
              <div className="font-mono font-bold text-base text-[#123D32] tabular-nums">{co.totalPapers || 0}</div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-3">
              <div className="text-[#557063]">Full-Text PDFs</div>
              <div className="font-mono font-bold text-base text-[#123D32] tabular-nums">{co.fullTextCount || 0}</div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-3">
              <div className="text-[#557063]">Abstract-Only</div>
              <div className="font-mono font-bold text-base text-[#123D32] tabular-nums">{co.abstractOnlyCount || 0}</div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-3">
              <div className="text-[#557063]">Year Span</div>
              <div className="font-mono font-bold text-base text-[#123D32] tabular-nums">{co.publicationYearSpan || 'n.d.'}</div>
            </div>
          </div>
        </section>

        {/* 6. Comparative Matrix */}
        <section id="sec-6" className="space-y-3">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">6. Comparative Analysis of Existing Research</h2>
          <p className="text-xs">{ca.objectivesSummary}</p>
          <p className="text-xs">{ca.methodologiesSummary}</p>
          <div className="overflow-x-auto border border-[#D1DFD6] rounded-lg">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#F8FAF9] border-b border-[#D1DFD6] text-[#123D32]">
                <tr>
                  <th className="p-2.5 font-semibold">Paper</th>
                  <th className="p-2.5 font-semibold">Objective</th>
                  <th className="p-2.5 font-semibold">Methodology &amp; Algorithms</th>
                  <th className="p-2.5 font-semibold">Dataset</th>
                  <th className="p-2.5 font-semibold">Evaluation Metrics</th>
                  <th className="p-2.5 font-semibold">Performance</th>
                  <th className="p-2.5 font-semibold">Reported Limitations</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E8F1EA]">
                {(ca.paperRows || []).map((row) => {
                  const pid = row.paper_id || row.paperId;
                  const algList = Array.isArray(row.algorithms_list)
                    ? row.algorithms_list
                    : Array.isArray(row.algorithms)
                      ? row.algorithms
                      : row.algorithms && row.algorithms !== 'Not reported'
                        ? [row.algorithms]
                        : [];
                  const algDisplay = algList.filter(Boolean).join(', ');

                  const metList = Array.isArray(row.metrics_list)
                    ? row.metrics_list
                    : Array.isArray(row.metrics)
                      ? row.metrics
                      : row.metrics && row.metrics !== 'Not reported'
                        ? [row.metrics]
                        : [];
                  const metDisplay = metList.filter(Boolean).join(', ') || 'Not reported';

                  const limDisplay = Array.isArray(row.limitations)
                    ? row.limitations.join('; ') || 'Not reported'
                    : typeof row.limitations === 'string' && row.limitations.trim()
                      ? row.limitations
                      : typeof row.limitations_count_display === 'number'
                        ? `${row.limitations_count_display} reported limitation(s)`
                        : typeof row.reported_limitations_count === 'number'
                          ? `${row.reported_limitations_count} reported limitation(s)`
                          : 'Not reported';

                  return (
                    <tr key={pid} className="align-top">
                      <td className="p-2.5 font-mono text-[11px] font-semibold text-[#123D32]">
                        {pid} ({row.year_display || row.year || 'n.d.'})
                      </td>
                      <td className="p-2.5">{row.objective || 'Not reported'}</td>
                      <td className="p-2.5">
                        <div>{row.methodology_summary || row.methodology || 'Not reported'}</div>
                        {algDisplay && (
                          <div className="text-[11px] text-[#4A5D54] mt-1">Algorithms: {algDisplay}</div>
                        )}
                      </td>
                      <td className="p-2.5">{row.primary_dataset_display || row.primary_dataset || row.dataset || 'Not reported'}</td>
                      <td className="p-2.5">{metDisplay}</td>
                      <td className="p-2.5">{row.performance_display || row.reported_performance || row.keyFindings || 'Not reported'}</td>
                      <td className="p-2.5">{limDisplay}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        {/* 7. Identified Research Gaps */}
        <section id="sec-7" className="space-y-3">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">7. Identified Research Gaps</h2>
          {gaps.length === 0 ? (
            <p className="text-xs text-[#4A5D54]">No evidence-supported gaps formulated.</p>
          ) : (
            <div className="space-y-4">
              {gaps.map((g) => {
                const gid = g.gap_id || g.gapId || '';
                const isUnverified = isUnverifiedCandidateGap(g) || Boolean(g.isUnverifiedCandidate);
                const categoryLabel = g.gap_category || g.gapCategory || (isSpeculativeGap(g) ? 'Speculative Opportunity' : (isUnverified ? 'Unverified Candidate (Requires Review)' : 'Evidence-Supported Gap'));
                const verificationWarn = g.verification_warning || g.verificationWarning;
                return (
                  <div key={gid} className="gap-card bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-4 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] font-bold text-[#176B50]">
                      <span>{gid.toUpperCase()} · {g.evidence_strength_label || g.evidenceStrengthLabel || g.evidence_strength} · {g.gap_type || g.gapType}</span>
                      <span className={`px-2 py-0.5 rounded text-[10px] uppercase ${
                        isUnverified
                          ? 'bg-amber-50 text-amber-900 border border-amber-300'
                          : 'bg-emerald-50 text-emerald-900 border border-emerald-200'
                      }`}>
                        {categoryLabel}
                      </span>
                    </div>
                    <h3 className="font-serif text-base font-bold text-[#123D32]">{g.title}</h3>
                    <p>{g.description || g.unresolvedProblem}</p>
                    {verificationWarn && (
                      <div className="bg-amber-50 border border-amber-300 rounded px-3 py-2 text-amber-950">
                        <strong>Verification Disclosure:</strong> {verificationWarn}
                      </div>
                    )}
                    <p><strong>Why Gap Exists:</strong> {g.why_gap_exists || g.whatRemainsUnresolved}</p>
                    {(g.research_significance || g.potentialMethodology) && (
                      <p><strong>Significance:</strong> {g.research_significance || g.potentialMethodology}</p>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* 8. Evidence Tables */}
        <section id="sec-8" className="space-y-4">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">8. Evidence Tables for Each Gap</h2>
          {evTables.map((tbl) => (
            <div key={tbl.tableNumber} className="space-y-2">
              <h3 className="text-xs font-bold text-[#123D32]">
                {tbl.tableNumber}: {tbl.gapTitle} ({tbl.gapCategory})
              </h3>
              {tbl.evidenceRows?.length > 0 ? (
                <div className="overflow-x-auto border border-[#D1DFD6] rounded-lg">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#F8FAF9] border-b border-[#D1DFD6]">
                      <tr>
                        <th className="p-2 font-semibold">Paper</th>
                        <th className="p-2 font-semibold">Finding / Limitation</th>
                        <th className="p-2 font-semibold">Location</th>
                        <th className="p-2 font-semibold">Verbatim Excerpt</th>
                        <th className="p-2 font-semibold">Relevance</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E8F1EA]">
                      {tbl.evidenceRows.map((ev, i) => {
                        const pid = resolvePaperId(ev);
                        const pdfEntry = uploadedPdfs[pid] || projectFilesMap[pid] || null;
                        return (
                          <tr key={i} className="align-top">
                            <td className="p-2 font-mono text-[11px] font-semibold">{ev.supportingPaper}</td>
                            <td className="p-2">{ev.findingOrLimitation || 'Reported Limitation'}</td>
                            <td className="p-2 font-mono text-[11px]">
                              {pdfEntry?.id && onPreviewPdf ? (
                                <button
                                  type="button"
                                  onClick={() =>
                                    onPreviewPdf({
                                      fileId: pdfEntry.id,
                                      paperId: pid,
                                      page: parsePageNumber(ev.page),
                                      excerpt: ev.excerpt,
                                      paperTitle: ev.supportingPaper,
                                      filename: pdfEntry.filename
                                    })
                                  }
                                  className="text-[#176B50] hover:text-[#123D32] font-semibold underline decoration-dotted cursor-pointer text-left"
                                  title="Open PDF preview at this page"
                                >
                                  {ev.page}
                                </button>
                              ) : (
                                ev.page
                              )}
                            </td>
                            <td className="p-2 italic font-serif">"{ev.excerpt}"</td>
                            <td className="p-2 text-[#4A5D54]">{ev.relevance || 'Supports gap claim'}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-xs text-[#557063]">{tbl.emptyEvidenceMessage}</p>
              )}
            </div>
          ))}
        </section>

        {/* 9. Cross-Paper Findings */}
        <section id="sec-9" className="space-y-4 text-xs">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">9. Cross-Paper Findings and Research Tensions</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-4 space-y-2">
              <h3 className="font-serif font-bold text-sm text-[#123D32]">9.1 Common Limitations &amp; Recurring Patterns</h3>
              {(xp.commonLimitations || []).length === 0 ? (
                <p className="text-[#4A5D54]">No recurring limitation themes reported.</p>
              ) : (
                <ul className="space-y-2">
                  {xp.commonLimitations.map((cl, idx) => {
                    const affectedIds = cl.affected_paper_ids || cl.affectedPaperIds || [];
                    const paperCount = cl.paper_count ?? cl.paperCount ?? affectedIds.length;
                    return (
                      <li key={idx}>
                        <strong className="text-[#123D32]">{cl.theme}</strong> ({paperCount} paper(s): {affectedIds.join(', ')})
                        {cl.statements?.[0]?.text && (
                          <span className="block text-[#4A5D54] mt-0.5">— "{cl.statements[0].text}"</span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
            <div className="bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg p-4 space-y-2">
              <h3 className="font-serif font-bold text-sm text-[#123D32]">9.2 Methodological Differences &amp; Contradictions</h3>
              {(xp.allTensions || []).length === 0 ? (
                <p className="text-[#4A5D54]">No direct empirical tensions reported across analyzed studies.</p>
              ) : (
                xp.allTensions.map((t, i) => (
                  <div key={i} className="bg-white border border-[#E0ECE4] rounded p-2.5 space-y-1">
                    <div className="font-bold text-[#123D32]">{t.conflictType ? `${t.conflictType}: ` : ''}{t.topic}</div>
                    <p>{t.observation_a || t.observationA}</p>
                    <p>{t.observation_b || t.observationB}</p>
                    {t.comparabilityBasis && <p className="text-[#176B50]">Comparability: {t.comparabilityBasis}</p>}
                    {t.implication && <p className="text-[#4A5D54] italic">Implication: {t.implication}</p>}
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        {/* 10. Proposed Research Questions and Objectives */}
        <section id="sec-10" className="space-y-3 text-xs">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">10. Proposed Research Questions and Objectives</h2>
          <div className="space-y-2">
            {(rqo.links || []).map((l) => (
              <div key={l.rqLabel} className="p-3 bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg space-y-1">
                <div className="font-mono font-bold text-[#123D32]">{l.rqLabel} ({l.gapId})</div>
                <p><strong>Question:</strong> {l.question}</p>
                <p><strong>Objective:</strong> {l.objective}</p>
              </div>
            ))}
          </div>
        </section>

        {/* 11. Future Research Directions */}
        <section id="sec-11" className="space-y-3 text-xs">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">11. Future Research Directions</h2>
          {(fd.groundedDirections || []).map((d) => (
            <div key={d.gapId} className="p-3 bg-[#F8FAF9] border border-[#D7E8DC] rounded-lg">
              <div className="font-bold text-[#123D32]">{d.gapTitle}</div>
              <p className="mt-1">{d.direction}</p>
            </div>
          ))}
          {(fd.speculativeOpportunities || []).length > 0 && (
            <div className="space-y-2 pt-2">
              <div className="font-semibold text-[#6B4E00]">Speculative Research Opportunities (Not Corpus-Established)</div>
              {fd.speculativeOpportunities.map((s) => (
                <div key={s.gap_id || s.gapId} className="p-3 bg-[#FEF9E7] border border-[#E5C97B] rounded-lg">
                  <div className="font-bold text-[#123D32]">{s.title}</div>
                  <p className="mt-1">{s.description || s.rationale}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* 12. Limitations & Disclosures */}
        <section id="sec-12" className="space-y-2 text-xs">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">12. Limitations and Methodological Disclosures</h2>
          <p><strong>12.1 Abstract-Only Impact:</strong> {lim.abstractOnlyImpact}</p>
          <p><strong>12.2 Incomplete Reporting Policy:</strong> {lim.incompleteSourceReporting}</p>
          <p><strong>12.3 Extraction Boundaries:</strong> {lim.automatedExtractionLimits}</p>
          <p><strong>12.4 Epistemic Boundary:</strong> {lim.corpusEpistemicBoundary}</p>
          {lim.humanVerificationRequirement && (
            <p><strong>12.5 Human Academic Verification Notice:</strong> {lim.humanVerificationRequirement}</p>
          )}
        </section>

        {/* 13. References */}
        <section id="sec-13" className="space-y-2 text-xs">
          <h2 className="font-serif text-xl font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">13. References</h2>
          <ol className="space-y-2">
            {refs.map((r) => (
              <li key={r.paperId || r.index} className="font-sans leading-relaxed break-words">
                <span>{r.ieeeText}</span>
                {r.scopeLabel && (
                  <span className="font-mono text-[11px] text-[#176B50] ml-1.5">
                    [{r.scopeLabel}; {r.verifiedEvidenceCount || 0} verified excerpt(s)]
                  </span>
                )}
              </li>
            ))}
          </ol>
        </section>
      </article>
    </div>
  );
}
