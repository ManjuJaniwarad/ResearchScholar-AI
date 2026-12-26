/**
 * ResearchScholar AI SaaS API Client
 * Centralized JWT session management, Axios interceptor integration,
 * automatic refresh on 401, and structured local Ollama / RAG error handling.
 */

import axios from 'axios';

const ACCESS_TOKEN_KEY = 'rs_access_token';
const REFRESH_TOKEN_KEY = 'rs_refresh_token';
const RAW_API_BASE = (import.meta?.env?.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '');

export function apiUrl(path) {
  if (!path) return RAW_API_BASE || '';
  if (/^https?:\/\//i.test(path)) return path;
  if (!RAW_API_BASE) return path;
  return `${RAW_API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
}

let refreshPromise = null;
let unauthorizedHandler = null;

export function getAccessToken() {
  try {
    return typeof localStorage !== 'undefined' ? localStorage.getItem(ACCESS_TOKEN_KEY) : null;
  } catch {
    return null;
  }
}

export function getRefreshToken() {
  try {
    return typeof localStorage !== 'undefined' ? localStorage.getItem(REFRESH_TOKEN_KEY) : null;
  } catch {
    return null;
  }
}

export function setSessionTokens(accessToken, refreshToken) {
  try {
    if (typeof localStorage === 'undefined') return;
    if (accessToken) localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
    if (refreshToken) localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
  } catch {
    // Ignore storage quota errors
  }
}

export function clearSessionTokens() {
  try {
    if (typeof localStorage === 'undefined') return;
    localStorage.removeItem(ACCESS_TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
  } catch {
    // Ignore
  }
}

export function onSessionExpired(handler) {
  unauthorizedHandler = handler;
}

export function extractApiError(err) {
  const res = err?.response;
  const status = res?.status || err?.status || null;
  const detail = res?.data?.detail;

  if (detail && typeof detail === 'object') {
    const code = detail.code || 'API_ERROR';
    const message = detail.message || detail.error || 'Request failed.';
    const action = detail.action || null;
    const instructions = Array.isArray(detail.instructions) ? detail.instructions : [];
    const error = new Error(action ? `${message} ${action}` : message);
    error.status = status;
    error.code = code;
    error.isLlmUnavailable = code === 'LLM_UNAVAILABLE' || status === 503;
    error.instructions = instructions;
    error.detail = detail;
    return error;
  }

  const msg =
    (typeof detail === 'string' && detail) ||
    res?.data?.error ||
    res?.data?.message ||
    err?.message ||
    'An unexpected API error occurred.';

  const error = new Error(msg);
  error.status = status;
  error.code = status === 503 ? 'LLM_UNAVAILABLE' : 'API_ERROR';
  error.isLlmUnavailable = status === 503;
  error.instructions = [];
  return error;
}

async function extractBlobApiError(err) {
  const data = err?.response?.data;
  if (typeof Blob !== 'undefined' && data instanceof Blob) {
    try {
      const text = await data.text();
      const parsed = JSON.parse(text);
      return extractApiError({
        ...err,
        response: { ...err.response, data: parsed }
      });
    } catch {
      // Fall back to standard extractor if blob is not JSON
    }
  }
  return extractApiError(err);
}

async function refreshAccessTokenOnce() {
  if (refreshPromise) return refreshPromise;
  const rt = getRefreshToken();
  if (!rt) return null;

  refreshPromise = axios
    .post(apiUrl('/api/auth/refresh'), { refresh_token: rt }, { withCredentials: true, _skipAuthRetry: true })
    .then((res) => {
      if (res.data?.access_token) {
        setSessionTokens(res.data.access_token, res.data.refresh_token || rt);
        return res.data.access_token;
      }
      return null;
    })
    .catch(() => {
      clearSessionTokens();
      if (typeof unauthorizedHandler === 'function') unauthorizedHandler();
      return null;
    })
    .finally(() => {
      refreshPromise = null;
    });

  return refreshPromise;
}

// Configure global axios defaults & interceptors for all /api/* requests
axios.defaults.withCredentials = true;

axios.interceptors.request.use((config) => {
  const url = config.url || '';
  if (url.startsWith('/api')) {
    config.url = apiUrl(url);
    const token = getAccessToken();
    if (token) {
      config.headers = config.headers || {};
      if (!config.headers.Authorization) {
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
  }
  return config;
});

axios.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error?.config;
    const status = error?.response?.status;
    const url = original?.url || '';

    if (
      status === 401 &&
      original &&
      !original._skipAuthRetry &&
      url.includes('/api/') &&
      !url.includes('/api/auth/login') &&
      !url.includes('/api/auth/register') &&
      !url.includes('/api/auth/refresh')
    ) {
      original._skipAuthRetry = true;
      const nextToken = await refreshAccessTokenOnce();
      if (nextToken) {
        original.headers = original.headers || {};
        original.headers.Authorization = `Bearer ${nextToken}`;
        return axios(original);
      }
    }
    return Promise.reject(error);
  }
);

/**
 * Authenticated fetch wrapper compatible with OrchestrationWorkspace and SSE helpers.
 */
export async function authFetch(url, options = {}) {
  const targetUrl = typeof url === 'string' && url.startsWith('/api') ? apiUrl(url) : url;
  const headers = new Headers(options.headers || {});
  const token = getAccessToken();
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  let res = await fetch(targetUrl, { ...options, headers, credentials: 'include' });
  if (res.status === 401 && !String(url).includes('/api/auth/refresh')) {
    const nextToken = await refreshAccessTokenOnce();
    if (nextToken) {
      headers.set('Authorization', `Bearer ${nextToken}`);
      res = await fetch(targetUrl, { ...options, headers, credentials: 'include' });
    }
  }
  return res;
}

export const authApi = {
  async register(payload) {
    try {
      const { data } = await axios.post('/api/auth/register', payload);
      setSessionTokens(data.access_token, data.refresh_token);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async login(payload) {
    try {
      const { data } = await axios.post('/api/auth/login', payload);
      setSessionTokens(data.access_token, data.refresh_token);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async logout() {
    const rt = getRefreshToken();
    try {
      await axios.post('/api/auth/logout', rt ? { refresh_token: rt } : null, { _skipAuthRetry: true });
    } catch {
      // Ignore logout network issues; clear local state unconditionally
    } finally {
      clearSessionTokens();
    }
  },
  async forgotPassword(email) {
    try {
      const { data } = await axios.post('/api/auth/forgot-password', { email });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async resetPassword(payload) {
    try {
      const { data } = await axios.post('/api/auth/reset-password', payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const usersApi = {
  async getMe() {
    try {
      const { data } = await axios.get('/api/users/me');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async updateMe(payload) {
    try {
      const { data } = await axios.patch('/api/users/me', payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async changePassword(payload) {
    try {
      const { data } = await axios.post('/api/users/me/change-password', payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const dashboardApi = {
  async get() {
    try {
      const { data } = await axios.get('/api/dashboard');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const projectsApi = {
  async list() {
    try {
      const { data } = await axios.get('/api/projects');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async create(payload) {
    try {
      const { data } = await axios.post('/api/projects', payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async get(projectId) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async update(projectId, payload) {
    try {
      const { data } = await axios.patch(`/api/projects/${encodeURIComponent(projectId)}`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async remove(projectId) {
    try {
      const { data } = await axios.delete(`/api/projects/${encodeURIComponent(projectId)}`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const discoveryApi = {
  async discoverProject(projectId, payload) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/discover`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async searchAcademic(payload) {
    try {
      const { data } = await axios.post('/api/academic/search', payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async importPapers(projectId, payload) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/papers/import`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async saveSelection(projectId, selections) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/papers/selection`, {
        selections
      });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async toggleSavePaper(projectId, payload) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/papers/save`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listSavedPapers() {
    try {
      const { data } = await axios.get('/api/saved-papers');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const filesApi = {
  async uploadPdfMultipart(projectId, paperId, file) {
    const formData = new FormData();
    formData.append('project_id', projectId);
    formData.append('paper_id', paperId);
    formData.append('file', file);
    try {
      const { data } = await axios.post('/api/files/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listFiles(projectId) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/files`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async downloadFile(fileId, filename = 'document.pdf') {
    try {
      const res = await axios.get(`/api/files/${encodeURIComponent(fileId)}/download`, {
        responseType: 'blob'
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      throw await extractBlobApiError(err);
    }
  },
  async getPdfBlobUrl(fileId) {
    try {
      const res = await axios.get(`/api/files/${encodeURIComponent(fileId)}/view`, {
        responseType: 'blob'
      });
      return URL.createObjectURL(res.data);
    } catch (err) {
      throw await extractBlobApiError(err);
    }
  },
  async getPages(fileId) {
    try {
      const { data } = await axios.get(`/api/files/${encodeURIComponent(fileId)}/pages`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async deleteFile(fileId) {
    try {
      const { data } = await axios.delete(`/api/files/${encodeURIComponent(fileId)}`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const analysisApi = {
  async analyzeProject(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/analyze`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const gapApi = {
  async runProjectGapAnalysis(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/gap-analysis`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const validationApi = {
  async verifyEvidence(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/verify-evidence`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async getValidation(projectId) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/validation`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async saveValidation(projectId, payload) {
    try {
      const { data } = await axios.put(`/api/projects/${encodeURIComponent(projectId)}/validation`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const reportsApi = {
  async generateReport(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/reports/generate`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listAll() {
    try {
      const { data } = await axios.get('/api/reports');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listForProject(projectId) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/reports`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async getReport(reportId, snapshot = false) {
    try {
      const { data } = await axios.get(`/api/reports/${encodeURIComponent(reportId)}`, {
        params: snapshot ? { snapshot: true } : undefined
      });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async exportReport(reportId, format, filename, snapshot = false) {
    try {
      const params = snapshot ? { format, snapshot: true } : { format };
      const res = await axios.get(`/api/reports/${encodeURIComponent(reportId)}/export`, {
        params,
        responseType: 'blob'
      });
      const ext = format === 'bibtex' ? 'bib' : format === 'markdown' ? 'md' : format;
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename || `ResearchScholar_Report.${ext}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      throw await extractBlobApiError(err);
    }
  }
};

export const ragApi = {
  async health() {
    try {
      const { data } = await axios.get('/api/rag/health');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async ingest(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/rag/ingest`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async query(projectId, payload) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/rag/query`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listChunks(projectId, paperId = null, limit = 100) {
    try {
      const params = { limit };
      if (paperId) params.paper_id = paperId;
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/rag/chunks`, { params });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const agentsApi = {
  async llmHealth() {
    const { data } = await axios.get('/api/llm/health', { _skipAuthRetry: true });
    return data;
  },
  async status() {
    try {
      const { data } = await axios.get('/api/agents/status');
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async listMessages(projectId, limit = 50) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/agents/messages`, {
        params: { limit }
      });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async postMessage(projectId, payload) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/agents/messages`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async validateReport(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/validate-report`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const historyApi = {
  async get(projectId = null, limit = 60) {
    try {
      const params = { limit };
      if (projectId) params.project_id = projectId;
      const { data } = await axios.get('/api/history', { params });
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  }
};

export const pipelineApi = {
  async start(projectId, payload = {}) {
    try {
      const { data } = await axios.post(`/api/projects/${encodeURIComponent(projectId)}/pipeline/start`, payload);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async continueRun(projectId, executionId, payload = {}) {
    try {
      const { data } = await axios.post(
        `/api/projects/${encodeURIComponent(projectId)}/pipeline/${encodeURIComponent(executionId)}/continue`,
        payload
      );
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async cancel(projectId, executionId) {
    try {
      const { data } = await axios.post(
        `/api/projects/${encodeURIComponent(projectId)}/pipeline/${encodeURIComponent(executionId)}/cancel`
      );
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async retry(projectId, executionId) {
    try {
      const { data } = await axios.post(
        `/api/projects/${encodeURIComponent(projectId)}/pipeline/${encodeURIComponent(executionId)}/retry`
      );
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async getLatest(projectId) {
    try {
      const { data } = await axios.get(`/api/projects/${encodeURIComponent(projectId)}/pipeline/latest`);
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  async getStatus(projectId, executionId) {
    try {
      const { data } = await axios.get(
        `/api/projects/${encodeURIComponent(projectId)}/pipeline/${encodeURIComponent(executionId)}`
      );
      return data;
    } catch (err) {
      throw extractApiError(err);
    }
  },
  streamUrl(projectId, executionId) {
    return apiUrl(`/api/projects/${encodeURIComponent(projectId)}/pipeline/${encodeURIComponent(executionId)}/stream`);
  }
};

export const systemApi = {
  async health() {
    const { data } = await axios.get('/api/health', { _skipAuthRetry: true });
    return data;
  },
  async llmHealth() {
    const { data } = await axios.get('/api/llm/health', { _skipAuthRetry: true });
    return data;
  },
  async modelsStatus() {
    const { data } = await axios.get('/api/models/status', { _skipAuthRetry: true });
    return data;
  }
};
