import React, { useState, useMemo } from 'react';
import {
  FileText,
  Copy,
  Check,
  ExternalLink,
  Download,
  Bookmark,
  BookmarkCheck,
  Sparkles,
  Filter,
  ArrowUpDown,
  BookOpen,
  Calendar,
  Award,
  Layers,
  ChevronDown,
  ChevronUp,
  ShieldCheck,
  CheckCircle2,
  FileCheck2,
  Lock,
  Unlock,
  RotateCcw
} from 'lucide-react';
import {
  DEFAULT_DISCOVERY_FILTERS,
  extractUniqueVenues,
  countActiveDiscoveryFilters,
  filterAndSortPapers
} from '../utils/discoveryFilters.js';

export default function SearchResults({
  searchData,
  onOpenPaperDetails,
  onSavePaper,
  savedPaperIds = new Set(),
  selectedPaperIds = null,
  onToggleSelectPaper = null,
  onSelectAllPapers = null,
  onDeselectAllPapers = null,
  onContinueToAnalysis = null,
  onQuickCopy,
  copied,
  onGoToOutput,
  onBackToWorkspace
}) {
  const [filterSource, setFilterSource] = useState(DEFAULT_DISCOVERY_FILTERS.source);
  const [filterOA, setFilterOA] = useState(DEFAULT_DISCOVERY_FILTERS.oa);
  const [filterMinScore, setFilterMinScore] = useState(DEFAULT_DISCOVERY_FILTERS.minScore);
  const [filterAuthor, setFilterAuthor] = useState(DEFAULT_DISCOVERY_FILTERS.author);
  const [filterVenue, setFilterVenue] = useState(DEFAULT_DISCOVERY_FILTERS.venue);
  const [filterYearMin, setFilterYearMin] = useState(DEFAULT_DISCOVERY_FILTERS.yearMin);
  const [filterYearMax, setFilterYearMax] = useState(DEFAULT_DISCOVERY_FILTERS.yearMax);
  const [sortBy, setSortBy] = useState(DEFAULT_DISCOVERY_FILTERS.sortBy);
  const [expandedAbstracts, setExpandedAbstracts] = useState({});

  const papers = searchData?.papers || [];
  const metadata = searchData?.output1?.search_metadata || {};
  const stats = searchData?.stats || {};

  const toggleAbstract = (id) => {
    setExpandedAbstracts(prev => ({
      ...prev,
      [id]: !prev[id]
    }));
  };

  const uniqueVenues = useMemo(() => extractUniqueVenues(papers), [papers]);

  const activeFilters = useMemo(
    () => ({
      source: filterSource,
      oa: filterOA,
      minScore: filterMinScore,
      author: filterAuthor,
      venue: filterVenue,
      yearMin: filterYearMin,
      yearMax: filterYearMax,
      sortBy
    }),
    [filterSource, filterOA, filterMinScore, filterAuthor, filterVenue, filterYearMin, filterYearMax, sortBy]
  );

  const activeFilterCount = useMemo(
    () => countActiveDiscoveryFilters(activeFilters),
    [activeFilters]
  );

  const resetAllFilters = () => {
    setFilterSource(DEFAULT_DISCOVERY_FILTERS.source);
    setFilterOA(DEFAULT_DISCOVERY_FILTERS.oa);
    setFilterMinScore(DEFAULT_DISCOVERY_FILTERS.minScore);
    setFilterAuthor(DEFAULT_DISCOVERY_FILTERS.author);
    setFilterVenue(DEFAULT_DISCOVERY_FILTERS.venue);
    setFilterYearMin(DEFAULT_DISCOVERY_FILTERS.yearMin);
    setFilterYearMax(DEFAULT_DISCOVERY_FILTERS.yearMax);
    setSortBy(DEFAULT_DISCOVERY_FILTERS.sortBy);
  };

  // Filtered and sorted papers
  const filteredPapers = useMemo(
    () => filterAndSortPapers(papers, activeFilters),
    [papers, activeFilters]
  );

  if (!papers || papers.length === 0) {
    const attemptedSources = metadata.sources_queried || stats.sourcesSucceeded || [];
    const attribution = stats.sourceAttribution || metadata.source_attribution || {};

    return (
      <div className="max-w-4xl mx-auto px-4 py-16 text-center space-y-6">
        <div className="w-16 h-16 rounded-full bg-[#E8F1EA] text-[#123D32] flex items-center justify-center mx-auto mb-2">
          <BookOpen className="w-8 h-8 text-[#176B50]" />
        </div>
        <div className="space-y-2">
          <h2 className="font-serif text-2xl font-bold text-[#123D32]">
            {searchData ? 'No Genuine Papers Found Matching Query' : 'No Search Results Active'}
          </h2>
          <p className="text-sm text-gray-600 max-w-lg mx-auto leading-relaxed">
            {searchData ? (
              <>
                {attemptedSources.length > 0
                  ? `The queried academic sources (${attemptedSources.join(', ')}) returned zero matching papers for `
                  : 'Zero matching papers were found for '}
                <strong className="text-emerald-950">"{searchData.output1?.research_topic}"</strong>.
              </>
            ) : (
              'Formulate an inquiry in the Search Workspace to execute the federated scholarly discovery pipeline and generate Output 1.'
            )}
          </p>
        </div>

        {searchData && Object.keys(attribution).length > 0 && (
          <div className="bg-white rounded-xl border border-[#D7E8DC] p-5 max-w-lg mx-auto text-left space-y-3 shadow-xs">
            <h4 className="text-xs font-bold uppercase tracking-wider text-gray-700">Academic Sources Status</h4>
            <div className="space-y-2">
              {Object.entries(attribution).map(([src, info]) => (
                <div key={src} className="flex items-center justify-between text-xs p-2 bg-[#F8FAF9] rounded-lg border border-[#E8F1EA]">
                  <span className="font-semibold text-[#123D32]">{src}</span>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                    info.status === 'success'
                      ? 'bg-emerald-100 text-emerald-800'
                      : info.status === 'rate_limited'
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-gray-100 text-gray-700'
                  }`}>
                    {info.status === 'success' ? `${info.count} papers` : (info.status === 'rate_limited' ? 'Rate Limited' : info.status)}
                  </span>
                </div>
              ))}
            </div>
            <div className="text-[11px] text-gray-500 pt-1">
              Tip: Broaden keywords, expand the year range, or remove strict inclusion terms in the workspace.
            </div>
          </div>
        )}

        <button
          onClick={onBackToWorkspace}
          className="bg-[#123D32] hover:bg-[#176B50] text-white px-6 py-2.5 rounded-lg text-sm font-semibold transition-colors cursor-pointer shadow-sm"
        >
          Return to Search Workspace
        </button>
      </div>
    );
  }

  const attribution = stats.sourceAttribution || metadata.source_attribution || {};

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Search Header Banner */}
      <div className="bg-white rounded-xl border border-[#D7E8DC] p-6 shadow-sm mb-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-[#E8F1EA]">
          <div>
            <div className="flex items-center space-x-2">
              <span className="text-[11px] font-mono uppercase bg-[#E8F1EA] text-[#123D32] font-bold px-2 py-0.5 rounded">
                Module 1 Discovery Results
              </span>
              <span className="text-xs text-gray-400">•</span>
              <span className="text-xs font-mono text-gray-500">
                Project ID: {searchData?.output1?.project_id || 'rs-proj-active'}
              </span>
            </div>
            <h1 className="font-serif text-2xl font-bold text-[#123D32] mt-1.5">
              {searchData?.output1?.research_topic || 'Literature Search'}
            </h1>
            {searchData?.output1?.research_question && (
              <p className="text-xs text-gray-600 italic font-serif mt-1">
                "{searchData.output1.research_question}"
              </p>
            )}
          </div>

          {/* Action buttons */}
          <div className="flex items-center space-x-2.5 shrink-0">
            <button
              onClick={onQuickCopy}
              className="flex items-center space-x-1.5 bg-[#123D32] hover:bg-[#176B50] text-white px-4 py-2 rounded-lg font-bold text-xs shadow-md transition-all active:scale-95 cursor-pointer"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-300" />
                  <span>Copied for Module 2!</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>Copy Output for Module 2</span>
                </>
              )}
            </button>

            <button
              onClick={onGoToOutput}
              className="flex items-center space-x-1.5 bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] px-3.5 py-2 rounded-lg font-semibold text-xs transition-colors cursor-pointer"
            >
              <FileCheck2 className="w-3.5 h-3.5 text-[#176B50]" />
              <span>Inspect Output 1 JSON</span>
            </button>
          </div>
        </div>

        {/* Discovery Metrics Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4 text-xs">
          <div className="bg-[#FAFDFB] p-2.5 rounded-lg border border-[#E8F1EA]">
            <span className="text-gray-500 block text-[10px] uppercase font-semibold">Total Retrieved</span>
            <span className="font-mono font-bold text-sm text-[#123D32]">
              {stats.totalRetrieved || papers.length} genuine papers
            </span>
          </div>

          <div className="bg-[#FAFDFB] p-2.5 rounded-lg border border-[#E8F1EA]">
            <span className="text-gray-500 block text-[10px] uppercase font-semibold">Deduplicated</span>
            <span className="font-mono font-bold text-sm text-emerald-700">
              {stats.deduplicatedCount || papers.length} unique DOIs
            </span>
          </div>

          <div className="bg-[#FAFDFB] p-2.5 rounded-lg border border-[#E8F1EA]">
            <span className="text-gray-500 block text-[10px] uppercase font-semibold">Sources Succeeded</span>
            <span className="font-mono font-semibold text-xs text-[#123D32] truncate block">
              {(stats.sourcesSucceeded || metadata.sources_succeeded || []).join(', ') || 'None'}
            </span>
          </div>

          <div className="bg-[#FAFDFB] p-2.5 rounded-lg border border-[#E8F1EA]">
            <span className="text-gray-500 block text-[10px] uppercase font-semibold">Module 2 Format</span>
            <span className="font-mono font-bold text-xs text-emerald-800 flex items-center">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 mr-1" />
              v1.0.0 Validated
            </span>
          </div>
        </div>

        {/* Source Verification Breakdown Badges */}
        {Object.keys(attribution).length > 0 && (
          <div className="mt-3 pt-3 border-t border-[#E8F1EA] space-y-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-gray-500 font-semibold uppercase text-[10px]">Sources Queried:</span>
              {Object.entries(attribution).map(([src, info]) => (
                <span
                  key={src}
                  className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded-md border text-[11px] ${
                    info.status === 'success'
                      ? 'bg-emerald-50 border-emerald-300 text-emerald-900 font-semibold'
                      : info.status === 'rate_limited'
                      ? 'bg-amber-50 border-amber-300 text-amber-900'
                      : 'bg-gray-50 border-gray-200 text-gray-600'
                  }`}
                  title={info.message || `${info.count} papers retrieved`}
                >
                  <span>{src}:</span>
                  <span className="font-mono font-bold">
                    {info.status === 'success' ? `${info.count} papers` : (info.status === 'rate_limited' ? 'Rate limited' : info.status)}
                  </span>
                </span>
              ))}
            </div>
            {Object.values(attribution).some((info) => info?.status === 'disabled_by_local_policy') && (
              <p className="text-[11px] text-[#355A4B]">
                Live scholarly network search is disabled under local-only policy. Use <strong>Import Papers</strong> (BibTeX / RIS / JSON) or upload full-text PDFs in Module 2 to expand your corpus.
              </p>
            )}
          </div>
        )}
      </div>


      {/* Filter and Sort Toolbar */}
      <div className="bg-white rounded-xl border border-[#D7E8DC] p-3.5 mb-6 shadow-sm space-y-3 text-xs">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Left: Dropdown & Facet Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center space-x-1 text-gray-500 mr-1 font-semibold">
              <Filter className="w-3.5 h-3.5 text-[#176B50]" />
              <span>Filters:</span>
            </div>

            <select
              aria-label="Filter by academic source"
              value={filterSource}
              onChange={(e) => setFilterSource(e.target.value)}
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 font-medium"
            >
              <option value="ALL">All Academic Sources</option>
              <option value="OpenAlex">OpenAlex</option>
              <option value="arXiv">arXiv</option>
              <option value="Semantic Scholar">Semantic Scholar</option>
              <option value="Crossref">Crossref</option>
              <option value="IEEE Xplore">IEEE Xplore</option>
            </select>

            <select
              aria-label="Filter by access type"
              value={filterOA}
              onChange={(e) => setFilterOA(e.target.value)}
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 font-medium"
            >
              <option value="ALL">All Access Types</option>
              <option value="OA_ONLY">Open Access Only</option>
              <option value="PDF_ONLY">Direct PDF Available</option>
            </select>

            <select
              aria-label="Filter by minimum relevance"
              value={filterMinScore}
              onChange={(e) => setFilterMinScore(parseFloat(e.target.value))}
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 font-medium"
            >
              <option value="0">All Relevance Scores</option>
              <option value="0.9">High Match (&gt;90%)</option>
              <option value="0.8">Good Match (&gt;80%)</option>
              <option value="0.7">Moderate Match (&gt;70%)</option>
            </select>

            <select
              aria-label="Filter by venue"
              value={filterVenue}
              onChange={(e) => setFilterVenue(e.target.value)}
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 font-medium max-w-[200px]"
            >
              <option value="ALL">All Venues ({uniqueVenues.length})</option>
              {uniqueVenues.map((v) => (
                <option key={v} value={v}>
                  {v}
                </option>
              ))}
            </select>

            <input
              type="text"
              aria-label="Filter by author"
              value={filterAuthor}
              onChange={(e) => setFilterAuthor(e.target.value)}
              placeholder="Author contains..."
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 placeholder:text-gray-400 w-40"
            />

            <div className="flex items-center gap-1">
              <input
                type="number"
                aria-label="Year from"
                value={filterYearMin}
                onChange={(e) => setFilterYearMin(e.target.value)}
                placeholder="Year min"
                min={1900}
                max={2035}
                className="px-2 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 w-24 font-mono tabular-nums"
              />
              <span className="text-gray-400">–</span>
              <input
                type="number"
                aria-label="Year to"
                value={filterYearMax}
                onChange={(e) => setFilterYearMax(e.target.value)}
                placeholder="Year max"
                min={1900}
                max={2035}
                className="px-2 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 w-24 font-mono tabular-nums"
              />
            </div>

            {activeFilterCount > 0 && (
              <button
                type="button"
                onClick={resetAllFilters}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-[#C3D7CB] bg-[#F2F7F4] hover:bg-[#E8F1EA] text-[#123D32] font-semibold cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Clear Filters ({activeFilterCount})</span>
              </button>
            )}
          </div>

          {/* Right: Sort & Count */}
          <div className="flex items-center space-x-2 self-end lg:self-auto shrink-0">
            <div className="flex items-center space-x-1 text-gray-500 font-semibold">
              <ArrowUpDown className="w-3.5 h-3.5 text-[#176B50]" />
              <span>Sort:</span>
            </div>

            <select
              aria-label="Sort papers"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              className="px-2.5 py-1.5 rounded-md border border-[#D1DFD6] bg-[#FDFEFE] text-gray-700 font-medium"
            >
              <option value="relevance">Highest Relevance</option>
              <option value="year_desc">Most Recent (Newest)</option>
              <option value="year_asc">Oldest First</option>
              <option value="citations">Most Cited</option>
              <option value="title">Title (A-Z)</option>
            </select>

            <span className="text-gray-400">|</span>

            <span className="text-gray-600 font-mono font-medium tabular-nums">
              Showing {filteredPapers.length} of {papers.length}
            </span>
          </div>
        </div>
      </div>

      {/* Per-Paper Corpus Selection Bar */}
      {selectedPaperIds && onToggleSelectPaper && (
        <div className="bg-[#F2F7F4] border border-[#C3D7CB] rounded-xl px-4 py-3 mb-5 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold text-[#123D32] font-mono tabular-nums">
              {selectedPaperIds.size} of {papers.length} paper(s) selected for Paper Analysis
            </span>
            {onSelectAllPapers && (
              <button
                type="button"
                onClick={onSelectAllPapers}
                className="text-[#176B50] hover:underline font-semibold cursor-pointer"
              >
                Select All
              </button>
            )}
            {onDeselectAllPapers && (
              <button
                type="button"
                onClick={onDeselectAllPapers}
                className="text-[#557063] hover:underline font-medium cursor-pointer"
              >
                Deselect All
              </button>
            )}
          </div>
          {onContinueToAnalysis && (
            <button
              type="button"
              disabled={selectedPaperIds.size === 0}
              onClick={onContinueToAnalysis}
              className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-50 text-white px-4 py-2 rounded-lg font-semibold cursor-pointer"
            >
              Continue to Paper Analysis ({selectedPaperIds.size})
            </button>
          )}
        </div>
      )}

      {/* Papers Grid */}
      <div className="space-y-4">
        {filteredPapers.map((paper, index) => {
          const isSaved = savedPaperIds.has(paper.paper_id);
          const isAbstractExpanded = expandedAbstracts[paper.paper_id];
          const hasScore = typeof paper.relevance_score === 'number' && Number.isFinite(paper.relevance_score);
          const relevancePct = hasScore ? Math.round(paper.relevance_score * 100) : null;
          const validAuthors = Array.isArray(paper.authors)
            ? paper.authors.map(a => String(a || '').trim()).filter(a => a && !/^(?:Anonymous Scholar|Unknown Author|arXiv Contributor|IEEE Author)$/i.test(a))
            : [];

          return (
            <article
              key={paper.paper_id}
              className="bg-white rounded-xl border border-[#D7E8DC] hover:border-[#176B50] p-5 shadow-sm transition-all hover:shadow-md"
            >
              {/* Card Header: Rank, Source, OA & Relevance Score */}
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <div className="flex items-center space-x-2">
                  {selectedPaperIds && onToggleSelectPaper && (
                    <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#123D32] cursor-pointer mr-1">
                      <input
                        type="checkbox"
                        checked={selectedPaperIds.has(paper.paper_id)}
                        onChange={() => onToggleSelectPaper(paper.paper_id)}
                        className="accent-[#123D32] w-4 h-4 rounded"
                      />
                      <span className="sr-only">Select paper {paper.title}</span>
                    </label>
                  )}
                  <span className="font-mono text-xs font-bold text-white bg-[#123D32] px-2 py-0.5 rounded">
                    #{index + 1}
                  </span>

                  {/* Source */}
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#E8F1EA] text-[#123D32] border border-[#C5DDD0]">
                    {paper.source || 'Source not listed'}
                  </span>

                  {/* Open Access Pill */}
                  {paper.open_access_status && paper.open_access_status !== 'closed' ? (
                    <span className="inline-flex items-center space-x-1 text-[11px] font-medium px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200">
                      <Unlock className="w-3 h-3 text-emerald-600" />
                      <span className="uppercase text-[10px] font-bold">{paper.open_access_status} OA</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center space-x-1 text-[11px] font-medium px-2 py-0.5 rounded bg-gray-50 text-gray-600 border border-gray-200">
                      <Lock className="w-3 h-3 text-gray-400" />
                      <span className="text-[10px]">Subscription</span>
                    </span>
                  )}

                  {/* Direct PDF Verified Pill */}
                  {paper.pdf_url && (
                    <a
                      href={paper.pdf_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center space-x-1 text-[11px] font-bold px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs"
                      title="Open Verified PDF"
                    >
                      <Download className="w-3 h-3" />
                      <span>PDF Available</span>
                    </a>
                  )}
                </div>

                {/* Relevance Score Pill */}
                <div className="flex items-center space-x-2">
                  <div className="text-right">
                    <span className="text-[10px] uppercase tracking-wider text-gray-500 font-semibold block">
                      Relevance Match
                    </span>
                    <span className="font-mono text-sm font-bold text-[#176B50]">
                      {relevancePct !== null ? `${relevancePct}%` : 'Unscored'}
                    </span>
                  </div>
                  <div className="w-10 h-2 bg-gray-100 rounded-full overflow-hidden border border-gray-200">
                    <div
                      className="h-full bg-gradient-to-r from-emerald-500 to-[#123D32] rounded-full"
                      style={{ width: `${relevancePct !== null ? relevancePct : 0}%` }}
                    ></div>
                  </div>
                </div>
              </div>

              {/* Title */}
              <h2 className="font-serif text-lg font-bold text-[#123D32] hover:text-[#176B50] leading-snug mb-2 cursor-pointer transition-colors">
                <button
                  onClick={() => onOpenPaperDetails(paper)}
                  className="text-left hover:underline focus:outline-none"
                >
                  {paper.title}
                </button>
              </h2>

              {/* Authors, Year, Venue, Citations */}
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-600 mb-3">
                <span className="font-medium text-[#1A2822]">
                  {validAuthors.length > 0 ? validAuthors.slice(0, 4).join(', ') : 'Author(s) not listed'}
                  {validAuthors.length > 4 && ` et al.`}
                </span>
                <span className="text-gray-300">•</span>
                <span className="flex items-center">
                  <Calendar className="w-3.5 h-3.5 mr-1 text-gray-400" />
                  {paper.year || 'n.d.'}
                </span>
                {paper.venue && (
                  <>
                    <span className="text-gray-300">•</span>
                    <span className="italic font-serif text-gray-700 truncate max-w-xs" title={paper.venue}>
                      {paper.venue}
                    </span>
                  </>
                )}
                {paper.citation_count !== undefined && paper.citation_count > 0 && (
                  <>
                    <span className="text-gray-300">•</span>
                    <span className="font-mono font-medium text-amber-800 bg-amber-50 px-1.5 py-0.2 rounded border border-amber-200">
                      {paper.citation_count.toLocaleString()} citations
                    </span>
                  </>
                )}
                {paper.doi && (
                  <>
                    <span className="text-gray-300">•</span>
                    <a
                      href={`https://doi.org/${paper.doi}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-mono text-[11px] text-emerald-800 hover:underline flex items-center"
                    >
                      <span>doi:{paper.doi}</span>
                      <ExternalLink className="w-3 h-3 ml-0.5" />
                    </a>
                  </>
                )}
              </div>

              {/* AI Relevance Explanation Box */}
              <div className="bg-[#FAFDFB] border border-[#D7E8DC] rounded-lg p-3 mb-3 text-xs">
                <div className="flex items-center space-x-1.5 text-[11px] font-bold text-[#176B50] mb-1">
                  <Sparkles className="w-3.5 h-3.5" />
                  <span className="font-mono uppercase tracking-wider">AI Relevance Rationale:</span>
                </div>
                <p className="text-gray-700 leading-relaxed font-sans">
                  {paper.relevance_explanation}
                </p>
              </div>

              {/* Abstract Snippet with Expand or Honest Metadata-Only Notice */}
              {paper.abstract ? (
                <div className="text-xs text-gray-600 mb-3 font-sans leading-relaxed">
                  <p className={isAbstractExpanded ? '' : 'line-clamp-2'}>
                    {paper.abstract}
                  </p>
                  {paper.abstract.length > 160 && (
                    <button
                      onClick={() => toggleAbstract(paper.paper_id)}
                      className="text-[#176B50] hover:text-[#123D32] font-semibold text-[11px] mt-1 flex items-center space-x-0.5"
                    >
                      <span>{isAbstractExpanded ? 'Show less abstract' : 'Read full abstract'}</span>
                      {isAbstractExpanded ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                    </button>
                  )}
                </div>
              ) : (
                <div className="text-[11px] text-amber-800 bg-amber-50/70 border border-amber-200 rounded-md px-3 py-1.5 mb-3">
                  Metadata-only record: No abstract was provided by {paper.source || 'the publisher index'}. Full-text PDF upload or external retrieval is required for evidence analysis.
                </div>
              )}

              {/* Keywords Tag List */}
              {paper.keywords && paper.keywords.length > 0 && (
                <div className="flex flex-wrap gap-1 mb-4">
                  {paper.keywords.slice(0, 5).map((kw, i) => (
                    <span key={i} className="text-[10px] bg-gray-100 text-gray-600 px-2 py-0.5 rounded font-mono">
                      #{kw}
                    </span>
                  ))}
                </div>
              )}

              {/* Card Footer Actions */}
              <div className="flex items-center justify-between pt-3 border-t border-[#E8F1EA] text-xs">
                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => onOpenPaperDetails(paper)}
                    className="flex items-center space-x-1 text-[#123D32] hover:text-[#176B50] font-semibold px-2 py-1 rounded hover:bg-[#E8F1EA] transition-colors"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>View Details & BibTeX</span>
                  </button>

                  {paper.verified_source_url && (
                    <a
                      href={paper.verified_source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center space-x-1 text-gray-600 hover:text-[#123D32] px-2 py-1 rounded hover:bg-gray-100 transition-colors"
                    >
                      <span>Verified Source</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}

                  {paper.institutional_url && (
                    <a
                      href={paper.institutional_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center space-x-1 text-[#176B50] hover:text-[#123D32] font-semibold px-2 py-1 rounded hover:bg-[#E8F1EA] transition-colors"
                      title="Open via configured institutional IEEE library portal (manual download for PDF upload)"
                    >
                      <span>Institutional Access</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>

                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => onSavePaper(paper)}
                    className={`flex items-center space-x-1 px-3 py-1.5 rounded-lg font-medium transition-colors ${
                      isSaved
                        ? 'bg-[#176B50] text-white'
                        : 'bg-white border border-[#D1DFD6] hover:bg-[#E8F1EA] text-[#123D32]'
                    }`}
                  >
                    {isSaved ? (
                      <>
                        <BookmarkCheck className="w-3.5 h-3.5" />
                        <span>Saved</span>
                      </>
                    ) : (
                      <>
                        <Bookmark className="w-3.5 h-3.5" />
                        <span>Save Paper</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
