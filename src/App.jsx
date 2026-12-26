/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import React, { useState, useEffect, useCallback, useMemo } from 'react';
import axios from 'axios';
import { FolderKanban, PlusCircle } from 'lucide-react';
import PublicLandingPage from './components/saas/PublicLandingPage.jsx';
import {
  LoginPage,
  RegisterPage,
  ForgotPasswordPage,
  ResetPasswordPage
} from './components/saas/AuthPages.jsx';
import AppShell from './components/saas/AppShell.jsx';
import SaaSDashboard from './components/saas/SaaSDashboard.jsx';
import ProjectsListPage from './components/saas/ProjectsListPage.jsx';
import CreateProjectWizard from './components/saas/CreateProjectWizard.jsx';
import ValidationWorkspacePage from './components/saas/ValidationWorkspacePage.jsx';
import GeneratedReportsPage from './components/saas/GeneratedReportsPage.jsx';
import FinalReportWorkspace from './components/saas/FinalReportWorkspace.jsx';
import ProfileSettingsPage from './components/saas/ProfileSettingsPage.jsx';
import EvidenceVerificationPage from './components/saas/EvidenceVerificationPage.jsx';
import ResearchHistoryPage from './components/saas/ResearchHistoryPage.jsx';
import { AboutPage, FeaturesPage } from './components/saas/MarketingInfoPages.jsx';
import Module1Discovery from './components/Module1Discovery.jsx';
import Module2Analysis from './components/Module2Analysis.jsx';
import Module3GapAnalyzer from './components/Module3GapAnalyzer.jsx';
import PdfPreviewModal from './components/PdfPreviewModal.jsx';
import Toast from './components/Toast.jsx';
import {
  authApi,
  usersApi,
  projectsApi,
  analysisApi,
  gapApi,
  reportsApi,
  systemApi,
  getAccessToken,
  clearSessionTokens,
  onSessionExpired,
  extractApiError
} from './services/apiClient.js';
import { validateOutput1Payload } from './utils/paperAnalysisEngine.js';
import { validateOutput2Payload } from './utils/researchGapEngine.js';
import { normalizeOutput3Report } from './utils/output3Normalizer.js';

const SIDEBAR_ROUTE_MAP = {
  dashboard: '/dashboard',
  projects: '/projects',
  'create-project': '/projects/new',
  discovery: '/discovery',
  analysis: '/analysis',
  'gap-analysis': '/gap-analysis',
  'evidence-verification': '/evidence-verification',
  validation: '/validation',
  reports: '/reports',
  history: '/history',
  profile: '/profile',
  settings: '/settings'
};

function parseRouteFromLocation() {
  if (typeof window === 'undefined') return { scope: 'public', page: 'landing' };
  const rawPath = window.location.pathname || '/';
  const path = rawPath.length > 1 ? rawPath.replace(/\/+$/, '') : '/';
  const params = new URLSearchParams(window.location.search || '');

  if (path === '/') return { scope: 'public', page: 'landing' };
  if (path === '/about') return { scope: 'public', page: 'about' };
  if (path === '/features') return { scope: 'public', page: 'features' };
  if (path === '/login') return { scope: 'public', page: 'login' };
  if (path === '/register') return { scope: 'public', page: 'register' };
  if (path === '/forgot-password') return { scope: 'public', page: 'forgot-password' };
  if (path === '/reset-password') {
    return { scope: 'public', page: 'reset-password', token: params.get('token') || '' };
  }

  const tabParam = params.get('tab') || null;

  if (path === '/dashboard') return { scope: 'app', nav: 'dashboard' };
  if (path === '/projects') return { scope: 'app', nav: 'projects' };
  if (path === '/projects/new') return { scope: 'app', nav: 'create-project' };
  if (path === '/discovery') return { scope: 'app', nav: 'discovery', tab: tabParam };
  if (path === '/analysis') return { scope: 'app', nav: 'analysis', tab: tabParam };
  if (path === '/gap-analysis') return { scope: 'app', nav: 'gap-analysis', tab: tabParam };
  if (path === '/evidence-verification') return { scope: 'app', nav: 'evidence-verification', tab: tabParam };
  if (path === '/validation') return { scope: 'app', nav: 'validation', tab: tabParam };
  if (path === '/reports') return { scope: 'app', nav: 'reports' };
  if (path === '/history') return { scope: 'app', nav: 'history' };
  if (path === '/profile') return { scope: 'app', nav: 'profile' };
  if (path === '/settings') return { scope: 'app', nav: 'settings' };

  const reportMatch = path.match(/^\/reports\/([^/]+)$/);
  if (reportMatch) {
    return { scope: 'app', nav: 'report-detail', reportId: decodeURIComponent(reportMatch[1]) };
  }

  const projectStageMatch = path.match(
    /^\/projects\/([^/]+)\/(discovery|analysis|gap-analysis|validation|evidence-verification|reports|history)$/
  );
  if (projectStageMatch) {
    return {
      scope: 'app',
      nav: projectStageMatch[2],
      projectId: decodeURIComponent(projectStageMatch[1]),
      tab: tabParam
    };
  }

  return { scope: 'public', page: 'landing' };
}

function NoActiveProjectPrompt({ moduleTitle, description, onCreateProject, onViewProjects }) {
  return (
    <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 py-16">
      <div className="bg-white border border-[#D1DFD6] rounded-xl p-8 text-center space-y-4">
        <div className="w-12 h-12 rounded-xl bg-[#E8F1EA] text-[#123D32] flex items-center justify-center mx-auto">
          <FolderKanban className="w-6 h-6 text-[#176B50]" />
        </div>
        <div className="space-y-1.5">
          <h2 className="font-serif text-xl font-bold text-[#123D32]">{moduleTitle}</h2>
          <p className="text-xs text-[#4A5D54] max-w-md mx-auto leading-relaxed">{description}</p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
          <button
            type="button"
            onClick={onCreateProject}
            className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-4 py-2.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
          >
            <PlusCircle className="w-4 h-4" />
            <span>Create Research Project</span>
          </button>
          <button
            type="button"
            onClick={onViewProjects}
            className="border border-[#D1DFD6] text-[#123D32] hover:bg-[#F2F7F4] text-xs font-semibold px-4 py-2.5 rounded-lg cursor-pointer"
          >
            Browse My Projects
          </button>
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const [route, setRoute] = useState(() => parseRouteFromLocation());
  const [authInitialized, setAuthInitialized] = useState(false);
  const [user, setUser] = useState(null);
  const [llmStatus, setLlmStatus] = useState(null);

  // Projects & Hydrated Active Project State
  const [projects, setProjects] = useState([]);
  const [activeProjectDetail, setActiveProjectDetail] = useState(null);
  const [activeReportId, setActiveReportId] = useState(null);

  // Unified End-to-End Pipeline State: Output 1 -> Output 2 -> Output 3
  const [initialSearchData, setInitialSearchData] = useState(null);
  const [selectedPaperIds, setSelectedPaperIds] = useState(null);
  const [importedPayload, setImportedPayload] = useState(null);
  const [customInstructions, setCustomInstructions] = useState('');
  const [uploadedPdfs, setUploadedPdfs] = useState({});
  const [analyses, setAnalyses] = useState([]);
  const [synthesis, setSynthesis] = useState(null);
  const [output2Payload, setOutput2Payload] = useState(null);
  const [output3Payload, setOutput3Payload] = useState(null);

  // Loading & Error States
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [module2Error, setModule2Error] = useState(null);
  const [module3Error, setModule3Error] = useState(null);
  const [toast, setToast] = useState(null);
  const [pdfPreviewTarget, setPdfPreviewTarget] = useState(null);

  const showToast = useCallback((message, type = 'success') => {
    setToast({ message, type });
  }, []);

  const navigate = useCallback((toPath, { replace = false } = {}) => {
    if (typeof window !== 'undefined') {
      if (window.location.pathname + window.location.search !== toPath) {
        if (replace) {
          window.history.replaceState({}, '', toPath);
        } else {
          window.history.pushState({}, '', toPath);
        }
      }
      window.scrollTo(0, 0);
    }
    const next = parseRouteFromLocation();
    if (next.nav === 'report-detail' && next.reportId) {
      setActiveReportId(next.reportId);
    }
    setRoute(next);
  }, []);

  useEffect(() => {
    const handlePop = () => {
      const next = parseRouteFromLocation();
      if (next.nav === 'report-detail' && next.reportId) {
        setActiveReportId(next.reportId);
      }
      setRoute(next);
    };
    window.addEventListener('popstate', handlePop);
    return () => window.removeEventListener('popstate', handlePop);
  }, []);

  const clearProjectWorkspaceState = useCallback(() => {
    setActiveProjectDetail(null);
    setInitialSearchData(null);
    setSelectedPaperIds(null);
    setImportedPayload(null);
    setCustomInstructions('');
    setUploadedPdfs({});
    setAnalyses([]);
    setSynthesis(null);
    setOutput2Payload(null);
    setOutput3Payload(null);
    setModule2Error(null);
    setModule3Error(null);
  }, []);

  const resetDownstreamOutputs = useCallback(() => {
    setAnalyses([]);
    setSynthesis(null);
    setOutput2Payload(null);
    setOutput3Payload(null);
    setModule2Error(null);
    setModule3Error(null);
  }, []);

  const hydrateFromDetail = useCallback((detail) => {
    if (!detail) {
      clearProjectWorkspaceState();
      return;
    }

    const enrichedDetail = {
      ...detail,
      project: {
        ...detail.project,
        inclusion_terms_json: detail.inclusion_terms || [],
        exclusion_terms_json: detail.exclusion_terms || []
      }
    };
    setActiveProjectDetail(enrichedDetail);

    const papers =
      Array.isArray(detail.papers) && detail.papers.length > 0
        ? detail.papers
        : Array.isArray(detail.output1?.papers)
          ? detail.output1.papers
          : [];

    if (papers.length > 0 || detail.output1) {
      const baseOutput1 = detail.output1 || {
        schema_version: '1.0.0',
        project_id: detail.project.id,
        research_topic: detail.project.research_topic,
        research_question: detail.project.research_question || '',
        papers,
        search_metadata: detail.discovery_metadata || {}
      };
      const allPapersForSearch =
        Array.isArray(detail.papers) && detail.papers.length > 0
          ? detail.papers
          : Array.isArray(baseOutput1.all_papers) && baseOutput1.all_papers.length > 0
            ? baseOutput1.all_papers
            : papers;

      const hasAnyExplicitFalse = allPapersForSearch.some((p) => p.is_selected === false);
      const selectedIds = allPapersForSearch
        .filter((p) => p.is_selected !== false)
        .map((p) => p.paper_id);
      const effectiveSelectedIds =
        selectedIds.length > 0 || hasAnyExplicitFalse
          ? selectedIds
          : allPapersForSearch.map((p) => p.paper_id);

      setInitialSearchData({
        output1: { ...baseOutput1, papers: allPapersForSearch },
        papers: allPapersForSearch,
        expansion: baseOutput1.search_metadata?.query_expansion || {},
        stats: {
          sourcesSucceeded: baseOutput1.search_metadata?.sources_succeeded || [],
          sourceAttribution: baseOutput1.search_metadata?.source_attribution || {}
        }
      });
      setSelectedPaperIds(effectiveSelectedIds);

      const selectedPapersOnly = allPapersForSearch.filter((p) =>
        effectiveSelectedIds.includes(p.paper_id)
      );
      setImportedPayload({
        ...baseOutput1,
        papers: selectedPapersOnly
      });
    } else {
      setInitialSearchData(null);
      setSelectedPaperIds(null);
      setImportedPayload(null);
    }

    const pdfMap = {};
    for (const f of detail.uploaded_files || []) {
      pdfMap[f.paper_id] = {
        id: f.id,
        paperId: f.paper_id,
        filename: f.original_filename,
        fileSize: f.file_size,
        extractionStatus: f.extraction_status,
        isScanned: f.is_scanned,
        warning: f.warning,
        pageCount: f.page_count,
        sectionCount: f.section_count,
        sections: f.sections || []
      };
    }
    setUploadedPdfs(pdfMap);
    setCustomInstructions(detail.custom_instructions || '');

    const out2 = detail.output2 || null;
    const nextAnalyses =
      Array.isArray(detail.analyses) && detail.analyses.length > 0
        ? detail.analyses
        : out2?.papers || out2?.analyses || [];
    setOutput2Payload(out2);
    setAnalyses(nextAnalyses);
    setSynthesis(out2?.cross_paper_synthesis || null);

    if (detail.output3) {
      const normalizedOut3 = normalizeOutput3Report(detail.output3, out2) || detail.output3;
      setOutput3Payload({
        clusters: normalizedOut3.clusters || detail.output3.clusters || [],
        tensions: normalizedOut3.cross_paper_tensions || [],
        candidateGaps: normalizedOut3.identified_research_gaps || [],
        finalReport: normalizedOut3,
        analysisEngine: normalizedOut3.analysis_engine || detail.output3.analysis_engine,
        evidenceSufficiency: normalizedOut3.evidence_sufficiency || detail.output3.evidence_sufficiency
      });
    } else {
      setOutput3Payload(null);
    }

    setModule2Error(null);
    setModule3Error(null);
  }, [clearProjectWorkspaceState]);

  const loadProjectWorkspace = useCallback(
    async (projectId) => {
      if (!projectId) {
        clearProjectWorkspaceState();
        return null;
      }
      const detail = await projectsApi.get(projectId);
      hydrateFromDetail(detail);
      return detail;
    },
    [hydrateFromDetail, clearProjectWorkspaceState]
  );

  const refreshProjectsList = useCallback(
    async ({ hydrateFirstIfEmpty = false } = {}) => {
      const list = await projectsApi.list();
      setProjects(list || []);
      if (hydrateFirstIfEmpty && list?.length > 0 && !activeProjectDetail?.project?.id) {
        await loadProjectWorkspace(list[0].id);
      }
      return list || [];
    },
    [activeProjectDetail?.project?.id, loadProjectWorkspace]
  );

  // Register global session-expired listener
  useEffect(() => {
    onSessionExpired(() => {
      try {
        localStorage.removeItem('researchscholar_saved_papers');
        localStorage.removeItem('rs_active_orchestration_id');
      } catch {}
      setUser(null);
      setProjects([]);
      clearProjectWorkspaceState();
      navigate('/login', { replace: true });
      showToast('Your session expired. Please log in again.', 'warning');
    });
  }, [clearProjectWorkspaceState, navigate, showToast]);

  // Bootstrap authentication + engine status on mount
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const health = await systemApi.llmHealth();
        if (active) setLlmStatus(health);
      } catch {
        // Backend status optional on bootstrap
      }

      try {
        if (getAccessToken()) {
          const me = await usersApi.getMe();
          if (!active) return;
          setUser(me);
          const list = await projectsApi.list();
          if (!active) return;
          setProjects(list || []);

          const initialRoute = parseRouteFromLocation();
          const targetProjectId = initialRoute.projectId || list?.[0]?.id;
          if (targetProjectId) {
            try {
              const detail = await projectsApi.get(targetProjectId);
              if (active) hydrateFromDetail(detail);
            } catch {
              // Ignore missing initial project
            }
          }
          if (initialRoute.nav === 'report-detail' && initialRoute.reportId) {
            setActiveReportId(initialRoute.reportId);
          }
        }
      } catch {
        clearSessionTokens();
        if (active) setUser(null);
      } finally {
        if (active) setAuthInitialized(true);
      }
    })();
    return () => {
      active = false;
    };
  }, [hydrateFromDetail]);

  // Redirect unauthenticated requests targeting /dashboard, /projects, etc. cleanly to /login
  useEffect(() => {
    if (!authInitialized) return;
    if (!user && route.scope === 'app') {
      navigate('/login', { replace: true });
    }
  }, [authInitialized, user, route.scope, navigate]);

  // Synchronize project context when deep-linking directly to /projects/:projectId/:stage
  useEffect(() => {
    if (!authInitialized || !user || !route.projectId) return;
    if (activeProjectDetail?.project?.id !== route.projectId) {
      loadProjectWorkspace(route.projectId).catch(() => {});
    }
  }, [authInitialized, user, route.projectId, activeProjectDetail?.project?.id, loadProjectWorkspace]);

  const handleAuthSuccess = useCallback(
    async (loggedInUser) => {
      setUser(loggedInUser);
      try {
        const list = await projectsApi.list();
        setProjects(list || []);
        if (list && list.length > 0) {
          await loadProjectWorkspace(list[0].id);
        } else {
          clearProjectWorkspaceState();
        }
      } catch {
        // Non-fatal
      }
      navigate('/dashboard');
      showToast(`Welcome back, ${loggedInUser.full_name}.`, 'success');
    },
    [clearProjectWorkspaceState, loadProjectWorkspace, navigate, showToast]
  );

  const handleLogout = useCallback(async () => {
    await authApi.logout();
    try {
      localStorage.removeItem('researchscholar_saved_papers');
      localStorage.removeItem('rs_active_orchestration_id');
    } catch {}
    setUser(null);
    setProjects([]);
    clearProjectWorkspaceState();
    navigate('/login');
    showToast('Signed out securely.', 'info');
  }, [clearProjectWorkspaceState, navigate, showToast]);

  const handleOpenProject = useCallback(
    async (project, targetNav = null) => {
      try {
        const detail = await loadProjectWorkspace(project.id);
        const stage = detail?.project?.current_stage;
        if (!targetNav && (stage === 'report' || stage === 'completed') && detail?.reports?.[0]?.id) {
          const rid = detail.reports[0].id;
          setActiveReportId(rid);
          navigate(`/reports/${encodeURIComponent(rid)}`);
          return;
        }
        let nav = targetNav;
        if (!nav) {
          if (stage === 'report' || stage === 'completed' || stage === 'validation') {
            nav = detail?.output3 ? 'validation' : 'gap-analysis';
          } else if (stage === 'gap_analysis') {
            nav = detail?.output2 || detail?.analyses?.length ? 'gap-analysis' : 'analysis';
          } else if (stage === 'analysis') {
            nav = detail?.papers?.length ? 'analysis' : 'discovery';
          } else {
            nav = 'discovery';
          }
        }
        navigate(SIDEBAR_ROUTE_MAP[nav] || '/discovery');
      } catch (err) {
        showToast(err.message, 'error');
      }
    },
    [loadProjectWorkspace, navigate, showToast]
  );

  const handleSidebarNav = useCallback(
    async (navId) => {
      if (
        ['discovery', 'analysis', 'gap-analysis', 'validation'].includes(navId) &&
        !activeProjectDetail?.project?.id &&
        projects.length > 0
      ) {
        try {
          await loadProjectWorkspace(projects[0].id);
        } catch {
          // Non-fatal
        }
      }
      navigate(SIDEBAR_ROUTE_MAP[navId] || '/dashboard');
    },
    [activeProjectDetail?.project?.id, projects, loadProjectWorkspace, navigate]
  );

  /**
   * Execute Module 3: Research Gap Identification strictly from validated Output 2 via Local Ollama + RAG Agent 3.
   */
  const executeModule3Analysis = useCallback(
    async (output2Data, { navigateToGap = false, quiet = false } = {}) => {
      const validation = validateOutput2Payload(output2Data);
      if (!validation.valid) {
        const msg = `Cannot run Module 3 without valid Output 2 data: ${validation.errors.join(' ')}`;
        setModule3Error(msg);
        setOutput3Payload(null);
        if (!quiet) showToast(msg, 'error');
        return null;
      }

      setModule3Error(null);
      setIsSynthesizing(true);

      try {
        const projectId = activeProjectDetail?.project?.id;
        let data;
        if (projectId) {
          data = await gapApi.runProjectGapAnalysis(projectId, {
            output2Payload: validation.data,
            preferences: {
              researchTopic: activeProjectDetail.project.research_topic,
              researchQuestion: activeProjectDetail.project.research_question || '',
              objectives: activeProjectDetail.project.objectives_json || []
            }
          });
        } else {
          const res = await axios.post('/api/gap/analyze', { output2Payload: validation.data });
          data = res.data;
        }

        const rawFinalReport = data?.finalReport || data?.output3;
        if (data && data.success && rawFinalReport) {
          const finalReport = normalizeOutput3Report(rawFinalReport, validation.data) || rawFinalReport;
          const resultObj = {
            clusters: finalReport.clusters || [],
            tensions: finalReport.cross_paper_tensions || [],
            candidateGaps: finalReport.identified_research_gaps || data.candidateGaps || [],
            finalReport,
            analysisEngine: finalReport.analysis_engine || 'Local Ollama + FAISS RAG',
            evidenceSufficiency: data.evidenceSufficiency || finalReport.evidence_sufficiency
          };
          setOutput3Payload(resultObj);
          if (projectId) {
            await loadProjectWorkspace(projectId).catch(() => {});
            refreshProjectsList().catch(() => {});
          }
          if (navigateToGap) navigate('/gap-analysis');
          if (!quiet) {
            showToast(
              `Module 3 synthesized ${resultObj.candidateGaps.length} research gap(s) from Output 2.`,
              'success'
            );
          }
          return resultObj;
        }
        throw new Error('Invalid response from Module 3 gap synthesis server.');
      } catch (err) {
        const apiErr = err?.isLlmUnavailable !== undefined ? err : extractApiError(err);
        setModule3Error(apiErr.message);
        if (!quiet) showToast(apiErr.message, 'error');
        return null;
      } finally {
        setIsSynthesizing(false);
      }
    },
    [activeProjectDetail, loadProjectWorkspace, navigate, refreshProjectsList, showToast]
  );

  /**
   * Execute Module 2: Research Paper Analysis Agent via FastAPI + PyMuPDF + Local Ollama + FAISS,
   * then automatically feed validated Output 2 into Module 3.
   */
  const executeModule2Analysis = useCallback(
    async (payloadToUse, instructionsToUse = '', pdfsToUse = null, navigateToAnalysis = false) => {
      const payload = payloadToUse || importedPayload;
      const activePdfs = pdfsToUse !== null ? pdfsToUse : uploadedPdfs;
      const activeInstructions =
        instructionsToUse !== undefined ? instructionsToUse : customInstructions;

      const validation = validateOutput1Payload(payload);
      if (!validation.valid) {
        const msg = `Invalid Output 1 input: ${validation.errors.join(' ')}`;
        setModule2Error(msg);
        resetDownstreamOutputs();
        showToast(msg, 'error');
        return null;
      }

      setModule2Error(null);
      setModule3Error(null);
      setIsAnalyzing(true);

      let producedOutput2 = null;

      try {
        const projectId = activeProjectDetail?.project?.id;
        const selectedIds = (validation.data.papers || []).map((p) => p.paper_id);
        let data;
        if (projectId) {
          data = await analysisApi.analyzeProject(projectId, {
            output1Payload: validation.data,
            customInstructions: activeInstructions,
            pdfUploads: activePdfs,
            selectedPaperIds: selectedIds
          });
        } else {
          const res = await axios.post('/api/analysis/process-papers', {
            output1Payload: validation.data,
            customInstructions: activeInstructions,
            pdfUploads: activePdfs,
            selectedPaperIds: selectedIds
          });
          data = res.data;
        }

        if (data && data.success && data.output2) {
          setAnalyses(data.analyses || data.output2.papers || []);
          setSynthesis(data.crossPaperSynthesis || data.output2.cross_paper_synthesis || null);
          setOutput2Payload(data.output2);
          producedOutput2 = data.output2;

          if (projectId) {
            refreshProjectsList().catch(() => {});
          }
          if (navigateToAnalysis) navigate('/analysis');
          showToast(
            `Analyzed ${(data.analyses || data.output2.papers || []).length} paper(s) with verified grounding.`,
            'success'
          );
        } else {
          throw new Error('Invalid response from Module 2 analysis server.');
        }
      } catch (err) {
        const apiErr = err?.isLlmUnavailable !== undefined ? err : extractApiError(err);
        setModule2Error(apiErr.message);
        showToast(apiErr.message, 'error');
      } finally {
        setIsAnalyzing(false);
      }

      if (producedOutput2) {
        await executeModule3Analysis(producedOutput2, { navigateToGap: false, quiet: true });
      } else if (activeProjectDetail?.project?.id) {
        await loadProjectWorkspace(activeProjectDetail.project.id).catch(() => {});
      }

      return producedOutput2;
    },
    [
      activeProjectDetail?.project?.id,
      importedPayload,
      uploadedPdfs,
      customInstructions,
      resetDownstreamOutputs,
      loadProjectWorkspace,
      refreshProjectsList,
      navigate,
      showToast,
      executeModule3Analysis
    ]
  );

  const executeSinglePaperRetry = useCallback(
    async (paperId) => {
      const projectId = activeProjectDetail?.project?.id;
      const validation = validateOutput1Payload(importedPayload);
      if (!projectId || !paperId || !validation.valid) {
        showToast('An active project with valid Output 1 papers is required to retry analysis.', 'error');
        return null;
      }
      setModule2Error(null);
      setIsAnalyzing(true);
      let producedOutput2 = null;
      try {
        const data = await analysisApi.analyzeProject(projectId, {
          output1Payload: validation.data,
          customInstructions,
          pdfUploads: uploadedPdfs,
          selectedPaperIds: [paperId],
          mergeExisting: true
        });
        if (data && data.success && data.output2) {
          setAnalyses(data.analyses || data.output2.papers || []);
          setSynthesis(data.crossPaperSynthesis || data.output2.cross_paper_synthesis || null);
          setOutput2Payload(data.output2);
          producedOutput2 = data.output2;
          await loadProjectWorkspace(projectId).catch(() => {});
          refreshProjectsList().catch(() => {});
          showToast(`Re-analyzed ${paperId} and updated project corpus.`, 'success');
        } else {
          throw new Error(`Invalid retry response for ${paperId}.`);
        }
      } catch (err) {
        const apiErr = err?.isLlmUnavailable !== undefined ? err : extractApiError(err);
        setModule2Error(apiErr.message);
        showToast(apiErr.message, 'error');
      } finally {
        setIsAnalyzing(false);
      }

      if (producedOutput2) {
        await executeModule3Analysis(producedOutput2, { navigateToGap: false, quiet: true });
      }
      return producedOutput2;
    },
    [
      activeProjectDetail?.project?.id,
      importedPayload,
      customInstructions,
      uploadedPdfs,
      loadProjectWorkspace,
      refreshProjectsList,
      showToast,
      executeModule3Analysis
    ]
  );

  const handleSendToModule2 = useCallback(
    (output1Data) => {
      resetDownstreamOutputs();
      const validation = validateOutput1Payload(output1Data);
      if (!validation.valid) {
        setImportedPayload(output1Data || null);
        return;
      }
      setImportedPayload(validation.data);
      executeModule2Analysis(validation.data, customInstructions, uploadedPdfs, false);
    },
    [resetDownstreamOutputs, executeModule2Analysis, customInstructions, uploadedPdfs]
  );

  const handleManualImportPayload = useCallback(
    (newPayload) => {
      const validation = validateOutput1Payload(newPayload);
      if (!validation.valid) {
        setModule2Error(validation.errors.join(' '));
        showToast(`Invalid Output 1 JSON: ${validation.errors[0]}`, 'error');
        return;
      }
      resetDownstreamOutputs();
      setImportedPayload(validation.data);
      showToast(`Imported ${validation.data.papers?.length || 0} papers into Module 2.`, 'success');
    },
    [resetDownstreamOutputs, showToast]
  );

  const handlePdfUploaded = useCallback(
    (paperId, pdfRecord) => {
      setUploadedPdfs((prev) => ({ ...prev, [paperId]: pdfRecord }));
      if (pdfRecord.isScanned || pdfRecord.extractionStatus === 'scanned_pdf') {
        showToast(
          `Scanned PDF attached for ${paperId} (OCR needed; abstract-only fallback will be used).`,
          'warning'
        );
      } else {
        showToast(
          `Parsed ${pdfRecord.pageCount} pages from ${pdfRecord.filename}. Re-run analysis to extract full-text claims.`,
          'success'
        );
      }
    },
    [showToast]
  );

  const handleRemovePdf = useCallback(
    (paperId) => {
      setUploadedPdfs((prev) => {
        const updated = { ...prev };
        delete updated[paperId];
        return updated;
      });
      showToast(`Removed PDF for ${paperId}.`, 'info');
    },
    [showToast]
  );

  const handleGenerateFormalReport = useCallback(async () => {
    const projectId = activeProjectDetail?.project?.id;
    const finalReport = output3Payload?.finalReport || output3Payload;
    if (!projectId || !finalReport) {
      showToast('A project and completed Module 3 gap analysis are required to generate a formal report.', 'warning');
      return;
    }
    try {
      const res = await reportsApi.generateReport(projectId, {
        output3Payload: finalReport,
        output2Payload
      });
      if (res?.report?.id) {
        await loadProjectWorkspace(projectId).catch(() => {});
        await refreshProjectsList().catch(() => {});
        setActiveReportId(res.report.id);
        navigate(`/reports/${encodeURIComponent(res.report.id)}`);
        showToast('Generated 13-section formal academic report.', 'success');
      }
    } catch (err) {
      showToast(err.message, 'error');
    }
  }, [activeProjectDetail?.project?.id, output3Payload, output2Payload, loadProjectWorkspace, refreshProjectsList, navigate, showToast]);

  const handleOpenOrchestrationResult = useCallback(
    (orchestrationResult) => {
      const out1 = orchestrationResult?.output1 || null;
      const out2 = orchestrationResult?.output2 || null;
      const out3 = orchestrationResult?.output3 || null;

      if (!out2 || !out3?.finalReport) {
        showToast('Orchestration has not produced a complete Output 3 report yet.', 'warning');
        return;
      }

      const normalizedFinalReport = normalizeOutput3Report(out3.finalReport, out2) || out3.finalReport;
      setModule2Error(null);
      setModule3Error(null);
      setImportedPayload(out1);
      setAnalyses(out2.analyses || out2.papers || []);
      setSynthesis(out2.cross_paper_synthesis || null);
      setOutput2Payload(out2);
      setOutput3Payload({
        ...out3,
        tensions: normalizedFinalReport.cross_paper_tensions || out3.tensions || [],
        candidateGaps: normalizedFinalReport.identified_research_gaps || out3.candidateGaps || [],
        finalReport: normalizedFinalReport
      });
      navigate('/gap-analysis');
      showToast('Loaded orchestrated Output 1, Output 2, and Output 3 into Research Gap Analysis.', 'success');
    },
    [navigate, showToast]
  );

  const activeNav = useMemo(() => {
    if (route.scope !== 'app') return 'dashboard';
    return route.nav === 'report-detail' ? 'reports' : route.nav;
  }, [route]);

  if (!authInitialized) {
    return (
      <div className="min-h-screen bg-[#F8FAF9] flex items-center justify-center text-xs text-[#4A5D54]">
        Initializing ResearchScholar AI Workspace...
      </div>
    );
  }

  // Public views (Landing, About, Features + Auth routes)
  if (route.scope === 'public' || !user) {
    if (route.page === 'about') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <AboutPage currentUser={user} onNavigate={(p) => navigate(p)} llmStatus={llmStatus} />
        </>
      );
    }
    if (route.page === 'features') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <FeaturesPage currentUser={user} onNavigate={(p) => navigate(p)} />
        </>
      );
    }
    if (route.page === 'login') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <LoginPage onAuthSuccess={handleAuthSuccess} onNavigate={(p) => navigate(p)} />
        </>
      );
    }
    if (route.page === 'register') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <RegisterPage onAuthSuccess={handleAuthSuccess} onNavigate={(p) => navigate(p)} />
        </>
      );
    }
    if (route.page === 'forgot-password') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <ForgotPasswordPage onNavigate={(p) => navigate(p)} />
        </>
      );
    }
    if (route.page === 'reset-password') {
      return (
        <>
          {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
          <ResetPasswordPage initialToken={route.token || ''} onNavigate={(p) => navigate(p)} />
        </>
      );
    }
    return (
      <>
        {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
        <PublicLandingPage
          onNavigate={(p) => navigate(p)}
          currentUser={user}
          llmStatus={llmStatus}
        />
      </>
    );
  }

  const activeProject = activeProjectDetail?.project || null;

  return (
    <>
      {toast && <Toast message={toast.message} type={toast.type} onClose={() => setToast(null)} />}
      {pdfPreviewTarget && (
        <PdfPreviewModal target={pdfPreviewTarget} onClose={() => setPdfPreviewTarget(null)} />
      )}

      <AppShell
        activeNav={activeNav}
        onSelectNav={handleSidebarNav}
        onLogout={handleLogout}
        user={user}
        projects={projects}
        activeProjectDetail={activeProjectDetail}
        onSwitchProject={(pid) => loadProjectWorkspace(pid).catch((err) => showToast(err.message, 'error'))}
        llmStatus={llmStatus}
      >
        {route.nav === 'dashboard' && (
          <SaaSDashboard
            user={user}
            onOpenProject={(proj) => handleOpenProject(proj)}
            onNavigate={(nav) => handleSidebarNav(nav)}
            onOpenReport={(reportId) => {
              setActiveReportId(reportId);
              navigate(`/reports/${encodeURIComponent(reportId)}`);
            }}
          />
        )}

        {route.nav === 'projects' && (
          <ProjectsListPage
            projects={projects}
            onOpenProject={(proj) => handleOpenProject(proj)}
            onNavigate={(nav) => handleSidebarNav(nav)}
            onProjectsChanged={async (deletedId, updatedId = null) => {
              const list = await refreshProjectsList();
              if (deletedId && activeProject?.id === deletedId) {
                if (list.length > 0) {
                  await loadProjectWorkspace(list[0].id);
                } else {
                  clearProjectWorkspaceState();
                }
              } else if (updatedId && activeProject?.id === updatedId) {
                await loadProjectWorkspace(activeProject.id);
              }
            }}
            showToast={showToast}
          />
        )}

        {route.nav === 'create-project' && (
          <CreateProjectWizard
            onCreated={async (created) => {
              await refreshProjectsList();
              await loadProjectWorkspace(created.id);
              navigate('/discovery');
            }}
            onCancel={() => navigate('/projects')}
            showToast={showToast}
          />
        )}

        {route.nav === 'discovery' &&
          (activeProject ? (
            <Module1Discovery
              activeProject={activeProject}
              initialSearchData={initialSearchData}
              initialSelectedIds={selectedPaperIds}
              initialSubTab={route.tab || null}
              uploadedPdfs={uploadedPdfs}
              onPdfUploaded={handlePdfUploaded}
              onPreviewPdf={setPdfPreviewTarget}
              onPipelineStateSync={async () => {
                if (activeProject?.id) {
                  await loadProjectWorkspace(activeProject.id).catch(() => {});
                  await refreshProjectsList().catch(() => {});
                }
              }}
              onNavigateValidation={() => navigate('/validation')}
              onOpenReport={(reportId) => {
                setActiveReportId(reportId);
                navigate(`/reports/${encodeURIComponent(reportId)}`);
              }}
              onDiscoveryComplete={async () => {
                if (activeProject?.id) {
                  await loadProjectWorkspace(activeProject.id);
                  await refreshProjectsList();
                }
              }}
              onSelectionSynced={(nextSet) => {
                const selectedArray = Array.from(nextSet || []);
                setSelectedPaperIds(selectedArray);
                if (initialSearchData?.output1) {
                  const chosen = (initialSearchData.papers || []).filter((p) =>
                    nextSet.has(p.paper_id)
                  );
                  setImportedPayload({
                    ...initialSearchData.output1,
                    papers: chosen
                  });
                }
              }}
              onSearchStarted={resetDownstreamOutputs}
              onSendToModule2={handleSendToModule2}
              onNavigateToModule2={() => navigate('/analysis')}
              onOpenOrchestrationResult={handleOpenOrchestrationResult}
              showToast={showToast}
            />
          ) : (
            <NoActiveProjectPrompt
              moduleTitle="Paper Discovery Workspace"
              description="Create a research project to configure your topic, academic domains, year boundaries, and federated scholarly search across OpenAlex, arXiv, Semantic Scholar, and Crossref."
              onCreateProject={() => navigate('/projects/new')}
              onViewProjects={() => navigate('/projects')}
            />
          ))}

        {route.nav === 'analysis' && (
          <Module2Analysis
            activeProjectId={activeProject?.id || null}
            importedPayload={importedPayload}
            onImportPayload={handleManualImportPayload}
            customInstructions={customInstructions}
            setCustomInstructions={setCustomInstructions}
            uploadedPdfs={uploadedPdfs}
            onPdfUploaded={handlePdfUploaded}
            onRemovePdf={handleRemovePdf}
            initialSubTab={route.tab || null}
            onPreviewPdf={setPdfPreviewTarget}
            analyses={analyses}
            synthesis={synthesis}
            output2Payload={output2Payload}
            isAnalyzing={isAnalyzing}
            isSynthesizing={isSynthesizing}
            module2Error={module2Error}
            onExecuteAnalysis={() =>
              executeModule2Analysis(importedPayload, customInstructions, uploadedPdfs, false)
            }
            onRetryPaper={activeProject ? executeSinglePaperRetry : null}
            onSendToModule3={(out2) => {
              const v2 = validateOutput2Payload(out2 || output2Payload);
              if (!v2.valid) {
                showToast('Valid Module 2 analyses are required before entering Module 3.', 'error');
                return;
              }
              if (output3Payload) {
                navigate('/gap-analysis');
              } else {
                executeModule3Analysis(v2.data, { navigateToGap: true });
              }
            }}
            onNavigateToModule1={() => navigate('/discovery')}
            onNavigateToModule3={() => {
              if (!validateOutput2Payload(output2Payload).valid) {
                showToast('Run Paper Analysis first before entering Research Gap Analysis.', 'warning');
                return;
              }
              if (output3Payload) {
                navigate('/gap-analysis');
              } else {
                executeModule3Analysis(output2Payload, { navigateToGap: true });
              }
            }}
            showToast={showToast}
          />
        )}

        {route.nav === 'gap-analysis' &&
          (activeProject || output2Payload || output3Payload ? (
            <Module3GapAnalyzer
              importedData={output2Payload}
              output3Data={output3Payload}
              isProjectMode={Boolean(activeProject)}
              isSynthesizing={isSynthesizing}
              gapError={module3Error}
              uploadedPdfs={uploadedPdfs}
              onPreviewPdf={setPdfPreviewTarget}
              onReRunGapAnalysis={() =>
                executeModule3Analysis(output2Payload, { navigateToGap: false })
              }
              onNavigateToModule2={() => navigate('/analysis')}
              onOpenValidationWorkspace={() => navigate('/validation')}
              onGenerateFormalReport={activeProject ? handleGenerateFormalReport : null}
              showToast={showToast}
            />
          ) : (
            <NoActiveProjectPrompt
              moduleTitle="Research Gap Analysis Workspace"
              description="Select or create a project and complete Paper Analysis (Module 2) to run local Ollama & FAISS RAG gap synthesis across your literature corpus."
              onCreateProject={() => navigate('/projects/new')}
              onViewProjects={() => navigate('/projects')}
            />
          ))}

        {route.nav === 'evidence-verification' &&
          (activeProject ? (
            <EvidenceVerificationPage
              activeProjectDetail={activeProjectDetail}
              output2Payload={output2Payload}
              output3Payload={output3Payload}
              uploadedPdfs={uploadedPdfs}
              onPreviewPdf={setPdfPreviewTarget}
              onProjectRefresh={() => loadProjectWorkspace(activeProject.id)}
              onNavigateToValidation={() => navigate('/validation')}
              showToast={showToast}
            />
          ) : (
            <NoActiveProjectPrompt
              moduleTitle="Evidence Verification & Vector RAG Explorer"
              description="Select or create a research project to inspect local FAISS vector chunks, query indexed documents semantically, and run Agent 4 evidence audits."
              onCreateProject={() => navigate('/projects/new')}
              onViewProjects={() => navigate('/projects')}
            />
          ))}

        {route.nav === 'validation' &&
          (activeProject ? (
            <ValidationWorkspacePage
              activeProjectDetail={activeProjectDetail}
              output2Payload={output2Payload}
              output3Payload={output3Payload}
              uploadedPdfs={uploadedPdfs}
              onPreviewPdf={setPdfPreviewTarget}
              onGenerateReport={handleGenerateFormalReport}
              onNavigateToModule3={() => navigate('/gap-analysis')}
              onProjectRefresh={() => loadProjectWorkspace(activeProject.id)}
              showToast={showToast}
            />
          ) : (
            <NoActiveProjectPrompt
              moduleTitle="Human Evidence Validation Workspace"
              description="Create a research project and complete Research Gap Analysis before performing Agent 4 & Agent 6 audits and human review sign-off."
              onCreateProject={() => navigate('/projects/new')}
              onViewProjects={() => navigate('/projects')}
            />
          ))}

        {route.nav === 'reports' && (
          <GeneratedReportsPage
            onOpenReport={(reportId) => {
              setActiveReportId(reportId);
              navigate(`/reports/${encodeURIComponent(reportId)}`);
            }}
            onNavigateToProjects={() => navigate('/projects')}
            showToast={showToast}
          />
        )}

        {route.nav === 'report-detail' && (
          <FinalReportWorkspace
            reportId={route.reportId || activeReportId}
            uploadedPdfs={uploadedPdfs}
            onPreviewPdf={setPdfPreviewTarget}
            onBack={() => navigate('/reports')}
            showToast={showToast}
          />
        )}

        {route.nav === 'history' && (
          <ResearchHistoryPage
            projects={projects}
            activeProjectId={activeProject?.id || null}
            onOpenReport={(reportId) => {
              setActiveReportId(reportId);
              navigate(`/reports/${encodeURIComponent(reportId)}`);
            }}
            showToast={showToast}
          />
        )}

        {route.nav === 'profile' && (
          <ProfileSettingsPage
            user={user}
            onUserUpdated={(updatedUser) => setUser(updatedUser)}
            llmStatus={llmStatus}
            mode="profile"
            showToast={showToast}
          />
        )}

        {route.nav === 'settings' && (
          <ProfileSettingsPage
            user={user}
            onUserUpdated={(updatedUser) => setUser(updatedUser)}
            llmStatus={llmStatus}
            mode="settings"
            showToast={showToast}
          />
        )}
      </AppShell>
    </>
  );
}
