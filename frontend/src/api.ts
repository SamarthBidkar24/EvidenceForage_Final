import type { ComparisonGroup, EvidenceItem, ResearchSession, Report, ReportInstructions, Task } from './types';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.name = 'ApiError'; this.status = status; }
}

async function request<T>(path: string, init: RequestInit = {}, timeout = 45_000): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { ...init, signal: AbortSignal.timeout(timeout), headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers } });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'TimeoutError') throw new ApiError('The request timed out. Your saved research is unchanged; you can retry this action.', 0);
    throw new ApiError('Could not connect to EvidenceForge. Check that the backend is running on port 8000, then retry.', 0);
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try { const body = await response.json() as { detail?: string }; if (body.detail) detail = body.detail; } catch { /* keep HTTP fallback */ }
    throw new ApiError(detail, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

const json = (method: string, body?: unknown): RequestInit => ({ method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
const research = (id: string) => `/api/research/${encodeURIComponent(id)}`;

export const api = {
  listResearch: () => request<ResearchSession[]>('/api/research'),
  getResearch: (id: string) => request<ResearchSession>(research(id)),
  createResearch: (body: { title?: string; research_question: string; objective?: string; scope?: string; researcher_name?: string }) => request<ResearchSession>('/api/research', json('POST', body)),
  generatePlan: (id: string) => request<ResearchSession>(`${research(id)}/plan`, json('POST', {}), 120_000),
  savePlan: (id: string, tasks: Task[]) => request<ResearchSession>(`${research(id)}/plan`, json('PUT', { tasks })),
  approvePlan: (id: string) => request<ResearchSession>(`${research(id)}/plan/approve`, json('POST', {})),
  startRetrieval: (id: string) => request<ResearchSession>(`${research(id)}/retrieval`, json('POST', {}), 90_000),
  decideSource: (id: string, sourceId: string, decision: string, reason?: string) => request<ResearchSession>(`${research(id)}/sources/${encodeURIComponent(sourceId)}/decision`, json('PUT', { decision, ...(reason ? { reason } : {}) })),
  additionalSources: (id: string, taskId: string) => request<ResearchSession>(`${research(id)}/sources/additional/${encodeURIComponent(taskId)}`, json('POST', {}), 90_000),
  approveSources: (id: string) => request<ResearchSession>(`${research(id)}/sources/approve`, json('POST', {})),
  runEvidence: (id: string) => request<ResearchSession>(`${research(id)}/evidence/run`, json('POST', {}), 240_000),
  getEvidence: (id: string) => request<{ status: string; evidence: EvidenceItem[]; comparisons: ComparisonGroup[]; task_coverage: import('./types').Coverage[]; coverage_basis: 'human_approved_evidence' | 'pre_review_estimate'; llm_calls: number }>(`${research(id)}/evidence`),
  decideEvidence: (id: string, evidenceId: string, decision: string, reason?: string, confirmLowConfidence = false) => request(`${research(id)}/evidence/${encodeURIComponent(evidenceId)}/decision`, json('PUT', { decision, ...(reason ? { reason } : {}), confirm_low_confidence: confirmLowConfidence })),
  decideComparison: (id: string, comparisonId: string, decision: string, reason?: string) => request(`${research(id)}/evidence/comparisons/${encodeURIComponent(comparisonId)}/decision`, json('PUT', { decision, ...(reason ? { reason } : {}) })),
  approveEvidence: (id: string) => request<ResearchSession>(`${research(id)}/evidence/approve`, json('POST', {})),
  saveInstructions: (id: string, body: ReportInstructions) => request(`${research(id)}/report-instructions`, json('PUT', body)),
  generateDraft: (id: string) => request<ResearchSession>(`${research(id)}/report/draft`, json('POST', {}), 120_000),
  regenerateDraft: (id: string) => request<ResearchSession>(`${research(id)}/report/regenerate`, json('POST', {}), 120_000),
  getDraft: (id: string) => request<{ status: string; instructions: ReportInstructions; draft: Report; markdown_preview: string; llm_calls: number }>(`${research(id)}/report/draft`),
  editDraft: (id: string, body: unknown) => request<{ draft: Report; markdown_preview: string }>(`${research(id)}/report/draft`, json('PUT', body)),
  reviewDraft: (id: string, body: { decision: string; statement_ids?: string[]; section_names?: string[]; reason?: string }) => request(`${research(id)}/report/draft/review`, json('PUT', body)),
  approveReport: (id: string) => request<ResearchSession>(`${research(id)}/report/approve`, json('POST', {})),
  getFinalReport: (id: string) => request<{ status: string; report: Report }>(`${research(id)}/report/final`),
  downloadReport: async (id: string) => {
    const response = await fetch(`${research(id)}/report/download`, { signal: AbortSignal.timeout(30_000) });
    if (!response.ok) throw new ApiError('Could not download the approved report.', response.status);
    return response.blob();
  },
};

