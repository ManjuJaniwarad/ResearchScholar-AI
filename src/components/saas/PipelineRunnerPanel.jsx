import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileText,
  Loader2,
  Play,
  RotateCcw,
  ShieldCheck,
  Square,
  Workflow
} from 'lucide-react';
import { authFetch, pipelineApi } from '../../services/apiClient.js';

const STAGE_ORDER = [
  { key: 'discovery', label: 'Agent 1: Discovery' },
  { key: 'analysis', label: 'Agent 2: Analysis & FAISS' },
  { key: 'gap_analysis', label: 'Agent 3: Gap Synthesis' },
  { key: 'evidence_verification', label: 'Agent 4: Evidence Audit' },
  { key: 'report_generation', label: 'Agent 5: 13-Section Report' },
  { key: 'report_validation', label: 'Agent 6: Report Validation' }
];

function statusStyle(status) {
  switch (status) {
    case 'COMPLETED':
      return 'bg-emerald-50 text-emerald-900 border-emerald-300';
    case 'RUNNING':
      return 'bg-[#E8F1EA] text-[#123D32] border-[#176B50]';
    case 'AWAITING_HUMAN_VALIDATION':
      return 'bg-amber-50 text-amber-950 border-amber-300';
    case 'FAILED':
      return 'bg-red-50 text-red-900 border-red-300';
    case 'CANCELLED':
      return 'bg-gray-100 text-gray-700 border-gray-300';
    default:
      return 'bg-[#F8FAF9] text-[#557063] border-[#D7E8DC]';
  }
}

export default function PipelineRunnerPanel({
  projectId,
  projectTitle = '',
  onPipelineStateSync = null,
  onNavigateValidation = null,
  onOpenReport = null,
  showToast = () => {}
}) {
  const [run, setRun] = useState(null);
  const [loadingLatest, setLoadingLatest] = useState(false);
  const [busyAction, setBusyAction] = useState(null);
  const [showLogs, setShowLogs] = useState(false);
  const [error, setError] = useState(null);
  const lastTerminalRef = useRef(null);

  const notifySyncIfReady = useCallback(
    (nextRun) => {
      if (!nextRun) return;
      const sig = `${nextRun.execution_id}:${nextRun.execution_status}`;
      if (
        ['AWAITING_HUMAN_VALIDATION', 'COMPLETED'].includes(nextRun.execution_status) &&
        lastTerminalRef.current !== sig
      ) {
        lastTerminalRef.current = sig;
        if (typeof onPipelineStateSync === 'function') {
          onPipelineStateSync(nextRun);
        }
      }
    },
    [onPipelineStateSync]
  );

  useEffect(() => {
    if (!projectId) {
      setRun(null);
      return;
    }
    let active = true;
    setLoadingLatest(true);
    setError(null);
    pipelineApi
      .getLatest(projectId)
      .then((res) => {
        if (active) {
          setRun(res?.run || null);
        }
      })
      .catch(() => {
        if (active) setRun(null);
      })
      .finally(() => {
        if (active) setLoadingLatest(false);
      });
    return () => {
      active = false;
    };
  }, [projectId]);

  const executionId = run?.execution_id;
  const executionStatus = run?.execution_status;
  const isRunning = ['PENDING', 'QUEUED', 'RUNNING'].includes(executionStatus);

  // Subscribe via authenticated SSE while running, with polling fallback
  useEffect(() => {
    if (!projectId || !executionId || !isRunning) return undefined;
    let active = true;
    const abortCtrl = new AbortController();
    let pollTimer = null;

    const startPollingFallback = () => {
      if (pollTimer || !active) return;
      pollTimer = setInterval(async () => {
        try {
          const res = await pipelineApi.getStatus(projectId, executionId);
          if (active && res?.run) {
            setRun(res.run);
            notifySyncIfReady(res.run);
          }
        } catch {
          // Ignore transient polling failures
        }
      }, 1500);
    };

    (async () => {
      try {
        const res = await authFetch(pipelineApi.streamUrl(projectId, executionId), {
          signal: abortCtrl.signal
        });
        if (!res.ok || !res.body) {
          startPollingFallback();
          return;
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (active) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split('\n\n');
          buffer = frames.pop() || '';
          for (const frame of frames) {
            const dataLine = frame
              .split('\n')
              .find((l) => l.startsWith('data:'));
            if (!dataLine) continue;
            try {
              const payload = JSON.parse(dataLine.slice(5).trim());
              if (active) {
                setRun(payload);
                notifySyncIfReady(payload);
              }
            } catch {
              // Ignore malformed frame
            }
          }
        }
      } catch (err) {
        if (active && err?.name !== 'AbortError') {
          startPollingFallback();
        }
      }
    })();

    return () => {
      active = false;
      abortCtrl.abort();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [projectId, executionId, isRunning, notifySyncIfReady]);

  const handleStart = async () => {
    if (!projectId) return;
    setError(null);
    setBusyAction('start');
    try {
      const res = await pipelineApi.start(projectId, { skipDiscoveryIfPopulated: true });
      setRun(res.run);
      lastTerminalRef.current = null;
      showToast('Started unified 6-agent Python pipeline.', 'info');
    } catch (err) {
      setError(err.message);
      showToast(err.message, 'error');
    } finally {
      setBusyAction(null);
    }
  };

  const handleContinue = async () => {
    if (!projectId || !executionId) return;
    setError(null);
    setBusyAction('continue');
    try {
      const res = await pipelineApi.continueRun(projectId, executionId, {
        targetVenue: 'IEEE / Academic Review'
      });
      setRun(res.run);
      showToast('Continuing pipeline to formal 13-section report & Agent 6 validation.', 'info');
    } catch (err) {
      setError(err.message);
      showToast(err.message, 'error');
    } finally {
      setBusyAction(null);
    }
  };

  const handleCancel = async () => {
    if (!projectId || !executionId) return;
    setBusyAction('cancel');
    try {
      const res = await pipelineApi.cancel(projectId, executionId);
      setRun(res.run);
      showToast('Cancelled active pipeline execution.', 'warning');
    } catch (err) {
      setError(err.message);
      showToast(err.message, 'error');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRetry = async () => {
    if (!projectId || !executionId) return;
    setError(null);
    setBusyAction('retry');
    try {
      const res = await pipelineApi.retry(projectId, executionId);
      setRun(res.run);
      lastTerminalRef.current = null;
      showToast('Retrying 6-agent pipeline run.', 'info');
    } catch (err) {
      setError(err.message);
      showToast(err.message, 'error');
    } finally {
      setBusyAction(null);
    }
  };

  const stagesMap = useMemo(() => run?.stages || {}, [run?.stages]);
  const generatedReportId = run?.report_id || run?.result_summary?.report_id || null;

  if (!projectId) return null;

  return (
    <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4 shadow-xs">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-[#E8F1EA] pb-3.5">
        <div className="space-y-0.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-[#176B50] font-semibold flex items-center gap-1.5">
            <Workflow className="w-3.5 h-3.5" />
            <span>Unified 6-Agent Backend Pipeline</span>
            {run?.execution_id && (
              <>
                <span>·</span>
                <span>{run.execution_id}</span>
              </>
            )}
          </div>
          <h2 className="font-serif text-base font-bold text-[#123D32]">
            Automated Research Workflow{projectTitle ? `: ${projectTitle}` : ''}
          </h2>
          <p className="text-xs text-[#4A5D54]">
            Runs Agents 1–4 with local Ollama + FAISS RAG, pauses strictly for your human validation sign-off, then completes Agents 5 &amp; 6.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {!isRunning && executionStatus !== 'AWAITING_HUMAN_VALIDATION' && (
            <button
              type="button"
              disabled={busyAction !== null || loadingLatest}
              onClick={handleStart}
              className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-3.5 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
            >
              {busyAction === 'start' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
              <span>{run ? 'Run New 6-Agent Pipeline' : 'Start 6-Agent Pipeline'}</span>
            </button>
          )}

          {executionStatus === 'AWAITING_HUMAN_VALIDATION' && (
            <>
              {onNavigateValidation && (
                <button
                  type="button"
                  onClick={onNavigateValidation}
                  className="bg-white hover:bg-[#F2F7F4] border border-[#C3D7CB] text-[#123D32] text-xs font-semibold px-3.5 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <ShieldCheck className="w-3.5 h-3.5 text-[#176B50]" />
                  <span>Open Validation Review</span>
                </button>
              )}
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={handleContinue}
                className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-3.5 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
              >
                {busyAction === 'continue' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileText className="w-3.5 h-3.5" />}
                <span>Continue to Formal Report</span>
              </button>
            </>
          )}

          {isRunning && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={handleCancel}
              className="bg-red-50 hover:bg-red-100 border border-red-200 text-red-800 text-xs font-semibold px-3 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Square className="w-3 h-3" />
              <span>Cancel Run</span>
            </button>
          )}

          {(executionStatus === 'FAILED' || executionStatus === 'CANCELLED') && (
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={handleRetry}
              className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs font-semibold px-3.5 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Retry Failed Run</span>
            </button>
          )}

          {executionStatus === 'COMPLETED' && generatedReportId && onOpenReport && (
            <button
              type="button"
              onClick={() => onOpenReport(generatedReportId)}
              className="bg-[#176B50] hover:bg-[#123D32] text-white text-xs font-semibold px-3.5 py-2 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Open Final Report</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-lg p-3 text-xs flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {/* 6-Stage Horizontal Stepper */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs">
        {STAGE_ORDER.map((st, idx) => {
          const info = stagesMap[st.key] || { status: 'pending' };
          const stStatus = String(info.status || 'pending').toUpperCase();
          return (
            <div key={st.key} className={`border rounded-lg p-2.5 space-y-1 ${statusStyle(stStatus)}`}>
              <div className="flex items-center justify-between gap-1 font-mono text-[10px] font-bold uppercase">
                <span>Step {idx + 1}</span>
                {stStatus === 'COMPLETED' ? (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-700 shrink-0" />
                ) : stStatus === 'RUNNING' ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-[#176B50] shrink-0" />
                ) : stStatus === 'FAILED' ? (
                  <AlertTriangle className="w-3.5 h-3.5 text-red-600 shrink-0" />
                ) : (
                  <Clock className="w-3 h-3 opacity-60 shrink-0" />
                )}
              </div>
              <div className="font-semibold leading-snug">{st.label}</div>
              <div className="font-mono text-[10px] opacity-80 truncate">{stStatus}</div>
            </div>
          );
        })}
      </div>

      {executionStatus === 'AWAITING_HUMAN_VALIDATION' && (
        <div className="bg-amber-50 border border-amber-300 text-amber-950 rounded-lg p-3 text-xs flex items-start gap-2">
          <ShieldCheck className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-semibold">Human Validation Gate Active (auto_approved = false)</div>
            <div className="text-amber-900">
              {run?.pause_reason ||
                'Review claims and gap ratings before continuing to formal 13-section report generation and Agent 6 audit.'}
            </div>
          </div>
        </div>
      )}

      {/* Expandable Stage Logs */}
      {run && (
        <div className="space-y-2 pt-1">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#4A5D54]">
            <div className="font-mono text-[11px]">
              Status: <strong className="text-[#123D32]">{executionStatus}</strong>
              {run.error_message && <span className="text-red-700 ml-2">· {run.error_message}</span>}
            </div>
            {(run.logs || []).length > 0 && (
              <button
                type="button"
                onClick={() => setShowLogs((prev) => !prev)}
                className="text-xs font-semibold text-[#176B50] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                {showLogs ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                <span>{showLogs ? 'Hide' : 'Show'} Execution Logs ({run.logs.length})</span>
              </button>
            )}
          </div>

          {showLogs && (run.logs || []).length > 0 && (
            <div className="bg-[#0D2D25] text-emerald-100 rounded-lg p-3 max-h-44 overflow-y-auto font-mono text-[11px] space-y-1">
              {run.logs.map((entry, idx) => {
                const prefix = entry.stage
                  ? `[${entry.stage}]`
                  : entry.timestamp
                  ? `[${new Date(entry.timestamp).toLocaleTimeString()}]`
                  : '[LOG]';
                return (
                  <div key={idx} className="leading-relaxed">
                    <span className="text-emerald-400">{prefix}</span> {entry.message}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
