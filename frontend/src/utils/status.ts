import type {
  AIAnalysisJobStatus,
  DocumentArtifactStatus,
  DocumentStatus,
  ToolJobStatus,
} from '@/types/document'

/** Visual tone of a status badge. One mapping per status family keeps colors consistent across screens. */
export type StatusTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

const documentTones: Record<DocumentStatus, StatusTone> = {
  uploaded: 'neutral',
  analyzing: 'info',
  processed: 'success',
  failed: 'danger',
}

const toolJobTones: Record<ToolJobStatus, StatusTone> = {
  pending: 'info',
  running: 'info',
  review: 'warning',
  completed: 'success',
  failed: 'danger',
}

const artifactTones: Record<DocumentArtifactStatus, StatusTone> = {
  verifying: 'info',
  ready_for_ai: 'success',
  needs_review: 'warning',
  failed: 'danger',
}

const aiJobTones: Record<AIAnalysisJobStatus, StatusTone> = {
  pending: 'info',
  running: 'info',
  retry_scheduled: 'warning',
  completed: 'success',
  failed: 'danger',
  cancelled: 'neutral',
}

const deadlineTones: Record<'overdue' | 'soon' | 'later', StatusTone> = {
  overdue: 'danger',
  soon: 'warning',
  later: 'info',
}

export const documentStatusTone = (status: DocumentStatus): StatusTone => documentTones[status] ?? 'neutral'
export const toolJobStatusTone = (status: ToolJobStatus): StatusTone => toolJobTones[status] ?? 'neutral'
export const artifactStatusTone = (status: DocumentArtifactStatus): StatusTone => artifactTones[status] ?? 'neutral'
export const aiJobStatusTone = (status: AIAnalysisJobStatus): StatusTone => aiJobTones[status] ?? 'neutral'
export const deadlineStatusTone = (status: 'overdue' | 'soon' | 'later'): StatusTone => deadlineTones[status] ?? 'neutral'
