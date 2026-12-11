import { requestJson } from './client'

export type FeedbackScope = 'document_chat' | 'library' | 'case'
export type FeedbackVerdict = 'wrong' | 'helpful'

export interface FeedbackCreate {
  scope: FeedbackScope
  verdict: FeedbackVerdict
  question: string
  answer: string
  comment?: string
  document_id?: number | null
  case_id?: number | null
  source_document_ids?: number[]
}

export interface FeedbackRead extends Required<Omit<FeedbackCreate, 'document_id' | 'case_id'>> {
  id: number
  document_id: number | null
  case_id: number | null
  created_at: string
}

export const feedbackApi = {
  create(payload: FeedbackCreate): Promise<FeedbackRead> {
    return requestJson('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
}
