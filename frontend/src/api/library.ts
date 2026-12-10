import { requestJson } from './client'
import type {
  LibraryAskRequest,
  LibraryAskResponse,
  PseudonymizedDocument,
  RestoredText,
} from '@/types/document'

const json = { 'Content-Type': 'application/json' }

export const libraryApi = {
  ask(payload: LibraryAskRequest): Promise<LibraryAskResponse> {
    return requestJson('/api/library/ask', {
      method: 'POST',
      headers: json,
      body: JSON.stringify(payload),
    })
  },

  pseudonymize(documentId: number): Promise<PseudonymizedDocument> {
    return requestJson(`/api/library/pseudonymize/${documentId}`, { method: 'POST' })
  },

  restore(text: string, mapping: Record<string, string>): Promise<RestoredText> {
    return requestJson('/api/library/restore', {
      method: 'POST',
      headers: json,
      body: JSON.stringify({ text, mapping }),
    })
  },
}
