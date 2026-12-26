import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FileSearch,
  Loader2,
  MessageSquare,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck
} from 'lucide-react';
import { agentsApi, ragApi, validationApi } from '../../services/apiClient.js';

export default function EvidenceVerificationPage({
  activeProjectDetail,
  output2Payload,
  output3Payload,
  uploadedPdfs = {},
  onPreviewPdf = null,
  onProjectRefresh,
  onNavigateToValidation,
  showToast = () => {}
}) {
  const project = activeProjectDetail?.project || null;
  const finalReport = output3Payload?.finalReport || output3Payload || null;

  const [agentVerification, setAgentVerification] = useState(
    activeProjectDetail?.validation?.verification_agent_result || null
  );
  const [isVerifying, setIsVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState(null);

  const [chunks, setChunks] = useState([]);
  const [storeStats, setStoreStats] = useState(null);
  const [loadingChunks, setLoadingChunks] = useState(false);
  const [loadError, setLoadError] = useState(null);
  const [isIndexing, setIsIndexing] = useState(false);

  const [ragQuery, setRagQuery] = useState('');
  const [ragHits, setRagHits] = useState(null);
  const [isQuerying, setIsQuerying] = useState(false);
  const [ragError, setRagError] = useState(null);

  const [messages, setMessages] = useState([]);
  const [executions, setExecutions] = useState([]);
  const [recipientAgent, setRecipientAgent] = useState('Research Paper Analysis Agent');
  const [messageBody, setMessageBody] = useState('');
  const [sendingMsg, setSendingMsg] = useState(false);

  const loadWorkspaceData = async (pid) => {
    if (!pid) return;
    setLoadingChunks(true);
    setLoadError(null);
    try {
      const [chunkRes, msgRes] = await Promise.all([
        ragApi.listChunks(pid, null, 80),
        agentsApi.listMessages(pid, 40)
      ]);
      setChunks(chunkRes?.chunks || []);
      setStoreStats(chunkRes?.store_stats || null);
      setMessages(msgRes?.messages || []);
      setExecutions(msgRes?.executions || []);
    } catch (err) {
      const msg = err.message || 'Failed to load indexed vector chunks.';
      setLoadError(msg);
      showToast(msg, 'error');
    } finally {
      setLoadingChunks(false);
    }
  };

  useEffect(() => {
    setAgentVerification(activeProjectDetail?.validation?.verification_agent_result || null);
    setRagHits(null);
    setVerifyError(null);
    setRagError(null);
    if (project?.id) {
      loadWorkspaceData(project.id);
    }
  }, [project?.id]);

  if (!project) {
    return null;
  }

  const handleRunAgent4 = async () => {
    if (!output2Payload || !finalReport) {
      showToast('Complete Module 2 Paper Analysis and Module 3 Gap Synthesis before running Agent 4.', 'warning');
      return;
    }
    setVerifyError(null);
    setIsVerifying(true);
    try {
      const res = await validationApi.verifyEvidence(project.id, {
        output2Payload,
        output3Payload: finalReport
      });
      setAgentVerification(res.verification);
      showToast('Agent 4 completed evidence verification. Human sign-off remains required.', 'success');
      await loadWorkspaceData(project.id);
      if (onProjectRefresh) await onProjectRefresh(project.id);
    } catch (err) {
      setVerifyError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsVerifying(false);
    }
  };

  const handleIngestRag = async () => {
    setRagError(null);
    setIsIndexing(true);
    try {
      const res = await ragApi.ingest(project.id, { force_reindex: true });
      showToast(
        `Indexed ${res.total_chunks_indexed || 0} chunk(s) into local FAISS vector store.`,
        'success'
      );
      await loadWorkspaceData(project.id);
    } catch (err) {
      setRagError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsIndexing(false);
    }
  };

  const handleSemanticQuery = async (e) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    setRagError(null);
    setIsQuerying(true);
    try {
      const res = await ragApi.query(project.id, { query: ragQuery.trim(), top_k: 6, min_score: 0.05 });
      setRagHits(res?.chunks || []);
    } catch (err) {
      setRagError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsQuerying(false);
    }
  };

  const handleSendMessage = async (e) => {
    e.preventDefault();
    if (!messageBody.trim()) return;
    setSendingMsg(true);
    try {
      await agentsApi.postMessage(project.id, {
        sender_agent: 'Researcher Coordinator',
        recipient_agent: recipientAgent,
        message_type: 'verification_directive',
        payload: { instruction: messageBody.trim() }
      });
      setMessageBody('');
      showToast(`Posted message to ${recipientAgent}.`, 'success');
      await loadWorkspaceData(project.id);
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setSendingMsg(false);
    }
  };

  const issues = agentVerification?.issues || [];

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Header */}
      <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs font-mono uppercase tracking-wider text-[#176B50] font-semibold">
            Agent 4 · Local FAISS RAG Provenance &amp; Verification
          </div>
          <h1 className="font-serif text-2xl font-bold text-[#123D32]">
            Evidence Verification &amp; Vector RAG Explorer
          </h1>
          <p className="text-xs text-[#4A5D54]">
            Project: <strong className="text-[#123D32]">{project.title}</strong> · Indexed Vectors:{' '}
            <span className="font-mono font-semibold text-[#123D32] tabular-nums">
              {storeStats?.total_vectors ?? chunks.length}
            </span>{' '}
            · Stored Chunks:{' '}
            <span className="font-mono font-semibold text-[#123D32] tabular-nums">{chunks.length}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            disabled={isIndexing}
            onClick={handleIngestRag}
            className="bg-[#E8F1EA] hover:bg-[#D7E8DC] disabled:opacity-60 text-[#123D32] text-xs font-semibold px-4 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            {isIndexing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Database className="w-3.5 h-3.5 text-[#176B50]" />}
            <span>{isIndexing ? 'Indexing FAISS...' : 'Rebuild Local FAISS Index'}</span>
          </button>

          <button
            type="button"
            disabled={isVerifying || !output2Payload || !finalReport}
            onClick={handleRunAgent4}
            className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-50 text-white text-xs font-semibold px-4 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            {isVerifying ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5" />}
            <span>{isVerifying ? 'Verifying...' : 'Run Agent 4 Audit'}</span>
          </button>

          {onNavigateToValidation && (
            <button
              type="button"
              onClick={onNavigateToValidation}
              className="bg-white hover:bg-[#F2F7F4] border border-[#C3D7CB] text-[#123D32] text-xs font-semibold px-4 py-2.5 rounded-lg cursor-pointer"
            >
              Human Sign-Off &amp; Agent 6
            </button>
          )}
        </div>
      </div>

      {loadError && (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <span>Unable to load workspace RAG data: {loadError}</span>
          <button
            type="button"
            onClick={() => loadWorkspaceData(project.id)}
            className="bg-white hover:bg-red-100 border border-red-300 text-red-900 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {/* Agent 4 Findings */}
      {verifyError && (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 flex items-start gap-2.5 text-xs">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">Evidence Verification Error</div>
            <p className="mt-0.5">{verifyError}</p>
          </div>
        </div>
      )}

      {agentVerification && (
        <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#E8F1EA] pb-3">
            <div>
              <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 text-[#176B50]" />
                <span>Agent 4 Claim &amp; Quote Verification Summary</span>
              </h2>
              <p className="text-xs text-[#4A5D54] mt-0.5">
                {agentVerification.audit_summary ||
                  (agentVerification.summary
                    ? `Audited ${agentVerification.summary.gaps_checked ?? 0} gap(s); flagged ${agentVerification.summary.issues_found ?? issues.length} item(s). Auto-approval disabled.`
                    : `Automated evidence audit reviewed ${issues.length} flagged item(s). Human sign-off remains required.`)}
              </p>
            </div>
            <span className="font-mono text-xs font-semibold text-[#123D32] tabular-nums">
              auto_approved: false · {issues.length} flagged
            </span>
          </div>

          {issues.length === 0 ? (
            <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3.5 text-xs text-emerald-950 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-[#176B50] shrink-0" />
              <span>All checked claims matched ingested paper text and page provenance.</span>
            </div>
          ) : (
            <div className="divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {issues.map((iss, idx) => (
                <div key={idx} className="p-3.5 text-xs space-y-1">
                  <div className="font-mono font-bold text-[#123D32]">
                    [{String(iss.severity || 'medium').toUpperCase()}] {iss.issue_type} · {iss.paper_id || iss.claim_reference || 'corpus'}
                  </div>
                  <p className="text-[#1A2822]">{iss.description}</p>
                  {iss.recommendation && <p className="text-[#4A5D54] text-[11px]">Recommendation: {iss.recommendation}</p>}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Semantic FAISS RAG Query Panel */}
      <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#E8F1EA] pb-3">
          <div>
            <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
              <FileSearch className="w-4 h-4 text-[#176B50]" />
              <span>Local FAISS Semantic Retrieval Query</span>
            </h2>
            <p className="text-xs text-[#4A5D54] mt-0.5">
              Query embedded project corpus chunks locally via Ollama embeddings &amp; FAISS cosine similarity. IEEE paywalled records remain metadata/abstract-scoped unless researcher-uploaded PDFs are provided.
            </p>
          </div>
          <button
            type="button"
            onClick={() => loadWorkspaceData(project.id)}
            className="text-xs font-semibold text-[#176B50] hover:underline inline-flex items-center gap-1 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingChunks ? 'animate-spin' : ''}`} />
            <span>Refresh Chunks</span>
          </button>
        </div>

        <form onSubmit={handleSemanticQuery} className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="text"
            value={ragQuery}
            onChange={(e) => setRagQuery(e.target.value)}
            placeholder="Search indexed papers semantically (e.g., dataset benchmark accuracy limitations)..."
            className="flex-1 px-3.5 py-2.5 rounded-lg border border-[#D1DFD6] text-xs bg-[#FDFEFE] focus:outline-none focus:ring-1 focus:ring-[#176B50]"
          />
          <button
            type="submit"
            disabled={isQuerying || !ragQuery.trim()}
            className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-4 py-2.5 rounded-lg inline-flex items-center justify-center gap-1.5 cursor-pointer"
          >
            {isQuerying ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
            <span>{isQuerying ? 'Searching...' : 'Query FAISS Index'}</span>
          </button>
        </form>

        {ragError && (
          <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-lg p-3 text-xs">
            {ragError}
          </div>
        )}

        {ragHits !== null && (
          <div className="space-y-2.5">
            <div className="text-xs font-mono text-[#123D32] font-semibold">
              Retrieved {ragHits.length} semantic chunk(s)
            </div>
            {ragHits.length === 0 ? (
              <div className="text-xs text-[#4A5D54] bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3.5">
                No chunks matched above the similarity threshold. Try rebuilding the FAISS index or adjusting query phrasing.
              </div>
            ) : (
              <div className="divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
                {ragHits.map((hit) => (
                  <div key={hit.chunk_id} className="p-3.5 text-xs space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#176B50]">
                      <span className="font-bold text-[#123D32]">
                        {hit.citation_tag || `[${hit.paper_id} | Page ${hit.page || 'N/A'} | ${hit.section}]`}
                      </span>
                      <span className="tabular-nums">
                        Score: {typeof hit.score === 'number' ? hit.score.toFixed(3) : '—'} · Scope: {hit.content_scope}
                      </span>
                    </div>
                    <div className="font-semibold text-[#123D32]">{hit.title}</div>
                    <p className="text-[#395147] leading-relaxed">{hit.text}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Indexed Chunk Sample */}
        <div className="pt-2 space-y-2">
          <div className="text-xs font-semibold text-[#123D32]">
            Stored Document Chunks ({chunks.length})
          </div>
          {chunks.length === 0 ? (
            <div className="text-xs text-[#4A5D54] bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-4">
              No document chunks indexed yet for this project. Run Paper Analysis or click “Rebuild Local FAISS Index”.
            </div>
          ) : (
            <div className="max-h-72 overflow-y-auto divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {chunks.slice(0, 25).map((c) => (
                <div key={c.id || c.chunk_id} className="p-3 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-[#557063]">
                    <span className="font-semibold text-[#123D32] flex flex-wrap items-center gap-1.5">
                      <span>{c.paper_id}</span>
                      <span>·</span>
                      {uploadedPdfs[c.paper_id]?.id && onPreviewPdf ? (
                        <button
                          type="button"
                          onClick={() =>
                            onPreviewPdf({
                              fileId: uploadedPdfs[c.paper_id].id,
                              paperId: c.paper_id,
                              page: c.page ? Number(c.page) : 1,
                              excerpt: c.text || '',
                              paperTitle: c.title || c.paper_id,
                              filename: uploadedPdfs[c.paper_id].filename
                            })
                          }
                          className="text-[#176B50] hover:text-[#123D32] underline decoration-dotted cursor-pointer"
                        >
                          {c.page ? `Page ${c.page}` : 'Open PDF'}
                        </button>
                      ) : (
                        <span>{c.page ? `Page ${c.page}` : 'Abstract/Metadata'}</span>
                      )}
                      <span>·</span>
                      <span>{c.section}</span>
                    </span>
                    <span className="tabular-nums">
                      {c.word_count} words · {c.content_scope}
                    </span>
                  </div>
                  <p className="text-[#395147] line-clamp-2">{c.text}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Inter-Agent Messages & Executions */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2 border-b border-[#E8F1EA] pb-2">
            <MessageSquare className="w-4 h-4 text-[#176B50]" />
            <span>Inter-Agent Message Log ({messages.length})</span>
          </h2>

          <form onSubmit={handleSendMessage} className="space-y-2.5 bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
            <select
              aria-label="Recipient Agent"
              value={recipientAgent}
              onChange={(e) => setRecipientAgent(e.target.value)}
              className="w-full px-2.5 py-1.5 rounded-lg border border-[#D1DFD6] text-xs bg-white text-[#123D32]"
            >
              <option value="Academic Discovery Agent">Agent 1 · Discovery</option>
              <option value="Research Paper Analysis Agent">Agent 2 · Analysis</option>
              <option value="Research Gap Analysis Agent">Agent 3 · Gap Synthesis</option>
              <option value="Evidence Verification Agent">Agent 4 · Verification</option>
              <option value="Academic Report Generation Agent">Agent 5 · Report Gen</option>
              <option value="Report Validation Agent">Agent 6 · Report Audit</option>
            </select>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={messageBody}
                onChange={(e) => setMessageBody(e.target.value)}
                placeholder="Send coordinator note or re-verification instruction..."
                className="flex-1 min-w-0 px-3 py-1.5 rounded-lg border border-[#D1DFD6] text-xs bg-white"
              />
              <button
                type="submit"
                disabled={sendingMsg || !messageBody.trim()}
                className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <Send className="w-3 h-3" />
                <span>Send</span>
              </button>
            </div>
          </form>

          {messages.length === 0 ? (
            <div className="text-xs text-[#4A5D54]">No inter-agent messages recorded for this project yet.</div>
          ) : (
            <div className="max-h-64 overflow-y-auto divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {messages.map((m) => (
                <div key={m.id} className="p-3 text-xs space-y-1">
                  <div className="font-mono text-[11px] font-semibold text-[#123D32]">
                    {m.sender_agent} → {m.recipient_agent} ({m.message_type})
                  </div>
                  <div className="text-[#4A5D54] break-words">
                    {typeof m.payload === 'object' ? JSON.stringify(m.payload) : String(m.payload || '')}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] border-b border-[#E8F1EA] pb-2">
            Recent Specialist Agent Executions ({executions.length})
          </h2>
          {executions.length === 0 ? (
            <div className="text-xs text-[#4A5D54]">No specialist agent execution telemetry persisted yet.</div>
          ) : (
            <div className="max-h-80 overflow-y-auto divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {executions.map((ex) => (
                <div key={ex.id} className="p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#123D32]">{ex.agent_name}</span>
                    <span className="font-mono text-[11px] text-[#176B50] tabular-nums">
                      {ex.status} · {ex.duration_ms}ms
                    </span>
                  </div>
                  <div className="font-mono text-[11px] text-[#557063]">
                    Model: {ex.model_used || 'deterministic'} · Stage: {ex.stage}
                  </div>
                  {ex.notes && <p className="text-[#395147]">{ex.notes}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
