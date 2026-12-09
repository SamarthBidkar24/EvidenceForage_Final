import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { BrowserRouter, Link, NavLink, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, BookOpen, Check, CheckCircle2, ChevronDown, ChevronRight,
  CircleAlert, CircleHelp, Clock3, FileCheck2, FileText, FlaskConical, FolderOpen, House, Info,
  LoaderCircle, Menu, MessageSquareText, Microscope, Plus, RefreshCw, Search, ShieldCheck,
  Sparkles, ThumbsDown, ThumbsUp, TriangleAlert, X,
} from 'lucide-react';
import { api } from './api';
import type { AuditEvent, ComparisonGroup, EvidenceItem, ResearchSession, ResearchSource, Report, ReportStatement, Status, Task } from './types';

type AsyncAction = { busy: string | null; error: string | null; run: (label: string, task: () => Promise<unknown>) => Promise<void>; clear: () => void; retry: () => void };
function useAction(): AsyncAction {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryTask, setRetryTask] = useState<(() => Promise<unknown>) | null>(null);
  const running = useRef(false);
  const run = async (label: string, task: () => Promise<unknown>) => {
    if (running.current) return;
    running.current = true;
    setBusy(label); setError(null); setRetryTask(() => task);
    try { await task(); } catch (cause) { setError(cause instanceof Error ? cause.message : 'The request failed.'); }
    finally { running.current = false; setBusy(null); }
  };
  return { busy, error, run, clear: () => setError(null), retry: () => { if (retryTask) void run('retry', retryTask); } };
}

function Button({ children, variant = 'secondary', icon, loading = false, disabled = false, onClick, type = 'button', className = '', ariaLabel }: {
  children: ReactNode; variant?: 'primary' | 'secondary' | 'danger' | 'quiet'; icon?: ReactNode; loading?: boolean; disabled?: boolean;
  onClick?: () => void; type?: 'button' | 'submit'; className?: string; ariaLabel?: string;
}) {
  return <button type={type} aria-label={ariaLabel} onClick={onClick} disabled={disabled || loading} className={`btn btn-${variant} ${className}`}>
    {loading ? <LoaderCircle size={15} className="animate-spin" /> : icon}{children}
  </button>;
}

function ErrorNotice({ action, retry }: { action: AsyncAction; retry?: boolean }) {
  if (!action.error) return null;
  return <div role="alert" className="flex items-start justify-between gap-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
    <div className="flex gap-2"><CircleAlert size={17} className="mt-0.5 shrink-0" /><span>{action.error}</span></div>
    <div className="flex shrink-0 gap-2">{retry && <button className="font-semibold underline" onClick={action.retry}>Retry</button>}<button onClick={action.clear} aria-label="Dismiss error"><X size={16} /></button></div>
  </div>;
}

function Card({ children, className = '' }: { children: ReactNode; className?: string }) { return <section className={`card ${className}`}>{children}</section>; }
function PageHeading({ eyebrow, title, description, action }: { eyebrow?: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div>{eyebrow && <p className="mb-2 text-xs font-bold uppercase tracking-[.14em] text-indigo-600">{eyebrow}</p>}<h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>{description && <p className="mt-1.5 max-w-3xl text-sm leading-6 text-slate-500">{description}</p>}</div>{action}</div>;
}
function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    draft: 'bg-slate-100 text-slate-600', plan_review: 'bg-amber-50 text-amber-700', approved: 'bg-blue-50 text-blue-700',
    source_review: 'bg-amber-50 text-amber-700', ready_for_evidence: 'bg-blue-50 text-blue-700', waiting_for_evidence_review: 'bg-amber-50 text-amber-700',
    ready_for_report_instructions: 'bg-indigo-50 text-indigo-700', waiting_for_draft_review: 'bg-amber-50 text-amber-700', report_approved: 'bg-emerald-50 text-emerald-700',
  };
  return <span className={`badge ${map[status] ?? 'bg-slate-100 text-slate-600'}`}>{status.replaceAll('_', ' ')}</span>;
}
function Empty({ icon: Icon = FolderOpen, title, detail, action }: { icon?: typeof FolderOpen; title: string; detail: string; action?: ReactNode }) {
  return <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50/60 px-6 py-14 text-center"><span className="mb-3 rounded-xl bg-white p-3 text-slate-400 shadow-sm"><Icon size={22} /></span><h3 className="font-semibold text-slate-800">{title}</h3><p className="mt-1 max-w-md text-sm leading-6 text-slate-500">{detail}</p>{action && <div className="mt-4">{action}</div>}</div>;
}
function LoadingBlock({ label = 'Loading research data…' }: { label?: string }) { return <div className="flex items-center justify-center gap-2 py-20 text-sm text-slate-500"><LoaderCircle size={17} className="animate-spin text-indigo-600" />{label}</div>; }
function FieldLabel({ children, optional = false, htmlFor }: { children: ReactNode; optional?: boolean; htmlFor?: string }) { return <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-semibold text-slate-700">{children}{optional && <span className="ml-1.5 font-normal text-slate-400">Optional</span>}</label>; }

const navItems = [
  { to: '/', title: 'Dashboard', icon: House },
  { to: '/research/new', title: 'New Research', icon: Plus },
  { to: '/history', title: 'Research History', icon: FolderOpen },
];

function AppShell() {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const activeWorkspace = location.pathname.startsWith('/research/') && location.pathname !== '/research/new';
  return <div className="app-shell flex min-h-screen bg-[#f7f8fb]">
    <aside className={`${mobileOpen ? 'fixed inset-y-0 left-0 z-40 flex' : 'hidden'} sidebar shrink-0 flex-col border-r border-slate-200 bg-white px-3 py-5 md:flex`}>
      <Link to="/" className="mb-9 flex items-center gap-3 px-2"><span className="brand-mark flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm"><FlaskConical size={21} /></span><span className="min-w-0"><span className="block text-[15px] font-extrabold tracking-tight text-slate-900">EvidenceForge</span><span className="brand-subtitle block text-[10px] font-medium text-slate-500">Human-Governed Research Analyst</span></span></Link>
      <p className="sidebar-label mb-2 px-3 text-[10px] font-bold uppercase tracking-[.15em] text-slate-400">Workspace</p>
      <nav className="sidebar-nav flex flex-col gap-1">{navItems.map(({ to, title, icon: Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={() => setMobileOpen(false)} className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] font-semibold transition ${isActive ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'}`}><Icon size={17} /><span className="sidebar-label">{title}</span></NavLink>)}</nav>
      {activeWorkspace && <div className="sidebar-label mt-8 rounded-xl border border-indigo-100 bg-indigo-50/70 p-3"><div className="mb-2 flex items-center gap-2 text-xs font-bold text-indigo-800"><ShieldCheck size={15} />Human review stays in control</div><p className="text-[11px] leading-5 text-indigo-700/80">Plans, sources, evidence and reports each wait for a researcher decision.</p></div>}
      <div className="sidebar-footer mt-auto border-t border-slate-100 px-2 pt-4 text-[11px] leading-5 text-slate-400">Research history is saved to your PostgreSQL workspace.</div>
    </aside>
    {mobileOpen && <button aria-label="Close menu" onClick={() => setMobileOpen(false)} className="fixed inset-0 z-30 bg-slate-900/20 md:hidden" />}
    <main className="workspace min-w-0 flex-1">
      <header className="flex h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 md:hidden"><button onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={20} /></button><span className="text-sm font-bold">EvidenceForge</span><span className="w-5" /></header>
      <div className="mx-auto w-full max-w-[1440px] px-4 py-7 sm:px-6 lg:px-9 lg:py-9"><RoutesContent /></div>
    </main>
  </div>;
}

function RoutesContent() {
  return <Routes>
    <Route path="/" element={<Dashboard />} />
    <Route path="/research/new" element={<NewResearch />} />
    <Route path="/history" element={<ResearchHistory />} />
    <Route path="/research/:id" element={<ResearchWorkspace />}>
      <Route index element={<StageRedirect />} />
      <Route path="question" element={<QuestionPage />} />
      <Route path="plan" element={<PlanPage />} />
      <Route path="sources" element={<SourcesPage />} />
      <Route path="evidence" element={<EvidencePage />} />
      <Route path="instructions" element={<InstructionsPage />} />
      <Route path="draft" element={<DraftPage />} />
      <Route path="final" element={<FinalReportPage />} />
    </Route>
    <Route path="*" element={<NotFound />} />
  </Routes>;
}

const WorkspaceContext = createContext<{ session: ResearchSession; refresh: () => Promise<void> } | null>(null);
function useWorkspace() { const value = useContext(WorkspaceContext); if (!value) throw new Error('Research workspace is unavailable'); return value; }

const steps = [
  { key: 'question', title: 'Research Question', icon: CircleHelp }, { key: 'plan', title: 'Research Plan', icon: FileText },
  { key: 'sources', title: 'Source Review', icon: BookOpen }, { key: 'evidence', title: 'Evidence Review', icon: Microscope },
  { key: 'instructions', title: 'Report Instructions', icon: MessageSquareText }, { key: 'draft', title: 'Draft Review', icon: FileCheck2 },
  { key: 'final', title: 'Final Report', icon: ShieldCheck },
];
function statusStep(status: Status): number {
  if (status === 'draft') return 0;
  if (status === 'plan_review') return 1;
  if (status === 'approved' || status === 'source_review') return 2;
  if (status === 'ready_for_evidence' || status === 'waiting_for_evidence_review') return 3;
  if (status === 'ready_for_report_instructions') return 4;
  if (status === 'waiting_for_draft_review') return 5;
  return 6;
}
function hasStep(session: ResearchSession, key: string): boolean {
  const status = session.status;
  if (key === 'question') return true;
  if (key === 'plan') return status !== 'draft' || Boolean(session.original_plan);
  if (key === 'sources') return ['approved','source_review','ready_for_evidence','waiting_for_evidence_review','ready_for_report_instructions','waiting_for_draft_review','report_approved'].includes(status) || Boolean(session.workflow_data.source_review);
  if (key === 'evidence') return ['ready_for_evidence','waiting_for_evidence_review','ready_for_report_instructions','waiting_for_draft_review','report_approved'].includes(status);
  if (key === 'instructions') return ['ready_for_report_instructions','waiting_for_draft_review','report_approved'].includes(status);
  if (key === 'draft') return ['waiting_for_draft_review','report_approved'].includes(status) || Boolean(session.workflow_data.reporting?.latest_draft);
  return status === 'report_approved';
}
function stepPath(id: string, key: string) { return `/research/${id}/${key}`; }

function ResearchWorkspace() {
  const { id = '' } = useParams();
  const [session, setSession] = useState<ResearchSession | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => { setLoading(true); setError(null); try { setSession(await api.getResearch(id)); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load this session.'); } finally { setLoading(false); } }, [id]);
  useEffect(() => { void load(); }, [load]);
  if (loading) return <LoadingBlock label="Opening saved research…" />;
  if (error || !session) return <div className="max-w-xl"><ErrorNotice action={{ busy: null, error, run: async () => load(), clear: () => setError(null), retry: () => void load() }} retry /><Link className="mt-4 inline-flex items-center gap-2 text-sm font-semibold text-indigo-700" to="/history"><ArrowLeft size={15} />Research history</Link></div>;
  const current = statusStep(session.status);
  return <WorkspaceContext.Provider value={{ session, refresh: load }}>
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3"><div><Link to="/history" className="mb-2 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-indigo-700"><ArrowLeft size={13} />All research</Link><h1 className="text-xl font-bold text-slate-900">{session.title}</h1><p className="mt-1 line-clamp-1 max-w-3xl text-sm text-slate-500">{session.research_question}</p></div><StatusBadge status={session.status} /></div>
    <div className="step-scroll mb-7 overflow-x-auto rounded-xl border border-slate-200 bg-white p-2">
      <div className="flex min-w-[850px] items-center">
        {steps.map((step, index) => {
          const done = index < current; const active = index === current; const available = hasStep(session, step.key); const Icon = step.icon;
          const inside = <><span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${done ? 'bg-emerald-100 text-emerald-700' : active ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-400'}`}>{done ? <Check size={15} /> : <Icon size={15} />}</span><span className="whitespace-nowrap text-[11px] font-semibold">{step.title}</span></>;
          return <div key={step.key} className="flex flex-1 items-center">{available ? <Link to={stepPath(id, step.key)} className={`flex items-center gap-2 rounded-lg px-2 py-1.5 ${active ? 'text-indigo-700' : done ? 'text-emerald-800 hover:bg-emerald-50' : 'text-slate-500 hover:bg-slate-50'}`}>{inside}</Link> : <div title="This stage is not available yet" className="flex cursor-not-allowed items-center gap-2 px-2 py-1.5 text-slate-400">{inside}</div>}{index < steps.length - 1 && <span className="mx-1 h-px min-w-3 flex-1 bg-slate-200" />}</div>;
        })}
      </div>
    </div>
    <Outlet />
    <AuditTimeline events={session.audit_events ?? []} compact />
  </WorkspaceContext.Provider>;
}

function StageRedirect() { const { session } = useWorkspace(); const path = steps[statusStep(session.status)].key; return <Navigate replace to={stepPath(session.id, path)} />; }

function Dashboard() {
  const [sessions, setSessions] = useState<ResearchSession[]>([]); const [loading, setLoading] = useState(true); const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => { setLoading(true); setError(null); try { setSessions(await api.listResearch()); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not load research history.'); } finally { setLoading(false); } }, []);
  useEffect(() => { void load(); }, [load]);
  const inProgress = sessions.filter(x => x.status !== 'report_approved').length;
  const approved = sessions.filter(x => x.status === 'report_approved').length;
  const pending = sessions.filter(x => ['plan_review','source_review','waiting_for_evidence_review','waiting_for_draft_review'].includes(x.status)).length;
  return <>
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4"><div><p className="mb-2 text-xs font-bold uppercase tracking-[.14em] text-indigo-600">Research workspace</p><h1 className="text-3xl font-bold tracking-tight text-slate-900">Good research starts with evidence.</h1><p className="mt-2 text-sm text-slate-500">Plan, review sources, validate findings and approve a cited report.</p></div><Link to="/research/new" className="btn btn-primary"><Plus size={16} />New Research</Link></div>
    {error && <div className="mb-5"><ErrorNotice action={{ busy: null, error, run: async () => load(), clear: () => setError(null), retry: () => void load() }} retry /></div>}
    <div className="mb-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Stat icon={FolderOpen} label="Total research sessions" value={loading ? '—' : sessions.length} detail="Saved in your workspace" />
      <Stat icon={Activity} label="Research in progress" value={loading ? '—' : inProgress} detail="Across all workflow stages" />
      <Stat icon={CheckCircle2} label="Approved reports" value={loading ? '—' : approved} detail="Ready to view and download" tone="green" />
      <Stat icon={Clock3} label="Pending human reviews" value={loading ? '—' : pending} detail="Plans, sources, evidence or drafts" tone="amber" />
    </div>
    <Card><div className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h2 className="font-bold text-slate-900">Recent research</h2><p className="mt-0.5 text-xs text-slate-500">Your most recently updated sessions</p></div><Link to="/history" className="text-xs font-bold text-indigo-700 hover:text-indigo-900">View history <ArrowRight size={13} className="ml-1 inline" /></Link></div>
      {loading ? <LoadingBlock /> : sessions.length === 0 ? <div className="p-5"><Empty icon={FlaskConical} title="No research sessions yet" detail="Create a research question to begin a human-governed evidence workflow." action={<Link to="/research/new" className="btn btn-primary"><Plus size={15} />Create research</Link>} /></div> : <div className="divide-y divide-slate-100">{sessions.slice(0, 6).map(s => <SessionRow key={s.id} session={s} />)}</div>}
    </Card>
  </>;
}
function Stat({ icon: Icon, label, value, detail, tone = 'blue' }: { icon: typeof FolderOpen; label: string; value: number | string; detail: string; tone?: 'blue' | 'green' | 'amber' }) {
  const styles = tone === 'green' ? 'bg-emerald-50 text-emerald-700' : tone === 'amber' ? 'bg-amber-50 text-amber-700' : 'bg-indigo-50 text-indigo-700';
  return <Card className="p-4"><div className="flex items-start justify-between"><div><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-3 text-3xl font-bold tracking-tight text-slate-900">{value}</p></div><span className={`rounded-lg p-2 ${styles}`}><Icon size={17} /></span></div><p className="mt-2 text-[11px] text-slate-400">{detail}</p></Card>;
}
function SessionRow({ session }: { session: ResearchSession }) {
  return <Link to={`/research/${session.id}`} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 transition hover:bg-slate-50"><div className="min-w-0"><p className="truncate text-sm font-bold text-slate-800">{session.title}</p><p className="mt-1 line-clamp-1 max-w-3xl text-xs text-slate-500">{session.research_question}</p><p className="mt-1.5 text-[11px] text-slate-400">Updated {formatDate(session.updated_at)}</p></div><div className="flex items-center gap-3"><StatusBadge status={session.status} /><ChevronRight size={16} className="text-slate-400" /></div></Link>;
}
function formatDate(date: string) { return new Date(date).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }); }

function NewResearch() {
  const navigate = useNavigate(); const action = useAction(); const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ title: '', research_question: '', objective: '', scope: '', researcher_name: '' });
  const update = (key: keyof typeof form, value: string) => setForm(x => ({ ...x, [key]: value }));
  const submit = async (event: React.FormEvent) => {
    event.preventDefault(); if (creating) return; setCreating(true);
    let id = '';
    try {
      const created = await api.createResearch({ ...form, ...(form.title.trim() ? { title: form.title.trim() } : {}) }); id = created.id;
      try { await api.generatePlan(id); navigate(`/research/${id}/plan`); }
      catch (cause) { navigate(`/research/${id}/plan`, { state: { planError: cause instanceof Error ? cause.message : 'Plan generation failed.' } }); }
    } catch (cause) { action.run('create', async () => { throw cause; }); }
    finally { setCreating(false); }
  };
  return <div className="mx-auto max-w-3xl"><PageHeading eyebrow="New session" title="Define a research question" description="Your question guides the plan. The Planner proposes tasks, and you review them before source research begins." />
    {action.error && <div className="mb-4"><ErrorNotice action={action} /></div>}
    <Card className="p-5 sm:p-7"><form onSubmit={submit} className="space-y-5">
      <div><FieldLabel htmlFor="research-title" optional>Research title</FieldLabel><input id="research-title" className="field" value={form.title} onChange={e => update('title', e.target.value)} placeholder="A concise name for this research session" maxLength={300} /></div>
      <div><FieldLabel htmlFor="research-question">Research question <span className="text-rose-600">*</span></FieldLabel><textarea id="research-question" required minLength={10} maxLength={5000} rows={4} className="field resize-y" value={form.research_question} onChange={e => update('research_question', e.target.value)} placeholder="What do you want to investigate?" /><p className="mt-1 text-xs text-slate-400">At least 10 characters. This stays separate from final report presentation instructions.</p></div>
      <div className="grid gap-4 sm:grid-cols-2"><div><FieldLabel htmlFor="research-objective" optional>Research objective</FieldLabel><textarea id="research-objective" rows={3} maxLength={5000} className="field resize-y" value={form.objective} onChange={e => update('objective', e.target.value)} placeholder="What should the research help you understand?" /></div><div><FieldLabel htmlFor="research-scope" optional>Scope</FieldLabel><textarea id="research-scope" rows={3} maxLength={5000} className="field resize-y" value={form.scope} onChange={e => update('scope', e.target.value)} placeholder="Topics, boundaries or exclusions" /></div></div>
      <div><FieldLabel htmlFor="researcher-name" optional>Researcher name</FieldLabel><input id="researcher-name" className="field max-w-md" maxLength={200} value={form.researcher_name} onChange={e => update('researcher_name', e.target.value)} placeholder="Name shown in session history" /></div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-5"><p className="text-xs text-slate-500">Creating the session will request one plan from the configured LLM.</p><Button type="submit" variant="primary" loading={creating} icon={<Sparkles size={15} />} disabled={form.research_question.trim().length < 10}>{creating ? 'Creating and planning…' : 'Create session & generate plan'}</Button></div>
    </form></Card>
  </div>;
}

function QuestionPage() {
  const { session } = useWorkspace();
  return <><PageHeading eyebrow="Research question" title="Research foundation" description="These original inputs remain separate from report presentation instructions." />
    <Card className="divide-y divide-slate-100"><InfoField label="Research question" value={session.research_question} /><InfoField label="Objective" value={session.objective || 'No objective provided.'} /><InfoField label="Scope" value={session.scope || 'No scope provided.'} /><InfoField label="Researcher" value={session.researcher_name || 'Not specified'} /><InfoField label="Created" value={formatDate(session.created_at)} /></Card>
    <div className="mt-5 flex justify-end"><Link className="btn btn-primary" to={stepPath(session.id, hasStep(session, 'plan') ? 'plan' : 'plan')}>Continue to plan <ArrowRight size={15} /></Link></div></>;
}
function InfoField({ label, value }: { label: string; value: string }) { return <div className="grid gap-1 px-5 py-4 sm:grid-cols-[170px_1fr]"><span className="text-xs font-semibold text-slate-500">{label}</span><span className="whitespace-pre-wrap text-sm leading-6 text-slate-800">{value}</span></div>; }

function PlanPage() {
  const { session, refresh } = useWorkspace(); const action = useAction();
  const routeState = useLocation().state as { planError?: string } | null;
  const plan = session.approved_plan ?? session.workflow_data.plan_draft ?? session.original_plan;
  const [tasks, setTasks] = useState<Task[]>(plan?.tasks ?? []); const [saved, setSaved] = useState(true);
  useEffect(() => { const next = session.approved_plan ?? session.workflow_data.plan_draft ?? session.original_plan; setTasks(next?.tasks ?? []); setSaved(true); }, [session.updated_at]);
  const editable = session.status === 'plan_review';
  const update = (i: number, key: keyof Task, value: string) => { setTasks(old => old.map((task, index) => index === i ? { ...task, [key]: value } : task)); setSaved(false); };
  const save = () => action.run('save', async () => { await api.savePlan(session.id, tasks); await refresh(); setSaved(true); });
  const generate = () => action.run('generate', async () => { await api.generatePlan(session.id); await refresh(); });
  const approve = () => action.run('approve', async () => { await api.approvePlan(session.id); await refresh(); });
  const ready = tasks.length >= 3 && tasks.length <= 5 && tasks.every(t => t.research_objective.trim() && t.search_query.trim() && t.expected_evidence.trim());
  return <><PageHeading eyebrow="Stage 2 · Human plan review" title="Research plan" description="Review the Planner’s proposed tasks. Changes are saved before you explicitly approve the plan." />
    {(routeState?.planError || action.error) && <div className="mb-4"><ErrorNotice action={{ ...action, error: action.error ?? routeState?.planError ?? null }} retry={session.status === 'draft'} /></div>}
    {session.status === 'draft' && <Card className="mb-5 flex flex-wrap items-center justify-between gap-3 p-5"><div><h3 className="font-bold">Plan generation did not complete</h3><p className="mt-1 text-sm text-slate-500">The research session is saved. You can explicitly retry plan generation.</p></div><Button variant="primary" onClick={generate} loading={action.busy === 'generate'} icon={<RefreshCw size={14} />}>Retry plan generation</Button></Card>}
    {plan ? <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><p className="text-xs text-slate-500">{tasks.length} tasks · plan version {editable ? 'awaiting review' : 'approved or saved'}</p>{editable && <span className="badge bg-indigo-50 text-indigo-700"><Sparkles size={12} />AI-generated · researcher editable</span>}</div>
      <div className="space-y-4">{tasks.map((task, i) => <Card key={`${task.task_id}-${i}`} className="p-5"><div className="mb-4 flex items-center justify-between"><div className="flex items-center gap-2"><span className="flex h-7 w-7 items-center justify-center rounded-full bg-indigo-50 text-xs font-bold text-indigo-700">{i + 1}</span><h3 className="font-bold text-slate-900">{task.task_id}</h3></div>{editable && <button className="btn btn-quiet text-rose-600" disabled={tasks.length <= 3} onClick={() => { setTasks(tasks.filter((_, index) => index !== i)); setSaved(false); }}><X size={14} />Remove</button>}</div>
        <div className="grid gap-4 md:grid-cols-3"><PlanField id={`${task.task_id}-objective`} label="Research objective" value={task.research_objective} editable={editable} onChange={v => update(i, 'research_objective', v)} /><PlanField id={`${task.task_id}-query`} label="Search query" value={task.search_query} editable={editable} onChange={v => update(i, 'search_query', v)} /><PlanField id={`${task.task_id}-evidence`} label="Expected evidence" value={task.expected_evidence} editable={editable} onChange={v => update(i, 'expected_evidence', v)} /></div>
      </Card>)}</div>
      {editable && <div className="mt-4 flex flex-wrap items-center justify-between gap-3"><Button variant="secondary" disabled={tasks.length >= 5} icon={<Plus size={15} />} onClick={() => { setTasks([...tasks, { task_id: `task-${tasks.length + 1}`, research_objective: '', search_query: '', expected_evidence: '' }]); setSaved(false); }}>Add task</Button><div className="flex flex-wrap gap-2"><Button onClick={save} loading={action.busy === 'save'} disabled={saved || !ready} icon={<Check size={15} />}>Save changes</Button><Button variant="primary" onClick={approve} loading={action.busy === 'approve'} disabled={!ready || !saved} icon={<ShieldCheck size={15} />}>Approve plan</Button></div></div>}
      {!editable && session.status === 'approved' && <Card className="mt-5 flex flex-wrap items-center justify-between gap-4 border-blue-100 bg-blue-50/50 p-5"><div><h3 className="font-bold text-slate-900">Plan approved</h3><p className="mt-1 text-sm text-slate-600">The next stage retrieves sources from the prepared local corpus.</p></div><Link to={stepPath(session.id, 'sources')} className="btn btn-primary">Continue to source review <ArrowRight size={15} /></Link></Card>}
      {editable && !saved && <p className="mt-3 text-xs text-slate-500">Save valid changes before plan approval. Plans require 3–5 complete tasks.</p>}
    </> : session.status !== 'draft' && <Empty title="No plan was saved" detail="The research session exists, but it has no generated plan." action={<Button variant="primary" onClick={generate} loading={action.busy === 'generate'}>Generate plan</Button>} />}
  </>;
}
function PlanField({ id, label, value, editable, onChange }: { id: string; label: string; value: string; editable: boolean; onChange: (value: string) => void }) { return <div><FieldLabel htmlFor={id}>{label}</FieldLabel>{editable ? <textarea id={id} rows={3} className="field resize-y text-sm" value={value} onChange={e => onChange(e.target.value)} /> : <p className="min-h-[70px] whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm leading-6 text-slate-700">{value}</p>}</div>; }

function SourcesPage() {
  const { session, refresh } = useWorkspace(); const action = useAction();
  const [rejecting, setRejecting] = useState<string | null>(null); const [reason, setReason] = useState('');
  const state = session.workflow_data.source_review; const sources = state?.sources ?? [];
  const editable = session.status === 'source_review';
  const pending = sources.filter(s => s.decision === 'pending').length; const accepted = sources.filter(s => s.decision === 'accepted').length;
  const setDecision = (source: ResearchSource, decision: string, rejectReason?: string) => action.run('decision', async () => { await api.decideSource(session.id, source.document_id, decision, rejectReason); setRejecting(null); setReason(''); await refresh(); });
  const retrieve = () => action.run('retrieve', async () => { await api.startRetrieval(session.id); await refresh(); });
  const approve = () => action.run('approve', async () => { await api.approveSources(session.id); await refresh(); });
  const startEvidence = () => action.run('evidence', async () => { await api.runEvidence(session.id); await refresh(); });
  return <><PageHeading eyebrow="Stage 3 · Source review" title="Review retrieved sources" description="Relevance measures query similarity. Provenance metadata describes traceability; neither is a substitute for your source decision." />
    <ErrorNotice action={action} retry />
    {session.status === 'approved' && !state && <Card className="flex flex-wrap items-center justify-between gap-4 p-5"><div><h3 className="font-bold text-slate-900">Plan approval is complete</h3><p className="mt-1 text-sm text-slate-500">Start retrieval from the local, prepared academic abstract collection.</p></div><Button variant="primary" loading={action.busy === 'retrieve'} onClick={retrieve} icon={<Search size={15} />}>Retrieve sources</Button></Card>}
    {state && <><div className="mb-4 flex flex-wrap gap-2"><Metric label="Retrieved sources" value={sources.length} /><Metric label="Pending decisions" value={pending} tone={pending ? 'amber' : 'green'} /><Metric label="Accepted" value={accepted} tone="green" /></div>
      {sources.length === 0 ? <Empty title="No sources returned" detail="No chunks matched the approved plan. You may request additional results for a research task." /> : <div className="space-y-4">{sources.map(source => <Card key={source.document_id} className="overflow-hidden"><div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-4"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-bold leading-5 text-slate-900">{source.title}</h3><DecisionBadge decision={source.decision} /></div><p className="mt-1 text-xs text-slate-500">{source.authors?.join(', ') || 'Authors unavailable'} · {source.publication_date || 'Date unavailable'} · {source.publisher}</p><a href={source.source_url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-indigo-700 hover:underline">Original source <ArrowRight size={11} /></a></div><span className="badge bg-slate-100 text-slate-700">{source.credibility?.label ?? 'provenance unknown'}</span></div>
        <div className="grid gap-4 p-5 lg:grid-cols-[1fr_280px]"><div><div className="mb-2 flex flex-wrap items-center gap-2"><p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">Original abstract</p>{source.content_availability === 'full_text' && <span className="badge bg-emerald-50 text-emerald-700">Full text indexed</span>}{source.pdf_url && <a href={source.pdf_url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-indigo-700 hover:underline">Open PDF</a>}</div><p className="max-h-44 overflow-auto whitespace-pre-wrap text-sm leading-6 text-slate-700">{source.original_content}</p>{source.task_associations.some(a => a.chunks.some(c => c.content_availability === 'full_text')) && <div className="mt-4 space-y-3"><p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">Retrieved full-text passages</p>{source.task_associations.flatMap(a => a.chunks.filter(c => c.content_availability === 'full_text').map(c => ({ task: a.task_id, chunk: c }))).map(({task, chunk}) => <div key={`${task}-${chunk.chunk_id}`} className="rounded-lg border border-slate-200 bg-slate-50 p-3"><p className="mb-2 text-xs font-semibold text-slate-600">{task} ? {chunk.section_name || 'Section unavailable'}{chunk.page_start ? ` ? p. ${chunk.page_start}${chunk.page_end && chunk.page_end !== chunk.page_start ? `?${chunk.page_end}` : ''}` : ''}</p><p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{chunk.content}</p></div>)}</div>}<div className="mt-3 flex flex-wrap gap-1.5">{source.task_associations.map(a => <span key={a.task_id} title="Cosine / BM25 / RRF ranking scores; these are not confidence probabilities" className="badge bg-indigo-50 text-indigo-700">{a.task_id} · {a.chunks.map(c => `cos ${c.similarity_score == null ? '?' : c.similarity_score.toFixed(2)} / BM25 ${c.bm25_score == null ? '?' : c.bm25_score.toFixed(2)} / RRF ${c.rrf_score?.toFixed(4) ?? '?'}`).join('; ')}</span>)}</div></div><div className="rounded-lg bg-slate-50 p-3"><p className="mb-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">Source review</p><p className="text-xs leading-5 text-slate-600">{source.credibility?.interpretation ?? 'Metadata completeness and source type provide provenance context.'}</p>{source.rejection_reason && <p className="mt-2 text-xs text-rose-700">Reason: {source.rejection_reason}</p>}
          {editable && <div className="mt-3 flex flex-wrap gap-1.5">{source.decision !== 'accepted' && <Button className="!px-2 !py-1.5 !text-[11px]" variant="secondary" disabled={Boolean(action.busy)} loading={action.busy === 'decision'} onClick={() => setDecision(source, 'accepted')} icon={<ThumbsUp size={12} />}>Accept</Button>}{source.decision !== 'low_confidence' && <Button className="!px-2 !py-1.5 !text-[11px]" variant="secondary" disabled={Boolean(action.busy)} onClick={() => setDecision(source, 'low_confidence')} icon={<TriangleAlert size={12} />}>Low confidence</Button>}{source.decision !== 'rejected' && <Button className="!px-2 !py-1.5 !text-[11px]" variant="danger" disabled={Boolean(action.busy)} onClick={() => { setRejecting(rejecting === source.document_id ? null : source.document_id); setReason(''); }} icon={<ThumbsDown size={12} />}>Reject</Button>}</div>}
          {rejecting === source.document_id && <div className="mt-3 space-y-2"><textarea aria-label="Reason for rejecting this source" className="field text-xs" rows={2} disabled={Boolean(action.busy)} value={reason} onChange={e => setReason(e.target.value)} placeholder="Reason for rejecting this source" /><Button variant="danger" disabled={Boolean(action.busy)||!reason.trim()} loading={action.busy === 'decision'} onClick={() => setDecision(source, 'rejected', reason)}>Save rejection</Button></div>}
        </div></div>
      </Card>)}</div>}
      {editable && <div className="mt-5 flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4"><div><p className="text-sm font-bold text-slate-800">Additional retrieval by task</p><p className="mt-1 text-xs text-slate-500">Previously retrieved chunks are excluded. New results need their own review decision.</p><div className="mt-2 flex flex-wrap gap-2">{(session.approved_plan?.tasks ?? []).map(task => <Button key={task.task_id} variant="secondary" disabled={Boolean(action.busy)} loading={action.busy === `additional-${task.task_id}`} onClick={() => action.run(`additional-${task.task_id}`, async () => { await api.additionalSources(session.id, task.task_id); await refresh(); })}><Plus size={12} />{task.task_id}</Button>)}</div></div><div className="min-w-56"><Button variant="primary" disabled={Boolean(action.busy)||pending > 0 || accepted === 0} loading={action.busy === 'approve'} onClick={approve} icon={<ShieldCheck size={15} />}>Approve source collection</Button><p className="mt-2 text-xs text-slate-500">{pending > 0 ? `${pending} sources still need a decision.` : accepted === 0 ? 'Accept at least one source.' : 'Every source has a decision.'}</p></div></div>}
      {session.status === 'ready_for_evidence' && <Card className="mt-5 flex flex-wrap items-center justify-between gap-3 bg-indigo-50/40 p-5"><div><h3 className="font-bold text-slate-900">Sources approved</h3><p className="mt-1 text-sm text-slate-500">Evidence extraction is a separate explicit step.</p></div><Button variant="primary" loading={action.busy === 'evidence'} onClick={startEvidence} icon={<Microscope size={15} />}>Start evidence extraction</Button></Card>}
      {['waiting_for_evidence_review','ready_for_report_instructions','waiting_for_draft_review','report_approved'].includes(session.status) && <div className="mt-5 flex justify-end"><Link className="btn btn-primary" to={stepPath(session.id, 'evidence')}>Continue to evidence review <ArrowRight size={15} /></Link></div>}
    </>}
    {!state && session.status !== 'approved' && <Empty title="Source review has not started" detail="Approve the research plan before retrieving local sources." action={<Link className="btn btn-secondary" to={stepPath(session.id, 'plan')}>View research plan</Link>} />}
  </>;
}
function DecisionBadge({ decision }: { decision: string }) { const colors: Record<string,string> = { pending: 'bg-amber-50 text-amber-700', accepted: 'bg-emerald-50 text-emerald-700', rejected: 'bg-rose-50 text-rose-700', low_confidence: 'bg-orange-50 text-orange-700' }; return <span className={`badge ${colors[decision] ?? 'bg-slate-100 text-slate-600'}`}>{decision.replaceAll('_', ' ')}</span>; }
function Metric({ label, value, tone = 'blue' }: { label: string; value: number; tone?: 'blue' | 'green' | 'amber' }) { return <span className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold ${tone === 'green' ? 'bg-emerald-50 text-emerald-700' : tone === 'amber' ? 'bg-amber-50 text-amber-700' : 'bg-indigo-50 text-indigo-700'}`}><b className="text-sm">{value}</b>{label}</span>; }

function EvidencePage() {
  const { session, refresh } = useWorkspace(); const action = useAction(); const [evidence, setEvidence] = useState<EvidenceItem[]>([]); const [comparisons, setComparisons] = useState<ComparisonGroup[]>([]); const [coverage, setCoverage] = useState<import('./types').Coverage[]>([]); const [coverageBasis, setCoverageBasis] = useState<'human_approved_evidence' | 'pre_review_estimate'>('pre_review_estimate'); const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<'evidence' | 'comparisons' | 'coverage'>('evidence'); const [reasonFor, setReasonFor] = useState<string | null>(null); const [reason, setReason] = useState(''); const [confirmLow, setConfirmLow] = useState<Record<string, boolean>>({});
  const pipeline = session.workflow_data.evidence_pipeline;
  const load = useCallback(async () => { if (!pipeline?.extraction) { setEvidence([]); return; } setLoading(true); try { const data = await api.getEvidence(session.id); setEvidence(data.evidence); setComparisons(data.comparisons); setCoverage(data.task_coverage); setCoverageBasis(data.coverage_basis); } catch (cause) { action.run('load', async () => { throw cause; }); } finally { setLoading(false); } }, [session.id, session.updated_at]);
  useEffect(() => { void load(); }, [load]);
  const start = () => action.run('extract', async () => { await api.runEvidence(session.id); await refresh(); });
  const decide = (item: EvidenceItem, decision: string, why?: string) => action.run(`decision-${item.evidence_id}`, async () => { await api.decideEvidence(session.id, item.evidence_id, decision, why, confirmLow[item.evidence_id] ?? false); setReasonFor(null); setReason(''); await refresh(); });
  const compareDecision = (id: string, decision: string, why?: string) => action.run(`compare-${id}`, async () => { await api.decideComparison(session.id, id, decision, why); await refresh(); });
  const approve = () => action.run('approve', async () => { await api.approveEvidence(session.id); await refresh(); });
  const sourceMap = new Map((session.workflow_data.source_review?.sources ?? []).map(s => [s.document_id, s]));
  const groups = pipeline?.comparison?.groups ?? comparisons; const gaps = pipeline?.coverage_gaps ?? coverage.filter(x => !x.sufficient_evidence);
  const pendingEvidence = evidence.filter(x => x.review?.decision === 'pending').length;
  const pendingComparisons = groups.reduce((n, g) => n + g.comparisons.filter(c => c.review_decision === 'pending').length, 0);
  const accepted = evidence.filter(x => x.review?.decision === 'accepted' && x.validation_status !== 'unsupported').length;
  const reviewable = session.status === 'waiting_for_evidence_review';
  return <><PageHeading eyebrow="Stage 4 · Evidence and Critic review" title="Review claims against their sources" description="Claims retain exact quotations, critic assessments and source confidence. Citation or quote matches do not replace your judgment." />
    <ErrorNotice action={action} retry />
    {session.status === 'ready_for_evidence' && <Card className="mb-5 flex flex-wrap items-center justify-between gap-3 p-5"><div><h3 className="font-bold">Ready to extract evidence</h3><p className="mt-1 text-sm text-slate-500">This makes bounded LLM requests using only accepted and low-confidence source chunks.</p></div><Button variant="primary" loading={action.busy === 'extract'} onClick={start} icon={<Sparkles size={15} />}>Run evidence, comparison & Critic stages</Button></Card>}
    {session.status === 'waiting_for_evidence_review' && <div className="mb-4 flex flex-wrap gap-2"><Metric label="Evidence items" value={evidence.length} /><Metric label="Pending evidence decisions" value={pendingEvidence} tone={pendingEvidence ? 'amber' : 'green'} /><Metric label="Pending comparison reviews" value={pendingComparisons} tone={pendingComparisons ? 'amber' : 'green'} /><Metric label="Accepted" value={accepted} tone="green" /></div>}
    {loading && <LoadingBlock label="Loading saved evidence…" />}
    {!loading && (evidence.length > 0 || pipeline?.extraction) && <Card>
      <div className="flex gap-1 overflow-auto border-b border-slate-100 px-4 pt-3">{([{key:'evidence',label:`Evidence (${evidence.length})`,icon:Microscope},{key:'comparisons',label:'Agreements & contradictions',icon:Activity},{key:'coverage',label:`Coverage gaps (${gaps.length})`,icon:TriangleAlert}] as const).map(x => <button key={x.key} onClick={() => setTab(x.key)} className={`flex items-center gap-2 whitespace-nowrap rounded-t-lg border-b-2 px-3 py-2.5 text-xs font-bold ${tab===x.key?'border-indigo-600 text-indigo-700':'border-transparent text-slate-500 hover:text-slate-800'}`}><x.icon size={14}/>{x.label}</button>)}</div>
      {tab==='evidence' && <div className="space-y-3 p-4">{evidence.map(item => <EvidenceCard key={item.evidence_id} item={item} sourceMap={sourceMap} actionable={reviewable} action={action} confirmLow={Boolean(confirmLow[item.evidence_id])} setConfirmLow={v=>setConfirmLow(s=>({...s,[item.evidence_id]:v}))} rejecting={reasonFor===item.evidence_id} reason={reason} setReason={setReason} onReject={()=>setReasonFor(item.evidence_id)} onCancelReject={()=>setReasonFor(null)} onDecision={decision=>decide(item,decision,decision==='rejected'?reason:undefined)}/>)}</div>}
      {tab==='comparisons' && <div className="space-y-4 p-4">{groups.length===0 && <Empty title="No comparison results" detail="The comparison stage did not identify reportable relationships."/>}{groups.map(group=><div key={group.research_task_id}><p className="mb-2 text-xs font-bold uppercase tracking-wide text-slate-500">{group.research_task_id} · {group.evidence_count} evidence items</p>{group.comparisons.length===0?<p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-500">No meaningful comparison was recorded for this task.</p>:group.comparisons.map(c=><ComparisonCard key={c.comparison_id} comparison={c} evidence={evidence} actionable={reviewable} busy={action.busy===`compare-${c.comparison_id}`} locked={Boolean(action.busy)} onDecision={(d,r)=>compareDecision(c.comparison_id,d,r)}/>)}</div>)}</div>}
      {tab==='coverage' && <div className="space-y-3 p-4"><p className="text-xs text-slate-500">Sufficient coverage requires verified evidence from two distinct approved source papers for the same task. {coverageBasis==='pre_review_estimate'?'These counts are preliminary until you approve evidence decisions.':'Counts below use only human-approved eligible evidence and its task-linked source chunks.'}</p>{coverage.map(g=>{const status=g.coverage_status??(g.sufficient_evidence?'sufficient':g.evidence_count?'partial':'no_supporting_evidence');const label=status==='sufficient'?'Sufficient evidence':status==='partial'?'Partial evidence coverage':'No supporting evidence';const tone=status==='sufficient'?'border-emerald-200 bg-emerald-50/70 text-emerald-900':'border-amber-200 bg-amber-50/70 text-amber-900';return <div key={g.research_task_id} className={`rounded-lg border p-4 ${tone}`}><p className="text-sm font-bold">{g.research_task_id}: {label}</p><p className="mt-1 text-xs leading-5">{g.verified_evidence_count} verified evidence items from {g.distinct_verified_sources} distinct sources; {g.required_distinct_verified_sources??2} are required. {status!=='sufficient'?'The supported portion can still be reported; remaining questions will be disclosed.':''}</p></div>})}{coverage.length===0&&<Empty title="Coverage is not available" detail="Run evidence validation to calculate task-level coverage."/>}</div>}
    </Card>}
    {reviewable && <div className="mt-4 flex flex-wrap items-start justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4"><div><p className="text-sm font-bold">Evidence review checklist</p><p className="mt-1 text-xs text-slate-500">Every evidence item and comparison needs a decision; unsupported evidence cannot be accepted.</p><p className="mt-1 text-xs font-semibold text-slate-600">{pendingEvidence} evidence · {pendingComparisons} comparisons · {accepted} accepted</p></div><div><Button variant="primary" disabled={Boolean(action.busy)||pendingEvidence>0 || pendingComparisons>0 || accepted===0 || evidence.some(x=>x.review.decision==='accepted'&&x.validation_status==='unsupported')} loading={action.busy==='approve'} onClick={approve} icon={<ShieldCheck size={15}/>}>Approve evidence for reporting</Button>{(pendingEvidence>0 || pendingComparisons>0 || accepted===0) && <p className="mt-2 max-w-xs text-right text-xs text-amber-700">{pendingEvidence>0?`${pendingEvidence} evidence decisions remain.`:pendingComparisons>0?`${pendingComparisons} comparison decisions remain.`:'Accept at least one eligible evidence item.'}</p>}</div></div>}
    {session.status==='ready_for_report_instructions' && <Card className="mt-5 flex flex-wrap items-center justify-between gap-3 bg-emerald-50/40 p-5"><div><h3 className="font-bold">Evidence review is approved</h3><p className="mt-1 text-sm text-slate-500">Coverage gaps are saved for disclosure in the report.</p></div><Link to={stepPath(session.id,'instructions')} className="btn btn-primary">Set report instructions <ArrowRight size={15}/></Link></Card>}
    {!pipeline && session.status!=='ready_for_evidence' && <Empty title="Evidence review is not available yet" detail="Complete and approve source review before running the Evidence Agent." action={<Link className="btn btn-secondary" to={stepPath(session.id,'sources')}>Review sources</Link>}/>}
  </>;
}

function EvidenceCard({item,sourceMap,actionable,action,confirmLow,setConfirmLow,rejecting,reason,setReason,onReject,onCancelReject,onDecision}:{item:EvidenceItem;sourceMap:Map<string,ResearchSource>;actionable:boolean;action:AsyncAction;confirmLow:boolean;setConfirmLow:(v:boolean)=>void;rejecting:boolean;reason:string;setReason:(v:string)=>void;onReject:()=>void;onCancelReject:()=>void;onDecision:(decision:string)=>void}) {
  const source = sourceMap.get(item.source_id); const usesLow = item.support_references.some(x=>x.source_decision==='low_confidence');
  return <article className="rounded-xl border border-slate-200 bg-white p-4"><div className="flex flex-wrap items-start justify-between gap-3"><div className="flex flex-wrap items-center gap-2"><span className="badge bg-slate-100 text-slate-600">{item.research_task_id}</span><span className={`badge ${item.validation_status==='verified'?'bg-emerald-50 text-emerald-700':item.validation_status==='unsupported'?'bg-rose-50 text-rose-700':'bg-amber-50 text-amber-700'}`}>{item.validation_status.replaceAll('_',' ')}</span><span className="badge bg-indigo-50 text-indigo-700">confidence: {item.confidence_level}</span>{usesLow&&<span className="badge bg-orange-50 text-orange-700">low-confidence source</span>}</div><DecisionBadge decision={item.review.decision}/></div>
    <h3 className="mt-3 text-sm font-bold leading-6 text-slate-900">{item.claim}</h3><p className="mt-1 text-xs leading-5 text-slate-500">{item.confidence_explanation}</p>
    <blockquote className="mt-3 border-l-2 border-indigo-300 bg-indigo-50/50 px-3 py-2.5 text-sm leading-6 text-slate-700">“{item.supporting_quotation}”</blockquote>
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs"><div><span className="font-semibold text-slate-700">Source: </span>{source?.title ?? item.source_id}{source?.source_url&&<> · <a className="font-semibold text-indigo-700 hover:underline" href={source.source_url} target="_blank" rel="noreferrer">Open source</a></>}</div><span className="text-slate-500">{item.relevant_context}</span></div>
    <p className="mt-2 text-xs leading-5 text-slate-600"><b>Critic:</b> {item.validation_explanation}</p>
    {actionable&&<div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">{usesLow&&item.review.decision!=='accepted'&&<label className="mr-auto flex items-center gap-2 text-xs font-medium text-orange-800"><input type="checkbox" disabled={Boolean(action.busy)} checked={confirmLow} onChange={e=>setConfirmLow(e.target.checked)}/>I explicitly confirm the low-confidence support.</label>}{item.review.decision!=='accepted'&&<Button className="!py-1.5 !text-xs" disabled={Boolean(action.busy)||item.validation_status==='unsupported'||(usesLow&&!confirmLow)} loading={action.busy===`decision-${item.evidence_id}`} onClick={()=>onDecision('accepted')} icon={<ThumbsUp size={13}/>}>Accept</Button>}{item.review.decision!=='rejected'&&<Button className="!py-1.5 !text-xs" variant="danger" disabled={Boolean(action.busy)} onClick={onReject} icon={<ThumbsDown size={13}/>}>Reject</Button>}{rejecting&&<div className="flex w-full gap-2"><input aria-label="Reason for rejecting this evidence" className="field text-xs" disabled={Boolean(action.busy)} value={reason} onChange={e=>setReason(e.target.value)} placeholder="Reason for rejecting this evidence"/><Button variant="danger" disabled={Boolean(action.busy)||!reason.trim()} loading={action.busy===`decision-${item.evidence_id}`} onClick={()=>onDecision('rejected')}>Save reason</Button><Button variant="quiet" ariaLabel="Cancel evidence rejection" disabled={Boolean(action.busy)} onClick={onCancelReject}><X size={14}/></Button></div>}</div>}
  </article>;
}
function ComparisonCard({comparison,evidence,actionable,busy,locked,onDecision}:{comparison:import('./types').EvidenceComparison;evidence:EvidenceItem[];actionable:boolean;busy:boolean;locked:boolean;onDecision:(decision:string,reason?:string)=>void}) {
  const [reason,setReason]=useState(''); const positions=comparison.evidence_ids.map(id=>evidence.find(x=>x.evidence_id===id)).filter((x):x is EvidenceItem=>Boolean(x));
  const label=comparison.classification.replaceAll('_',' ');
  return <div className={`mb-3 rounded-xl border p-4 ${comparison.classification==='direct_contradiction'?'border-rose-200 bg-rose-50/30':'border-slate-200 bg-white'}`}><div className="flex flex-wrap items-center justify-between gap-2"><span className={`badge ${comparison.classification==='direct_contradiction'?'bg-rose-100 text-rose-800':'bg-indigo-50 text-indigo-700'}`}>{label}</span><DecisionBadge decision={comparison.review_decision}/></div><div className="mt-3 grid gap-3 md:grid-cols-2">{positions.map((item,index)=><div key={item.evidence_id} className="rounded-lg bg-slate-50 p-3"><p className="text-[10px] font-bold uppercase tracking-wide text-slate-500">Evidence position {index+1}</p><p className="mt-1 text-sm font-semibold leading-5 text-slate-800">{item.claim}</p><p className="mt-2 border-l-2 border-slate-300 pl-2 text-xs leading-5 text-slate-600">“{item.supporting_quotation}”</p></div>)}</div><p className="mt-3 text-sm leading-6 text-slate-700">{comparison.explanation}</p>{comparison.methodology_differences&&<p className="mt-1 text-xs leading-5 text-slate-500"><b>Method or context:</b> {comparison.methodology_differences}</p>}
  {actionable&&<div className="mt-3 flex flex-wrap items-center gap-2"><Button className="!py-1.5 !text-xs" variant="secondary" disabled={locked} loading={busy} onClick={()=>onDecision('retained')} icon={<Check size={13}/>}>{comparison.classification==='direct_contradiction'?'Retain both positions':'Retain comparison'}</Button><details className={locked?'pointer-events-none opacity-50':'group'}><summary aria-disabled={locked} tabIndex={locked?-1:0} onClick={e=>{if(locked)e.preventDefault()}} className="cursor-pointer list-none text-xs font-semibold text-slate-500 hover:text-rose-700">Mark not relevant</summary><div className="mt-2 flex gap-2"><input className="field text-xs" disabled={locked} value={reason} onChange={e=>setReason(e.target.value)} placeholder="Reason"/><Button className="!py-1.5 !text-xs" variant="danger" disabled={locked||!reason.trim()} loading={busy} onClick={()=>onDecision('not_relevant',reason)}>Save</Button></div></details></div>}
  </div>;
}

function InstructionsPage() {
  const { session, refresh } = useWorkspace(); const action = useAction(); const navigate=useNavigate();
  const saved=session.workflow_data.reporting?.instructions;
  const [form,setForm]=useState({title:'',intended_audience:'Research stakeholders',preferred_format:'Structured research report',required_depth:'Standard',focus_areas:'',presentation_instructions:''});
  useEffect(()=>{setForm({title:saved?.title??session.title,intended_audience:saved?.intended_audience??'Research stakeholders',preferred_format:saved?.preferred_format??'Structured research report',required_depth:saved?.required_depth??'Standard',focus_areas:saved?.focus_areas?.join(', ')??'',presentation_instructions:saved?.presentation_instructions??''});},[session.updated_at]);
  const editable=['ready_for_report_instructions','waiting_for_draft_review'].includes(session.status);
  const instructions=()=>({title:form.title.trim()||session.title,intended_audience:form.intended_audience,preferred_format:form.preferred_format,required_depth:form.required_depth,focus_areas:form.focus_areas.split(',').map(x=>x.trim()).filter(Boolean),presentation_instructions:form.presentation_instructions});
  const save=()=>action.run('save',async()=>{await api.saveInstructions(session.id,instructions());await refresh();});
  const generate=()=>action.run('generate',async()=>{await api.saveInstructions(session.id,instructions());await api.generateDraft(session.id);await refresh();navigate(stepPath(session.id,'draft'));});
  const regenerate=()=>action.run('regenerate',async()=>{await api.saveInstructions(session.id,instructions());await api.regenerateDraft(session.id);await refresh();navigate(stepPath(session.id,'draft'));});
  return <><PageHeading eyebrow="Stage 5 · Report instructions" title="Shape the final report" description="These settings guide presentation only. They do not change the original research question or approved evidence." />
    <ErrorNotice action={action} retry />
    <Card className="mb-5 border-indigo-100 bg-indigo-50/40 p-5"><p className="text-[11px] font-bold uppercase tracking-wide text-indigo-700">Original research question</p><p className="mt-2 text-sm leading-6 text-slate-800">{session.research_question}</p></Card>
    <Card className="p-5 sm:p-7"><div className="grid gap-5 md:grid-cols-2"><div className="md:col-span-2"><FieldLabel htmlFor="report-title">Report title</FieldLabel><input id="report-title" className="field" disabled={!editable} value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></div><div><FieldLabel htmlFor="report-audience">Intended audience</FieldLabel><input id="report-audience" className="field" disabled={!editable} value={form.intended_audience} onChange={e=>setForm({...form,intended_audience:e.target.value})}/></div><div><FieldLabel htmlFor="report-format">Preferred format</FieldLabel><select id="report-format" className="field" disabled={!editable} value={form.preferred_format} onChange={e=>setForm({...form,preferred_format:e.target.value})}>{['Structured research report','Executive brief','Technical report','Academic report','Comparative analysis'].map(x=><option key={x}>{x}</option>)}</select></div><div><FieldLabel htmlFor="report-depth">Required depth</FieldLabel><select id="report-depth" className="field" disabled={!editable} value={form.required_depth} onChange={e=>setForm({...form,required_depth:e.target.value})}>{['Concise','Standard','Detailed'].map(x=><option key={x}>{x}</option>)}</select></div><div><FieldLabel htmlFor="report-focus" optional>Focus areas <span className="font-normal text-slate-400">(comma-separated)</span></FieldLabel><input id="report-focus" className="field" disabled={!editable} value={form.focus_areas} onChange={e=>setForm({...form,focus_areas:e.target.value})} placeholder="Evaluation metrics, methodology…"/></div><div className="md:col-span-2"><FieldLabel htmlFor="report-instructions" optional>Additional presentation instructions</FieldLabel><textarea id="report-instructions" className="field resize-y" rows={4} disabled={!editable} value={form.presentation_instructions} onChange={e=>setForm({...form,presentation_instructions:e.target.value})} placeholder="Tone, structure, assumptions to state…"/></div></div>
      <div className="mt-6 flex flex-wrap justify-between gap-3 border-t border-slate-100 pt-5">{editable?<><Button disabled={Boolean(action.busy)} onClick={save} loading={action.busy==='save'} icon={<Check size={15}/>}>Save instructions</Button>{session.status==='ready_for_report_instructions'?<Button variant="primary" disabled={Boolean(action.busy)} onClick={generate} loading={action.busy==='generate'} icon={<Sparkles size={15}/>}>Generate draft</Button>:<Button variant="primary" disabled={Boolean(action.busy)} onClick={regenerate} loading={action.busy==='regenerate'} icon={<RefreshCw size={15}/>}>Regenerate draft</Button>}</>:<Link className="btn btn-secondary" to={stepPath(session.id,'draft')}>View saved draft <ArrowRight size={14}/></Link>}</div>
      {session.status==='waiting_for_draft_review'&&<p className="mt-3 text-xs text-slate-500">Regeneration is explicit. Save revised instructions first; an existing draft is preserved if generation fails.</p>}
    </Card>
  </>;
}

function CitationDetails({ citation, evidence, onClose }: { citation: import('./types').Citation | null; evidence: EvidenceItem[]; onClose: () => void }) {
  if(!citation)return null; const item=evidence.find(x=>x.evidence_id===citation.evidence_id);
  return <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/30" onClick={onClose}><div className="h-full w-full max-w-lg overflow-auto bg-white p-6 shadow-2xl" onClick={e=>e.stopPropagation()}><div className="mb-5 flex items-start justify-between"><div><span className="badge bg-indigo-50 text-indigo-700">Citation [{citation.citation_number}]</span><h2 className="mt-3 text-lg font-bold">{citation.source_title}</h2></div><button type="button" aria-label="Close citation details" className="rounded-lg p-2 hover:bg-slate-100" onClick={onClose}><X size={18}/></button></div><p className="text-xs text-slate-500">{citation.authors.join(', ')} · {citation.publication_date||'Publication date unavailable'}</p>{(citation.section_name||citation.page_start!=null)&&<p className="mt-1 text-xs text-slate-600">{citation.section_name||'Section unavailable'}{citation.page_start!=null?` ? pp. ${citation.page_start}${citation.page_end!=null&&citation.page_end!==citation.page_start?`?${citation.page_end}`:''}`:''}</p>}<a className="mt-2 inline-flex text-sm font-semibold text-indigo-700 hover:underline" href={citation.source_url} target="_blank" rel="noreferrer">Open original source <ArrowRight size={13} className="ml-1"/></a>{citation.pdf_url&&<a className="ml-4 mt-2 inline-flex text-sm font-semibold text-indigo-700 hover:underline" href={citation.pdf_url} target="_blank" rel="noreferrer">Open full-text PDF</a>}{item&&<><div className="mt-6"><p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">Evidence claim</p><p className="mt-2 text-sm leading-6 text-slate-800">{item.claim}</p></div><div className="mt-4"><p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">Supporting quotation</p><blockquote className="mt-2 border-l-2 border-indigo-300 bg-indigo-50/50 p-3 text-sm leading-6 text-slate-700">“{citation.supporting_quotation}”</blockquote></div><p className="mt-4 text-xs text-slate-500">Critic: {item.validation_status.replaceAll('_',' ')} — {item.validation_explanation}</p></>}</div></div>;
}

function InlineStatement({ statement, references, onCitation }: { statement: ReportStatement; references: Report['references']; onCitation: (c: Report['references'][number])=>void }) {
  return <div className="prose-report"><span className={`badge mb-1 ${statement.statement_type==='evidence_synthesis'?'bg-violet-50 text-violet-700':'bg-slate-100 text-slate-600'}`}>{statement.statement_type==='evidence_synthesis'?'Evidence synthesis':'Reported finding'}</span><p>{statement.text}{[...new Set(statement.citations.map(c=>c.citation_number))].map(n=>{const ref=references.find(r=>r.citation_number===n);return ref?<button key={n} className="citation-link" onClick={()=>onCitation(ref)}>[{n}]</button>:null})}</p></div>;
}
function ReportDocument({ report, onCitation }: { report: Report; evidence?: EvidenceItem[]; onCitation:(c:Report['references'][number])=>void }) {
  return <div className="space-y-5"><Card className="p-6 sm:p-8"><h2 className="mb-5 text-2xl font-bold tracking-tight text-slate-900">{report.title}</h2><section className="mb-7"><SectionTitle>Executive Summary</SectionTitle>{report.executive_summary.map(s=><InlineStatement key={s.statement_id} statement={s} references={report.references} onCitation={onCitation}/>)}</section><section className="mb-7"><SectionTitle>Research Objective and Scope</SectionTitle><p className="prose-report whitespace-pre-wrap">{report.objective_scope}</p></section><section className="mb-7"><SectionTitle>Research Methodology</SectionTitle><p className="prose-report">{report.methodology}</p></section><section className="mb-7"><SectionTitle>Key Findings by Research Task</SectionTitle>{report.key_findings.map(task=><div key={task.research_task_id} className="mb-5"><h3 className="mb-2 text-sm font-bold text-slate-800">{task.research_task_id}: {task.research_objective}</h3>{task.findings.map(s=><InlineStatement key={s.statement_id} statement={s} references={report.references} onCitation={onCitation}/>)}{task.coverage_gap&&<div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-900"><b>Coverage gap, not a finding:</b> {task.gap_disclosure}</div>}</div>)}</section><section className="mb-7"><SectionTitle>Agreements and Contradictory Findings</SectionTitle>{report.comparison_discussion.map(c=><div key={c.statement_id} className="mb-3 rounded-lg border border-slate-200 bg-slate-50 p-3"><span className="badge bg-indigo-50 text-indigo-700">{c.relationship.replaceAll('_',' ')}</span><div className="mt-2"><InlineStatement statement={c} references={report.references} onCitation={onCitation}/></div></div>)}</section><section className="mb-7"><SectionTitle>Evidence-backed Conclusions</SectionTitle>{report.conclusions.map(s=><InlineStatement key={s.statement_id} statement={s} references={report.references} onCitation={onCitation}/>)}</section><section className="mb-7"><SectionTitle>Limitations</SectionTitle>{report.limitations.length?report.limitations.map(s=><InlineStatement key={s.statement_id} statement={s} references={report.references} onCitation={onCitation}/>):<p className="prose-report">No study-specific limitations were approved.</p>}{report.workflow_disclosures?.map((text,i)=><div key={i} className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-900"><b>Workflow disclosure:</b> {text}</div>)}</section><section><SectionTitle>Unanswered Research Questions</SectionTitle><ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-slate-700">{report.unanswered_questions.map((q,i)=><li key={i}>{q}</li>)}</ul></section></Card>
    <Card className="p-5"><SectionTitle>References</SectionTitle><div className="space-y-3">{report.references.map(ref=><div key={ref.citation_number} className="border-b border-slate-100 pb-3 last:border-0"><div className="flex items-start gap-2"><span className="badge bg-slate-100 text-slate-700">[{ref.citation_number}]</span><div><p className="text-sm font-semibold text-slate-800">{ref.source_title}</p><p className="mt-0.5 text-xs text-slate-500">{ref.authors.join(', ')} · {ref.publication_date||'Date unavailable'}</p><a href={ref.source_url} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs font-semibold text-indigo-700 hover:underline">Original source</a>{(ref.section_name||ref.page_start!=null)&&<p className="mt-1 text-xs text-slate-500">{ref.section_name||'Section unavailable'}{ref.page_start!=null?` ? pp. ${ref.page_start}${ref.page_end!=null&&ref.page_end!==ref.page_start?`?${ref.page_end}`:''}`:''}</p>}{ref.pdf_url&&<a href={ref.pdf_url} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs font-semibold text-indigo-700 hover:underline">Full-text PDF</a>}<details className="mt-1 text-xs text-slate-600"><summary className="cursor-pointer font-semibold">Supporting quotation · evidence {ref.evidence_id.slice(0,8)}</summary><p className="mt-2 border-l-2 border-slate-300 pl-2 leading-5">“{ref.supporting_quotation}”</p></details></div></div></div>)}</div></Card>
  </div>;
}
function SectionTitle({children}:{children:ReactNode}){return <h3 className="mb-3 border-b border-slate-100 pb-2 text-[11px] font-extrabold uppercase tracking-[.12em] text-slate-500">{children}</h3>;}

function DraftPage() {
  const {session,refresh}=useWorkspace(); const action=useAction(); const [draft,setDraft]=useState<Report|null>(session.workflow_data.reporting?.latest_draft??null); const [loading,setLoading]=useState(false); const [citation,setCitation]=useState<Report['references'][number]|null>(null); const [editing,setEditing]=useState(false); const [dirty,setDirty]=useState(false);
  const editable=session.status==='waiting_for_draft_review'; const evidence=session.workflow_data.evidence_pipeline?.extraction?.items??[];
  const load=useCallback(async()=>{setLoading(true);try{const data=await api.getDraft(session.id);setDraft(data.draft);setDirty(false);}catch(cause){action.run('load',async()=>{throw cause;});}finally{setLoading(false);}},[session.id,session.updated_at]);
  useEffect(()=>{if(session.workflow_data.reporting?.latest_draft)void load();},[session.updated_at]);
  const allStatements=(d:Report)=>d.executive_summary.concat(d.key_findings.flatMap(t=>t.findings),d.comparison_discussion,d.conclusions,d.limitations);
  const pendingStatements=draft?allStatements(draft).filter(s=>s.human_review_required&&s.human_review_decision!=='accepted'):[];
  const pendingSections=draft?(draft.review_required_sections??[]).filter(k=>draft.section_review_decisions?.[k]?.decision!=='accepted'):[];
  const citationsOk=draft?.citation_integrity.valid===true;
  const approvalReason=!editable?'This report is not awaiting draft review.':!citationsOk?'Citation integrity has unresolved issues.':pendingStatements.length?`${pendingStatements.length} edited factual statements need explicit review.`:pendingSections.length?`${pendingSections.length} edited report sections need explicit review.`:null;
  const statement=(s:ReportStatement)=>({statement_id:s.statement_id,text:s.text,evidence_ids:s.evidence_ids,statement_type:s.statement_type??'reported_finding'});
  const save=()=>{if(!draft)return;const body={title:draft.title,objective_scope:draft.objective_scope,methodology:draft.methodology,executive_summary:draft.executive_summary.map(statement),key_findings:draft.key_findings.map(t=>({research_task_id:t.research_task_id,findings:t.findings.map(statement)})),comparison_discussion:draft.comparison_discussion.map(c=>({comparison_id:c.comparison_id,text:c.text})),conclusions:draft.conclusions.map(statement),limitations:draft.limitations.map(statement)};action.run('save',async()=>{const res=await api.editDraft(session.id,body);setDraft(res.draft);setDirty(false);await refresh();});};
  const acceptEdits=()=>{if(!draft)return;action.run('review',async()=>{await api.reviewDraft(session.id,{decision:'accepted',statement_ids:pendingStatements.map(s=>s.statement_id),section_names:pendingSections});await refresh();await load();});};
  const approve=()=>action.run('approve',async()=>{await api.approveReport(session.id);await refresh();});
  const updateText=(path:string,value:string)=>{if(!draft)return;const next=structuredClone(draft);const [section,id]=path.split(':');if(section==='summary')next.executive_summary.find(x=>x.statement_id===id)!.text=value;else if(section==='conclusion')next.conclusions.find(x=>x.statement_id===id)!.text=value;else if(section==='limitation')next.limitations.find(x=>x.statement_id===id)!.text=value;else if(section==='comparison')next.comparison_discussion.find(x=>x.statement_id===id)!.text=value;else{const [taskId,statementId]=path.split(':');void taskId;void statementId;}setDraft(next);setDirty(true);};
  const updateFinding=(taskId:string,statementId:string,value:string)=>{if(!draft)return;const next=structuredClone(draft);const item=next.key_findings.find(t=>t.research_task_id===taskId)?.findings.find(s=>s.statement_id===statementId);if(item)item.text=value;setDraft(next);setDirty(true);};
  const updateSection=(key:'title'|'objective_scope'|'methodology',value:string)=>{if(!draft)return;setDraft({...draft,[key]:value});setDirty(true);};
  const generateAgain=()=>action.run('regenerate',async()=>{await api.regenerateDraft(session.id);await refresh();await load();});
  if(loading&&!draft)return <LoadingBlock label="Loading saved report draft…"/>;
  if(!draft)return <><PageHeading eyebrow="Stage 6 · Draft review" title="Report draft"/><Empty title="No draft has been generated" detail="Save report instructions, then explicitly generate a draft." action={<Link className="btn btn-primary" to={stepPath(session.id,'instructions')}>Report instructions</Link>}/></>;
  return <><PageHeading eyebrow="Stage 6 · Draft review" title={editing?'Edit structured draft':'Review research report'} description="Inline references link to approved evidence and source quotations. Citation validity does not itself prove semantic support." action={<div className="flex gap-2">{editable&&!editing&&<Button onClick={()=>setEditing(true)} icon={<FileText size={14}/>}>Edit sections</Button>}{editable&&<Button variant="secondary" disabled={dirty} loading={action.busy==='regenerate'} onClick={generateAgain} icon={<RefreshCw size={14}/>}>Explicitly regenerate</Button>}</div>}/>
    <ErrorNotice action={action} retry />
    <div className="mb-4 flex flex-wrap items-center gap-2"><StatusBadge status={session.status}/><span className={`badge ${citationsOk?'bg-emerald-50 text-emerald-700':'bg-rose-50 text-rose-700'}`}>{citationsOk?'citation integrity valid':'citation failures'}</span><span className="badge bg-slate-100 text-slate-600">{draft.references.length} references</span><span className="badge bg-slate-100 text-slate-600">Version {draft.version}</span></div>
    {editing?<Card className="mb-5 p-5"><div className="mb-4 flex items-center justify-between"><h2 className="font-bold">Structured section editor</h2><Button variant="quiet" onClick={()=>{setEditing(false);setDraft(session.workflow_data.reporting?.latest_draft??draft);setDirty(false);}}>Cancel</Button></div><div className="space-y-5"><div><FieldLabel>Title</FieldLabel><input className="field" value={draft.title} onChange={e=>updateSection('title',e.target.value)}/></div><div><FieldLabel>Objective and scope</FieldLabel><textarea className="field" rows={3} value={draft.objective_scope} onChange={e=>updateSection('objective_scope',e.target.value)}/></div><div><FieldLabel>Methodology</FieldLabel><textarea className="field" rows={3} value={draft.methodology} onChange={e=>updateSection('methodology',e.target.value)}/></div>
      <EditStatementSection title="Executive summary" items={draft.executive_summary} edit={s=>updateText(`summary:${s.statement_id}`,s.text)} />
      {draft.key_findings.map(task=><EditStatementSection key={task.research_task_id} title={`${task.research_task_id} findings`} items={task.findings} edit={s=>updateFinding(task.research_task_id,s.statement_id,s.text)} />)}
      <EditStatementSection title="Comparison discussion" items={draft.comparison_discussion} edit={s=>updateText(`comparison:${s.statement_id}`,s.text)} />
      <EditStatementSection title="Conclusions" items={draft.conclusions} edit={s=>updateText(`conclusion:${s.statement_id}`,s.text)} />
      <EditStatementSection title="Limitations" items={draft.limitations} edit={s=>updateText(`limitation:${s.statement_id}`,s.text)} />
    </div><div className="mt-5 flex flex-wrap justify-between gap-2 border-t border-slate-100 pt-4"><p className="self-center text-xs text-slate-500">Evidence IDs remain attached. Edited factual text needs explicit review.</p><Button variant="primary" disabled={!dirty} loading={action.busy==='save'} onClick={save} icon={<Check size={14}/>}>Save edits and revalidate citations</Button></div></Card>:<ReportDocument report={draft} evidence={evidence} onCitation={setCitation}/>}
    {!editing&&editable&&<Card className="mt-5 flex flex-wrap items-center justify-between gap-4 p-5"><div className="max-w-2xl"><h3 className="font-bold text-slate-900">Human draft decision</h3><p className="mt-1 text-xs leading-5 text-slate-500">Review the report and citations. Edited factual text is invalidated until you explicitly confirm review.</p>{approvalReason&&<p className="mt-2 flex items-center gap-1.5 text-xs font-semibold text-amber-700"><Info size={13}/>{approvalReason}</p>}</div><div className="flex flex-wrap gap-2">{(pendingStatements.length>0||pendingSections.length>0)&&<Button disabled={Boolean(action.busy)} onClick={acceptEdits} loading={action.busy==='review'} icon={<Check size={14}/>}>Confirm reviewed edits</Button>}<Button variant="primary" disabled={Boolean(action.busy)||Boolean(approvalReason)||dirty} loading={action.busy==='approve'} onClick={approve} icon={<ShieldCheck size={15}/>}>Approve final report</Button></div></Card>}
    {session.status==='report_approved'&&<div className="mt-5 flex justify-end"><Link to={stepPath(session.id,'final')} className="btn btn-primary">View final report <ArrowRight size={14}/></Link></div>}
    <CitationDetails citation={citation} evidence={evidence} onClose={()=>setCitation(null)}/>
  </>;
}
function EditStatementSection({title,items,edit}:{title:string;items:ReportStatement[];edit:(s:ReportStatement)=>void}){return <div><h3 className="mb-2 text-sm font-bold text-slate-800">{title}</h3>{items.map(s=><div key={s.statement_id} className="mb-3 rounded-lg border border-slate-200 p-3"><textarea aria-label={`${title} statement ${s.statement_id}`} className="field resize-y text-sm leading-6" rows={3} value={s.text} onChange={e=>edit({...s,text:e.target.value})}/><div className="mt-2 flex flex-wrap items-center gap-1"><span className="mr-1 text-[10px] font-bold uppercase text-slate-400">Evidence refs</span>{s.evidence_ids.map(id=><span key={id} className="badge bg-indigo-50 text-indigo-700">{id.slice(0,8)}</span>)}</div></div>)}</div>;}

function FinalReportPage() {
  const {session}=useWorkspace(); const action=useAction(); const [report,setReport]=useState<Report|null>(session.workflow_data.reporting?.final_report??null); const [loading,setLoading]=useState(false); const [citation,setCitation]=useState<Report['references'][number]|null>(null);
  const load=useCallback(async()=>{setLoading(true);try{setReport((await api.getFinalReport(session.id)).report);}catch(cause){action.run('load',async()=>{throw cause;});}finally{setLoading(false);}},[session.id]); useEffect(()=>{void load();},[load]);
  const download=()=>action.run('download',async()=>{const blob=await api.downloadReport(session.id);const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=`evidenceforge-${session.id}.md`;a.click();URL.revokeObjectURL(url);});
  if(loading&&!report)return <LoadingBlock label="Loading approved report…"/>;
  if(!report)return <><PageHeading title="Final report"/><ErrorNotice action={action} retry/><Empty title="No approved final report" detail="Only a human-approved report can be downloaded." action={<Link className="btn btn-secondary" to={stepPath(session.id,'draft')}>Return to draft review</Link>}/></>;
  const evidence=session.workflow_data.evidence_pipeline?.extraction?.items??[];
  return <><PageHeading eyebrow="Stage 7 · Approved report" title={report.title} description="This report is final and read-only. Inline citations open their evidence and source quotations." action={<Button variant="primary" onClick={download} loading={action.busy==='download'} icon={<ArrowDownToLine size={15}/>}>Download Markdown</Button>}/><ErrorNotice action={action} retry/><div className="mb-4 flex flex-wrap items-center gap-2"><span className="badge bg-emerald-50 text-emerald-700"><ShieldCheck size={13}/>Human approved</span><span className="text-xs text-slate-500">{report.approved_at?`Approved ${formatDate(report.approved_at)}`:''}</span><span className="badge bg-slate-100 text-slate-600">{report.references.length} numbered references</span></div><ReportDocument report={report} evidence={evidence} onCitation={setCitation}/><CitationDetails citation={citation} evidence={evidence} onClose={()=>setCitation(null)}/></>;
}

function ResearchHistory() {
  const [sessions,setSessions]=useState<ResearchSession[]>([]);const [loading,setLoading]=useState(true);const [error,setError]=useState<string|null>(null);const [search,setSearch]=useState('');const [expanded,setExpanded]=useState<string|null>(null);const [detail,setDetail]=useState<ResearchSession|null>(null);
  const load=useCallback(async()=>{setLoading(true);setError(null);try{setSessions(await api.listResearch());}catch(cause){setError(cause instanceof Error?cause.message:'Could not load history.');}finally{setLoading(false);}},[]);useEffect(()=>{void load();},[load]);
  const open=async(id:string)=>{if(expanded===id){setExpanded(null);setDetail(null);return;}setExpanded(id);try{setDetail(await api.getResearch(id));}catch(cause){setError(cause instanceof Error?cause.message:'Could not open session details.');}};
  const filtered=sessions.filter(s=>`${s.title} ${s.research_question}`.toLowerCase().includes(search.toLowerCase()));
  return <><PageHeading eyebrow="Saved workspace" title="Research history" description="Reopen a session to inspect its saved workflow data, decisions, report and audit events." action={<Link to="/research/new" className="btn btn-primary"><Plus size={15}/>New Research</Link>}/>{error&&<div className="mb-4"><div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">{error}</div></div>}
    <Card><div className="border-b border-slate-100 p-4"><div className="relative max-w-md"><Search className="absolute left-3 top-2.5 text-slate-400" size={15}/><input className="field pl-9" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search title or research question"/></div></div>{loading?<LoadingBlock/>:filtered.length===0?<div className="p-5"><Empty title={sessions.length?'No matching research':'No saved research'} detail={sessions.length?'Try another search phrase.':'New sessions appear here as soon as they are created.'}/></div>:<div className="divide-y divide-slate-100">{filtered.map(s=><div key={s.id}><div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4"><button className="min-w-0 flex-1 text-left" onClick={()=>void open(s.id)}><p className="truncate text-sm font-bold text-slate-800">{s.title}</p><p className="mt-1 line-clamp-1 text-xs text-slate-500">{s.research_question}</p><p className="mt-1 text-[11px] text-slate-400">Created {formatDate(s.created_at)}</p></button><StatusBadge status={s.status}/><Button variant="quiet" onClick={()=>void open(s.id)} icon={<ChevronDown size={14}/>}>{expanded===s.id?'Close':'Inspect'}</Button><Link to={`/research/${s.id}`} className="btn btn-secondary">Open workspace <ArrowRight size={13}/></Link></div>{expanded===s.id&&<div className="border-t border-slate-100 bg-slate-50/70 p-5">{detail?<><p className="mb-4 text-xs text-slate-500">Plan: {(detail.approved_plan??detail.original_plan)?.tasks.length??0} tasks · Sources: {detail.workflow_data.source_review?.sources.length??0} · Evidence: {detail.workflow_data.evidence_pipeline?.extraction?.items.length??0} · Report: {detail.workflow_data.reporting?.final_report?'approved':detail.workflow_data.reporting?.latest_draft?'draft saved':'not generated'}</p><AuditTimeline events={detail.audit_events??[]} /></>:<LoadingBlock label="Loading session history…"/>}</div>}</div>)}</div>}</Card>
  </>;
}
function AuditTimeline({events,compact=false}:{events:AuditEvent[];compact?:boolean}) { if(!events.length)return null;return <div className={compact?'mt-7':'mt-3'}><details className="group"><summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-bold text-slate-500"><Activity size={14}/>{compact?'Session audit timeline':'Audit timeline'}<span className="badge bg-slate-100 text-slate-500">{events.length}</span><ChevronDown size={13} className="transition group-open:rotate-180"/></summary><div className="mt-3 space-y-2 border-l border-slate-200 pl-4">{events.slice().reverse().map(e=><div key={e.id} className="relative flex flex-wrap items-baseline justify-between gap-2"><span className="absolute -left-[21px] top-1.5 h-2 w-2 rounded-full bg-indigo-400 ring-4 ring-[#f7f8fb]"/><span className="text-xs font-semibold text-slate-700">{eventTitle(e.event_type)}</span><time className="text-[10px] text-slate-400">{new Date(e.created_at).toLocaleString()}</time></div>)}</div></details></div>;}
function eventTitle(event:string){return event.replaceAll('_',' ').replace(/\b\w/g,c=>c.toUpperCase());}

function NotFound(){return <div className="mx-auto max-w-xl py-16 text-center"><h1 className="text-2xl font-bold">Page not found</h1><p className="mt-2 text-sm text-slate-500">This EvidenceForge page does not exist.</p><Link to="/" className="btn btn-primary mt-5">Return to dashboard</Link></div>;}

export default function App(){return <BrowserRouter><AppShell/></BrowserRouter>;}
