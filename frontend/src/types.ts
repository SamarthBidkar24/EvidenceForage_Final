export type Status =
  | 'draft' | 'plan_review' | 'approved' | 'source_review' | 'ready_for_evidence'
  | 'waiting_for_evidence_review' | 'ready_for_report_instructions'
  | 'waiting_for_draft_review' | 'report_approved';

export interface Task {
  task_id: string;
  research_objective: string;
  search_query: string;
  expected_evidence: string;
}

export interface AuditEvent { id: number; event_type: string; details: Record<string, unknown>; created_at: string }

export interface ChunkAssociation {
  task_id: string;
  chunks: Array<{ chunk_id: string; content: string; similarity_score: number | null; bm25_score?: number | null; rrf_score?: number; semantic_rank?: number | null; bm25_rank?: number | null; search_query: string; section_name?: string | null; page_start?: number | null; page_end?: number | null; content_availability?: 'abstract' | 'full_text' }>;
}

export interface ResearchSource {
  document_id: string; title: string; authors: string[]; source_url: string; publication_date: string | null;
  pdf_url?: string | null; content_availability?: 'abstract' | 'full_text';
  collection_date: string; publisher: string; document_type: string; original_content: string;
  credibility: { label: string; criteria: Record<string, unknown>; interpretation?: string };
  decision: 'pending' | 'accepted' | 'rejected' | 'low_confidence'; rejection_reason?: string | null;
  task_associations: ChunkAssociation[];
}

export interface EvidenceItem {
  evidence_id: string; research_task_id: string; source_id: string; chunk_id: string; claim: string;
  supporting_quotation: string; relevant_context: string; confidence_level: string; confidence_explanation: string;
  source_confidence: string; validation_status: 'verified' | 'needs_human_review' | 'unsupported'; validation_explanation: string;
  support_references: Array<{ source_id: string; chunk_id: string; supporting_quotation: string; source_decision: string }>;
  review: { decision: 'pending' | 'accepted' | 'rejected'; reason?: string | null; confirmed_low_confidence: boolean };
  source_details?: Array<ResearchSource | null>;
}

export interface EvidenceComparison {
  comparison_id: string; evidence_ids: string[];
  classification: 'supporting_agreement' | 'direct_contradiction' | 'different_context_or_assumptions' | 'insufficient_evidence';
  explanation: string; methodology_differences: string;
  review_decision: 'pending' | 'retained' | 'not_relevant'; review_reason?: string | null;
}

export interface ComparisonGroup { research_task_id: string; evidence_ids: string[]; evidence_count: number; comparisons: EvidenceComparison[]; insufficient_evidence?: boolean }
export interface Coverage { research_task_id: string; evidence_count: number; verified_evidence_count: number; distinct_verified_sources: number; required_distinct_verified_sources?: number; coverage_status?: 'no_supporting_evidence' | 'partial' | 'sufficient'; sufficient_evidence: boolean }

export interface Citation {
  citation_number: number; evidence_id: string; source_id: string; supporting_quotation: string;
  source_title: string; authors: string[]; publication_date: string | null; source_url: string;
  pdf_url?: string | null; section_name?: string | null; page_start?: number | null; page_end?: number | null; content_availability?: 'abstract' | 'full_text';
}

export interface ReportStatement {
  statement_id: string; text: string; evidence_ids: string[]; citations: Array<{ citation_number: number; evidence_id: string; source_id: string }>;
  statement_type?: 'reported_finding' | 'evidence_synthesis';
  human_review_required?: boolean; human_review_decision?: string; human_review_reason?: string;
}
export interface TaskReport { research_task_id: string; research_objective: string; findings: ReportStatement[]; coverage_gap: boolean; coverage_status?: string; gap_disclosure: string | null }
export interface ComparisonReport extends ReportStatement { comparison_id: string; relationship: string }
export interface Report {
  title: string; version: number; section_count: number; executive_summary: ReportStatement[]; objective_scope: string;
  methodology: string; key_findings: TaskReport[]; comparison_discussion: ComparisonReport[];
  conclusions: ReportStatement[]; limitations: ReportStatement[]; workflow_disclosures?: string[]; unanswered_questions: string[];
  references: Citation[]; citation_integrity: { valid: boolean; failures: string[]; semantic_support_verified: boolean };
  review_required_sections?: string[]; section_review_decisions?: Record<string, { decision: string; reason?: string }>;
  markdown?: string; approved_at?: string;
}

export interface ResearchSession {
  id: string; title: string; research_question: string; objective: string; scope: string; researcher_name: string;
  status: Status; original_plan: { tasks: Task[] } | null; approved_plan: { tasks: Task[] } | null;
  workflow_data: {
    plan_draft?: { tasks: Task[] };
    source_review?: { review_approved: boolean; sources: ResearchSource[] };
    evidence_pipeline?: {
      extraction?: { items: EvidenceItem[] };
      comparison?: { groups: ComparisonGroup[] };
      critic?: { task_coverage: Coverage[] };
      coverage_gaps?: Coverage[];
      accepted_evidence_ids?: string[];
      review_approved?: boolean;
    };
    reporting?: {
      instructions?: ReportInstructions;
      original_draft?: Report;
      latest_draft?: Report;
      latest_reviewed_draft?: Report;
      final_report?: Report;
      draft_history?: Report[];
      llm_calls?: number;
    };
  };
  created_at: string; updated_at: string; audit_events?: AuditEvent[];
}

export interface ReportInstructions {
  title: string | null; intended_audience: string; preferred_format: string; required_depth: string;
  focus_areas: string[]; presentation_instructions: string;
}

