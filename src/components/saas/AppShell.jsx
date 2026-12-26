import React, { useState } from 'react';
import {
  AlertTriangle,
  Brain,
  ClipboardCheck,
  Clock,
  Cpu,
  FileText,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Menu,
  PlusCircle,
  Search,
  Settings,
  ShieldCheck,
  UserCheck,
  X
} from 'lucide-react';

export const SIDEBAR_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'projects', label: 'My Research Projects', icon: FolderKanban },
  { id: 'create-project', label: 'Create Research Project', icon: PlusCircle },
  { id: 'discovery', label: 'Paper Discovery', icon: Search },
  { id: 'analysis', label: 'Paper Analysis', icon: Cpu },
  { id: 'gap-analysis', label: 'Research Gap Analysis', icon: Brain },
  { id: 'evidence-verification', label: 'Evidence Verification', icon: ShieldCheck },
  { id: 'validation', label: 'Report Validation', icon: ClipboardCheck },
  { id: 'reports', label: 'Generated Reports', icon: FileText },
  { id: 'history', label: 'Research History', icon: Clock },
  { id: 'profile', label: 'Profile', icon: UserCheck },
  { id: 'settings', label: 'Settings', icon: Settings }
];

export default function AppShell({
  activeNav,
  onSelectNav,
  onLogout,
  user,
  projects = [],
  activeProjectDetail = null,
  onSwitchProject,
  llmStatus = null,
  children
}) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const activeProject = activeProjectDetail?.project || null;

  const handleNavClick = (id) => {
    setMobileOpen(false);
    onSelectNav(id);
  };

  const renderSidebarBody = (isMobile = false) => (
    <div className="h-full flex flex-col justify-between bg-[#0B2821] text-emerald-100">
      <div className="overflow-y-auto">
        {/* Brand */}
        <div className="px-4 h-16 border-b border-[#164438] flex items-center justify-between">
          <button
            type="button"
            onClick={() => handleNavClick('dashboard')}
            className="flex items-center gap-2.5 text-left cursor-pointer focus:outline-none"
          >
            <div className="w-8 h-8 rounded-lg bg-[#176B50] flex items-center justify-center shrink-0">
              <Brain className="w-4 h-4 text-emerald-100" />
            </div>
            <div>
              <div className="font-brand font-bold text-xs tracking-wider text-white">
                RESEARCH SCHOLAR
              </div>
              <div className="font-mono text-[10px] text-emerald-300">Local 6-Agent Workspace</div>
            </div>
          </button>

          {isMobile && (
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation drawer"
              className="text-emerald-200 hover:text-white p-1 cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Navigation Links */}
        <nav aria-label="Workspace sidebar" className="p-3 space-y-1">
          {SIDEBAR_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeNav === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleNavClick(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors text-left cursor-pointer ${
                  isActive
                    ? 'bg-[#176B50] text-white font-semibold'
                    : 'text-emerald-100/80 hover:bg-[#123D32] hover:text-white'
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-white' : 'text-emerald-300/80'}`} />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom User & Logout Section */}
      <div className="p-3 border-t border-[#164438] space-y-2.5">
        <div className="px-3 py-2 rounded-lg bg-[#0E3128] text-xs">
          <div className="font-semibold text-white truncate">{user?.full_name || 'Researcher'}</div>
          <div className="text-[11px] text-emerald-300/80 truncate">
            {user?.institution || user?.email}
          </div>
        </div>

        <button
          type="button"
          onClick={onLogout}
          className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-emerald-100/80 hover:bg-[#123D32] hover:text-white transition-colors cursor-pointer"
        >
          <LogOut className="w-4 h-4 text-emerald-300/80 shrink-0" />
          <span>Logout</span>
        </button>
      </div>
    </div>
  );

  const showLlmNotice = llmStatus && llmStatus.status !== 'ready';

  return (
    <div className="min-h-screen bg-[#F8FAF9] text-[#1A2822] flex">
      {/* Desktop Persistent Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 border-r border-[#164438] sticky top-0 h-screen">
        {renderSidebarBody(false)}
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative w-72 max-w-[85vw] h-full z-10 shadow-xl">
            {renderSidebarBody(true)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Context Header */}
        <header className="sticky top-0 z-30 bg-white border-b border-[#D1DFD6] px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden p-2 rounded-lg border border-[#D1DFD6] text-[#123D32] hover:bg-[#F2F7F4] cursor-pointer"
            >
              <Menu className="w-4 h-4" />
            </button>

            <div className="min-w-0">
              <div className="text-[11px] font-mono uppercase tracking-wider text-[#557063]">
                {SIDEBAR_ITEMS.find((i) => i.id === activeNav)?.label || 'Workspace'}
              </div>
              <div className="text-sm font-serif font-bold text-[#123D32] truncate">
                {activeProject ? activeProject.title : 'ResearchScholar AI Platform'}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            {projects.length > 0 && (
              <div className="flex items-center gap-2">
                <label htmlFor="active-project-select" className="hidden sm:inline text-xs text-[#4A5D54] font-medium">
                  Project:
                </label>
                <select
                  id="active-project-select"
                  value={activeProject?.id || ''}
                  onChange={(e) => e.target.value && onSwitchProject(e.target.value)}
                  className="text-xs font-medium text-[#123D32] bg-[#F8FAF9] border border-[#D1DFD6] rounded-lg px-2.5 py-1.5 max-w-[180px] sm:max-w-[240px] truncate cursor-pointer focus:outline-none focus:ring-1 focus:ring-[#176B50]"
                >
                  <option value="" disabled>
                    Select active project...
                  </option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.title}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <button
              type="button"
              onClick={() => handleNavClick('create-project')}
              className="hidden sm:inline-flex items-center gap-1.5 bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-3 py-1.5 rounded-lg transition-colors cursor-pointer"
            >
              <PlusCircle className="w-3.5 h-3.5" />
              <span>New Project</span>
            </button>
          </div>
        </header>

        {/* Honest Local Ollama Setup Notice Banner (when local Ollama daemon or models are absent) */}
        {showLlmNotice && (
          <div className="bg-[#FEF9E7] border-b border-[#E5C97B] px-4 sm:px-6 py-2.5 text-xs text-[#6B4E00] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0" />
              <span>
                <strong>Local Ollama Setup Required:</strong> Run{' '}
                <code className="font-mono bg-white/70 px-1 rounded">ollama serve</code>,{' '}
                <code className="font-mono bg-white/70 px-1 rounded">
                  ollama pull {llmStatus.model || 'qwen2.5:7b-instruct'}
                </code>
                , and{' '}
                <code className="font-mono bg-white/70 px-1 rounded">
                  ollama pull {llmStatus.embedding_model || 'nomic-embed-text'}
                </code>{' '}
                to execute live local agents &amp; FAISS RAG. Project management, PDF upload, validation sign-off, and report exports remain active.
              </span>
            </div>
            <button
              type="button"
              onClick={() => handleNavClick('settings')}
              className="text-[11px] font-semibold text-[#123D32] underline cursor-pointer shrink-0"
            >
              Inspect Local AI Status
            </button>
          </div>
        )}

        {/* Active Page Body */}
        <main className="flex-1 min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
