import React, { useEffect, useState } from 'react';
import { ArrowRight, Download, FileText, Loader2, RefreshCw, Search } from 'lucide-react';
import { reportsApi } from '../../services/apiClient.js';

export default function GeneratedReportsPage({ onOpenReport, onNavigateToProjects = null, showToast = () => {} }) {
  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [exportingKey, setExportingKey] = useState(null);
  const [searchQuery, setSearchQuery] = useState('');

  const loadReports = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await reportsApi.listAll();
      setReports(res.reports || []);
    } catch (err) {
      setError(err.message || 'Unable to load generated reports.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  const handleExport = async (r, format) => {
    const key = `${r.id}-${format}`;
    setExportingKey(key);
    try {
      const ext = format === 'bibtex' ? 'bib' : format === 'markdown' ? 'md' : format;
      await reportsApi.exportReport(r.id, format, `ResearchScholar_Report_${r.project_id}.${ext}`);
      showToast(`Exported report as ${ext.toUpperCase()}.`, 'success');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setExportingKey(null);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="border-b border-[#D7E8DC] pb-4">
        <div className="text-xs font-mono uppercase tracking-wider text-[#176B50] font-semibold">
          Academic Deliverables Archive
        </div>
        <h1 className="font-serif text-2xl font-bold text-[#123D32] mt-1">Generated Reports</h1>
        <p className="text-xs text-[#4A5D54] mt-1">
          Inspect 13-section research gap synthesis reports across all your projects and export formatted PDF, DOCX, Markdown, BibTeX, or Output 3 JSON.
        </p>
      </div>

      {loading ? (
        <div className="py-12 flex items-center justify-center gap-2 text-xs text-[#4A5D54]">
          <Loader2 className="w-4 h-4 animate-spin text-[#176B50]" />
          <span>Loading saved reports...</span>
        </div>
      ) : error ? (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <span>Failed to load generated reports: {error}</span>
          <button
            type="button"
            onClick={loadReports}
            className="bg-white hover:bg-red-100 border border-red-300 text-red-900 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      ) : reports.length === 0 ? (
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-10 text-center space-y-3">
          <FileText className="w-8 h-8 text-[#557063] mx-auto" />
          <h2 className="font-serif text-lg font-bold text-[#123D32]">No reports generated yet</h2>
          <p className="text-xs text-[#4A5D54] max-w-md mx-auto">
            Complete Paper Discovery, Paper Analysis, and Gap Synthesis in a research project, then click “Generate Formal Report”.
          </p>
          {onNavigateToProjects && (
            <button
              type="button"
              onClick={onNavigateToProjects}
              className="mt-2 bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
            >
              <span>Open Research Projects</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="relative max-w-md">
            <Search className="w-3.5 h-3.5 text-[#557063] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter reports by title, topic, or validation status..."
              aria-label="Filter reports"
              className="w-full bg-white border border-[#D1DFD6] focus:border-[#176B50] focus:outline-none rounded-lg pl-9 pr-3 py-2 text-xs text-[#123D32]"
            />
          </div>
          {reports
            .filter((r) => {
              const q = searchQuery.trim().toLowerCase();
              if (!q) return true;
              return (
                String(r.title || '').toLowerCase().includes(q) ||
                String(r.research_topic || '').toLowerCase().includes(q) ||
                String(r.review_status || '').toLowerCase().includes(q)
              );
            })
            .map((r) => (
              <article
                key={r.id}
                className="bg-white border border-[#D1DFD6] rounded-xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4"
              >
                <div className="space-y-1 min-w-0">
                  <div className="text-[11px] font-mono text-[#176B50] tabular-nums flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className="font-semibold">{r.report_version}</span>
                    <span aria-hidden="true">·</span>
                    <span>
                      Review: {r.review_status}
                      {r.snapshot_review_status && r.snapshot_review_status !== r.review_status
                        ? ` (snapshot: ${r.snapshot_review_status})`
                        : ''}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span>{new Date(r.created_at).toLocaleDateString()}</span>
                  </div>
                  <h2 className="font-serif text-lg font-bold text-[#123D32] truncate">{r.title}</h2>
                  <p className="text-xs text-[#4A5D54] truncate">Topic: {r.research_topic}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {['pdf', 'docx', 'markdown', 'bibtex', 'json'].map((fmt) => (
                    <button
                      key={fmt}
                      type="button"
                      disabled={exportingKey === `${r.id}-${fmt}`}
                      onClick={() => handleExport(r, fmt)}
                      className="bg-[#F2F7F4] hover:bg-[#E8F1EA] border border-[#D1DFD6] text-[#123D32] text-xs font-medium px-3 py-1.5 rounded-lg flex items-center gap-1 cursor-pointer uppercase"
                    >
                      <Download className="w-3 h-3" />
                      <span>{fmt === 'markdown' ? 'MD' : fmt === 'bibtex' ? 'BIB' : fmt}</span>
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => onOpenReport(r.id)}
                    className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-1.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
                  >
                    <span>View 13-Section Report</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </article>
            ))}
        </div>
      )}
    </div>
  );
}
