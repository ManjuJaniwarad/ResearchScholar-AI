import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Columns,
  Download,
  FileText,
  Loader2,
  X
} from 'lucide-react';
import { filesApi } from '../services/apiClient.js';

function renderHighlightedText(text, excerpt) {
  const source = String(text || '');
  const needle = String(excerpt || '').trim();
  if (!source) return 'No text extracted on this page.';
  if (!needle || needle.length < 8) return source;

  const lowerSource = source.toLowerCase();
  const cleanNeedle = needle.replace(/^["'\u201C]+|["'\u201D]+$/g, '').trim();
  const candidates = [cleanNeedle, cleanNeedle.slice(0, 64), cleanNeedle.slice(0, 36)].filter(
    (c) => c.length >= 8
  );

  for (const cand of candidates) {
    const idx = lowerSource.indexOf(cand.toLowerCase());
    if (idx !== -1) {
      const before = source.slice(0, idx);
      const matched = source.slice(idx, idx + cand.length);
      const after = source.slice(idx + cand.length);
      return (
        <>
          {before}
          <mark className="bg-amber-200/80 text-[#123D32] px-0.5 rounded font-medium">{matched}</mark>
          {after}
        </>
      );
    }
  }
  return source;
}

export default function PdfPreviewModal({ target, onClose }) {
  const [viewMode, setViewMode] = useState('split'); // 'split' | 'pdf' | 'text'
  const [activePage, setActivePage] = useState(
    Number.isFinite(Number(target?.page)) && Number(target?.page) > 0 ? Number(target.page) : 1
  );
  const [blobUrl, setBlobUrl] = useState(null);
  const [pagesData, setPagesData] = useState([]);
  const [fileMeta, setFileMeta] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!target?.fileId) return undefined;
    let active = true;
    let createdUrl = null;
    const requestedPage =
      Number.isFinite(Number(target?.page)) && Number(target?.page) > 0 ? Number(target.page) : 1;
    setActivePage(requestedPage);
    setLoading(true);
    setError(null);
    setBlobUrl(null);
    setPagesData([]);
    setFileMeta(null);

    Promise.allSettled([filesApi.getPdfBlobUrl(target.fileId), filesApi.getPages(target.fileId)]).then(
      ([blobRes, pagesRes]) => {
        if (!active) {
          if (blobRes.status === 'fulfilled' && blobRes.value) {
            URL.revokeObjectURL(blobRes.value);
          }
          return;
        }
        if (blobRes.status === 'fulfilled') {
          createdUrl = blobRes.value;
          setBlobUrl(blobRes.value);
        }
        if (pagesRes.status === 'fulfilled' && pagesRes.value?.file) {
          setFileMeta(pagesRes.value.file);
          setPagesData(Array.isArray(pagesRes.value.file.pages) ? pagesRes.value.file.pages : []);
        }
        if (blobRes.status === 'rejected' && pagesRes.status === 'rejected') {
          setError(
            blobRes.reason?.message || pagesRes.reason?.message || 'Unable to load PDF preview.'
          );
        }
        setLoading(false);
      }
    );

    return () => {
      active = false;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [target?.fileId, target?.page]);

  useEffect(() => {
    if (!target) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [target, onClose]);

  const totalPages = useMemo(() => {
    const metaCount = Number(fileMeta?.pageCount) || 0;
    const arrCount = pagesData.length;
    return Math.max(metaCount, arrCount, 1);
  }, [fileMeta?.pageCount, pagesData.length]);

  const currentPageObj = useMemo(() => {
    return (
      pagesData.find((p) => Number(p.pageNumber || p.page) === activePage) ||
      pagesData[activePage - 1] ||
      null
    );
  }, [pagesData, activePage]);

  if (!target) return null;

  const pdfFragmentUrl = blobUrl ? `${blobUrl}#page=${activePage}` : null;
  const displayTitle = target.paperTitle || fileMeta?.original_filename || target.filename || 'PDF Document';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`PDF Preview for ${displayTitle}`}
      className="fixed inset-0 z-50 bg-black/65 backdrop-blur-xs flex items-center justify-center p-3 sm:p-5"
    >
      <div className="bg-white border border-[#D7E8DC] rounded-2xl shadow-2xl w-full max-w-6xl h-[88vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="bg-[#123D32] text-white px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-emerald-200">
              {target.paperId && (
                <span className="bg-[#176B50] px-2 py-0.5 rounded font-bold text-white">
                  {target.paperId}
                </span>
              )}
              <span>{fileMeta?.original_filename || target.filename || 'Attached PDF'}</span>
              <span>·</span>
              <span className="tabular-nums">
                Page {activePage} of {totalPages}
              </span>
              {fileMeta?.isScanned && (
                <>
                  <span>·</span>
                  <span className="text-amber-300 font-semibold">Scanned PDF Notice</span>
                </>
              )}
            </div>
            <h2 className="font-serif text-base sm:text-lg font-bold text-white truncate mt-0.5">
              {displayTitle}
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <div className="inline-flex rounded-lg bg-[#0D2D25] border border-emerald-500/30 p-0.5 text-[11px]">
              {[
                { id: 'split', label: 'Split', icon: Columns },
                { id: 'pdf', label: 'PDF', icon: FileText },
                { id: 'text', label: 'Reader', icon: BookOpen }
              ].map((m) => {
                const Icon = m.icon;
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setViewMode(m.id)}
                    className={`px-2.5 py-1 rounded-md font-semibold inline-flex items-center gap-1 cursor-pointer ${
                      viewMode === m.id ? 'bg-[#176B50] text-white' : 'text-emerald-200 hover:text-white'
                    }`}
                  >
                    <Icon className="w-3 h-3" />
                    <span>{m.label}</span>
                  </button>
                );
              })}
            </div>

            {target.fileId && (
              <button
                type="button"
                onClick={() => filesApi.downloadFile(target.fileId, fileMeta?.original_filename || 'paper.pdf')}
                className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download</span>
              </button>
            )}

            <button
              type="button"
              onClick={onClose}
              aria-label="Close PDF preview"
              className="text-emerald-200 hover:text-white p-1.5 rounded-lg hover:bg-[#176B50] cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Highlighted citation banner */}
        {target.excerpt && (
          <div className="bg-[#F8FAF9] border-b border-[#D7E8DC] px-5 py-2.5 text-xs flex items-start gap-2 shrink-0">
            <span className="font-mono font-bold text-[#176B50] shrink-0">Target Excerpt:</span>
            <span className="italic font-serif text-[#1D2A24] line-clamp-2">"{target.excerpt}"</span>
          </div>
        )}

        {/* Body */}
        <div className="flex-1 min-h-0 flex flex-col bg-[#F8FAF9]">
          {loading ? (
            <div className="flex-1 flex items-center justify-center gap-2 text-xs text-[#4A5D54]">
              <Loader2 className="w-4 h-4 animate-spin text-[#176B50]" />
              <span>Loading authenticated PDF stream and extracted page index...</span>
            </div>
          ) : error ? (
            <div className="p-6">
              <div className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 text-xs flex items-start gap-2.5">
                <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold">PDF Preview Unavailable</div>
                  <p className="mt-0.5">{error}</p>
                </div>
              </div>
            </div>
          ) : (
            <div
              className={`flex-1 min-h-0 grid ${
                viewMode === 'split' ? 'grid-cols-1 lg:grid-cols-2' : 'grid-cols-1'
              } divide-y lg:divide-y-0 lg:divide-x divide-[#D7E8DC]`}
            >
              {(viewMode === 'split' || viewMode === 'pdf') && (
                <div className="min-h-0 flex flex-col bg-[#F1F5F3]">
                  <div className="px-4 py-2 border-b border-[#D7E8DC] flex items-center justify-between gap-2 bg-[#FAFDFB] text-xs shrink-0">
                    <span className="font-semibold text-[#123D32]">
                      PDF Document Frame · Page {activePage}
                    </span>
                    <button
                      type="button"
                      onClick={() => setViewMode('text')}
                      className="text-[11px] font-semibold text-[#176B50] hover:underline cursor-pointer"
                    >
                      Expand Reader
                    </button>
                  </div>
                  {pdfFragmentUrl ? (
                    <object
                      key={pdfFragmentUrl}
                      data={pdfFragmentUrl}
                      type="application/pdf"
                      className="w-full h-full flex-1 min-h-[320px] bg-white"
                    >
                      <iframe
                        title="PDF Document Frame"
                        src={pdfFragmentUrl}
                        className="w-full h-full flex-1 min-h-[320px] border-0 bg-white"
                      />
                    </object>
                  ) : (
                    <div className="flex-1 flex flex-col items-center justify-center p-6 text-center text-xs text-[#4A5D54] space-y-2">
                      <FileText className="w-8 h-8 text-[#176B50]" />
                      <p>Native PDF embed could not be rendered. Use the Extracted Page Reader or Download button.</p>
                    </div>
                  )}
                </div>
              )}

              {(viewMode === 'split' || viewMode === 'text') && (
                <div className="min-h-0 flex flex-col bg-white">
                  <div className="px-4 py-2.5 border-b border-[#E8F1EA] flex flex-wrap items-center justify-between gap-2 bg-[#FAFDFB] shrink-0">
                    <span className="text-xs font-semibold text-[#123D32]">
                      Extracted Page Text Reader
                    </span>
                    <div className="flex items-center gap-1.5 text-xs">
                      <button
                        type="button"
                        disabled={activePage <= 1}
                        onClick={() => setActivePage((p) => Math.max(1, p - 1))}
                        className="p-1 rounded border border-[#D1DFD6] text-[#123D32] hover:bg-[#E8F1EA] disabled:opacity-40 cursor-pointer"
                        aria-label="Previous page"
                      >
                        <ChevronLeft className="w-3.5 h-3.5" />
                      </button>
                      <select
                        aria-label="Jump to page"
                        value={activePage}
                        onChange={(e) => setActivePage(Number(e.target.value))}
                        className="border border-[#D1DFD6] rounded px-2 py-1 text-xs font-mono text-[#123D32] bg-white"
                      >
                        {Array.from({ length: totalPages }, (_, idx) => idx + 1).map((pg) => (
                          <option key={pg} value={pg}>
                            Page {pg}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={activePage >= totalPages}
                        onClick={() => setActivePage((p) => Math.min(totalPages, p + 1))}
                        className="p-1 rounded border border-[#D1DFD6] text-[#123D32] hover:bg-[#E8F1EA] disabled:opacity-40 cursor-pointer"
                        aria-label="Next page"
                      >
                        <ChevronRight className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="flex-1 overflow-y-auto p-5 text-xs sm:text-sm leading-relaxed text-[#1D2A24] font-serif whitespace-pre-wrap">
                    {currentPageObj?.section && (
                      <div className="mb-3 font-mono text-[11px] text-[#176B50] font-semibold">
                        Section detected: {currentPageObj.section}
                      </div>
                    )}
                    {currentPageObj
                      ? renderHighlightedText(currentPageObj.text, target.excerpt)
                      : fileMeta?.warning || 'No extracted text available for this page.'}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
