import type { DocumentConclusion } from '@/types/document'

/** Plain text of an AI answer for feedback: the answer, or its conclusions with their quotes. */
export function answerText(answer: string | null | undefined, conclusions: DocumentConclusion[] | null | undefined): string {
  const parts: string[] = []
  if (answer?.trim()) parts.push(answer.trim())
  for (const conclusion of conclusions ?? []) {
    parts.push(conclusion.observation)
    for (const citation of conclusion.citations) {
      parts.push(`  «${citation.quote}»${citation.page ? ` (p. ${citation.page})` : ''}`)
    }
  }
  return parts.join('\n').slice(0, 20000)
}

export function citedDocumentIds(conclusions: DocumentConclusion[] | null | undefined): number[] {
  const ids = new Set<number>()
  for (const conclusion of conclusions ?? []) {
    for (const citation of conclusion.citations) if (citation.document_id) ids.add(citation.document_id)
  }
  return [...ids]
}
