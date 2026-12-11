export type DocumentStatus = 'uploaded' | 'analyzing' | 'processed' | 'failed'
export type ExtractionQuality = 'unknown' | 'high' | 'medium' | 'low'
export type ContentReviewMode = 'quick' | 'thorough'

export interface AnalysisProgress {
  stage?: string
  completed_pages?: number
  total_pages?: number | null
}

export interface ExtractionQualityMeta {
  requires_manual_review?: boolean
  manual_review_pages?: Array<number | null>
  [key: string]: unknown
}

export interface ContentReviewMeta {
  complete?: boolean
  batch_count?: number
  reviewed_chars?: number
  [key: string]: unknown
}

export interface LayoutReviewMeta {
  complete?: boolean
  reviewed_pages?: number[]
  [key: string]: unknown
}

export interface DocumentRead {
  id: number
  user_id: number
  filename: string
  content_type: string
  size_bytes: number
  status: DocumentStatus
  analysis_progress: AnalysisProgress
  extracted_text: string
  extraction_quality: ExtractionQuality
  extraction_quality_meta: ExtractionQualityMeta
  detected_language: string | null
  language_distribution: Record<string, number>
  word_count: number
  char_count: number
  error_message: string | null
  ai_summary: string
  ai_model: string | null
  ai_error: string | null
  ai_summary_meta: Record<string, unknown>
  content_review: string
  content_review_model: string | null
  content_review_error: string | null
  content_review_mode: ContentReviewMode | null
  content_review_meta: ContentReviewMeta
  layout_review: string
  layout_review_model: string | null
  layout_review_error: string | null
  layout_review_meta: LayoutReviewMeta
  tags: string[]
  doc_type: DocumentType
  created_at: string
  updated_at: string
}

export interface DashboardSummary {
  total_documents: number
  processed_documents: number
  failed_documents: number
  storage_bytes: number
  detected_languages: Record<string, number>
}

export interface AIChatMessage {
  role: 'user' | 'assistant'
  content: string
  conclusions?: DocumentConclusion[]
  limitations?: string[]
  pages_reviewed?: number[]
}

export type AIChatMode = 'question' | 'analysis' | 'suggestions'

export interface DocumentConclusion {
  observation: string
  suggestion: string
  requires_review: boolean
  citations: {
    chunk_index: number
    quote: string
    page: number | null
    text_matched: boolean
    document_id?: number | null
    document_name?: string | null
  }[]
}

export interface AIChatRequest {
  question: string
  history: AIChatMessage[]
  mode?: AIChatMode
}

export interface AIChatResponse {
  answer: string
  model: string
  truncated_context: boolean
  privacy_applied: boolean
  masked_entity_count: number
  conclusions?: DocumentConclusion[]
  limitations?: string[]
  pages_reviewed?: number[]
  retrieval_method?: string
}

export type ToolJobStatus = 'pending' | 'running' | 'review' | 'completed' | 'failed'
export type CompressionMode = 'low' | 'recommended' | 'extreme'
export type RedactionMode = 'black' | 'pseudonymize'
export type RedactionCategory = 'personal' | 'financial' | 'visual' | 'service' | 'context'

export interface RedactionFinding {
  id: string
  page: number
  group: RedactionCategory
  category: string
  text: string
  confidence: number
  pdf_rect: number[]
  rect: { x: number; y: number; width: number; height: number }
}

export interface RedactionArea {
  id: string
  page: number
  rect: RedactionFinding['rect']
}

export interface ToolJobRead {
  id: number
  source_document_id: number | null
  kind: 'compression' | 'word_to_pdf' | 'pdf_to_word' | 'redaction'
  status: ToolJobStatus
  stage: string
  progress: number
  hidden_from_history?: boolean
  source_filename: string
  source_content_type: string
  options: Record<string, unknown>
  findings: RedactionFinding[]
  result_filename: string | null
  result_content_type: string | null
  result_size_bytes: number | null
  result_artifact_id: number | null
  result_meta: Record<string, unknown>
  error_message: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export type DocumentArtifactStatus = 'verifying' | 'ready_for_ai' | 'needs_review' | 'failed'

export interface ArtifactCoverageReport {
  page_count?: number
  checked_pages?: number[]
  unchecked_pages?: number[]
  native_text_pages?: number[]
  image_only_pages?: number[]
  verification_completed?: boolean
  [key: string]: unknown
}

export interface ArtifactVerificationReport {
  passed?: boolean
  risks?: string[]
  source_hash_verified?: boolean
  artifact_hash_verified?: boolean
  selected_text_residual_count?: number
  remaining_finding_count?: number
  [key: string]: unknown
}

export interface DocumentArtifactRead {
  id: number
  source_document_id: number
  kind: string
  status: DocumentArtifactStatus
  filename: string
  content_type: string
  size_bytes: number
  source_sha256: string
  artifact_sha256: string
  privacy_policy: DocumentPrivacyPolicy
  policy_version: string
  detector_version: string
  coverage_report: ArtifactCoverageReport
  verification_report: ArtifactVerificationReport
  error_message: string | null
  created_at: string
  updated_at: string
  verified_at: string | null
}

export interface DocumentPrivacyPolicy {
  categories: RedactionCategory[]
  redaction_mode: RedactionMode | null
  selected_finding_count: number
  manual_confirmation: boolean
  flattened: boolean
  selectable_text: boolean
  render_dpi: number | null
  image_format: string | null
  jpeg_quality: number | null
}

export type AIAnalysisTask = 'summary' | 'content_review' | 'layout_review'
export type AIAnalysisJobStatus =
  | 'pending'
  | 'running'
  | 'retry_scheduled'
  | 'completed'
  | 'failed'
  | 'cancelled'
export type AIFileRetention = 'delete_after_analysis' | 'retain_48h'
export type RemoteCleanupStatus =
  | 'not_applicable'
  | 'pending'
  | 'retained'
  | 'deleted'
  | 'failed'
export type AIAnalysisFindingCategory =
  | 'grammar'
  | 'style'
  | 'logic'
  | 'consistency'
  | 'ocr'
  | 'layout'
  | 'accessibility'
  | 'other'
export type AIAnalysisFindingSeverity = 'critical' | 'high' | 'medium' | 'low'
export type AIAnalysisEvidenceBasis = 'native_text' | 'ocr' | 'vision'

export interface AIAnalysisCoverage {
  pages_reviewed: number[]
  complete: boolean
  limitations: string[]
}

export interface AIAnalysisKeyPoint {
  text: string
  page: number | null
  evidence: string
  evidence_verified: boolean
}

export interface AIAnalysisFinding {
  category: AIAnalysisFindingCategory
  severity: AIAnalysisFindingSeverity
  page: number
  evidence: string
  explanation: string
  suggestion: string
  confidence: number
  basis: AIAnalysisEvidenceBasis
  requires_human_review: boolean
  evidence_verified: boolean
}

export interface ProtectedDocumentAnalysis {
  task: AIAnalysisTask
  overview: string
  verdict: string
  key_points: AIAnalysisKeyPoint[]
  findings: AIAnalysisFinding[]
  coverage: AIAnalysisCoverage
  external_review?: ProtectedDocumentAnalysis
  local_analysis?: ProtectedDocumentAnalysis
  review_note?: string
}

export interface AIAnalysisJobRead {
  id: number
  artifact_id: number
  task: AIAnalysisTask
  status: AIAnalysisJobStatus
  stage: string
  progress: number
  worker_active: boolean
  provider: string
  model: string | null
  retention: AIFileRetention
  result: Partial<ProtectedDocumentAnalysis>
  usage: Record<string, unknown>
  attempts: number
  not_before: string | null
  error_code: string | null
  public_error: string | null
  remote_file_present: boolean
  remote_cleanup_status: RemoteCleanupStatus
  remote_cleanup_error: string | null
  provider_file_expires_at: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface AIAnalysisJobCreate {
  artifact_id: number
  task: AIAnalysisTask
  retention: AIFileRetention
  consent_to_external_processing: boolean
  acknowledge_provider_data_terms: boolean
  processing_mode?: 'local' | 'review' | 'external'
}

export interface AIProviderInfo {
  provider: string
  model: string
  service_tier: 'unpaid' | 'paid'
  max_remote_retention_hours: number
  requires_verified_artifact: boolean
  local_processing?: boolean
  external_review_available?: boolean
}

export interface LibraryAskRequest {
  question: string
  history: AIChatMessageLike[]
  document_ids?: number[] | null
  pseudonymize: boolean
}

export interface AIChatMessageLike {
  role: 'user' | 'assistant'
  content: string
}

export interface LibrarySource {
  document_id: number
  filename: string
  chunks_used: number
}

export interface LibraryAskResponse extends AIChatResponse {
  sources: LibrarySource[]
  documents_searched: number
  documents_total: number
}

export interface PseudonymizedDocument {
  document_id: number
  filename: string
  text: string
  mapping: Record<string, string>
  entity_count: number
  categories: Record<string, number>
}

export interface RestoredText {
  text: string
  restored_count: number
}

export interface CaseSummary {
  id: number
  name: string
  documents_count: number
  created_at: string
}

export interface CaseDocumentRef {
  document_id: number
  filename: string
  page: number | null
}

export interface CaseParty {
  kind: 'IIN' | 'BIN'
  number: string
  context: string
  documents: CaseDocumentRef[]
}

export interface CaseFact {
  id: number
  document_id: number
  document_name: string
  key: string
  label: string
  value: string
  unit: string
  quote: string
  page: number | null
  reliable: boolean
  manual?: boolean
}

export type CaseFactKey =
  | 'contract_date'
  | 'payment_term_days'
  | 'total_amount'
  | 'due_date'
  | 'delivery_date'
  | 'penalty_rate_percent_per_day'

export interface CaseFactWrite {
  document_id: number
  key: CaseFactKey
  value: string
  unit?: string
  page?: number | null
  note?: string
}

export interface CaseTimelineEntry {
  date: string
  key: string
  label: string
  document_id: number
  document_name: string
  page: number | null
  quote: string
}

export interface CaseContradiction {
  key: string
  label: string
  values: {
    value: string
    unit: string
    document_id: number
    document_name: string
    page: number | null
    quote: string
  }[]
}

export interface CaseDetail {
  id: number
  name: string
  created_at: string
  documents: {
    document_id: number
    filename: string
    status: string
    facts_extracted: boolean
    extract_status?: 'none' | 'pending' | 'running' | 'done' | 'failed'
    extract_progress?: number
    extract_error?: string | null
  }[]
  parties: CaseParty[]
  facts: CaseFact[]
  timeline: CaseTimelineEntry[]
  contradictions: CaseContradiction[]
}

export type ReviewSeverity = 'high' | 'medium' | 'low'

export interface ReviewFinding {
  code: string
  severity: ReviewSeverity
  quote: string
  page: number | null
  params: Record<string, string>
}

export interface ContractReview {
  document_id: number
  kind: 'contract' | 'addendum' | 'other'
  findings: ReviewFinding[]
  checks: string[]
}

export interface CaseReviewFinding {
  code:
    | 'invoice_exceeds_contract'
    | 'unknown_party_in_secondary'
    | 'contract_number_mismatch'
    | 'contract_date_mismatch'
  severity: ReviewSeverity
  primary_document_id: number
  primary_document_name: string
  primary_page: number | null
  primary_quote: string
  secondary_document_id: number
  secondary_document_name: string
  secondary_page: number | null
  secondary_quote: string
  params: Record<string, string>
}

export interface CaseReview {
  case_id: number
  findings: CaseReviewFinding[]
}

export interface CaseDeadline {
  case_id: number
  case_name: string
  document_id: number
  document_name: string
  key: 'due_date' | 'delivery_date'
  label: string
  date: string
  status: 'overdue' | 'soon' | 'later'
  days_remaining: number
  page: number | null
  quote: string
}

export interface DocumentPages {
  document_id: number
  page_count: number
  pages: { page: number; text: string }[]
}

export interface LocateQuoteResponse {
  page: number | null
  matched: boolean
  /** Rectangles relative to the page size: [x0, y0, x1, y1], each 0..1. */
  rects: number[][]
}

export type DocumentType =
  | 'contract'
  | 'addendum'
  | 'act'
  | 'invoice'
  | 'power_of_attorney'
  | 'claim'
  | 'other'
  | 'unknown'

export const DOCUMENT_TYPES: DocumentType[] = [
  'contract',
  'addendum',
  'act',
  'invoice',
  'power_of_attorney',
  'claim',
  'other',
  'unknown',
]

export interface DocumentUpdate {
  filename?: string
  tags?: string[]
}

export interface DocumentSearchHit {
  document_id: number
  filename: string
  snippet: string
  match_count: number
}
