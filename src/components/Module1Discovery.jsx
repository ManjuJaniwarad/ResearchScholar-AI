import React, { useState } from 'react';
import {
  Search,
  Sparkles,
  Database,
  Bookmark,
  FileCode,
  Check,
  Copy,
  Download,
  ArrowRight,
  ShieldCheck,
  Cpu,
  Layers,
  ChevronRight,
  Code,
  Workflow
} from 'lucide-react';
import SearchWorkspace from './SearchWorkspace.jsx';
import SearchResults from './SearchResults.jsx';
import SavedPapersView from './SavedPapersView.jsx';
import PaperDetailsModal from './PaperDetailsModal.jsx';
import OrchestrationWorkspace from './OrchestrationWorkspace.jsx';
import PipelineRunnerPanel from './saas/PipelineRunnerPanel.jsx';
import { discoveryApi } from '../services/apiClient.js';
import { copyToClipboard } from '../utils/clipboard.js';

export default function Module1Discovery({
  activeProject = null,
  initialSearchData = null,
  initialSelectedIds = null,
  initialSubTab = null,
  uploadedPdfs = {},
  onPdfUploaded = null,
  onPreviewPdf = null,
  onPipelineStateSync = null,
  onNavigateValidation = null,
  onOpenReport = null,
  onDiscoveryComplete = null,
  onSelectionSynced = null,
  onSearchStarted,
  onSendToModule2,
  onNavigateToModule2,
  onOpenOrchestrationResult,
  showToast = () => {}
}) {
  const [subView, setSubView] = useState(() => {
    if (initialSubTab && ['workspace', 'results', 'saved', 'orchestrator'].includes(initialSubTab)) {
      return initialSubTab;
    }
    return initialSearchData?.papers?.length ? 'results' : 'workspace';
  });
  const [isLoading, setIsLoading] = useState(false);
  const [discoveryError, setDiscoveryError] = useState(null);
  const [searchData, setSearchData] = useState(initialSearchData);
  const [selectedPaperIds, setSelectedPaperIds] = useState(() => {
    if (initialSelectedIds) return new Set(initialSelectedIds);
    return new Set((initialSearchData?.papers || []).map((p) => p.paper_id));
  });
  const [selectedPaper, setSelectedPaper] = useState(null);
  const [showOutput1Modal, setShowOutput1Modal] = useState(false);
  const [savedPapers, setSavedPapers] = useState(() => {
    if (activeProject) return [];
    try {
      const saved = localStorage.getItem('researchscholar_saved_papers');
      if (saved) return JSON.parse(saved);
    } catch (e) {}
    return [];
  });
  const [copied, setCopied] = useState(false);

  // Sync state when active project or persisted search data changes
  React.useEffect(() => {
    setSearchData(initialSearchData);
    setDiscoveryError(null);
    if (initialSelectedIds) {
      setSelectedPaperIds(new Set(initialSelectedIds));
    } else if (initialSearchData?.papers) {
      setSelectedPaperIds(new Set(initialSearchData.papers.map((p) => p.paper_id)));
    } else {
      setSelectedPaperIds(new Set());
    }
    if (initialSubTab && ['workspace', 'results', 'saved', 'orchestrator'].includes(initialSubTab)) {
      setSubView(initialSubTab);
    } else if (initialSearchData?.papers?.length) {
      setSubView('results');
    } else {
      setSubView('workspace');
    }
  }, [activeProject?.id, initialSearchData, initialSubTab]);

  // Hydrate saved papers from authenticated API when logged in
  React.useEffect(() => {
    if (!activeProject) return;
    let mounted = true;
    discoveryApi
      .listSavedPapers()
      .then((res) => {
        if (mounted && Array.isArray(res?.papers)) {
          setSavedPapers(res.papers);
        }
      })
      .catch((err) => {
        if (mounted) {
          setSavedPapers([]);
          showToast(err.message || 'Could not load saved papers library.', 'error');
        }
      });
    return () => {
      mounted = false;
    };
  }, [activeProject?.id]);

  // Agent State
  const [agentPhase, setAgentPhase] = useState('READY'); // 'READY', 'EXPANDING', 'SEARCHING', 'RANKING', 'COMPLETE'

  const handleSearch = async (formValues) => {
    const cleanTopic = (formValues?.topic || '').trim();
    if (cleanTopic.length < 2) {
      const msg = 'Research topic is required and must be at least 2 characters.';
      setDiscoveryError(msg);
      showToast(msg, 'error');
      return;
    }
    setIsLoading(true);
    setDiscoveryError(null);
    setAgentPhase('EXPANDING');
    if (onSearchStarted) onSearchStarted();

    try {
      const res = activeProject?.id
        ? await discoveryApi.discoverProject(activeProject.id, {
            ...formValues,
            topic: cleanTopic,
            project_id: activeProject.id,
            objectives: activeProject.objectives_json || []
          })
        : await discoveryApi.searchAcademic({ ...formValues, topic: cleanTopic });

      const result = {
        output1: res.output1,
        papers: res.papers || [],
        expansion: res.expansion || res.output1?.search_metadata?.query_expansion || {},
        stats: {
          sourcesSucceeded: res.sourcesSucceeded || [],
          sourceAttribution: res.sourceAttribution || {}
        }
      };

      setSearchData(result);
      const nextSelected = new Set(
        (result.papers || []).filter((p) => p.is_selected !== false).map((p) => p.paper_id)
      );
      setSelectedPaperIds(nextSelected);
      setAgentPhase('COMPLETE');
      setSubView('results');

      if (onDiscoveryComplete) {
        await onDiscoveryComplete(result);
      }

      if (result.papers && result.papers.length > 0) {
        if (!activeProject && onSendToModule2 && result.output1) {
          onSendToModule2(result.output1);
        }
        showToast(
          `Discovered ${result.papers.length} verified paper(s) from ${(result.stats?.sourcesSucceeded || []).join(', ') || 'local corpus'}!`,
          'success'
        );
      } else {
        const obs = result.output1?.search_metadata?.query_expansion?.corpusObservations;
        showToast(
          obs || 'No genuinely relevant papers matched your topic. Review source status or adjust filters.',
          'warning'
        );
      }
    } catch (err) {
      console.error('Search error:', err);
      setDiscoveryError(err.message);
      showToast(err.message, 'error');
      setAgentPhase('READY');
    } finally {
      setIsLoading(false);
    }
  };

  const syncSelections = async (nextSet) => {
    setSelectedPaperIds(nextSet);
    if (!activeProject?.id || !searchData?.papers?.length) return;
    try {
      const selections = searchData.papers.map((p) => ({
        paper_id: p.paper_id,
        is_selected: nextSet.has(p.paper_id)
      }));
      await discoveryApi.saveSelection(activeProject.id, selections);
      if (onSelectionSynced) onSelectionSynced(nextSet);
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const handleToggleSelectPaper = (paperId) => {
    const next = new Set(selectedPaperIds);
    if (next.has(paperId)) next.delete(paperId);
    else next.add(paperId);
    syncSelections(next);
  };

  const handleSelectAllPapers = () => {
    syncSelections(new Set((searchData?.papers || []).map((p) => p.paper_id)));
  };

  const handleDeselectAllPapers = () => {
    syncSelections(new Set());
  };

  const handleContinueToAnalysis = () => {
    if (!searchData?.output1) return;
    const selectedOnly = (searchData.papers || []).filter((p) => selectedPaperIds.has(p.paper_id));
    if (selectedOnly.length === 0) {
      showToast('Select at least one paper to analyze in Module 2.', 'warning');
      return;
    }
    const payload = {
      ...searchData.output1,
      papers: selectedOnly
    };
    if (onSendToModule2) onSendToModule2(payload);
    if (onNavigateToModule2) onNavigateToModule2();
  };

  const handleCopyOutput1Json = async () => {
    if (!searchData?.output1) return;
    await copyToClipboard(JSON.stringify(searchData.output1, null, 2));
    setCopied(true);
    showToast('Copied Output 1 JSON to clipboard.', 'success');
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownloadOutput1Json = () => {
    if (!searchData?.output1) return;
    const blob = new Blob([JSON.stringify(searchData.output1, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `ResearchScholar_Output1_${searchData.output1.project_id || 'discovery'}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast('Downloaded Output 1 JSON.', 'success');
  };

  const handleToggleSavePaper = async (paper, tagsArray, userNote) => {
    if (!paper || !paper.paper_id) return;
    const hasNotesOrTags = tagsArray !== undefined || userNote !== undefined;
    const exists = savedPapers.some(p => p.paper_id === paper.paper_id);
    let updated;
    let toastMsg;
    let toastType;

    if (exists && !hasNotesOrTags) {
      updated = savedPapers.filter(p => p.paper_id !== paper.paper_id);
      toastMsg = 'Paper removed from saved bookshelf.';
      toastType = 'info';
    } else if (exists && hasNotesOrTags) {
      updated = savedPapers.map(p =>
        p.paper_id === paper.paper_id
          ? { ...p, tags: tagsArray ?? p.tags, notes: userNote ?? p.notes }
          : p
      );
      toastMsg = 'Updated saved paper notes and tags.';
      toastType = 'success';
    } else {
      const enrichedPaper = hasNotesOrTags
        ? { ...paper, tags: tagsArray || [], notes: userNote || '' }
        : paper;
      updated = [...savedPapers, enrichedPaper];
      toastMsg = 'Paper saved to your collection.';
      toastType = 'success';
    }

    const prevSaved = savedPapers;
    setSavedPapers(updated);
    if (!activeProject?.id) {
      try {
        localStorage.setItem('researchscholar_saved_papers', JSON.stringify(updated));
      } catch (e) {}
    }

    if (activeProject?.id) {
      try {
        await discoveryApi.toggleSavePaper(activeProject.id, {
          paper_id: paper.paper_id,
          is_saved: hasNotesOrTags ? true : !exists,
          tags: tagsArray,
          notes: userNote,
          paper
        });
      } catch (err) {
        setSavedPapers(prevSaved);
        showToast(err.message || 'Failed to sync saved paper with your account.', 'error');
        return;
      }
    }
    showToast(toastMsg, toastType);
  };

  const handleRemoveSavedPaper = async (paperIdOrObj) => {
    const targetId = typeof paperIdOrObj === 'string' ? paperIdOrObj : paperIdOrObj?.paper_id;
    if (!targetId) return;
    const prevSaved = savedPapers;
    const updated = savedPapers.filter(p => p.paper_id !== targetId);
    setSavedPapers(updated);
    if (!activeProject?.id) {
      try {
        localStorage.setItem('researchscholar_saved_papers', JSON.stringify(updated));
      } catch (e) {}
    }
    if (activeProject?.id) {
      try {
        await discoveryApi.toggleSavePaper(activeProject.id, {
          paper_id: targetId,
          is_saved: false
        });
      } catch (err) {
        setSavedPapers(prevSaved);
        showToast(err.message || 'Failed to remove paper from your saved library.', 'error');
        return;
      }
    }
    showToast('Paper removed from saved bookshelf.', 'info');
  };

  const savedIdsSet = new Set(savedPapers.map(p => p.paper_id));

  const handleSearchNewTopic = () => {
    setSubView('workspace');
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const workspaceEl = document.getElementById('scholar-paper-discovery-workspace');
        if (workspaceEl) {
          const headerEl = document.querySelector('header');
          const headerHeight = headerEl ? headerEl.getBoundingClientRect().height : 96;
          const subNavOffset = 56;
          const targetTop = workspaceEl.getBoundingClientRect().top + window.scrollY - headerHeight - subNavOffset;
          window.scrollTo({
            top: Math.max(0, targetTop),
            behavior: 'smooth'
          });
        }
        const topicInput = document.getElementById('research-topic');
        if (topicInput && typeof topicInput.focus === 'function') {
          topicInput.focus({ preventScroll: true });
        }
      });
    });
  };

  return (
    <div className="min-h-screen bg-[#F8FAF9] text-[#1D2A24] pb-24">
      {/* Module 1 Header Banner */}
      <section className="bg-gradient-to-r from-[#123D32] via-[#176B50] to-[#123D32] text-white pt-8 pb-10 px-4 sm:px-6 lg:px-8 border-b border-[#245D4B] shadow-inner">
        <div className="max-w-7xl mx-auto">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center space-x-2 bg-emerald-950/60 border border-emerald-400/30 px-3 py-1 rounded-full text-xs font-mono text-emerald-300 mb-2">
                <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
                <span>STEP 1: DISCOVERY AGENT</span>
                <span>•</span>
                <span>FEDERATED SCHOLARLY SEARCH</span>
              </div>
              <h1 className="text-2xl sm:text-3xl font-serif font-bold text-white tracking-tight">
                Module 1: Research Paper Discovery
              </h1>
              <p className="text-emerald-100/90 text-sm mt-1 max-w-2xl leading-relaxed font-sans">
                Enter your research topic. The Discovery Agent searches real academic indexes (OpenAlex, arXiv, Semantic Scholar, Crossref), eliminates duplicates using mathematical distance metrics, and <strong className="text-white font-semibold">passes selected papers cleanly to Module 2</strong>.
              </p>
            </div>

            {/* Quick Actions */}
            <div className="flex items-center space-x-3">
              <button
                type="button"
                onClick={() => setSubView('orchestrator')}
                className={`text-xs px-4 py-2.5 rounded-lg font-bold transition-colors flex items-center space-x-1.5 cursor-pointer shadow whitespace-nowrap shrink-0 ${
                  subView === 'orchestrator'
                    ? 'bg-white text-[#123D32]'
                    : 'bg-[#0E3027] hover:bg-[#174A3D] text-emerald-200 border border-emerald-400/50'
                }`}
              >
                <Workflow className="w-4 h-4" />
                <span>Orchestration Agent</span>
              </button>

              <button
                onClick={handleSearchNewTopic}
                className="bg-emerald-500 hover:bg-emerald-400 text-[#0E3027] text-xs px-4 py-2.5 rounded-lg font-bold transition-colors flex items-center space-x-1.5 cursor-pointer shadow whitespace-nowrap shrink-0"
              >
                <Search className="w-4 h-4 text-[#0E3027]" />
                <span>Search New Topic</span>
              </button>

              {searchData?.papers?.length > 0 && onNavigateToModule2 && (
                <button
                  onClick={onNavigateToModule2}
                  className="bg-[#0D2D25] hover:bg-[#15463A] text-emerald-200 border border-emerald-500/50 text-xs px-4 py-2.5 rounded-lg font-semibold transition-colors flex items-center space-x-1.5 cursor-pointer"
                >
                  <span>Go to Module 2</span>
                  <ArrowRight className="w-4 h-4 text-emerald-400" />
                </button>
              )}
            </div>
          </div>

          {/* Simple Pipeline Breadcrumb */}
          <div className="mt-6 bg-[#0E3027]/90 border border-[#2B7A63] rounded-xl p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center space-x-2 text-emerald-200">
              <span className="bg-emerald-400 text-[#123D32] font-bold px-2 py-0.5 rounded text-[11px]">
                1. Discovery Active
              </span>
              <span className="text-emerald-400 font-bold">➔</span>
              <span className="text-emerald-300/80">2. Analysis (Automatic)</span>
              <span className="text-emerald-400 font-bold">➔</span>
              <span className="text-emerald-300/80">3. Gap Identification (Automatic)</span>
            </div>

            <div className="text-[11px] font-mono text-emerald-300">
              {searchData
                ? (activeProject
                    ? `${searchData.papers?.length} found • ${selectedPaperIds.size} selected for Module 2`
                    : `${searchData.papers?.length} papers found • Sent to Module 2`)
                : 'Ready for search'}
            </div>
          </div>
        </div>
      </section>

      {/* Sub-view switcher */}
      <div className="bg-white border-b border-[#D7E8DC] relative z-30 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-wrap items-center justify-between gap-2 py-2">
          <div className="flex items-center space-x-2 text-xs font-medium">
            <button
              onClick={() => setSubView('workspace')}
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                subView === 'workspace'
                  ? 'bg-[#123D32] text-white font-semibold'
                  : 'text-[#2D4A3E] hover:bg-[#E8F1EA]'
              }`}
            >
              <Search className="w-3.5 h-3.5" />
              <span>Search Form</span>
            </button>

            <button
              onClick={() => setSubView('results')}
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                subView === 'results'
                  ? 'bg-[#123D32] text-white font-semibold'
                  : 'text-[#2D4A3E] hover:bg-[#E8F1EA]'
              }`}
            >
              <Database className="w-3.5 h-3.5" />
              <span>Discovered Papers</span>
              {searchData?.papers?.length > 0 && (
                <span className="bg-emerald-100 text-[#123D32] px-1.5 py-0.2 rounded-full text-[10px] font-bold">
                  {searchData.papers.length}
                </span>
              )}
            </button>

            <button
              onClick={() => setSubView('saved')}
              className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg transition-colors cursor-pointer ${
                subView === 'saved'
                  ? 'bg-[#123D32] text-white font-semibold'
                  : 'text-[#2D4A3E] hover:bg-[#E8F1EA]'
              }`}
            >
              <Bookmark className="w-3.5 h-3.5" />
              <span>Saved Papers</span>
              {savedPapers.length > 0 && (
                <span className="bg-emerald-100 text-[#123D32] px-1.5 py-0.2 rounded-full text-[10px] font-bold">
                  {savedPapers.length}
                </span>
              )}
            </button>
          </div>

          <div className="text-xs text-emerald-800 font-medium">
            100% Automated Pipeline: No Manual Copy/Paste
          </div>
        </div>
      </div>

      {/* Main Content Area */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-6 space-y-6">
        {activeProject?.id && subView !== 'orchestrator' && (
          <PipelineRunnerPanel
            projectId={activeProject.id}
            projectTitle={activeProject.title}
            onPipelineStateSync={onPipelineStateSync}
            onNavigateValidation={onNavigateValidation}
            onOpenReport={onOpenReport}
            showToast={showToast}
          />
        )}

        {/* Automatic Handoff Notification Banner */}
        {searchData?.papers?.length > 0 && subView === 'results' && (
          <div className="mb-6 bg-emerald-50 border border-emerald-300 rounded-xl p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 shadow-xs">
            <div className="flex items-center space-x-3">
              <div className="w-8 h-8 rounded-full bg-emerald-600 text-white flex items-center justify-center flex-shrink-0 font-bold text-sm">
                ✓
              </div>
              <div>
                <h4 className="text-sm font-bold text-emerald-950">
                  {activeProject
                    ? `${searchData.papers.length} Papers Discovered (${selectedPaperIds.size} Selected for Module 2)`
                    : `${searchData.papers.length} Papers Discovered & Transferred to Module 2`}
                </h4>
                <p className="text-xs text-emerald-800 mt-0.5">
                  {activeProject
                    ? 'Review and select the papers you want analyzed below, then click "Send Selected to Module 2" or open Module 2 directly.'
                    : 'The Discovery Agent completed retrieval. Module 2 (Paper Analysis) is ready.'}
                </p>
              </div>
            </div>

            {activeProject ? (
              <button
                type="button"
                onClick={handleContinueToAnalysis}
                className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs px-4 py-2 rounded-lg font-bold transition-colors flex items-center space-x-1.5 cursor-pointer shadow-sm self-start sm:self-auto flex-shrink-0"
              >
                <span>Analyze Selected ({selectedPaperIds.size}) in Module 2</span>
                <ArrowRight className="w-4 h-4 text-emerald-300" />
              </button>
            ) : (
              onNavigateToModule2 && (
                <button
                  onClick={onNavigateToModule2}
                  className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs px-4 py-2 rounded-lg font-bold transition-colors flex items-center space-x-1.5 cursor-pointer shadow-sm self-start sm:self-auto flex-shrink-0"
                >
                  <span>Open Module 2: Paper Analysis</span>
                  <ArrowRight className="w-4 h-4 text-emerald-300" />
                </button>
              )
            )}
          </div>
        )}

        {discoveryError && (
          <div role="alert" className="mb-6 bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs">
            <div className="font-bold">Discovery Agent Notice</div>
            <p className="mt-0.5">{discoveryError}</p>
          </div>
        )}

        {subView === 'workspace' && (
          <SearchWorkspace
            onSearch={handleSearch}
            isLoading={isLoading}
            initialValues={
              activeProject
                ? {
                    topic: activeProject.research_topic,
                    question: activeProject.research_question || '',
                    domain: activeProject.domain || 'All Academic Domains',
                    keywords: activeProject.keywords_json || [],
                    yearRange: [activeProject.year_min || 2018, activeProject.year_max || 2026],
                    preferredSources: activeProject.preferred_sources_json || ['OpenAlex', 'arXiv', 'Semantic Scholar', 'Crossref'],
                    papersRequired: activeProject.paper_count_pref || 15,
                    inclusionTerms: activeProject.inclusion_terms_json || [],
                    exclusionTerms: activeProject.exclusion_terms_json || []
                  }
                : searchData?.queryExpansion
            }
          />
        )}

        {subView === 'results' && (
          <SearchResults
            searchData={searchData}
            onOpenPaperDetails={(paper) => setSelectedPaper(paper)}
            onSavePaper={handleToggleSavePaper}
            savedPaperIds={savedIdsSet}
            selectedPaperIds={selectedPaperIds}
            onToggleSelectPaper={handleToggleSelectPaper}
            onSelectAllPapers={handleSelectAllPapers}
            onDeselectAllPapers={handleDeselectAllPapers}
            onContinueToAnalysis={handleContinueToAnalysis}
            onQuickCopy={handleCopyOutput1Json}
            copied={copied}
            onGoToOutput={() => setShowOutput1Modal(true)}
            onBackToWorkspace={handleSearchNewTopic}
          />
        )}

        {subView === 'saved' && (
          <SavedPapersView
            savedPapers={savedPapers}
            onOpenPaperDetails={(paper) => setSelectedPaper(paper)}
            onRemovePaper={handleRemoveSavedPaper}
            onExportSavedAsOutput1={(customOutput) => {
              if (onSendToModule2) onSendToModule2(customOutput);
              if (onNavigateToModule2) onNavigateToModule2();
              showToast(`Transferred ${customOutput.papers?.length || 0} saved paper(s) to Module 2.`, 'success');
            }}
            onGoToWorkspace={handleSearchNewTopic}
          />
        )}

        {subView === 'orchestrator' && (
          <OrchestrationWorkspace
            activeProjectId={activeProject?.id || null}
            initialTopic={activeProject?.research_topic || searchData?.output1?.research_topic || ''}
            initialQuestion={activeProject?.research_question || searchData?.output1?.research_question || ''}
            onReturnToDiscovery={() => setSubView('workspace')}
            onOpenReportInModule3={(orchestrationResult) => {
              if (onOpenOrchestrationResult) {
                onOpenOrchestrationResult(orchestrationResult);
              }
            }}
            showToast={showToast}
          />
        )}
      </main>

      {/* Paper Details Modal */}
      {selectedPaper && (
        <PaperDetailsModal
          paper={selectedPaper}
          onClose={() => setSelectedPaper(null)}
          onSave={handleToggleSavePaper}
          isSaved={savedIdsSet.has(selectedPaper.paper_id)}
          activeProjectId={activeProject?.id || null}
          uploadedPdf={uploadedPdfs[selectedPaper.paper_id] || null}
          onPdfUploaded={onPdfUploaded}
          onPreviewPdf={onPreviewPdf}
        />
      )}

      {/* Output 1 JSON Review, Copy & Download Modal */}
      {showOutput1Modal && searchData?.output1 && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-xl max-w-3xl w-full p-6 shadow-xl max-h-[85vh] flex flex-col">
            <div className="flex items-center justify-between pb-3 border-b border-gray-100 gap-2">
              <div className="flex items-center space-x-2">
                <Code className="w-4 h-4 text-[#176B50]" />
                <h3 className="text-sm font-bold text-[#123D32]">Output 1 JSON Manifest (Schema v1.0.0)</h3>
              </div>
              <div className="flex items-center space-x-2">
                <button
                  onClick={handleCopyOutput1Json}
                  className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs px-3 py-1 rounded-md font-semibold flex items-center space-x-1 cursor-pointer"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-700" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copied ? 'Copied!' : 'Copy JSON'}</span>
                </button>
                <button
                  onClick={handleDownloadOutput1Json}
                  className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs px-3 py-1 rounded-md font-semibold flex items-center space-x-1 cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download</span>
                </button>
                <button
                  onClick={() => setShowOutput1Modal(false)}
                  className="text-gray-400 hover:text-gray-600 text-sm font-bold cursor-pointer px-1"
                >
                  ✕
                </button>
              </div>
            </div>
            <pre className="mt-3 bg-[#0D2D25] text-emerald-200 p-4 rounded-lg font-mono text-xs overflow-auto flex-1">
              {JSON.stringify(searchData.output1, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
