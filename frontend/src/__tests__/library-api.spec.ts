import { afterEach, describe, expect, it, vi } from 'vitest'

import { libraryApi } from '@/api/library'

function mockFetch(body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('libraryApi', () => {
  it('sends the question with the privacy flag', async () => {
    const fetchMock = mockFetch({ answer: 'ok', sources: [] })
    await libraryApi.ask({ question: 'Who pays?', history: [], pseudonymize: true })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/library/ask')
    expect(JSON.parse(init.body)).toEqual({ question: 'Who pays?', history: [], pseudonymize: true })
  })

  it('restores text with the supplied key', async () => {
    const fetchMock = mockFetch({ text: 'a@b.kz', restored_count: 1 })
    await libraryApi.restore('[EMAIL_1]', { '[EMAIL_1]': 'a@b.kz' })
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).mapping).toEqual({ '[EMAIL_1]': 'a@b.kz' })
  })
})
