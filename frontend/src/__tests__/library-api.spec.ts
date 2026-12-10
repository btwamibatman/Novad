import { afterEach, describe, expect, it, vi } from 'vitest'

import { casesApi } from '@/api/cases'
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

describe('casesApi', () => {
  it('extracts terms one document per request', async () => {
    const fetchMock = mockFetch({ id: 1 })
    await casesApi.extract(1, 7)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/cases/1/documents/7/extract')
    expect(init.method).toBe('POST')
  })

  it('asks a question limited to the case', async () => {
    const fetchMock = mockFetch({ answer: 'ok', sources: [] })
    await casesApi.ask(3, 'Deadline?', false)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/cases/3/ask')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ question: 'Deadline?', history: [], pseudonymize: false })
  })
})
