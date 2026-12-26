import React, { useMemo, useState } from 'react';
import {
  ArrowRight,
  FolderKanban,
  Pencil,
  PlusCircle,
  Search,
  Trash2,
  X
} from 'lucide-react';
import { projectsApi } from '../../services/apiClient.js';

function stageLabel(stage) {
  const map = {
    created: 'Setup',
    discovery: 'Paper Discovery',
    selection: 'Selection',
    analysis: 'Paper Analysis',
    gap_analysis: 'Gap Synthesis',
    validation: 'Validation',
    report: 'Report Ready',
    completed: 'Completed'
  };
  return map[stage] || stage;
}

export default function ProjectsListPage({
  projects = [],
  onOpenProject,
  onNavigate,
  onProjectsChanged,
  showToast = () => {}
}) {
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [deletingId, setDeletingId] = useState(null);
  const [editingProject, setEditingProject] = useState(null);
  const [editTitle, setEditTitle] = useState('');
  const [editTopic, setEditTopic] = useState('');
  const [editQuestion, setEditQuestion] = useState('');
  const [editDomain, setEditDomain] = useState('');
  const [editKeywords, setEditKeywords] = useState('');
  const [editObjectives, setEditObjectives] = useState('');
  const [editYearMin, setEditYearMin] = useState(2018);
  const [editYearMax, setEditYearMax] = useState(2026);
  const [editPaperCount, setEditPaperCount] = useState(15);
  const [editSources, setEditSources] = useState(['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref']);
  const [editInclusion, setEditInclusion] = useState('');
  const [editExclusion, setEditExclusion] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return projects.filter((p) => {
      if (statusFilter !== 'all' && p.status !== statusFilter) return false;
      if (!q) return true;
      return (
        (p.title || '').toLowerCase().includes(q) ||
        (p.research_topic || '').toLowerCase().includes(q) ||
        (p.domain || '').toLowerCase().includes(q)
      );
    });
  }, [projects, query, statusFilter]);

  const handleDelete = async (projectId) => {
    try {
      await projectsApi.remove(projectId);
      setDeletingId(null);
      showToast('Project deleted cleanly.', 'info');
      if (onProjectsChanged) await onProjectsChanged(projectId);
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const handleStartEdit = (project) => {
    setEditingProject(project);
    setEditTitle(project.title || '');
    setEditTopic(project.research_topic || '');
    setEditQuestion(project.research_question || '');
    setEditDomain(project.domain || '');
    setEditKeywords(Array.isArray(project.keywords_json) ? project.keywords_json.join(', ') : '');
    setEditObjectives(Array.isArray(project.objectives_json) ? project.objectives_json.join('\n') : '');
    setEditYearMin(project.year_min || 2018);
    setEditYearMax(project.year_max || 2026);
    setEditPaperCount(project.paper_count_pref || 15);
    setEditSources(
      Array.isArray(project.preferred_sources_json) && project.preferred_sources_json.length > 0
        ? project.preferred_sources_json
        : ['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref']
    );
    setEditInclusion(Array.isArray(project.inclusion_terms_json) ? project.inclusion_terms_json.join(', ') : '');
    setEditExclusion(Array.isArray(project.exclusion_terms_json) ? project.exclusion_terms_json.join(', ') : '');
  };

  const toggleEditSource = (src) => {
    setEditSources((prev) =>
      prev.includes(src)
        ? (prev.length > 1 ? prev.filter((s) => s !== src) : prev)
        : [...prev, src]
    );
  };

  const handleSaveEdit = async (e) => {
    e.preventDefault();
    if (!editingProject) return;
    const yMin = Number(editYearMin) || 2018;
    const yMax = Number(editYearMax) || 2026;
    if (yMin > yMax) {
      showToast('Year From must be less than or equal to Year To.', 'error');
      return;
    }
    setSavingEdit(true);
    try {
      const updatedId = editingProject.id;
      await projectsApi.update(updatedId, {
        title: editTitle.trim(),
        research_topic: editTopic.trim(),
        research_question: editQuestion.trim(),
        domain: editDomain.trim(),
        keywords: editKeywords.split(',').map((k) => k.trim()).filter(Boolean),
        objectives: editObjectives.split('\n').map((o) => o.trim()).filter(Boolean),
        year_min: yMin,
        year_max: yMax,
        paper_count_pref: Math.max(1, Math.min(50, Number(editPaperCount) || 15)),
        preferred_sources: editSources,
        inclusion_terms: editInclusion.split(',').map((t) => t.trim()).filter(Boolean),
        exclusion_terms: editExclusion.split(',').map((t) => t.trim()).filter(Boolean)
      });
      setEditingProject(null);
      showToast('Updated project settings.', 'success');
      if (onProjectsChanged) await onProjectsChanged(null, updatedId);
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setSavingEdit(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#D7E8DC] pb-5">
        <div>
          <h1 className="font-serif text-2xl font-bold text-[#123D32]">My Research Projects</h1>
          <p className="text-xs text-[#4A5D54] mt-1">
            Select any project to resume discovery, PDF inspection, gap analysis, validation, or report exports.
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigate('create-project')}
          className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer self-start sm:self-auto"
        >
          <PlusCircle className="w-4 h-4" />
          <span>Create Research Project</span>
        </button>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 bg-white border border-[#D1DFD6] rounded-xl p-3.5">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-[#557063] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter by title, research topic, or domain..."
            className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-[#D1DFD6] focus:outline-none focus:ring-1 focus:ring-[#176B50]"
          />
        </div>
        <div className="flex items-center gap-1.5 text-xs">
          {[
            { id: 'all', label: `All (${projects.length})` },
            { id: 'in_progress', label: 'In Progress' },
            { id: 'completed', label: 'Completed' }
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setStatusFilter(tab.id)}
              className={`px-3 py-1.5 rounded-lg font-medium cursor-pointer ${
                statusFilter === tab.id
                  ? 'bg-[#123D32] text-white'
                  : 'text-[#2D4A3E] hover:bg-[#E8F1EA]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-10 text-center space-y-3">
          <FolderKanban className="w-8 h-8 text-[#557063] mx-auto" />
          <h2 className="font-serif text-lg font-bold text-[#123D32]">No matching research projects</h2>
          <p className="text-xs text-[#4A5D54]">
            {projects.length === 0
              ? 'Create your first project to organize discovery, PDF uploads, and gap reports.'
              : 'Try adjusting your search filter or status selection.'}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {filtered.map((p) => (
            <article
              key={p.id}
              className="bg-white border border-[#D1DFD6] rounded-xl p-5 flex flex-col justify-between space-y-4"
            >
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2 text-[11px] font-mono text-[#176B50]">
                  <span className="font-semibold uppercase">{stageLabel(p.current_stage)}</span>
                  <span className="text-[#557063] tabular-nums">{p.year_min}–{p.year_max}</span>
                </div>

                <h2 className="font-serif text-lg font-bold text-[#123D32]">{p.title}</h2>
                <p className="text-xs text-[#395147] leading-relaxed">{p.research_topic}</p>
                {p.research_question && (
                  <p className="text-xs italic text-[#557063] font-serif line-clamp-2">
                    "{p.research_question}"
                  </p>
                )}
              </div>

              <div className="space-y-3 pt-3 border-t border-[#E8F1EA]">
                <div className="text-[11px] font-mono text-[#4A5D54] tabular-nums flex flex-wrap items-center gap-x-2.5 gap-y-1">
                  <span>{p.paper_count} discovered</span>
                  <span aria-hidden="true">·</span>
                  <span>{p.selected_paper_count} selected</span>
                  <span aria-hidden="true">·</span>
                  <span>{p.analysis_count} analyzed</span>
                  <span aria-hidden="true">·</span>
                  <span>{p.gap_count} gaps</span>
                  <span aria-hidden="true">·</span>
                  <span>{p.report_count} reports</span>
                </div>

                {deletingId === p.id ? (
                  <div className="bg-red-50 border border-red-200 rounded-lg p-2.5 flex items-center justify-between gap-2 text-xs">
                    <span className="text-red-900 font-medium">Delete project and uploaded PDFs?</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleDelete(p.id)}
                        className="text-red-700 font-bold hover:underline cursor-pointer"
                      >
                        Confirm Delete
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeletingId(null)}
                        className="text-[#4A5D54] hover:underline cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleStartEdit(p)}
                        className="text-xs text-[#395147] hover:text-[#123D32] px-2.5 py-1.5 rounded-lg border border-[#D1DFD6] hover:bg-[#F2F7F4] flex items-center gap-1 cursor-pointer"
                      >
                        <Pencil className="w-3 h-3" />
                        <span>Edit</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeletingId(p.id)}
                        className="text-xs text-red-700 hover:bg-red-50 px-2.5 py-1.5 rounded-lg border border-red-200 flex items-center gap-1 cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" />
                        <span>Delete</span>
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={() => onOpenProject(p)}
                      className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2 rounded-lg flex items-center gap-1.5 cursor-pointer"
                    >
                      <span>Open Workspace</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Edit Modal */}
      {editingProject && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <form
            onSubmit={handleSaveEdit}
            className="bg-white rounded-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-6 border border-[#D1DFD6] shadow-xl space-y-4"
          >
            <div className="flex items-center justify-between border-b border-[#E8F1EA] pb-3">
              <h2 className="font-serif text-lg font-bold text-[#123D32]">Update Project Settings</h2>
              <button type="button" onClick={() => setEditingProject(null)} className="text-[#557063] hover:text-[#123D32] cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div>
              <label htmlFor="edit-proj-title" className="block text-xs font-semibold text-[#123D32] mb-1">Project Title</label>
              <input
                id="edit-proj-title"
                required
                minLength={3}
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-[#D1DFD6] rounded-lg"
              />
            </div>
            <div>
              <label htmlFor="edit-proj-topic" className="block text-xs font-semibold text-[#123D32] mb-1">Research Topic</label>
              <input
                id="edit-proj-topic"
                required
                minLength={2}
                value={editTopic}
                onChange={(e) => setEditTopic(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-[#D1DFD6] rounded-lg"
              />
            </div>
            <div>
              <label htmlFor="edit-proj-rq" className="block text-xs font-semibold text-[#123D32] mb-1">Research Question</label>
              <textarea
                id="edit-proj-rq"
                rows={2}
                value={editQuestion}
                onChange={(e) => setEditQuestion(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="edit-proj-domain" className="block text-xs font-semibold text-[#123D32] mb-1">Academic Domain</label>
                <input
                  id="edit-proj-domain"
                  value={editDomain}
                  onChange={(e) => setEditDomain(e.target.value)}
                  placeholder="e.g. Computer Science / Artificial Intelligence"
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
              <div>
                <label htmlFor="edit-proj-keywords" className="block text-xs font-semibold text-[#123D32] mb-1">Keywords (comma-separated)</label>
                <input
                  id="edit-proj-keywords"
                  value={editKeywords}
                  onChange={(e) => setEditKeywords(e.target.value)}
                  placeholder="transformer, clinical nlp, calibration"
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
            </div>
            <div>
              <label htmlFor="edit-proj-objectives" className="block text-xs font-semibold text-[#123D32] mb-1">Research Objectives (one per line)</label>
              <textarea
                id="edit-proj-objectives"
                rows={2}
                value={editObjectives}
                onChange={(e) => setEditObjectives(e.target.value)}
                className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
              />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label htmlFor="edit-proj-ymin" className="block text-xs font-semibold text-[#123D32] mb-1">Year From</label>
                <input
                  id="edit-proj-ymin"
                  type="number"
                  min={1950}
                  max={2026}
                  value={editYearMin}
                  onChange={(e) => setEditYearMin(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
              <div>
                <label htmlFor="edit-proj-ymax" className="block text-xs font-semibold text-[#123D32] mb-1">Year To</label>
                <input
                  id="edit-proj-ymax"
                  type="number"
                  min={1950}
                  max={2026}
                  value={editYearMax}
                  onChange={(e) => setEditYearMax(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
              <div>
                <label htmlFor="edit-proj-count" className="block text-xs font-semibold text-[#123D32] mb-1">Papers Target</label>
                <input
                  id="edit-proj-count"
                  type="number"
                  min={1}
                  max={50}
                  value={editPaperCount}
                  onChange={(e) => setEditPaperCount(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
            </div>
            <div>
              <div className="block text-xs font-semibold text-[#123D32] mb-1.5">Preferred Literature Databases</div>
              <div className="flex flex-wrap gap-2">
                {['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref', 'IEEE Xplore'].map((src) => {
                  const active = editSources.includes(src);
                  return (
                    <button
                      key={src}
                      type="button"
                      onClick={() => toggleEditSource(src)}
                      className={`text-xs px-2.5 py-1 rounded-md border cursor-pointer ${
                        active
                          ? 'bg-[#123D32] text-white border-[#123D32] font-semibold'
                          : 'bg-[#F8FAF9] text-[#395147] border-[#D1DFD6]'
                      }`}
                    >
                      {src}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label htmlFor="edit-proj-inc" className="block text-xs font-semibold text-[#123D32] mb-1">Inclusion Terms (comma-separated)</label>
                <input
                  id="edit-proj-inc"
                  value={editInclusion}
                  onChange={(e) => setEditInclusion(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
              <div>
                <label htmlFor="edit-proj-exc" className="block text-xs font-semibold text-[#123D32] mb-1">Exclusion Terms (comma-separated)</label>
                <input
                  id="edit-proj-exc"
                  value={editExclusion}
                  onChange={(e) => setEditExclusion(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-[#D1DFD6] rounded-lg"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditingProject(null)}
                className="px-4 py-2 text-xs border border-[#D1DFD6] rounded-lg cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingEdit}
                className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer"
              >
                {savingEdit ? 'Saving...' : 'Save Changes'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
