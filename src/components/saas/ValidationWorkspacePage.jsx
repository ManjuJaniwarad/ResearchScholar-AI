import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  FileCheck2,
  FileText,
  Loader2,
  RefreshCw,
  Save,
  ShieldAlert,
  ShieldCheck
} from 'lucide-react';
import ReportValidationDashboard from '../ReportValidationDashboard.jsx';
import { agentsApi, validationApi } from '../../services/apiClient.js';
import { buildReportValidationKey, computeOutput3Fingerprint } from '../../utils/reportValidationEngine.js';
import { normalizeOutput3Report } from '../../utils/output3Normalizer.js';
import { getValidationRecord, saveValidationRecord } from '../../utils/storage.js';

export default function ValidationWorkspacePage({
  activeProjectDetail,
  output2Payload,
  output3Payload,
  uploadedPdfs = {},
  onPreviewPdf = null,
  onGenerateReport,
  onNavigateToModule3,
  onProjectRefresh,
  showToast = () => {}
}) {
  const project = activeProjectDetail?.project || null;
  const rawFinalReport = output3Payload?.finalReport || output3Payload || null;
  const finalReport = React.useMemo(
    () => normalizeOutput3Report(rawFinalReport, output2Payload) || rawFinalReport,
    [rawFinalReport, output2Payload]
  );

  const [agentVerification, setAgentVerification] = useState(
    activeProjectDetail?.validation?.verification_agent_result || null
  );
  const [reportValidation, setReportValidation] = useState(
    activeProjectDetail?.validation?.report_validation_result || null
  );
  const [serverValidation, setServerValidation] = useState(activeProjectDetail?.validation || null);
  const [isVerifying, setIsVerifying] = useState(false);
  const [isValidatingReport, setIsValidatingReport] = useState(false);
  const [isSavingServer, setIsSavingServer] = useState(false);
  const [isGeneratingReport, setIsGeneratingReport] = useState(false);
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);
  const [syncState, setSyncState] = useState('idle'); // 'idle' | 'pending' | 'saving' | 'synced' | 'error'
  const [hydrationTick, setHydrationTick] = useState(0);
  const [agentError, setAgentError] = useState(null);
  const [validationLoadError, setValidationLoadError] = useState(null);
  const autoSaveTimerRef = React.useRef(null);

  const loadSavedValidation = React.useCallback(async (pid, reportObj) => {
    if (!pid) return;
    setValidationLoadError(null);
    try {
      const res = await validationApi.getValidation(pid);
      const val = res?.validation || null;
      setServerValidation(val);
      if (val?.verification_agent_result) {
        setAgentVerification(val.verification_agent_result);
      }
      setReportValidation(val?.report_validation_result || null);
      // Hydrate local validation storage from DB record when missing or DB is newer
      if (reportObj && res?.exists && val) {
        const storageKey = buildReportValidationKey(reportObj);
        const existingLocal = getValidationRecord(storageKey);
        const dbTime = val.updated_at ? Date.parse(val.updated_at) || 0 : 0;
        const localTime = existingLocal?.updated_at ? Date.parse(existingLocal.updated_at) || 0 : 0;
        if (!existingLocal || (dbTime > 0 && dbTime > localTime)) {
          saveValidationRecord(storageKey, {
            storage_key: storageKey,
            project_id: pid,
            output3_fingerprint: val.output3_fingerprint || computeOutput3Fingerprint(reportObj),
            output3_version: val.report_version_number || 1,
            reviewer_name: val.reviewer_name || '',
            claim_verifications: val.claim_verifications || {},
            edited_claims: val.edited_claims || {},
            removed_claim_ids: val.removed_claim_ids || [],
            gap_reviews: val.gap_reviews || {},
            rq_alignments: val.rq_alignments || {},
            completeness_checklist: val.completeness_checklist || {},
            reviewer_notes: val.reviewer_notes || ''
          });
          setHydrationTick((t) => t + 1);
          setHasUnsavedChanges(false);
          setSyncState('synced');
        }
      }
    } catch (err) {
      setValidationLoadError(err.message || 'Unable to synchronize saved validation decisions.');
    }
  }, []);

  useEffect(() => {
    if (!project?.id) return;
    loadSavedValidation(project.id, finalReport);
  }, [project?.id, finalReport, loadSavedValidation]);

  useEffect(() => {
    return () => {
      if (autoSaveTimerRef.current) {
        clearTimeout(autoSaveTimerRef.current);
      }
    };
  }, []);

  if (!project || !finalReport) {
    return (
      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-14 text-center space-y-4">
        <div className="bg-white border border-[#D1DFD6] rounded-xl p-10 space-y-4">
          <ClipboardCheck className="w-8 h-8 text-[#176B50] mx-auto" />
          <h1 className="font-serif text-xl font-bold text-[#123D32]">
            Report Validation Workspace Requires Output 3 Synthesis
          </h1>
          <p className="text-xs text-[#4A5D54] max-w-md mx-auto leading-relaxed">
            Run Module 1 Discovery, Module 2 Paper Analysis, and Module 3 Gap Synthesis on an active project before running Evidence Verification, Agent 6 Report Validation, and human sign-off.
          </p>
          {onNavigateToModule3 && (
            <button
              type="button"
              onClick={onNavigateToModule3}
              className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-5 py-2.5 rounded-lg inline-flex items-center gap-2 cursor-pointer"
            >
              <span>Go to Research Gap Analysis</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>
    );
  }

  const handleRunVerificationAgent = async () => {
    setAgentError(null);
    setIsVerifying(true);
    try {
      const res = await validationApi.verifyEvidence(project.id, {
        output2Payload,
        output3Payload: finalReport
      });
      setAgentVerification(res.verification);
      showToast('Agent 4 Evidence Verification completed audit. Human sign-off remains required.', 'success');
      if (onProjectRefresh) await onProjectRefresh(project.id);
    } catch (err) {
      setAgentError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsVerifying(false);
    }
  };

  const handleRunAgent6ReportValidation = async () => {
    setAgentError(null);
    setIsValidatingReport(true);
    try {
      const res = await agentsApi.validateReport(project.id, {
        output2Payload,
        output3Payload: finalReport
      });
      setReportValidation(res.reportValidation || null);
      showToast('Agent 6 Report Validation audit finished across 13-section checklist & citations.', 'success');
      if (onProjectRefresh) await onProjectRefresh(project.id);
    } catch (err) {
      setAgentError(err.message);
      showToast(err.message, 'error');
    } finally {
      setIsValidatingReport(false);
    }
  };

  const persistValidationRecordToServer = React.useCallback(
    async (recordOverride = null, { notify = false } = {}) => {
      if (!project?.id || !finalReport) return null;
      setIsSavingServer(true);
      setSyncState('saving');
      try {
        const storageKey = buildReportValidationKey(finalReport);
        const localRec = recordOverride || getValidationRecord(storageKey) || {};
        const fp = localRec.output3_fingerprint || computeOutput3Fingerprint(finalReport);

        const savedRes = await validationApi.saveValidation(project.id, {
          output3_fingerprint: fp,
          claim_verifications: localRec.claim_verifications || {},
          gap_reviews: localRec.gap_reviews || {},
          rq_alignments: localRec.rq_alignments || {},
          completeness_checklist: localRec.completeness_checklist || {},
          reviewer_notes: localRec.reviewer_notes || '',
          reviewer_name: localRec.reviewer_name || '',
          edited_claims: localRec.edited_claims || {},
          removed_claim_ids: localRec.removed_claim_ids || []
        });
        setServerValidation(savedRes.validation);
        setHasUnsavedChanges(false);
        setSyncState('synced');
        if (notify) {
          showToast(`Saved validation decisions to database (${savedRes.validation?.overall_status}).`, 'success');
          if (onProjectRefresh) await onProjectRefresh(project.id);
        }
        return savedRes.validation;
      } catch (err) {
        setSyncState('error');
        if (notify) showToast(err.message, 'error');
        return null;
      } finally {
        setIsSavingServer(false);
      }
    },
    [project?.id, finalReport, onProjectRefresh, showToast]
  );

  const handleSyncValidationToDb = async () => {
    if (autoSaveTimerRef.current) {
      clearTimeout(autoSaveTimerRef.current);
      autoSaveTimerRef.current = null;
    }
    await persistValidationRecordToServer(null, { notify: true });
  };

  const handleDashboardRecordChange = React.useCallback(
    (nextRecord) => {
      setHasUnsavedChanges(true);
      setSyncState('pending');
      if (autoSaveTimerRef.current) {
        clearTimeout(autoSaveTimerRef.current);
      }
      autoSaveTimerRef.current = setTimeout(() => {
        autoSaveTimerRef.current = null;
        persistValidationRecordToServer(nextRecord, { notify: false });
      }, 650);
    },
    [persistValidationRecordToServer]
  );

  const handleTriggerReportGeneration = async () => {
    setIsGeneratingReport(true);
    try {
      await handleSyncValidationToDb();
      if (onGenerateReport) await onGenerateReport();
    } finally {
      setIsGeneratingReport(false);
    }
  };

  const issues = agentVerification?.issues || [];
  const reportIssues = reportValidation?.issues || [];

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Top Header & Actions */}
      <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs font-mono uppercase tracking-wider text-[#176B50] font-semibold">
            Agent 4 + Agent 6 Audits + Human Expert Sign-Off
          </div>
          <h1 className="font-serif text-2xl font-bold text-[#123D32]">
            Evidence Verification &amp; Report Validation
          </h1>
          <p className="text-xs text-[#4A5D54]">
            Project: <strong className="text-[#123D32]">{project.title}</strong> · Database validation status:{' '}
            <span className="font-mono font-semibold text-[#123D32]">
              {serverValidation?.overall_status || 'pending_review'}
            </span>
            {syncState === 'saving' && (
              <span className="ml-2 font-mono text-[11px] text-[#176B50]">· Saving to MongoDB...</span>
            )}
            {syncState === 'synced' && (
              <span className="ml-2 font-mono text-[11px] text-[#176B50]">· Synced to MongoDB</span>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            type="button"
            disabled={isVerifying}
            onClick={handleRunVerificationAgent}
            className="bg-[#E8F1EA] hover:bg-[#D7E8DC] disabled:opacity-60 text-[#123D32] text-xs font-semibold px-3.5 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            {isVerifying ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ShieldCheck className="w-3.5 h-3.5 text-[#176B50]" />}
            <span>{isVerifying ? 'Auditing Claims...' : 'Run Agent 4 (Evidence)'}</span>
          </button>

          <button
            type="button"
            disabled={isValidatingReport}
            onClick={handleRunAgent6ReportValidation}
            className="bg-[#E8F1EA] hover:bg-[#D7E8DC] disabled:opacity-60 text-[#123D32] text-xs font-semibold px-3.5 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            {isValidatingReport ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileCheck2 className="w-3.5 h-3.5 text-[#176B50]" />}
            <span>{isValidatingReport ? 'Validating Report...' : 'Run Agent 6 (13-Section Audit)'}</span>
          </button>

          <button
            type="button"
            disabled={isSavingServer}
            onClick={handleSyncValidationToDb}
            className="bg-white hover:bg-[#F2F7F4] border border-[#C3D7CB] text-[#123D32] text-xs font-semibold px-3.5 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{isSavingServer ? 'Saving...' : 'Save Review to Database'}</span>
          </button>

          {onGenerateReport && (
            <button
              type="button"
              disabled={isGeneratingReport}
              onClick={handleTriggerReportGeneration}
              className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-4 py-2.5 rounded-lg flex items-center gap-1.5 cursor-pointer"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>{isGeneratingReport ? 'Generating...' : 'Generate Formal Report'}</span>
            </button>
          )}
        </div>
      </div>

      {validationLoadError && (
        <div role="alert" className="bg-amber-50 border border-amber-200 text-amber-950 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <span>Could not synchronize previous validation decisions from the database: {validationLoadError}</span>
          <button
            type="button"
            onClick={() => loadSavedValidation(project.id, finalReport)}
            className="bg-white hover:bg-amber-100 border border-amber-300 text-amber-950 font-semibold px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Retry Sync</span>
          </button>
        </div>
      )}

      {/* Unsaved Local Changes Banner */}
      {hasUnsavedChanges && (
        <div className="bg-amber-50 border border-amber-300 text-amber-950 rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0" />
            <span>
              You have unsaved validation edits in your browser. Save them to persist decisions into the project database and final reports.
            </span>
          </div>
          <button
            type="button"
            disabled={isSavingServer}
            onClick={handleSyncValidationToDb}
            className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-3 py-1.5 rounded-lg shrink-0 cursor-pointer self-start sm:self-center"
          >
            {isSavingServer ? 'Saving...' : 'Save Review to Database'}
          </button>
        </div>
      )}

      {/* Agent Error */}
      {agentError && (
        <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-xl p-4 flex items-start gap-2.5 text-xs">
          <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">Validation Agent Error</div>
            <p className="mt-0.5">{agentError}</p>
          </div>
        </div>
      )}

      {/* Agent 6 13-Section Report Validation Audit */}
      {reportValidation && (
        <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#E8F1EA] pb-3">
            <div>
              <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                <FileCheck2 className="w-4 h-4 text-[#176B50]" />
                <span>Agent 6 Report Validation Audit (13-Section Completeness &amp; Traceability)</span>
              </h2>
              <p className="text-xs text-[#4A5D54] mt-0.5">
                {reportValidation.executive_verdict ||
                  reportValidation.overall_assessment ||
                  'Automated audit checks 13 sections, citation matching, RQ/RO alignment, and coherence.'}
              </p>
            </div>
            <span className="text-[11px] font-mono text-[#123D32] font-semibold tabular-nums">
              Status: {reportValidation.overall_status || reportValidation.validation_status || 'reviewed'} · Score:{' '}
              {reportValidation.overall_score ?? reportValidation.readiness_score ?? '—'}/100 · auto_approved: false
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] font-mono uppercase text-[#557063]">13 Sections</div>
              <div className="font-mono font-bold text-[#123D32] mt-0.5 tabular-nums">
                {reportValidation.sections_present_count ?? 13} / 13
              </div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] font-mono uppercase text-[#557063]">Missing Citations</div>
              <div className="font-mono font-bold text-[#123D32] mt-0.5 tabular-nums">
                {(reportValidation.unmatched_citations || []).length}
              </div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] font-mono uppercase text-[#557063]">RQ/RO Traceability</div>
              <div className="font-mono font-bold text-[#123D32] mt-0.5">
                {(reportValidation.rq_ro_traceable ?? reportValidation.checklist?.rq_ro_traceable)
                  ? 'Aligned'
                  : 'Check Needed'}
              </div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] font-mono uppercase text-[#557063]">Flagged Issues</div>
              <div className="font-mono font-bold text-[#123D32] mt-0.5 tabular-nums">
                {reportIssues.length}
              </div>
            </div>
          </div>

          {reportIssues.length === 0 ? (
            <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3.5 text-xs text-emerald-950 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-[#176B50] shrink-0" />
              <span>13-section completeness, IEEE citation matching, and RQ/RO alignment passed Agent 6 checks.</span>
            </div>
          ) : (
            <div className="divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {reportIssues.map((iss, idx) => (
                <div key={idx} className="p-3.5 text-xs space-y-1">
                  <div className="font-mono font-bold text-[#123D32]">
                    [{String(iss.severity || 'medium').toUpperCase()}] {iss.category || iss.section || 'report'}
                  </div>
                  <p className="text-[#1A2822]">{iss.description}</p>
                  {iss.recommendation && <p className="text-[#4A5D54] text-[11px]">Recommendation: {iss.recommendation}</p>}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Agent 4 Audit Report */}
      {agentVerification && (
        <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#E8F1EA] pb-3">
            <div>
              <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 text-[#176B50]" />
                <span>Automated Evidence Verification Agent (Agent 4) Audit</span>
              </h2>
              <p className="text-xs text-[#4A5D54] mt-0.5">
                {agentVerification.audit_summary || 'Automated audit compares claims, quotes, paper IDs, and page numbers against source records.'}
              </p>
            </div>
            <span className="text-[11px] font-mono text-[#123D32] font-semibold">
              auto_approved: false · {issues.length} issue(s) flagged
            </span>
          </div>

          {issues.length === 0 ? (
            <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-3.5 text-xs text-emerald-950 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-[#176B50] shrink-0" />
              <span>No automated citation, page mismatch, or overstatement issues flagged. Complete human sign-off below.</span>
            </div>
          ) : (
            <div className="divide-y divide-[#E8F1EA] border border-[#D7E8DC] rounded-lg">
              {issues.map((iss, idx) => (
                <div key={idx} className="p-3.5 text-xs space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-bold text-[#123D32]">
                      [{String(iss.severity || 'medium').toUpperCase()}] {iss.issue_type} · {iss.paper_id || iss.claim_reference || 'corpus'}
                    </span>
                  </div>
                  <p className="text-[#1A2822]">{iss.description}</p>
                  {iss.recommendation && (
                    <p className="text-[#4A5D54] text-[11px]">Recommendation: {iss.recommendation}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Existing Comprehensive Phase 2 Human Validation Dashboard */}
      <ReportValidationDashboard
        finalReport={finalReport}
        output2Data={output2Payload}
        externalSyncVersion={hydrationTick}
        onRecordChange={handleDashboardRecordChange}
        uploadedPdfs={uploadedPdfs}
        onPreviewPdf={onPreviewPdf}
        showToast={showToast}
      />
    </div>
  );
}
