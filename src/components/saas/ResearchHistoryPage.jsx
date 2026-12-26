import React, { useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  Clock,
  FileText,
  Loader2,
  RefreshCw,
  Workflow
} from 'lucide-react';
import { historyApi } from '../../services/apiClient.js';

function formatTimestamp(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  } catch {
    return iso;
  }
}

export default function ResearchHistoryPage({
  projects = [],
  activeProjectId = null,
  onOpenReport,
  showToast = () => {}
}) {
  const [selectedProjectId, setSelectedProjectId] = useState(activeProjectId || '');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadHistory = async (pid) => {
    setLoading(true);
    setError(null);
    try {
      const res = await historyApi.get(pid || null, 80);
      setData(res);
    } catch (err) {
      const msg = err.message || 'Failed to load research history.';
      setError(msg);
      showToast(msg, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory(selectedProjectId);
  }, [selectedProjectId]);

  const summary = data?.summary || {
    total_projects: 0,
    total_agent_executions: 0,
    total_reports: 0,
    total_orchestrator_runs: 0
  };
  const activities = data?.activities || [];
  const executions = data?.agent_executions || [];
  const reports = data?.reports || [];
  const orchRuns = data?.orchestration_runs || [];

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Header & Filter */}
      <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="text-xs font-mono uppercase tracking-wider text-[#176B50] font-semibold">
            Full Auditability &amp; Provenance
          </div>
          <h1 className="font-serif text-2xl font-bold text-[#123D32] mt-0.5">
            Research History &amp; Multi-Agent Execution Log
          </h1>
          <p className="text-xs text-[#4A5D54] mt-1">
            Inspect persisted activity timelines, Agent 1–6 task plans &amp; tool traces, generated 13-section reports, and orchestrator runs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <select
            aria-label="Filter history by project"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            className="text-xs font-medium text-[#123D32] bg-[#F8FAF9] border border-[#D1DFD6] rounded-lg px-3 py-2"
          >
            <option value="">All Research Projects</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => loadHistory(selectedProjectId)}
            className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs font-semibold px-3 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Metrics */}
      <section className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Projects Owned</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {summary.total_projects}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Agent 1–6 Executions</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#176B50] mt-1">
            {summary.total_agent_executions}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Reports Generated</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {summary.total_reports}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Orchestrator Runs</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {summary.total_orchestrator_runs}
          </div>
        </div>
      </section>

      {loading ? (
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-10 flex items-center justify-center gap-2 text-xs text-[#4A5D54]">
          <Loader2 className="w-4 h-4 animate-spin text-[#176B50]" />
          <span>Loading persisted research history...</span>
        </div>
      ) : error ? (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <span>Unable to load research history: {error}</span>
          <button
            type="button"
            onClick={() => loadHistory(selectedProjectId)}
            className="bg-white hover:bg-red-100 border border-red-300 text-red-900 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Specialist Agent Executions */}
          <section className="lg:col-span-7 bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-[#E8F1EA] flex items-center justify-between">
              <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                <Bot className="w-4 h-4 text-[#176B50]" />
                <span>Specialist Agent Execution History</span>
              </h2>
              <span className="font-mono text-xs text-[#557063] tabular-nums">{executions.length} runs</span>
            </div>
            {executions.length === 0 ? (
              <div className="p-6 text-xs text-[#4A5D54]">
                No specialist agent runs persisted yet for this filter.
              </div>
            ) : (
              <div className="divide-y divide-[#E8F1EA] max-h-[540px] overflow-y-auto">
                {executions.map((ex) => (
                  <div key={ex.id} className="p-4 text-xs space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[#123D32]">{ex.agent_name}</span>
                      <span className="font-mono text-[11px] text-[#176B50] tabular-nums">
                        {ex.status} · {ex.duration_ms}ms · {ex.total_tokens || 0} tokens
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-[#557063]">
                      {ex.project_title ? `${ex.project_title} · ` : ''}Stage: {ex.stage} · Model: {ex.model_used || 'deterministic'} · {formatTimestamp(ex.created_at)}
                    </div>
                    {ex.notes && <p className="text-[#395147]">{ex.notes}</p>}
                    {Array.isArray(ex.tools_used) && ex.tools_used.length > 0 && (
                      <div className="font-mono text-[11px] text-[#123D32]">
                        Tools: {ex.tools_used.join(', ')}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Right Column: Activity Timeline, Reports, Orchestrator Runs */}
          <div className="lg:col-span-5 space-y-6">
            <section className="bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E8F1EA]">
                <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                  <Activity className="w-4 h-4 text-[#176B50]" />
                  <span>Workspace Activity Timeline</span>
                </h2>
              </div>
              {activities.length === 0 ? (
                <div className="p-5 text-xs text-[#4A5D54]">No activity events recorded yet.</div>
              ) : (
                <div className="divide-y divide-[#E8F1EA] max-h-64 overflow-y-auto">
                  {activities.map((a) => (
                    <div key={a.id} className="p-3.5 text-xs space-y-0.5">
                      <div className="font-medium text-[#123D32]">{a.action}</div>
                      <div className="font-mono text-[11px] text-[#557063]">
                        {a.project_title ? `${a.project_title} · ` : ''}{a.stage} · {formatTimestamp(a.created_at)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E8F1EA]">
                <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                  <FileText className="w-4 h-4 text-[#176B50]" />
                  <span>Generated Reports ({reports.length})</span>
                </h2>
              </div>
              {reports.length === 0 ? (
                <div className="p-5 text-xs text-[#4A5D54]">No formal reports generated yet.</div>
              ) : (
                <div className="divide-y divide-[#E8F1EA]">
                  {reports.map((r) => (
                    <div key={r.id} className="p-3.5 flex items-center justify-between gap-2 text-xs">
                      <div className="min-w-0">
                        <div className="font-semibold text-[#123D32] truncate">{r.title || r.research_topic}</div>
                        <div className="font-mono text-[11px] text-[#557063]">
                          v{r.report_version} · {r.review_status} · {formatTimestamp(r.created_at)}
                        </div>
                      </div>
                      {onOpenReport && (
                        <button
                          type="button"
                          onClick={() => onOpenReport(r.id)}
                          className="text-xs font-semibold text-[#176B50] hover:underline cursor-pointer shrink-0"
                        >
                          Open
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E8F1EA]">
                <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                  <Workflow className="w-4 h-4 text-[#176B50]" />
                  <span>Immutable Orchestrator Runs ({orchRuns.length})</span>
                </h2>
              </div>
              {orchRuns.length === 0 ? (
                <div className="p-5 text-xs text-[#4A5D54]">No end-to-end orchestrator runs recorded yet.</div>
              ) : (
                <div className="divide-y divide-[#E8F1EA]">
                  {orchRuns.map((o) => (
                    <div key={o.id} className="p-3.5 text-xs space-y-0.5">
                      <div className="font-semibold text-[#123D32] truncate">{o.research_topic}</div>
                      <div className="font-mono text-[11px] text-[#557063] flex items-center gap-1.5">
                        <Clock className="w-3 h-3" />
                        <span>{o.execution_status} · {formatTimestamp(o.created_at)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
