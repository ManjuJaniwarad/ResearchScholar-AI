import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  BookOpen,
  Clock,
  FileText,
  FolderKanban,
  Loader2,
  PlusCircle,
  RefreshCw,
  Search
} from 'lucide-react';
import { dashboardApi } from '../../services/apiClient.js';

function formatStageLabel(stage) {
  const map = {
    created: 'Project Created',
    discovery: 'Paper Discovery',
    selection: 'Paper Selection',
    analysis: 'Paper Analysis',
    gap_analysis: 'Gap Analysis',
    validation: 'Validation Review',
    report: 'Report Ready',
    completed: 'Completed'
  };
  return map[stage] || stage || 'Created';
}

function formatDate(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return iso;
  }
}

export default function SaaSDashboard({ user, onOpenProject, onNavigate, onOpenReport }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadDashboard = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await dashboardApi.get();
      setData(res);
    } catch (err) {
      setError(err.message || 'Unable to load dashboard metrics.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-16 flex items-center justify-center gap-2 text-sm text-[#395147]">
        <Loader2 className="w-4 h-4 animate-spin text-[#176B50]" />
        <span>Loading research dashboard...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-10">
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <span>Failed to load dashboard metrics: {error}</span>
          <button
            type="button"
            onClick={loadDashboard}
            className="bg-white hover:bg-red-100 border border-red-300 text-red-900 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      </div>
    );
  }

  const stats = data || {
    total_projects: 0,
    projects_in_progress: 0,
    completed_projects: 0,
    total_papers_discovered: 0,
    total_reports_generated: 0,
    recent_projects: [],
    recent_reports: [],
    recent_activity: []
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {/* Greeting & Quick Actions */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#D7E8DC] pb-6">
        <div>
          <h1 className="font-serif text-2xl sm:text-3xl font-bold text-[#123D32]">
            Welcome back, {user?.full_name || 'Researcher'}
          </h1>
          <p className="text-xs text-[#4A5D54] mt-1">
            {user?.institution ? `${user.institution} · ` : ''}
            {user?.research_field || 'Academic Literature & Research Gap Workspace'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={() => onNavigate('projects')}
            className="bg-white hover:bg-[#F2F7F4] border border-[#C3D7CB] text-[#123D32] text-xs font-semibold px-4 py-2.5 rounded-lg transition-colors cursor-pointer"
          >
            All Projects
          </button>
          <button
            type="button"
            onClick={() => onNavigate('create-project')}
            className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2.5 rounded-lg transition-colors flex items-center gap-1.5 cursor-pointer shadow-xs"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Create Research Project</span>
          </button>
        </div>
      </div>

      {/* Real Database Metrics */}
      <section aria-label="Workspace metrics" className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Total Projects</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {stats.total_projects}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">In Progress</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#176B50] mt-1">
            {stats.projects_in_progress}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Completed</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {stats.completed_projects}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4">
          <div className="text-[11px] font-medium text-[#557063]">Papers Discovered</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {stats.total_papers_discovered}
          </div>
        </div>
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-4 col-span-2 md:col-span-1">
          <div className="text-[11px] font-medium text-[#557063]">Reports Generated</div>
          <div className="text-2xl font-mono font-bold tabular-nums text-[#123D32] mt-1">
            {stats.total_reports_generated}
          </div>
        </div>
      </section>

      {stats.total_projects === 0 ? (
        <section className="bg-white border border-[#D1DFD6] rounded-xl p-10 text-center max-w-2xl mx-auto space-y-4">
          <div className="w-12 h-12 rounded-full bg-[#E8F1EA] text-[#123D32] flex items-center justify-center mx-auto">
            <Search className="w-5 h-5 text-[#176B50]" />
          </div>
          <h2 className="font-serif text-xl font-bold text-[#123D32]">Start your first research project</h2>
          <p className="text-xs text-[#4A5D54] max-w-md mx-auto leading-relaxed">
            Define a research topic, question, and literature boundaries. Your project saves every discovered paper, uploaded PDF, extraction audit, and generated report automatically.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('create-project')}
            className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-5 py-2.5 rounded-lg inline-flex items-center gap-2 cursor-pointer"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Create Research Project</span>
          </button>
        </section>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Recent Projects */}
          <section className="lg:col-span-7 bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-[#E8F1EA] flex items-center justify-between">
              <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                <FolderKanban className="w-4 h-4 text-[#176B50]" />
                <span>Recent Research Projects</span>
              </h2>
              <button
                type="button"
                onClick={() => onNavigate('projects')}
                className="text-xs font-semibold text-[#176B50] hover:underline cursor-pointer"
              >
                View all
              </button>
            </div>

            <div className="divide-y divide-[#E8F1EA]">
              {stats.recent_projects.map((p) => (
                <div key={p.id} className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-[#FAFDFB]">
                  <div className="min-w-0 space-y-1">
                    <div className="font-serif font-bold text-sm text-[#123D32] truncate">{p.title}</div>
                    <div className="text-xs text-[#4A5D54] truncate">{p.research_topic}</div>
                    <div className="text-[11px] font-mono text-[#557063] tabular-nums flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <span>{formatStageLabel(p.current_stage)}</span>
                      <span aria-hidden="true">·</span>
                      <span>{p.paper_count} papers</span>
                      <span aria-hidden="true">·</span>
                      <span>{p.analysis_count} analyzed</span>
                      <span aria-hidden="true">·</span>
                      <span>{p.gap_count} gaps</span>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenProject(p)}
                    className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs font-semibold px-3.5 py-2 rounded-lg flex items-center gap-1.5 cursor-pointer shrink-0 self-start sm:self-center"
                  >
                    <span>Resume</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </section>

          {/* Right Column: Recent Reports & Activity */}
          <div className="lg:col-span-5 space-y-6">
            <section className="bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E8F1EA] flex items-center justify-between">
                <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                  <FileText className="w-4 h-4 text-[#176B50]" />
                  <span>Recent Generated Reports</span>
                </h2>
                <button
                  type="button"
                  onClick={() => onNavigate('reports')}
                  className="text-xs font-semibold text-[#176B50] hover:underline cursor-pointer"
                >
                  All reports
                </button>
              </div>
              {stats.recent_reports.length === 0 ? (
                <div className="p-5 text-xs text-[#557063]">
                  No formal reports generated yet. Complete gap synthesis on a project to generate your first 13-section report.
                </div>
              ) : (
                <div className="divide-y divide-[#E8F1EA]">
                  {stats.recent_reports.slice(0, 4).map((r) => (
                    <div key={r.id} className="p-4 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-[#123D32] truncate">{r.research_topic}</div>
                        <div className="text-[11px] font-mono text-[#557063] mt-0.5 tabular-nums">
                          {r.review_status}
                          {r.snapshot_review_status && r.snapshot_review_status !== r.review_status
                            ? ` (snapshot: ${r.snapshot_review_status})`
                            : ''}{' '}
                          · {formatDate(r.created_at)}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenReport(r.id)}
                        className="text-xs font-semibold text-[#176B50] hover:underline cursor-pointer shrink-0"
                      >
                        Open
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="bg-white border border-[#D1DFD6] rounded-xl overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E8F1EA]">
                <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                  <Clock className="w-4 h-4 text-[#176B50]" />
                  <span>Recent Activity</span>
                </h2>
              </div>
              {stats.recent_activity.length === 0 ? (
                <div className="p-5 text-xs text-[#557063]">No activity recorded yet.</div>
              ) : (
                <ul className="divide-y divide-[#E8F1EA] max-h-64 overflow-y-auto">
                  {stats.recent_activity.slice(0, 8).map((act) => (
                    <li key={act.id} className="px-4 py-2.5 text-xs">
                      <div className="font-medium text-[#123D32]">{act.action}</div>
                      <div className="text-[11px] text-[#557063] flex items-center justify-between gap-2 mt-0.5 font-mono tabular-nums">
                        <span className="truncate">{act.details || act.stage || 'workspace'}</span>
                        <span className="shrink-0">{formatDate(act.created_at)}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
