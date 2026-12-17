import { supabase } from "./supabase";

function resolveApiBase(): string {
  const configured = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
  if (configured) {
    const normalized = configured.replace(/\/+$/, "");
    return normalized.endsWith("/api/v1") ? normalized : `${normalized}/api/v1`;
  }
  if (import.meta.env.DEV) {
    return "http://127.0.0.1:8000/api/v1";
  }
  console.error(
    "[Z-Brain] VITE_API_BASE_URL is not configured for production. Falling back to /api/v1."
  );
  return "/api/v1";
}

export const API_BASE = resolveApiBase();

export type MemberRole = "owner" | "admin" | "editor" | "reviewer" | "viewer";

export interface UserProfile {
  id: string;
  email: string;
  full_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  role: MemberRole;
  created_at: string;
  updated_at: string;
}

export interface OrgMember {
  id: string;
  org_id: string;
  user_id: string;
  email: string;
  full_name: string | null;
  role: MemberRole;
  created_at: string;
}

export interface OrgInvitation {
  id: string;
  org_id: string;
  org_name: string | null;
  email: string;
  role: MemberRole;
  status: "pending" | "accepted" | "revoked" | "expired";
  invited_by: string | null;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
  invite_url?: string | null;
}

export interface AuditLogEntry {
  id: string;
  org_id: string;
  actor_id: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export type DocumentSourceType =
  | "upload"
  | "url"
  | "email"
  | "wiki"
  | "policy"
  | "minutes"
  | "contract"
  | "other";

export type DocumentStatus = "pending" | "processing" | "ready" | "failed" | "archived";

export interface DocumentVersionSummary {
  id: string;
  document_id: string;
  version_number: number;
  content_sha256: string;
  mime_type: string | null;
  byte_size: number | null;
  storage_path: string | null;
  valid_from: string;
  valid_until: string | null;
  created_by: string | null;
  created_at: string;
  chunk_count: number;
}

export interface DocumentChunk {
  id: string;
  document_version_id: string;
  chunk_index: number;
  content: string;
  token_count: number | null;
  char_start: number | null;
  char_end: number | null;
  page_number: number | null;
}

export interface IngestionJob {
  id: string;
  org_id: string;
  document_id: string | null;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  org_id: string;
  title: string;
  source_type: DocumentSourceType;
  source_uri: string | null;
  content_sha256: string;
  status: DocumentStatus;
  current_version_id: string | null;
  version_count: number;
  ingested_at: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface OCRMetadata {
  extraction_method: string;
  ocr_provider: string;
  average_confidence: number;
  requires_verification: boolean;
  verified_by_human: boolean;
  verified_by?: string | null;
  low_confidence_pages: number[];
  unreadable_pages: number[];
  warnings: string[];
}

export interface DocumentDetail extends DocumentSummary {
  extracted_text: string | null;
  ocr_metadata?: OCRMetadata | null;
  current_version: DocumentVersionSummary | null;
  versions: DocumentVersionSummary[];
  chunks: DocumentChunk[];
  jobs: IngestionJob[];
}

export interface DocumentUploadResponse {
  duplicate: boolean;
  duplicate_reason: string | null;
  document: DocumentSummary;
  version: DocumentVersionSummary;
  job: IngestionJob;
  ocr_metadata?: OCRMetadata | null;
}

export type ClaimLifecycleStatus =
  | "draft"
  | "proposed"
  | "under_review"
  | "verified"
  | "active"
  | "disputed"
  | "superseded"
  | "retired"
  | "expired";

export type ClaimKind =
  | "fact"
  | "policy"
  | "decision"
  | "metric"
  | "assumption"
  | "obligation";

export interface EvidenceSpan {
  id: string;
  claim_version_id: string;
  document_version_id: string;
  document_id: string | null;
  document_title: string | null;
  chunk_id: string | null;
  char_start: number;
  char_end: number;
  excerpt: string;
  excerpt_sha256: string;
  locator: string | null;
  integrity_ok: boolean;
}

export interface ClaimVersion {
  id: string;
  claim_id: string;
  version_number: number;
  statement: string;
  claim_kind: ClaimKind;
  confidence: number;
  subject: string | null;
  predicate: string | null;
  value: string | null;
  unit: string | null;
  condition_scope: string | null;
  effective_date: string | null;
  owner_id: string | null;
  valid_from: string;
  valid_until: string | null;
  supersedes_version_id: string | null;
  created_by: string | null;
  created_at: string;
}

export interface ClaimLifecycleEvent {
  id: string;
  claim_id: string;
  from_status: ClaimLifecycleStatus | null;
  to_status: ClaimLifecycleStatus;
  reason: string | null;
  actor_id: string | null;
  occurred_at: string;
}

export interface ClaimSummary {
  id: string;
  org_id: string;
  claim_key: string;
  lifecycle_status: ClaimLifecycleStatus;
  current_version_id: string | null;
  statement: string | null;
  claim_kind: ClaimKind | null;
  confidence: number | null;
  subject: string | null;
  predicate: string | null;
  value: string | null;
  unit: string | null;
  condition_scope: string | null;
  effective_date: string | null;
  version_count: number;
  created_at: string;
  updated_at: string;
}

export interface ClaimDetail extends ClaimSummary {
  current_version: ClaimVersion | null;
  versions: ClaimVersion[];
  evidence_spans: EvidenceSpan[];
  lifecycle_events: ClaimLifecycleEvent[];
  allowed_transitions: ClaimLifecycleStatus[];
}

export interface ClaimExtractResponse {
  document_id: string;
  document_version_id: string;
  extracted_count: number;
  skipped_duplicates: number;
  claims: ClaimSummary[];
}

export type ContradictionType = "numerical" | "temporal" | "authority" | "process";
export type ContradictionSeverity = "low" | "medium" | "high" | "critical";
export type ContradictionStatus = "open" | "reviewing" | "confirmed" | "dismissed" | "resolved";
export type ReviewDecision = "confirm" | "dismiss" | "needs_more_evidence" | "defer";

export interface ContradictionClaimSide {
  claim_id: string;
  claim_key: string;
  lifecycle_status: ClaimLifecycleStatus;
  claim_version_id: string;
  version_number: number;
  statement: string;
  subject: string | null;
  predicate: string | null;
  value: string | null;
  unit: string | null;
  condition_scope: string | null;
  effective_date: string | null;
  confidence: number;
  evidence_spans: EvidenceSpan[];
}

export interface ContradictionReview {
  id: string;
  contradiction_id: string;
  reviewer_id: string;
  reviewer_email: string | null;
  decision: ReviewDecision;
  notes: string | null;
  created_at: string;
}

export interface ContradictionSummary {
  id: string;
  org_id: string;
  claim_version_a_id: string;
  claim_version_b_id: string;
  claim_a_key: string;
  claim_a_statement: string;
  claim_b_key: string;
  claim_b_statement: string;
  contradiction_type: ContradictionType | null;
  severity: ContradictionSeverity;
  status: ContradictionStatus;
  detection_method: string;
  confidence: number | null;
  nli_score: number | null;
  description: string;
  detected_at: string;
}

export interface ContradictionDetail extends ContradictionSummary {
  claim_a: ContradictionClaimSide;
  claim_b: ContradictionClaimSide;
  reviews: ContradictionReview[];
}

export interface ContradictionScanResponse {
  scanned_claims: number;
  newly_detected: number;
  findings: ContradictionSummary[];
}

export interface AnswerCitation {
  claim_id: string;
  claim_key: string;
  claim_version_id: string;
  statement: string;
  lifecycle_status: ClaimLifecycleStatus;
  evidence_status: "verified" | "disputed" | "outdated" | "unverified";
  confidence: number;
  is_disputed: boolean;
  evidence_span_id: string | null;
  document_id: string | null;
  document_title: string | null;
  locator: string | null;
  excerpt: string | null;
  integrity_ok: boolean | null;
}

export interface RelevantContradiction {
  id: string;
  claim_a_key: string;
  claim_a_statement: string;
  claim_b_key: string;
  claim_b_statement: string;
  contradiction_type: string | null;
  severity: string;
  status: string;
  description: string;
}

export interface KnowledgeAnswer {
  query_id: string;
  answer_id: string;
  question_text: string;
  as_of: string;
  answer_text: string;
  confidence: number;
  has_disputes: boolean;
  insufficient_evidence: boolean;
  evidence_summary: "verified" | "disputed" | "partial_unverified" | "insufficient_evidence";
  citations: AnswerCitation[];
  contradictions: RelevantContradiction[];
  created_at: string;
}

export type DependencyType =
  | "depends_on"
  | "derived_from"
  | "impacts"
  | "constrains"
  | "implements";

export interface DependencyEdge {
  id: string;
  from_claim_id: string;
  from_claim_key: string;
  to_claim_id: string;
  to_claim_key: string;
  dependency_type: DependencyType;
  notes: string | null;
  created_at: string;
}

export interface ImpactedClaimItem {
  claim_id: string;
  claim_key: string;
  statement: string | null;
  lifecycle_status: string;
  impact_level: "direct" | "indirect" | "potential";
  confirmed: boolean;
  depth: number;
  via_type: DependencyType | null;
  explanation: string;
  owner_email: string | null;
  owner_name: string | null;
}

export interface ImpactedDocumentItem {
  document_id: string;
  title: string;
  source_type: string;
  relation_reason: string;
}

export interface ImpactedContradictionItem {
  contradiction_id: string;
  claim_a_key: string;
  claim_b_key: string;
  contradiction_type: string | null;
  severity: string;
  status: string;
  description: string;
}

export interface BlastRadiusAnalysis {
  root_claim_id: string;
  root_claim_key: string;
  root_statement: string | null;
  root_lifecycle_status: string;
  max_depth: number;
  impacted_claims: ImpactedClaimItem[];
  edges: DependencyEdge[];
  impacted_documents: ImpactedDocumentItem[];
  related_contradictions: ImpactedContradictionItem[];
  responsible_owners: string[];
}

export type DecisionType = "policy" | "operational" | "exception" | "investment";
export type DecisionStatus = "proposed" | "approved" | "rejected" | "reversed" | "expired";
export type DecisionEntityType = "claim" | "document" | "contradiction" | "simulation";
export type DecisionRelation =
  | "based_on"
  | "implements"
  | "supersedes"
  | "conflicts_with"
  | "simulated_by";

export interface DecisionLink {
  id: string;
  decision_id: string;
  entity_type: DecisionEntityType;
  entity_id: string;
  relation: DecisionRelation;
  entity_label: string | null;
  created_at: string;
}

export interface Decision {
  id: string;
  org_id: string;
  title: string;
  rationale: string | null;
  decision_type: DecisionType;
  status: DecisionStatus;
  decided_at: string | null;
  decided_by: string | null;
  decided_by_email: string | null;
  created_at: string;
  updated_at: string;
  links: DecisionLink[];
}

export interface LineageClaimItem {
  claim_id: string;
  claim_key: string;
  statement: string | null;
  lifecycle_status: string;
  relation: DecisionRelation;
  stance: "supporting" | "opposing";
  is_disputed: boolean;
  changed_since_decision: boolean;
  evidence_excerpts: string[];
}

export interface LineageDocumentItem {
  document_id: string;
  title: string;
  status: string;
  relation: DecisionRelation;
  stance: string;
  changed_since_decision: boolean;
}

export interface LineageContradictionItem {
  contradiction_id: string;
  claim_a_key: string;
  claim_b_key: string;
  contradiction_type: string | null;
  status: string;
  description: string;
  relation: DecisionRelation;
  reviews: {
    reviewer_email: string | null;
    decision: string;
    notes: string | null;
    created_at: string;
  }[];
}

export interface DecisionLineage {
  decision: Decision;
  supporting_claims: LineageClaimItem[];
  opposing_claims: LineageClaimItem[];
  documents: LineageDocumentItem[];
  contradictions: LineageContradictionItem[];
  has_outdated_or_disputed_evidence: boolean;
  timeline: {
    action: string;
    actor_email: string | null;
    metadata: Record<string, unknown>;
    created_at: string;
  }[];
}

export interface HistoricalClaimItem {
  claim_id: string;
  claim_key: string;
  claim_version_id: string;
  version_number: number;
  statement: string;
  claim_kind: string;
  historical_status: string;
  confidence: number;
  subject: string | null;
  predicate: string | null;
  value: string | null;
  unit: string | null;
  condition_scope: string | null;
  effective_date: string | null;
  uploaded_at: string | null;
  discovered_at: string;
  version_created_at: string;
  valid_from: string;
  valid_until: string | null;
  document_id: string | null;
  document_title: string | null;
  evidence_excerpt: string | null;
  changed_after_as_of: boolean;
}

export interface HistoricalDocumentItem {
  document_id: string;
  document_version_id: string;
  title: string;
  version_number: number;
  source_type: string;
  content_sha256: string;
  uploaded_at: string;
  valid_from: string;
  valid_until: string | null;
}

export interface TimeMachineSnapshot {
  as_of: string;
  claim_count: number;
  document_count: number;
  changed_after_count: number;
  claims: HistoricalClaimItem[];
  documents: HistoricalDocumentItem[];
}

export interface ClaimDiffItem {
  claim_id: string;
  claim_key: string;
  change_type: "added" | "modified" | "retired_or_expired";
  from_statement: string | null;
  to_statement: string | null;
  from_status: string | null;
  to_status: string | null;
  from_version_number: number | null;
  to_version_number: number | null;
}

export interface TimeMachineCompare {
  from_ts: string;
  to_ts: string;
  added_claims: ClaimDiffItem[];
  modified_claims: ClaimDiffItem[];
  retired_or_expired_claims: ClaimDiffItem[];
  new_document_versions: HistoricalDocumentItem[];
}

export type SimulationStatus = "draft" | "running" | "completed" | "failed" | "archived";
export type SimulationAction =
  | "add_claim"
  | "modify_claim"
  | "retire_claim"
  | "add_dependency"
  | "remove_dependency";

export interface SimulationSummary {
  id: string;
  org_id: string;
  name: string;
  description: string | null;
  status: SimulationStatus;
  baseline_as_of: string;
  created_at: string;
  completed_at: string | null;
  change_count: number;
  impact_count: number;
}

export interface SimulationChangeItem {
  id: string;
  action: SimulationAction;
  claim_id: string | null;
  claim_key: string | null;
  current_statement: string | null;
  current_value: string | null;
  current_unit: string | null;
  payload: Record<string, string | null>;
  sort_order: number;
}

export interface SimulationImpactItem {
  id: string;
  affected_claim_id: string | null;
  affected_claim_key: string | null;
  affected_decision_id: string | null;
  affected_decision_title: string | null;
  impact_severity: string;
  explanation: string;
  is_ai_suggestion: boolean;
}

export interface SimulationDetail extends SimulationSummary {
  changes: SimulationChangeItem[];
  deterministic_impacts: SimulationImpactItem[];
  ai_suggestions: SimulationImpactItem[];
  impacted_documents: string[];
}

export type IntegrityStatus = "verified" | "failed" | "missing" | "needs_reverification";

export interface EvidenceIntegrityItem {
  span_id: string;
  claim_id: string;
  claim_key: string;
  claim_version_id: string;
  document_id: string;
  document_title: string;
  document_version_id: string;
  version_number: number;
  is_current_document_version: boolean;
  char_start: number;
  char_end: number;
  excerpt: string;
  excerpt_sha256: string;
  locator: string | null;
  stored_integrity_ok: boolean;
  computed_integrity_ok: boolean;
  status: IntegrityStatus;
  reason: string;
}

export interface EvidenceIntegrityReport {
  total_spans: number;
  verified_count: number;
  failed_count: number;
  missing_count: number;
  needs_reverification_count: number;
  items: EvidenceIntegrityItem[];
  history: {
    id: string;
    action: string;
    actor_email: string | null;
    metadata: Record<string, unknown>;
    created_at: string;
  }[];
}

export type FeedbackTargetType = "answer" | "claim" | "contradiction" | "citation" | "interview";
export type FeedbackStatus =
  | "pending"
  | "assigned"
  | "accepted"
  | "dismissed"
  | "corrected"
  | "approved";

export interface FeedbackItem {
  id: string;
  org_id: string;
  target_type: FeedbackTargetType;
  target_id: string;
  target_label: string | null;
  status: FeedbackStatus;
  rating: number | null;
  is_helpful: boolean | null;
  is_false_positive: boolean;
  correction_text: string | null;
  proposed_value: string | null;
  proposed_unit: string | null;
  comment: string | null;
  created_by: string | null;
  created_by_email: string | null;
  assigned_to: string | null;
  assigned_to_email: string | null;
  created_at: string;
  history: {
    action: string;
    actor_email: string | null;
    metadata: Record<string, unknown>;
    created_at: string;
  }[];
}

export interface FeedbackAnalytics {
  total_feedback: number;
  pending_count: number;
  accepted_count: number;
  dismissed_count: number;
  corrected_count: number;
  approved_count: number;
  false_positive_count: number;
  by_target_type: Record<string, number>;
  recommendations: { area: string; signal: string; recommendation: string }[];
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (session?.access_token) {
    headers.set("Authorization", `Bearer ${session.access_token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (res.status === 204) {
    return undefined as T;
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(res.status, body.detail || `Request failed (${res.status})`);
  }
  return body as T;
}

export type DebtCategory =
  | "stale_knowledge"
  | "unverified_knowledge"
  | "contradictory_knowledge"
  | "low_confidence"
  | "ownership_review"
  | "documentation_gap";

export type DebtSeverity = "low" | "medium" | "high" | "critical";
export type DebtStatus = "open" | "in_progress" | "blocked" | "resolved";

export interface DebtAuditEntry {
  action: string;
  actor_email: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface KnowledgeDebtItem {
  id: string;
  org_id: string;
  category: DebtCategory;
  debt_type: string;
  title: string;
  reason: string;
  recommended_action: string;
  severity: DebtSeverity;
  status: DebtStatus;
  severity_weight: number;
  claim_id: string | null;
  claim_key: string | null;
  subject: string | null;
  document_id: string | null;
  document_title: string | null;
  document_version_number: number | null;
  contradiction_id: string | null;
  gap_id: string | null;
  assigned_to: string | null;
  assigned_to_email: string | null;
  evidence_excerpt: string | null;
  detected_at: string;
  resolved_at: string | null;
  history: DebtAuditEntry[];
}

export interface DebtCategoryBreakdown {
  category: DebtCategory;
  label: string;
  open_count: number;
  resolved_count: number;
  weighted_points: number;
  share_pct: number;
  rule_summary: string;
}

export interface DebtDistributionItem {
  label: string;
  open_count: number;
  weighted_points: number;
}

export interface DebtSnapshot {
  id: string;
  captured_at: string;
  overall_score: number;
  score_breakdown: Record<string, unknown>;
  open_contradiction_count: number;
  stale_claim_count: number;
  missing_evidence_count: number;
  coverage_gap_count: number;
  undocumented_decision_count: number;
  expired_policy_count: number;
  notes: string | null;
}

export interface KnowledgeDebtSummary {
  org_id: string;
  has_knowledge_records: boolean;
  overall_score: number;
  health_band: string;
  raw_weighted_points: number;
  total_open_items: number;
  total_resolved_items: number;
  affected_claims_count: number;
  critical_count: number;
  high_count: number;
  stale_claims_count: number;
  verified_claims_count: number;
  previous_score: number | null;
  score_delta: number | null;
  has_historical_comparison: boolean;
  methodology_summary: string;
  severity_thresholds: Record<string, string>;
  categories: DebtCategoryBreakdown[];
  by_document: DebtDistributionItem[];
  by_subject: DebtDistributionItem[];
}

export interface KnowledgeDebtListResponse {
  items: KnowledgeDebtItem[];
  total: number;
  limit: number;
  offset: number;
}

export type GapCategory =
  | "missing_process"
  | "missing_decision"
  | "missing_policy"
  | "missing_ownership"
  | "missing_operational"
  | "contradiction_gap";

export type InterviewType =
  | "process_discovery"
  | "policy_clarification"
  | "decision_explanation"
  | "operational_capture"
  | "ownership_clarification"
  | "contradiction_resolution";

export type InterviewStatus = "draft" | "scheduled" | "in_progress" | "completed" | "cancelled";
export type QuestionStatus = "unanswered" | "answered" | "skipped" | "needs_followup";

export interface KnowledgeGap {
  id: string;
  org_id: string;
  title: string;
  description: string | null;
  category: GapCategory;
  severity: DebtSeverity;
  priority_score: number;
  reason: string;
  business_impact: string;
  status: "open" | "in_progress" | "blocked" | "resolved";
  affected_refs: string[];
  recommended_questions: string[];
  suggested_participants: string[];
  interview_count: number;
  approved_claims_count: number;
  created_at: string;
}

export interface InterviewResponseItem {
  id: string;
  question_id: string;
  answer_text: string;
  notes: string | null;
  supporting_document_id: string | null;
  captured_claim_id: string | null;
  responder_id: string | null;
  responder_email: string | null;
  created_at: string;
}

export interface InterviewQuestionItem {
  id: string;
  interview_id: string;
  gap_id: string | null;
  prompt: string;
  sort_order: number;
  is_ai_generated: boolean;
  status: QuestionStatus;
  responses: InterviewResponseItem[];
  created_at: string;
}

export interface CandidateClaimItem {
  candidate_id: string;
  statement: string;
  claim_kind: string;
  subject: string | null;
  predicate: string | null;
  value: string | null;
  unit: string | null;
  confidence: number;
  source_question_id: string;
  source_response_id: string;
  source_excerpt: string;
  duplicate_warning: string | null;
  contradiction_warning: string | null;
  status: string;
  created_claim_id: string | null;
}

export interface InterviewDetail {
  id: string;
  org_id: string;
  gap_id: string | null;
  gap_title: string | null;
  title: string;
  description: string | null;
  interview_type: InterviewType;
  priority: DebtSeverity;
  status: InterviewStatus;
  interviewer_id: string | null;
  interviewer_email: string | null;
  interviewee_id: string | null;
  interviewee_email: string | null;
  scheduled_at: string | null;
  completed_at: string | null;
  created_at: string;
  questions: InterviewQuestionItem[];
  candidates: CandidateClaimItem[];
}

export interface GapInterviewMetrics {
  total_gaps: number;
  open_gaps: number;
  resolved_gaps: number;
  critical_high_gaps: number;
  by_category: Record<string, number>;
  total_interviews: number;
  scheduled_interviews: number;
  completed_interviews: number;
  incomplete_interviews: number;
  questions_answered: number;
  questions_followup: number;
  claims_extracted: number;
  claims_approved: number;
}

export const api = {
  getMe: () => request<UserProfile>("/auth/me"),
  updateMe: (full_name: string) =>
    request<UserProfile>("/auth/me", {
      method: "PATCH",
      body: JSON.stringify({ full_name }),
    }),
  listOrgs: () => request<Organization[]>("/orgs"),
  createOrg: (payload: { name: string; slug: string; description?: string }) =>
    request<Organization>("/orgs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateOrg: (orgId: string, payload: { name?: string; description?: string }) =>
    request<Organization>(`/orgs/${orgId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  listMembers: (orgId: string) => request<OrgMember[]>(`/orgs/${orgId}/members`),
  updateMemberRole: (orgId: string, memberId: string, role: MemberRole) =>
    request<OrgMember>(`/orgs/${orgId}/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),
  removeMember: (orgId: string, memberId: string) =>
    request<void>(`/orgs/${orgId}/members/${memberId}`, { method: "DELETE" }),
  listInvitations: (orgId: string) =>
    request<OrgInvitation[]>(`/orgs/${orgId}/invitations`),
  createInvitation: (orgId: string, payload: { email: string; role: MemberRole }) =>
    request<OrgInvitation>(`/orgs/${orgId}/invitations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  revokeInvitation: (orgId: string, invitationId: string) =>
    request<void>(`/orgs/${orgId}/invitations/${invitationId}`, {
      method: "DELETE",
    }),
  listMyInvitations: () => request<OrgInvitation[]>("/invitations/mine"),
  acceptInvitation: (token: string) =>
    request<Organization>("/invitations/accept", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  listAuditLogs: (orgId: string, limit = 50) =>
    request<AuditLogEntry[]>(`/orgs/${orgId}/audit-logs?limit=${limit}`),
  listDocuments: (
    orgId: string,
    params?: { search?: string; status?: string; source_type?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.status) qs.set("status", params.status);
    if (params?.source_type) qs.set("source_type", params.source_type);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<DocumentSummary[]>(`/orgs/${orgId}/documents${suffix}`);
  },
  getDocument: (orgId: string, docId: string) =>
    request<DocumentDetail>(`/orgs/${orgId}/documents/${docId}`),
  uploadDocument: (
    orgId: string,
    file: File,
    opts?: { title?: string; source_type?: DocumentSourceType; document_id?: string }
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (opts?.title) form.append("title", opts.title);
    if (opts?.source_type) form.append("source_type", opts.source_type);
    if (opts?.document_id) form.append("document_id", opts.document_id);
    return request<DocumentUploadResponse>(`/orgs/${orgId}/documents/upload`, {
      method: "POST",
      body: form,
    });
  },
  reprocessDocument: (orgId: string, docId: string) =>
    request<DocumentDetail>(`/orgs/${orgId}/documents/${docId}/reprocess`, {
      method: "POST",
    }),
  verifyOcrDocument: (orgId: string, docId: string, correctedText: string, notes?: string) =>
    request<DocumentDetail>(`/orgs/${orgId}/documents/${docId}/verify-ocr`, {
      method: "POST",
      body: JSON.stringify({ corrected_text: correctedText, notes }),
    }),
  listClaims: (
    orgId: string,
    params?: { search?: string; status?: string; kind?: string; min_confidence?: number }
  ) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.status) qs.set("status", params.status);
    if (params?.kind) qs.set("kind", params.kind);
    if (params?.min_confidence !== undefined) qs.set("min_confidence", String(params.min_confidence));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ClaimSummary[]>(`/orgs/${orgId}/claims${suffix}`);
  },
  getClaim: (orgId: string, claimId: string) =>
    request<ClaimDetail>(`/orgs/${orgId}/claims/${claimId}`),
  extractClaimsFromDocument: (orgId: string, docId: string) =>
    request<ClaimExtractResponse>(`/orgs/${orgId}/claims/extract/${docId}`, {
      method: "POST",
    }),
  createClaimVersion: (
    orgId: string,
    claimId: string,
    payload: {
      statement: string;
      claim_kind: ClaimKind;
      confidence: number;
      subject?: string;
      predicate?: string;
      value?: string;
      unit?: string;
      condition_scope?: string;
      effective_date?: string;
    }
  ) =>
    request<ClaimDetail>(`/orgs/${orgId}/claims/${claimId}/versions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  transitionClaim: (
    orgId: string,
    claimId: string,
    payload: { to_status: ClaimLifecycleStatus; reason?: string }
  ) =>
    request<ClaimDetail>(`/orgs/${orgId}/claims/${claimId}/transition`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listContradictions: (
    orgId: string,
    params?: { status?: string; severity?: string; contradiction_type?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.contradiction_type) qs.set("contradiction_type", params.contradiction_type);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ContradictionSummary[]>(`/orgs/${orgId}/contradictions${suffix}`);
  },
  getContradiction: (orgId: string, contradictionId: string) =>
    request<ContradictionDetail>(`/orgs/${orgId}/contradictions/${contradictionId}`),
  scanContradictions: (orgId: string) =>
    request<ContradictionScanResponse>(`/orgs/${orgId}/contradictions/scan`, {
      method: "POST",
    }),
  reviewContradiction: (
    orgId: string,
    contradictionId: string,
    payload: { decision: ReviewDecision; notes?: string; resolve?: boolean }
  ) =>
    request<ContradictionDetail>(`/orgs/${orgId}/contradictions/${contradictionId}/review`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAnswers: (orgId: string, limit = 25) =>
    request<KnowledgeAnswer[]>(`/orgs/${orgId}/answers?limit=${limit}`),
  askQuestion: (orgId: string, payload: { question: string; as_of?: string }) =>
    request<KnowledgeAnswer>(`/orgs/${orgId}/answers/ask`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  analyzeBlastRadius: (orgId: string, claimId: string, maxDepth = 8) =>
    request<BlastRadiusAnalysis>(`/orgs/${orgId}/blast-radius/claims/${claimId}?max_depth=${maxDepth}`),
  createDependency: (
    orgId: string,
    payload: {
      from_claim_id: string;
      to_claim_id: string;
      dependency_type: DependencyType;
      notes?: string;
    }
  ) =>
    request<DependencyEdge>(`/orgs/${orgId}/blast-radius/dependencies`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteDependency: (orgId: string, depId: string) =>
    request<void>(`/orgs/${orgId}/blast-radius/dependencies/${depId}`, {
      method: "DELETE",
    }),
  listDecisions: (
    orgId: string,
    params?: { search?: string; status?: string; decision_type?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.status) qs.set("status", params.status);
    if (params?.decision_type) qs.set("decision_type", params.decision_type);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Decision[]>(`/orgs/${orgId}/decisions${suffix}`);
  },
  createDecision: (
    orgId: string,
    payload: {
      title: string;
      rationale?: string;
      decision_type: DecisionType;
      status: DecisionStatus;
    }
  ) =>
    request<Decision>(`/orgs/${orgId}/decisions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getDecisionLineage: (orgId: string, decisionId: string) =>
    request<DecisionLineage>(`/orgs/${orgId}/decisions/${decisionId}/lineage`),
  addDecisionLink: (
    orgId: string,
    decisionId: string,
    payload: {
      entity_type: DecisionEntityType;
      entity_id: string;
      relation: DecisionRelation;
    }
  ) =>
    request<Decision>(`/orgs/${orgId}/decisions/${decisionId}/links`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDecisionStatus: (orgId: string, decisionId: string, status: DecisionStatus) =>
    request<Decision>(`/orgs/${orgId}/decisions/${decisionId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  getTimeMachineSnapshot: (orgId: string, asOfIso: string) =>
    request<TimeMachineSnapshot>(
      `/orgs/${orgId}/time-machine/snapshot?as_of=${encodeURIComponent(asOfIso)}`
    ),
  compareTimeMachine: (orgId: string, fromIso: string, toIso: string) =>
    request<TimeMachineCompare>(
      `/orgs/${orgId}/time-machine/compare?from=${encodeURIComponent(fromIso)}&to=${encodeURIComponent(toIso)}`
    ),
  askTimeMachine: (orgId: string, payload: { question: string; as_of: string }) =>
    request<KnowledgeAnswer>(`/orgs/${orgId}/time-machine/ask`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listSimulations: (orgId: string) =>
    request<SimulationSummary[]>(`/orgs/${orgId}/simulations`),
  getSimulation: (orgId: string, simId: string) =>
    request<SimulationDetail>(`/orgs/${orgId}/simulations/${simId}`),
  createSimulation: (
    orgId: string,
    payload: {
      name: string;
      description?: string;
      changes: {
        action: SimulationAction;
        claim_id?: string;
        proposed_statement?: string;
        proposed_value?: string;
        proposed_unit?: string;
      }[];
    }
  ) =>
    request<SimulationDetail>(`/orgs/${orgId}/simulations`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runSimulation: (orgId: string, simId: string) =>
    request<SimulationDetail>(`/orgs/${orgId}/simulations/${simId}/run`, {
      method: "POST",
    }),
  approveSimulation: (
    orgId: string,
    simId: string,
    payload: { reason?: string; link_decision_id?: string }
  ) =>
    request<SimulationDetail>(`/orgs/${orgId}/simulations/${simId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  rejectSimulation: (orgId: string, simId: string, payload: { reason?: string }) =>
    request<SimulationDetail>(`/orgs/${orgId}/simulations/${simId}/reject`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getEvidenceIntegrity: (orgId: string) =>
    request<EvidenceIntegrityReport>(`/orgs/${orgId}/evidence/integrity`),
  verifyEvidenceIntegrity: (orgId: string) =>
    request<EvidenceIntegrityReport>(`/orgs/${orgId}/evidence/verify`, {
      method: "POST",
    }),
  reverifyEvidenceSpan: (orgId: string, spanId: string, realignToCurrent = false) =>
    request<EvidenceIntegrityItem>(`/orgs/${orgId}/evidence/${spanId}/reverify`, {
      method: "POST",
      body: JSON.stringify({ realign_to_current: realignToCurrent }),
    }),
  listFeedback: (
    orgId: string,
    params?: { status?: string; target_type?: string; search?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.target_type) qs.set("target_type", params.target_type);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<FeedbackItem[]>(`/orgs/${orgId}/feedback${suffix}`);
  },
  getFeedbackAnalytics: (orgId: string) =>
    request<FeedbackAnalytics>(`/orgs/${orgId}/feedback/analytics`),
  createFeedback: (
    orgId: string,
    payload: {
      target_type: FeedbackTargetType;
      target_id: string;
      rating?: number;
      is_helpful?: boolean;
      is_false_positive?: boolean;
      reason?: string;
      comment?: string;
      correction_text?: string;
      proposed_value?: string;
      proposed_unit?: string;
    }
  ) =>
    request<FeedbackItem>(`/orgs/${orgId}/feedback`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  assignFeedback: (orgId: string, feedbackId: string, assignee_user_id: string) =>
    request<FeedbackItem>(`/orgs/${orgId}/feedback/${feedbackId}/assign`, {
      method: "POST",
      body: JSON.stringify({ assignee_user_id }),
    }),
  reviewFeedback: (
    orgId: string,
    feedbackId: string,
    payload: {
      status: FeedbackStatus;
      notes?: string;
      correction_text?: string;
      proposed_value?: string;
      proposed_unit?: string;
    }
  ) =>
    request<FeedbackItem>(`/orgs/${orgId}/feedback/${feedbackId}/review`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  approveFeedbackCorrection: (orgId: string, feedbackId: string, notes?: string) =>
    request<FeedbackItem>(`/orgs/${orgId}/feedback/${feedbackId}/approve-correction`, {
      method: "POST",
      body: JSON.stringify({ notes }),
    }),
  getDebtSummary: (orgId: string) =>
    request<KnowledgeDebtSummary>(`/orgs/${orgId}/knowledge-debt/summary`),
  getDebtTrends: (orgId: string, limit = 30) =>
    request<DebtSnapshot[]>(`/orgs/${orgId}/knowledge-debt/trends?limit=${limit}`),
  recalculateDebt: (orgId: string, captureSnapshot = true, notes?: string) =>
    request<KnowledgeDebtSummary>(`/orgs/${orgId}/knowledge-debt/recalculate`, {
      method: "POST",
      body: JSON.stringify({ capture_snapshot: captureSnapshot, notes }),
    }),
  listDebtItems: (
    orgId: string,
    params?: {
      category?: string;
      severity?: string;
      status?: string;
      subject?: string;
      search?: string;
      limit?: number;
      offset?: number;
    }
  ) => {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.status) qs.set("status", params.status);
    if (params?.subject) qs.set("subject", params.subject);
    if (params?.search) qs.set("search", params.search);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<KnowledgeDebtListResponse>(`/orgs/${orgId}/knowledge-debt/items${suffix}`);
  },
  assignDebtItem: (orgId: string, debtId: string, assignee_user_id: string, notes?: string) =>
    request<KnowledgeDebtItem>(`/orgs/${orgId}/knowledge-debt/items/${debtId}/assign`, {
      method: "POST",
      body: JSON.stringify({ assignee_user_id, notes }),
    }),
  remediateDebtItem: (
    orgId: string,
    debtId: string,
    payload: { status: DebtStatus; notes?: string }
  ) =>
    request<KnowledgeDebtItem>(`/orgs/${orgId}/knowledge-debt/items/${debtId}/remediate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getGapInterviewMetrics: (orgId: string) =>
    request<GapInterviewMetrics>(`/orgs/${orgId}/gap-interviews/metrics`),
  listGaps: (
    orgId: string,
    params?: { category?: string; severity?: string; status?: string; search?: string }
  ) => {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.severity) qs.set("severity", params.severity);
    if (params?.status) qs.set("status", params.status);
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ items: KnowledgeGap[]; total: number }>(`/orgs/${orgId}/gap-interviews/gaps${suffix}`);
  },
  refreshGaps: (orgId: string) =>
    request<{ items: KnowledgeGap[]; total: number }>(`/orgs/${orgId}/gap-interviews/gaps/refresh`, {
      method: "POST",
    }),
  resolveGap: (orgId: string, gapId: string) =>
    request<KnowledgeGap>(`/orgs/${orgId}/gap-interviews/gaps/${gapId}/resolve`, {
      method: "POST",
    }),
  listInterviews: (orgId: string, status?: string) =>
    request<InterviewDetail[]>(
      `/orgs/${orgId}/gap-interviews${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),
  createInterview: (
    orgId: string,
    payload: {
      gap_id?: string;
      title: string;
      description?: string;
      interview_type: InterviewType;
      priority: DebtSeverity;
      interviewer_id?: string;
      interviewee_id?: string;
    }
  ) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateInterview: (
    orgId: string,
    interviewId: string,
    payload: { status?: InterviewStatus; title?: string; interviewee_id?: string }
  ) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews/${interviewId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  addInterviewQuestion: (orgId: string, interviewId: string, prompt: string) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews/${interviewId}/questions`, {
      method: "POST",
      body: JSON.stringify({ prompt }),
    }),
  generateInterviewQuestions: (orgId: string, interviewId: string) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews/${interviewId}/questions/generate`, {
      method: "POST",
    }),
  saveInterviewResponse: (
    orgId: string,
    questionId: string,
    payload: { answer_text: string; notes?: string; question_status?: QuestionStatus }
  ) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews/questions/${questionId}/responses`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  extractInterviewClaims: (orgId: string, interviewId: string) =>
    request<InterviewDetail>(`/orgs/${orgId}/gap-interviews/${interviewId}/extract-claims`, {
      method: "POST",
    }),
  approveInterviewCandidate: (orgId: string, interviewId: string, candidateId: string) =>
    request<InterviewDetail>(
      `/orgs/${orgId}/gap-interviews/${interviewId}/candidates/${candidateId}/approve`,
      { method: "POST" }
    ),
};
