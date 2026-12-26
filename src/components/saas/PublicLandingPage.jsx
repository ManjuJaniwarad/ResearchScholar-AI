import React from 'react';
import {
  ArrowRight,
  BookOpen,
  Brain,
  CheckCircle2,
  ClipboardCheck,
  Cpu,
  FileText,
  Layers,
  Lock,
  Search,
  ShieldCheck,
  Workflow
} from 'lucide-react';

const SIX_AGENTS = [
  {
    step: 'Agent 01',
    name: 'Academic Discovery Agent',
    module: 'Module 1 · Output 1 (v1.0.0)',
    summary:
      'Formulates structured query expansions locally with Ollama and executes live federated retrieval across OpenAlex, arXiv, Semantic Scholar, Crossref, and permitted IEEE metadata with DOI deduplication.'
  },
  {
    step: 'Agent 02',
    name: 'Research Paper Analysis Agent',
    module: 'Module 2 · Output 2 (v2.0.0)',
    summary:
      'Parses open-access and researcher-uploaded PDFs page-by-page using PyMuPDF, indexes chunks into a local FAISS vector store, and extracts objectives, datasets, metrics, and verbatim page-anchored quotes.'
  },
  {
    step: 'Agent 03',
    name: 'Research Gap Analysis Agent',
    module: 'Module 3 · Output 3 (v3.0.0)',
    summary:
      'Retrieves top-k semantic chunks via FAISS RAG and synthesizes cross-paper consensus, methodological tensions, and evidence-graded research gaps without fabricating citations.'
  },
  {
    step: 'Agent 04',
    name: 'Evidence Verification Agent',
    module: 'Quality Gate · Audit Only',
    summary:
      'Cross-verifies quotes, page numbers, and paper IDs deterministically and semantically against PDFs and FAISS RAG chunks. Flags unsupported claims without ever auto-approving.'
  },
  {
    step: 'Agent 05',
    name: 'Academic Report Generation Agent',
    module: 'Formal Synthesis · 13 Sections',
    summary:
      'Compiles validated findings, Evidence Tables 8.x, RQ/RO traceability matrices, and IEEE references into a 13-section scholarly report exportable as PDF, DOCX, Markdown, and JSON.'
  },
  {
    step: 'Agent 06',
    name: 'Report Validation Agent',
    module: 'Publication Audit · 13 Sections',
    summary:
      'Validates 13-section completeness, citation-to-reference integrity, RQ/RO alignment, and factual consistency via local Ollama structured critique before formal export.'
  }
];

const CORE_MODULES = [
  {
    number: '01',
    title: 'Module 1 · Paper Discovery',
    description:
      'Define topic, research question, year boundaries, and inclusion or exclusion criteria. Review deduplicated candidates with open-access indicators, institutional IEEE login links, and corpus selection.',
    outputs: ['Local Ollama query plan', 'Deduplicated DOI corpus', 'Output 1 JSON v1.0.0']
  },
  {
    number: '02',
    title: 'Module 2 · Paper Analysis & RAG',
    description:
      'Attach supplementary PDFs (%PDF- validated up to 35 MB) alongside open-access retrieval. Automatically indexes sections into local FAISS vectors and extracts structured page-anchored tables.',
    outputs: ['FAISS vector chunk index', 'Verbatim claim evidence', 'Output 2 JSON v2.0.0']
  },
  {
    number: '03',
    title: 'Module 3 · Research Gap Analysis',
    description:
      'Compare findings across 10 analytical dimensions grounded in FAISS RAG retrieval, surface empirical contradictions, and formulate verifiable research questions and objectives.',
    outputs: ['Sufficiency assessment', 'Graded research gaps', 'Output 3 JSON v3.0.0']
  }
];

const REPORT_SECTIONS_PREVIEW = [
  '1. Title Page & Disclosures',
  '2. Table of Contents',
  '3. Executive Summary',
  '4. Research Topic & Scope',
  '5. Literature Overview',
  '6. Comparative Analysis Matrix',
  '7. Identified Research Gaps',
  '8. Evidence Tables (Table 8.x)',
  '9. Cross-Paper Tensions',
  '10. Proposed RQs & Objectives',
  '11. Future Research Directions',
  '12. Limitations & Disclosures',
  '13. Verified IEEE References'
];

export default function PublicLandingPage({ onNavigate, currentUser, llmStatus }) {
  const isEngineReady = llmStatus?.status === 'ready';

  return (
    <div className="min-h-screen bg-[#F8FAF9] text-[#1A2822] flex flex-col">
      {/* Top Navigation */}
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

          <nav aria-label="Primary landing navigation" className="hidden md:flex items-center gap-6 text-xs font-medium text-[#2D4A3E]">
            <a href="#how-it-works" className="hover:text-[#123D32] transition-colors">How It Works</a>
            <a href="#modules" className="hover:text-[#123D32] transition-colors">Modules</a>
            <a href="#agents" className="hover:text-[#123D32] transition-colors">6-Agent Pipeline</a>
            <button type="button" onClick={() => onNavigate('/features')} className="hover:text-[#123D32] transition-colors cursor-pointer">
              Features
            </button>
            <button type="button" onClick={() => onNavigate('/about')} className="hover:text-[#123D32] transition-colors cursor-pointer">
              About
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

      <main className="flex-1">
        {/* Hero Section */}
        <section className="bg-white border-b border-[#D1DFD6]">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20 grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
            <div className="lg:col-span-7 space-y-6">
              <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
                Local Multi-Agent AI · FAISS Vector RAG · Verifiable Synthesis
              </div>

              <h1 className="font-serif text-3xl sm:text-5xl font-bold text-[#123D32] leading-[1.12] tracking-tight max-w-2xl">
                Turn scattered scholarly papers into verifiable research gaps.
              </h1>

              <p className="text-base text-[#395147] leading-relaxed max-w-xl">
                ResearchScholar AI coordinates six specialized local Ollama agents backed by a project-scoped FAISS vector database and PyMuPDF parsing. Every claim is anchored to verbatim excerpts and page numbers, audited twice before export, and preserved across persistent project workspaces.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button
                  type="button"
                  onClick={() => onNavigate(currentUser ? '/projects/new' : '/register')}
                  className="bg-[#123D32] hover:bg-[#176B50] text-white text-sm font-semibold px-6 py-3 rounded-lg transition-colors flex items-center gap-2 cursor-pointer shadow-xs"
                >
                  <span>{currentUser ? 'Create Research Project' : 'Get Started Free'}</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate(currentUser ? '/dashboard' : '/login')}
                  className="bg-white hover:bg-[#F2F7F4] text-[#123D32] border border-[#C3D7CB] text-sm font-semibold px-5 py-3 rounded-lg transition-colors cursor-pointer"
                >
                  {currentUser ? 'Go to Dashboard' : 'Sign In to Workspace'}
                </button>
              </div>

              <div className="pt-2 space-y-1.5 text-xs text-[#4A5D54] font-mono tabular-nums">
                <div>OpenAlex · arXiv · Semantic Scholar · Crossref · IEEE Metadata</div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span>Local FAISS Vector RAG</span>
                  {llmStatus && (
                    <span className="text-[#176B50]">
                      Local Engine: {isEngineReady
                        ? `Ollama Ready (${llmStatus.model || 'qwen2.5:7b-instruct'})`
                        : `Ollama ${llmStatus.model || 'qwen2.5:7b-instruct'} (${llmStatus.ollama_reachable ? 'Model Pull Needed' : 'Daemon Offline'})`}
                    </span>
                  )}
                </div>
              </div>
            </div>

            {/* Structured Pipeline Architectural Schematic */}
            <div className="lg:col-span-5">
              <div className="bg-[#F8FAF9] border border-[#D1DFD6] rounded-xl p-6 space-y-4">
                <div className="flex items-center justify-between border-b border-[#D7E8DC] pb-3 text-xs">
                  <span className="font-serif font-bold text-[#123D32] text-sm">
                    6-Agent Local Synthesis Pipeline
                  </span>
                  <span className="font-mono text-[#176B50] text-[11px]">Ollama + FAISS</span>
                </div>

                <ol className="space-y-2.5 text-xs">
                  <li className="bg-white border border-[#D7E8DC] rounded-lg p-3 flex items-start gap-3">
                    <span className="font-mono font-bold text-[#123D32] pt-0.5 tabular-nums">01</span>
                    <div>
                      <div className="font-semibold text-[#123D32]">Query Planning &amp; Paper Discovery</div>
                      <div className="text-[#4A5D54] mt-0.5">Deduplicates live indexes &amp; saves Output 1 v1.0.0</div>
                    </div>
                  </li>
                  <li className="bg-white border border-[#D7E8DC] rounded-lg p-3 flex items-start gap-3">
                    <span className="font-mono font-bold text-[#123D32] pt-0.5 tabular-nums">02</span>
                    <div>
                      <div className="font-semibold text-[#123D32]">PyMuPDF + Local FAISS Indexing</div>
                      <div className="text-[#4A5D54] mt-0.5">Page-anchored chunks + Output 2 v2.0.0</div>
                    </div>
                  </li>
                  <li className="bg-white border border-[#D7E8DC] rounded-lg p-3 flex items-start gap-3">
                    <span className="font-mono font-bold text-[#123D32] pt-0.5 tabular-nums">03</span>
                    <div>
                      <div className="font-semibold text-[#123D32]">RAG-Grounded Gap Synthesis</div>
                      <div className="text-[#4A5D54] mt-0.5">Top-k semantic retrieval + Output 3 v3.0.0</div>
                    </div>
                  </li>
                  <li className="bg-white border border-[#D7E8DC] rounded-lg p-3 flex items-start gap-3">
                    <span className="font-mono font-bold text-[#123D32] pt-0.5 tabular-nums">04</span>
                    <div>
                      <div className="font-semibold text-[#123D32]">Evidence Audit + Human Sign-Off</div>
                      <div className="text-[#4A5D54] mt-0.5">Substrings &amp; RAG checked; scholar controls approval</div>
                    </div>
                  </li>
                  <li className="bg-[#123D32] text-white rounded-lg p-3 flex items-start gap-3">
                    <span className="font-mono font-bold text-emerald-300 pt-0.5 tabular-nums">05–06</span>
                    <div>
                      <div className="font-semibold">13-Section Report + Validation Agent</div>
                      <div className="text-emerald-100/85 mt-0.5">Audited &amp; exportable to PDF, DOCX, Markdown &amp; JSON</div>
                    </div>
                  </li>
                </ol>
              </div>
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section id="how-it-works" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 space-y-8">
          <div className="max-w-2xl space-y-2">
            <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
              How It Works
            </div>
            <h2 className="font-serif text-2xl sm:text-3xl font-bold text-[#123D32]">
              From research inquiry to defensible literature gaps
            </h2>
            <p className="text-sm text-[#4A5D54] leading-relaxed">
              Every project stores your discovery selections, uploaded PDFs, local FAISS vector chunks, structured extractions, audit logs, and generated reports in one workspace.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
              <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
                <Search className="w-4 h-4" />
              </div>
              <h3 className="font-serif text-lg font-bold text-[#123D32]">1. Scope &amp; Discover</h3>
              <p className="text-xs text-[#4A5D54] leading-relaxed">
                Create a project with your topic, research questions, and date window. Retrieve authentic records from OpenAlex, arXiv, Semantic Scholar, Crossref, and permitted IEEE metadata.
              </p>
            </div>

            <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
              <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
                <Cpu className="w-4 h-4" />
              </div>
              <h3 className="font-serif text-lg font-bold text-[#123D32]">2. Embed &amp; Ground Locally</h3>
              <p className="text-xs text-[#4A5D54] leading-relaxed">
                Upload PDFs or ingest open-access full text. Sections are chunked into local FAISS embeddings while Ollama extracts methods, datasets, and metrics anchored to verbatim quotes.
              </p>
            </div>

            <div className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-3">
              <div className="w-9 h-9 rounded-lg bg-[#E8F1EA] text-[#123D32] flex items-center justify-center">
                <ClipboardCheck className="w-4 h-4" />
              </div>
              <h3 className="font-serif text-lg font-bold text-[#123D32]">3. Verify &amp; Publish</h3>
              <p className="text-xs text-[#4A5D54] leading-relaxed">
                Run RAG-grounded gap synthesis, trigger Agent 4 Evidence Verification and Agent 6 Report Validation, record your human review, and export PDF, DOCX, Markdown, or JSON.
              </p>
            </div>
          </div>
        </section>

        {/* Core Modules Section */}
        <section id="modules" className="bg-white border-y border-[#D1DFD6] py-14">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-8">
            <div className="max-w-2xl space-y-2">
              <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
                Modular Architecture
              </div>
              <h2 className="font-serif text-2xl sm:text-3xl font-bold text-[#123D32]">
                Three Core Research Modules
              </h2>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {CORE_MODULES.map((mod) => (
                <div
                  key={mod.number}
                  className="bg-[#F8FAF9] border border-[#D1DFD6] rounded-xl p-6 flex flex-col justify-between space-y-5"
                >
                  <div className="space-y-3">
                    <div className="font-mono text-xs font-bold text-[#176B50] tabular-nums">
                      MODULE {mod.number}
                    </div>
                    <h3 className="font-serif text-xl font-bold text-[#123D32]">{mod.title}</h3>
                    <p className="text-xs text-[#395147] leading-relaxed">{mod.description}</p>
                  </div>
                  <ul className="pt-3 border-t border-[#D7E8DC] space-y-1.5 text-xs text-[#123D32] font-medium">
                    {mod.outputs.map((item) => (
                      <li key={item} className="flex items-center gap-2">
                        <CheckCircle2 className="w-3.5 h-3.5 text-[#176B50] shrink-0" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* 6 AI Agents Showcase */}
        <section id="agents" className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-14 space-y-8">
          <div className="max-w-2xl space-y-2">
            <div className="text-xs font-mono uppercase tracking-widest text-[#176B50] font-semibold">
              Local Multi-Agent Reasoning
            </div>
            <h2 className="font-serif text-2xl sm:text-3xl font-bold text-[#123D32]">
              Six Local Ollama &amp; RAG Specialist Agents
            </h2>
            <p className="text-sm text-[#4A5D54] leading-relaxed">
              Each stage invokes a dedicated Pydantic-validated specialist executing locally with deterministic post-verification, preserving full auditability inside your project history.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {SIX_AGENTS.map((ag) => (
              <article
                key={ag.step}
                className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-2.5 flex flex-col justify-between"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px] font-mono text-[#176B50]">
                    <span className="font-bold">{ag.step}</span>
                    <span>{ag.module}</span>
                  </div>
                  <h3 className="font-serif text-base font-bold text-[#123D32]">{ag.name}</h3>
                  <p className="text-xs text-[#4A5D54] leading-relaxed">{ag.summary}</p>
                </div>
              </article>
            ))}
          </div>
        </section>

        {/* Evidence Validation & Academic Reports Split Section */}
        <section id="validation" className="bg-white border-t border-[#D1DFD6] py-14">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid grid-cols-1 lg:grid-cols-12 gap-8">
            {/* Validation Policy */}
            <div className="lg:col-span-6 bg-[#F8FAF9] border border-[#D1DFD6] rounded-xl p-6 space-y-4">
              <div className="flex items-center gap-2 text-xs font-mono font-semibold text-[#176B50] uppercase tracking-wider">
                <ShieldCheck className="w-4 h-4" />
                <span>Epistemic Safety &amp; IEEE Compliance</span>
              </div>
              <h2 className="font-serif text-2xl font-bold text-[#123D32]">
                Grounded in local RAG. Never scraped or auto-approved.
              </h2>
              <ul className="space-y-3 text-xs text-[#395147] leading-relaxed">
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-[#176B50] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#123D32]">No Fabricated Citations:</strong> Paper IDs, DOIs, quotes, and page numbers are validated against local PDF pages and FAISS chunks.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-[#176B50] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#123D32]">Respects IEEE Paywall Boundaries:</strong> Paywalled IEEE full text is never scraped; only permitted metadata and institutional login links are surfaced.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <Lock className="w-4 h-4 text-[#176B50] shrink-0 mt-0.5" />
                  <span>
                    <strong className="text-[#123D32]">Dual Verification Gate:</strong> Agents 4 &amp; 6 flag unsupported claims or section omissions while leaving final sign-off strictly to the researcher.
                  </span>
                </li>
              </ul>
            </div>

            {/* Report Structure */}
            <div id="reports" className="lg:col-span-6 bg-[#123D32] text-white rounded-xl p-6 space-y-4">
              <div className="flex items-center gap-2 text-xs font-mono font-semibold text-emerald-300 uppercase tracking-wider">
                <FileText className="w-4 h-4" />
                <span>13-Section Academic Export</span>
              </div>
              <h2 className="font-serif text-2xl font-bold">
                Publication-ready scholarly deliverables
              </h2>
              <p className="text-xs text-emerald-100/90 leading-relaxed">
                Export your synthesis with transparent human review disclosures in Word (.docx), formatted PDF (.pdf), clean Markdown (.md), or schema-validated Output 3 JSON.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1.5 text-xs text-emerald-100 pt-1">
                {REPORT_SECTIONS_PREVIEW.map((sec) => (
                  <div key={sec} className="truncate font-mono text-[11px]">
                    {sec}
                  </div>
                ))}
              </div>
              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => onNavigate(currentUser ? '/reports' : '/register')}
                  className="bg-white hover:bg-emerald-50 text-[#123D32] text-xs font-bold px-4 py-2.5 rounded-lg transition-colors inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <span>{currentUser ? 'View Generated Reports' : 'Start Your First Literature Review'}</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Clean Editorial Footer */}
      <footer className="bg-[#0B2821] text-emerald-100/80 border-t border-[#133E33] py-10 text-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
          <div className="space-y-1.5">
            <div className="font-brand font-bold text-sm text-white tracking-wider">
              RESEARCH SCHOLAR AI
            </div>
            <p className="text-[11px] text-emerald-200/75 max-w-md">
              Autonomous 6-Agent Local Academic Research &amp; RAG Platform · FastAPI + Ollama + FAISS + React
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
