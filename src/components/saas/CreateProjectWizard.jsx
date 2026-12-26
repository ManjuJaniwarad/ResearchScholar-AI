import React, { useState } from 'react';
import { ArrowRight, Plus, X } from 'lucide-react';
import { projectsApi } from '../../services/apiClient.js';

const DOMAIN_OPTIONS = [
  'Computer Science / Artificial Intelligence',
  'Biomedicine & Health Sciences',
  'Physics & Astronomy',
  'Materials Science & Chemistry',
  'Environmental & Climate Sciences',
  'Mathematics & Statistics',
  'Economics & Quantitative Finance',
  'Social & Cognitive Sciences',
  'Engineering & Robotics',
  'Interdisciplinary Studies'
];

const SOURCE_OPTIONS = ['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref', 'IEEE Xplore'];

export default function CreateProjectWizard({ onCreated, onCancel, showToast = () => {} }) {
  const [title, setTitle] = useState('');
  const [researchTopic, setResearchTopic] = useState('');
  const [researchQuestion, setResearchQuestion] = useState('');
  const [domain, setDomain] = useState(DOMAIN_OPTIONS[0]);
  const [objectives, setObjectives] = useState(['']);
  const [keywordInput, setKeywordInput] = useState('');
  const [keywords, setKeywords] = useState([]);
  const [yearMin, setYearMin] = useState(2019);
  const [yearMax, setYearMax] = useState(2026);
  const [paperCountPref, setPaperCountPref] = useState(10);
  const [preferredSources, setPreferredSources] = useState(['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref']);
  const [inclusionInput, setInclusionInput] = useState('');
  const [exclusionInput, setExclusionInput] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleAddKeyword = () => {
    const trimmed = keywordInput.trim();
    if (trimmed && !keywords.includes(trimmed)) {
      setKeywords([...keywords, trimmed]);
      setKeywordInput('');
    }
  };

  const toggleSource = (src) => {
    if (preferredSources.includes(src)) {
      if (preferredSources.length > 1) {
        setPreferredSources(preferredSources.filter((s) => s !== src));
      }
    } else {
      setPreferredSources([...preferredSources, src]);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      const created = await projectsApi.create({
        title: title.trim(),
        research_topic: researchTopic.trim(),
        research_question: researchQuestion.trim(),
        objectives: objectives.map((o) => o.trim()).filter(Boolean),
        domain,
        keywords,
        year_min: Number(yearMin) || 2019,
        year_max: Number(yearMax) || 2026,
        paper_count_pref: Number(paperCountPref) || 10,
        preferred_sources: preferredSources,
        inclusion_terms: inclusionInput.split(',').map((s) => s.trim()).filter(Boolean),
        exclusion_terms: exclusionInput.split(',').map((s) => s.trim()).filter(Boolean)
      });
      showToast(`Created project "${created.title}".`, 'success');
      if (onCreated) await onCreated(created);
    } catch (err) {
      setError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="border-b border-[#D7E8DC] pb-4">
        <div className="text-xs font-mono uppercase tracking-wider text-[#176B50] font-semibold">
          New Synthesis Workspace
        </div>
        <h1 className="font-serif text-2xl sm:text-3xl font-bold text-[#123D32] mt-1">
          Create Research Project
        </h1>
        <p className="text-xs text-[#4A5D54] mt-1">
          Define your research inquiry and corpus parameters. Your project immediately advances to Paper Discovery with these settings pre-loaded.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {error && (
          <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs">
            {error}
          </div>
        )}

        <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">
            1. Research Scope &amp; Question
          </h2>

          <div>
            <label htmlFor="proj-title" className="block text-xs font-semibold text-[#123D32] mb-1">
              Project Title *
            </label>
            <input
              id="proj-title"
              type="text"
              required
              minLength={3}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Differential Privacy Trade-offs in Clinical Federated Learning"
              className="w-full px-3.5 py-2.5 rounded-lg border border-[#D1DFD6] text-sm focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>

          <div>
            <label htmlFor="proj-topic" className="block text-xs font-semibold text-[#123D32] mb-1">
              Research Topic *
            </label>
            <input
              id="proj-topic"
              type="text"
              required
              minLength={2}
              value={researchTopic}
              onChange={(e) => setResearchTopic(e.target.value)}
              placeholder="e.g., Federated learning privacy guarantees in healthcare diagnostics"
              className="w-full px-3.5 py-2.5 rounded-lg border border-[#D1DFD6] text-sm focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>

          <div>
            <label htmlFor="proj-rq" className="block text-xs font-semibold text-[#123D32] mb-1">
              Primary Research Question
            </label>
            <textarea
              id="proj-rq"
              rows={2}
              value={researchQuestion}
              onChange={(e) => setResearchQuestion(e.target.value)}
              placeholder="e.g., How do differential privacy budgets impact convergence across non-IID multi-hospital cohorts?"
              className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-xs focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#123D32]">Research Objectives (Optional)</span>
              <button
                type="button"
                onClick={() => setObjectives([...objectives, ''])}
                className="text-xs font-semibold text-[#176B50] hover:underline flex items-center gap-1 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Objective</span>
              </button>
            </div>
            {objectives.map((obj, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <input
                  type="text"
                  value={obj}
                  onChange={(e) => {
                    const next = [...objectives];
                    next[idx] = e.target.value;
                    setObjectives(next);
                  }}
                  placeholder={`Objective ${idx + 1}...`}
                  className="flex-1 px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs"
                />
                {objectives.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setObjectives(objectives.filter((_, i) => i !== idx))}
                    aria-label="Remove objective"
                    className="text-[#557063] hover:text-red-700 p-1 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">
            2. Discovery Boundaries &amp; Sources
          </h2>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label htmlFor="proj-domain" className="block text-xs font-semibold text-[#123D32] mb-1">
                Research Domain
              </label>
              <select
                id="proj-domain"
                value={domain}
                onChange={(e) => setDomain(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs bg-white"
              >
                {DOMAIN_OPTIONS.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="proj-kw-input" className="block text-xs font-semibold text-[#123D32] mb-1">
                Seed Keywords
              </label>
              <div className="flex gap-2">
                <input
                  id="proj-kw-input"
                  type="text"
                  value={keywordInput}
                  onChange={(e) => setKeywordInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ',') {
                      e.preventDefault();
                      handleAddKeyword();
                    }
                  }}
                  placeholder="Type keyword and Enter"
                  className="flex-1 px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs"
                />
                <button
                  type="button"
                  onClick={handleAddKeyword}
                  className="bg-[#E8F1EA] text-[#123D32] px-3 py-2 rounded-lg text-xs font-semibold cursor-pointer"
                >
                  Add
                </button>
              </div>
              {keywords.length > 0 && (
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {keywords.map((k) => (
                    <span key={k} className="inline-flex items-center gap-1 bg-[#F2F7F4] border border-[#D1DFD6] px-2 py-0.5 rounded text-[11px] text-[#123D32]">
                      <span>{k}</span>
                      <button type="button" onClick={() => setKeywords(keywords.filter((x) => x !== k))} className="cursor-pointer">
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label htmlFor="proj-year-min" className="block text-xs font-semibold text-[#123D32] mb-1">
                From Year
              </label>
              <input
                id="proj-year-min"
                type="number"
                min={1950}
                max={2026}
                value={yearMin}
                onChange={(e) => setYearMin(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs font-mono tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="proj-year-max" className="block text-xs font-semibold text-[#123D32] mb-1">
                To Year
              </label>
              <input
                id="proj-year-max"
                type="number"
                min={1950}
                max={2026}
                value={yearMax}
                onChange={(e) => setYearMax(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs font-mono tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="proj-count" className="block text-xs font-semibold text-[#123D32] mb-1">
                Target Papers (1–50)
              </label>
              <input
                id="proj-count"
                type="number"
                min={1}
                max={50}
                value={paperCountPref}
                onChange={(e) => setPaperCountPref(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs font-mono tabular-nums"
              />
            </div>
          </div>

          <div>
            <div className="text-xs font-semibold text-[#123D32] mb-2">Preferred Academic Sources</div>
            <div className="flex flex-wrap gap-2">
              {SOURCE_OPTIONS.map((src) => {
                const checked = preferredSources.includes(src);
                return (
                  <label
                    key={src}
                    className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs cursor-pointer ${
                      checked
                        ? 'bg-[#E8F1EA] border-[#176B50] text-[#123D32] font-semibold'
                        : 'bg-white border-[#D1DFD6] text-[#4A5D54]'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleSource(src)}
                      className="accent-[#123D32]"
                    />
                    <span>{src}</span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label htmlFor="proj-inc" className="block text-xs font-semibold text-[#123D32] mb-1">
                Inclusion Terms (comma-separated)
              </label>
              <input
                id="proj-inc"
                type="text"
                value={inclusionInput}
                onChange={(e) => setInclusionInput(e.target.value)}
                placeholder="e.g., benchmark, randomized"
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs"
              />
            </div>
            <div>
              <label htmlFor="proj-exc" className="block text-xs font-semibold text-[#123D32] mb-1">
                Exclusion Terms (comma-separated)
              </label>
              <input
                id="proj-exc"
                type="text"
                value={exclusionInput}
                onChange={(e) => setExclusionInput(e.target.value)}
                placeholder="e.g., editorial, retracted"
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs"
              />
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-3">
          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="px-4 py-2.5 text-xs font-semibold border border-[#D1DFD6] rounded-lg text-[#395147] hover:bg-white cursor-pointer"
            >
              Cancel
            </button>
          )}
          <button
            type="submit"
            disabled={isSubmitting || title.trim().length < 3 || researchTopic.trim().length < 2}
            className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-6 py-2.5 rounded-lg flex items-center gap-2 cursor-pointer"
          >
            <span>{isSubmitting ? 'Creating Project...' : 'Create Project & Go to Discovery'}</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </form>
    </div>
  );
}
