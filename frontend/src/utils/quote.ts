/** Same normalisation as the backend viewer: drop quote marks and ellipses, collapse spaces. */
export function normalizeQuote(quote: string): string {
  return quote
    .replace(/…|\.\.\./g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[«»"'“”„.\s]+|[«»"'“”„.\s]+$/g, '')
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export interface TextPart {
  text: string
  mark: boolean
}

/**
 * Split page text into plain and highlighted parts. Whitespace in the quote matches any
 * whitespace in the text, case is ignored. Falls back to the first 6 words of the quote
 * when the whole quote is not found (models often paraphrase the tail).
 */
export function highlightQuote(text: string, quote: string | null | undefined): { parts: TextPart[]; found: boolean } {
  const normalized = quote ? normalizeQuote(quote) : ''
  if (!normalized) return { parts: [{ text, mark: false }], found: false }
  const words = normalized.split(' ')
  const candidates = [normalized]
  if (words.length > 6) candidates.push(words.slice(0, 6).join(' '))
  for (const candidate of candidates) {
    const pattern = new RegExp(candidate.split(' ').map(escapeRegExp).join('\\s+'), 'i')
    const match = pattern.exec(text)
    if (match) {
      const start = match.index
      const end = start + match[0].length
      const parts: TextPart[] = []
      if (start > 0) parts.push({ text: text.slice(0, start), mark: false })
      parts.push({ text: text.slice(start, end), mark: true })
      if (end < text.length) parts.push({ text: text.slice(end), mark: false })
      return { parts, found: true }
    }
  }
  return { parts: [{ text, mark: false }], found: false }
}
