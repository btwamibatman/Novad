import { requestJson } from './client'
import type {
  AIChatMessageLike,
  CaseDeadline,
  CaseDetail,
  CaseFactWrite,
  CaseReview,
  CaseSummary,
  LibraryAskResponse,
} from '@/types/document'

const json = { 'Content-Type': 'application/json' }

export const casesApi = {
  list(): Promise<CaseSummary[]> {
    return requestJson('/api/cases')
  },

  create(name: string): Promise<CaseDetail> {
    return requestJson('/api/cases', { method: 'POST', headers: json, body: JSON.stringify({ name }) })
  },

  get(caseId: number): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}`)
  },

  rename(caseId: number, name: string): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}`, { method: 'PATCH', headers: json, body: JSON.stringify({ name }) })
  },

  addFact(caseId: number, fact: CaseFactWrite): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/facts`, { method: 'POST', headers: json, body: JSON.stringify(fact) })
  },

  updateFact(caseId: number, factId: number, fact: CaseFactWrite): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/facts/${factId}`, {
      method: 'PUT',
      headers: json,
      body: JSON.stringify(fact),
    })
  },

  deleteFact(caseId: number, factId: number): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/facts/${factId}`, { method: 'DELETE' })
  },

  deadlinesIcsUrl(): string {
    return '/api/cases/deadlines.ics'
  },

  remove(caseId: number): Promise<void> {
    return requestJson(`/api/cases/${caseId}`, { method: 'DELETE' })
  },

  addDocument(caseId: number, documentId: number): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/documents`, {
      method: 'POST',
      headers: json,
      body: JSON.stringify({ document_id: documentId }),
    })
  },

  removeDocument(caseId: number, documentId: number): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/documents/${documentId}`, { method: 'DELETE' })
  },

  extract(caseId: number, documentId: number): Promise<CaseDetail> {
    return requestJson(`/api/cases/${caseId}/documents/${documentId}/extract`, { method: 'POST' })
  },

  ask(
    caseId: number,
    question: string,
    pseudonymize: boolean,
    history: AIChatMessageLike[] = [],
  ): Promise<LibraryAskResponse> {
    return requestJson(`/api/cases/${caseId}/ask`, {
      method: 'POST',
      headers: json,
      body: JSON.stringify({ question, history, pseudonymize }),
    })
  },

  review(caseId: number): Promise<CaseReview> {
    return requestJson(`/api/cases/${caseId}/review`)
  },

  reportUrl(caseId: number, format: 'md' | 'html' | 'docx' = 'html'): string {
    return `/api/cases/${caseId}/report?format=${format}`
  },

  deadlines(): Promise<CaseDeadline[]> {
    return requestJson('/api/cases/deadlines')
  },
}
