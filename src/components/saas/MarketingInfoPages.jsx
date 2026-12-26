import React from 'react';
import {
  ArrowRight,
  Brain,
  CheckCircle2,
  ClipboardCheck,
  Cpu,
  Database,
  FileText,
  Lock,
  Search,
  ShieldCheck,
  Workflow
} from 'lucide-react';

function PublicMarketingFrame({ currentUser, onNavigate, activeRoute, children }) {
  return (
    <div className="min-h-screen bg-[#F8FAF9] text-[#1A2822] flex flex-col">
      <header className="sticky top-0 z-40 bg-white/95 backdrop-blur border-b border-[#D1DFD6]">
        <div className="max-w-7xl mx-auto px-3 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-2 sm:gap-4">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              onNavigate('/');
            }}
            className="flex items-center gap-2 text-[#123D32] focus:outline-none min-w-0"
          >
            <div className="w-7 h-7 sm:w-8 sm:h-8 rounded-lg bg-[#123D32] text-white flex items-center justify-center shrink-0">
              <Brain className="w-4 h-4 text-emerald-300" />
            </div>
            <div className="flex items-baseline gap-1 min-w-0">
              <span className="font-brand font-bold text-[11px] sm:text-base tracking-wide text-[#123D32] whitespace-nowrap">
                RESEARCH SCHOLAR
              </span>
              <span className="font-mono text-[10px] sm:text-xs font-bold text-[#176B50] shrink-0">AI</span>
            </div>
          </a>

          <nav aria-label="Primary marketing navigation" className="hidden md:flex items-center gap-6 text-xs font-medium text-[#2D4A3E]">
            <button
              type="button"
              onClick={() => onNavigate('/')}
              className={`cursor-pointer hover:text-[#123D32] ${activeRoute === 'landing' ? 'text-[#123D32] font-semibold' : ''}`}
            >
              Overview
            </button>
            <button
              type="button"
              onClick={() => onNavigate('/features')}
              className={`cursor-pointer hover:text-[#123D32] ${activeRoute === 'features' ? 'text-[#123D32] font-semibold' : ''}`}
            >
              Features &amp; Agents
            </button>
            <button
              type="button"
              onClick={() => onNavigate('/about')}
              className={`cursor-pointer hover:text-[#123D32] ${activeRoute === 'about' ? 'text-[#123D32] font-semibold' : ''}`}
            >
              About &amp; Architecture
            </button>
          </nav>

          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            {currentUser ? (
              <button
                type="button"
                onClick={() => onNavigate('/dashboard')}
                className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-3 sm:px-4 py-2 rounded-lg transition-colors flex items-center gap-1.5 cursor-pointer whitespace-nowrap"
              >
                <span>Open Workspace</span>
                <ArrowRight className="hidden sm:inline w-3.5 h-3.5" />
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => onNavigate('/login')}
                  className="text-xs font-semibold text-[#123D32] hover:bg-[#E8F1EA] px-2.5 sm:px-3.5 py-2 rounded-lg transition-colors cursor-pointer whitespace-nowrap"
                >
                  Login
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('/register')}
                  className="bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold px-3 sm:px-4 py-2 rounded-lg transition-colors flex items-center gap-1.5 cursor-pointer whitespace-nowrap"
                >
                  <span>Get Started</span>
                  <ArrowRight className="hidden sm:inline w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">{children}</main>

      <footer className="bg-[#0B2821] text-emerald-100/80 border-t border-[#133E33] py-10 text-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <div className="font-brand font-bold text-sm text-white tracking-wider">
              RESEARCH SCHOLAR AI
            </div>
            <p className="text-[11px] text-emerald-200/75 max-w-md">
              Local 6-Agent Academic Research &amp; RAG Platform · FastAPI + Ollama + FAISS + React
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-5 text-xs">
            <button type="button" onClick={() => onNavigate('/features')} className="hover:text-white cursor-pointer">
              Features
            </button>
            <button type="button" onClick={() => onNavigate('/about')} className="hover:text-white cursor-pointer">
              About
            </button>
            <button type="button" onClick={() => onNavigate('/login')} className="hover:text-white cursor-pointer">
              Login
            </button>
            <button type="button" onClick={() => onNavigate('/register')} className="hover:text-white cursor-pointer">
              Register
            </button>
            <a href="/docs" className="hover:text-white">
              API Docs
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function AboutPage({ currentUser, onNavigate, llmStatus }) {
  return (
    <PublicMarketingFrame currentUser={currentUser} onNavigate={onNavigate} activeRoute="about">
      <section className="bg-white border-b border-[#D1DFD6] py-14">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-5">
          <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
            Architecture &amp; Epistemic Standards
          </div>
          <h1 className="font-serif text-3xl sm:text-4xl font-bold text-[#123D32] leading-tight">
            Built for verifiable local academic synthesis without cloud LLM lock-in.
          </h1>
          <p className="text-sm text-[#395147] leading-relaxed max-w-3xl">
            ResearchScholar AI pairs an immutable workflow orchestrator with six locally executed AI agents, local Ollama models, local embedding vectors, and project-scoped FAISS retrieval indexes.
          </p>
          {llmStatus && (
            <div className="bg-[#F8FAF9] border border-[#D1DFD6] rounded-xl p-4 text-xs font-mono text-[#123D32] flex flex-wrap items-center justify-between gap-3">
              <span>
                Local LLM Provider: <strong>{llmStatus.provider || 'ollama'}</strong> ({llmStatus.model || 'qwen2.5:7b-instruct'}) · Embedding: <strong>{llmStatus.embedding_model || 'nomic-embed-text'}</strong>
              </span>
              <span className="font-semibold">
                Status: {llmStatus.status === 'ready' ? 'Ready' : llmStatus.status || 'Offline'}
              </span>
            </div>
          )}
        </div>
      </section>

      <section className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-12 grid grid-cols-1 md:grid-cols-2 gap-6">
        <article className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
          <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
            <Workflow className="w-4 h-4" />
          </div>
          <h2 className="font-serif text-lg font-bold text-[#123D32]">Preserved Immutable Orchestrator</h2>
          <p className="text-xs text-[#4A5D54] leading-relaxed">
            Core orchestration retries, cancellation controls, workflow status streaming, and checkpoint recovery remain untouched. Specialist agents coordinate via an additive coordinator layer that persists execution telemetry and inter-agent messages cleanly.
          </p>
        </article>

        <article className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
          <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
            <Database className="w-4 h-4" />
          </div>
          <h2 className="font-serif text-lg font-bold text-[#123D32]">Local FAISS Vector RAG</h2>
          <p className="text-xs text-[#4A5D54] leading-relaxed">
            Every PDF uploaded or fetched via open access is parsed page-by-page with PyMuPDF, chunked by section and page boundaries, embedded locally with Ollama, and indexed into per-project FAISS stores with SQLite provenance records.
          </p>
        </article>

        <article className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
          <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <h2 className="font-serif text-lg font-bold text-[#123D32]">Strict IEEE Non-Scraping Compliance</h2>
          <p className="text-xs text-[#4A5D54] leading-relaxed">
            Paywalled IEEE Xplore full text is never scraped or injected into prompts or vector stores. Permitted metadata, DOIs, and researcher-configured institutional login links guide manual access without violating publisher boundaries.
          </p>
        </article>

        <article className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
          <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
            <Lock className="w-4 h-4" />
          </div>
          <h2 className="font-serif text-lg font-bold text-[#123D32]">Dual Verification &amp; Human Gate</h2>
          <p className="text-xs text-[#4A5D54] leading-relaxed">
            Agent 4 verifies quotes and page anchors against FAISS and PDF pages, while Agent 6 audits 13-section report completeness, citations, and RQ/RO traceability. Neither agent auto-approves human validation gates.
          </p>
        </article>
      </section>
    </PublicMarketingFrame>
  );
}

const FEATURES_LIST = [
  {
    icon: Search,
    step: 'Agent 01',
    title: 'Academic Discovery Agent',
    body: 'Plans structured query expansions locally via Ollama and searches OpenAlex, arXiv, Semantic Scholar, Crossref, and permitted IEEE metadata with DOI deduplication.'
  },
  {
    icon: Cpu,
    step: 'Agent 02',
    title: 'Research Paper Analysis Agent',
    body: 'Parses PDFs page-by-page using PyMuPDF, builds local FAISS embeddings, and extracts structured objectives, datasets, baselines, metrics, and verbatim page-anchored quotes.'
  },
  {
    icon: Brain,
    step: 'Agent 03',
    title: 'Research Gap Analysis Agent',
    body: 'Queries the local FAISS RAG index before synthesizing cross-paper themes, empirical contradictions, and evidence-graded research gaps.'
  },
  {
    icon: ShieldCheck,
    step: 'Agent 04',
    title: 'Evidence Verification Agent',
    body: 'Audits extracted claims deterministically and semantically against RAG chunks and PDF pages to detect misquotes, page mismatches, and overclaims.'
  },
  {
    icon: FileText,
    step: 'Agent 05',
    title: 'Academic Report Generation Agent',
    body: 'Generates a complete 13-section scholarly report with Evidence Tables 8.x, RQ/RO traceability, and IEEE references exportable to PDF, DOCX, Markdown, and JSON.'
  },
  {
    icon: ClipboardCheck,
    step: 'Agent 06',
    title: 'Report Validation Agent',
    body: 'Performs automated pre-publication audit across all 13 sections, verifying citation integrity, scope alignment, contradictions, and formal completeness.'
  }
];

export function FeaturesPage({ currentUser, onNavigate }) {
  return (
    <PublicMarketingFrame currentUser={currentUser} onNavigate={onNavigate} activeRoute="features">
      <section className="bg-white border-b border-[#D1DFD6] py-14">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
          <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
            Platform Capabilities
          </div>
          <h1 className="font-serif text-3xl sm:text-4xl font-bold text-[#123D32]">
            Six Local Specialist Agents + Semantic FAISS RAG
          </h1>
          <p className="text-sm text-[#395147] max-w-3xl leading-relaxed">
            Every step from multi-database discovery to final 13-section export runs through typed Pydantic contracts, local embeddings, and auditable provenance logs.
          </p>
        </div>
      </section>

      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-12 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {FEATURES_LIST.map((item) => {
          const Icon = item.icon;
          return (
            <article key={item.step} className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
              <div className="flex items-center justify-between">
                <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
                  <Icon className="w-4 h-4 text-[#176B50]" />
                </div>
                <span className="font-mono text-xs font-bold text-[#176B50]">{item.step}</span>
              </div>
              <h2 className="font-serif text-lg font-bold text-[#123D32]">{item.title}</h2>
              <p className="text-xs text-[#4A5D54] leading-relaxed">{item.body}</p>
            </article>
          );
        })}
      </section>

      <section className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 pb-14">
        <div className="bg-[#123D32] text-white rounded-xl p-8 flex flex-col sm:flex-row sm:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <h2 className="font-serif text-2xl font-bold">Ready to launch your local literature workspace?</h2>
            <p className="text-xs text-emerald-100/85">
              Connect local Ollama models or inspect pre-seeded verification workflows inside your account.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate(currentUser ? '/dashboard' : '/register')}
            className="bg-white hover:bg-emerald-50 text-[#123D32] text-xs font-bold px-5 py-3 rounded-lg inline-flex items-center gap-2 cursor-pointer shrink-0"
          >
            <span>{currentUser ? 'Open Dashboard' : 'Create Free Account'}</span>
            <CheckCircle2 className="w-4 h-4" />
          </button>
        </div>
      </section>
    </PublicMarketingFrame>
  );
}
