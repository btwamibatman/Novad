import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

import { ApiError } from '@/api/client'
import { dashboardApi } from '@/api/dashboard'
import { documentsApi } from '@/api/documents'
import { useAuthStore } from '@/stores/auth'
import DocumentMetaEditor from '@/components/documents/DocumentMetaEditor.vue'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import { makeDocument } from './fixtures'

function file(name: string): File {
  return new File(['%PDF-1.4'], name, { type: 'application/pdf' })
}

function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
  vi.spyOn(useAuthStore(), 'checkSession').mockResolvedValue(undefined as never)
  vi.spyOn(dashboardApi, 'summary').mockResolvedValue({} as never)
  return pinia
}

describe('document library store', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
    i18n.global.locale.value = 'en'
  })

  it('uploads several files one by one and keeps going after a failure', async () => {
    setup()
    const store = useDocumentsStore()
    const upload = vi
      .spyOn(documentsApi, 'upload')
      .mockResolvedValueOnce(makeDocument({ id: 1 }))
      .mockRejectedValueOnce(new ApiError('Too large', 413, null, null))
      .mockResolvedValueOnce(makeDocument({ id: 3 }))
    vi.spyOn(documentsApi, 'list').mockResolvedValue([makeDocument({ id: 1 }), makeDocument({ id: 3 })])

    const result = await store.uploadMany([file('a.pdf'), file('b.pdf'), file('c.pdf')])

    expect(upload).toHaveBeenCalledTimes(3)
    expect(result.uploaded.map((doc) => doc.id)).toEqual([1, 3])
    expect(result.failed.map((failure) => failure.name)).toEqual(['b.pdf'])
    expect(store.selectedId).toBe(3)
    expect(store.uploadProgress).toBeNull()
    expect(store.busy).toBe(false)
  })

  it('waits for Retry-After once when the upload limit is hit', async () => {
    vi.useFakeTimers()
    setup()
    const store = useDocumentsStore()
    const upload = vi
      .spyOn(documentsApi, 'upload')
      .mockRejectedValueOnce(new ApiError('Rate limit exceeded', 429, null, '2'))
      .mockResolvedValueOnce(makeDocument({ id: 5 }))
    vi.spyOn(documentsApi, 'list').mockResolvedValue([makeDocument({ id: 5 })])

    const pending = store.uploadMany([file('a.pdf')])
    await vi.advanceTimersByTimeAsync(1999)
    expect(upload).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    const result = await pending

    expect(upload).toHaveBeenCalledTimes(2)
    expect(result.uploaded).toHaveLength(1)
  })

  it('filters by type, by tag and by text found inside documents', async () => {
    setup()
    const store = useDocumentsStore()
    store.documents = [
      makeDocument({ id: 1, filename: 'dogovor.pdf', doc_type: 'contract', tags: ['Альфа'] }),
      makeDocument({ id: 2, filename: 'schet.pdf', doc_type: 'invoice', tags: ['альфа', '2026'] }),
      makeDocument({ id: 3, filename: 'akt.pdf', doc_type: 'act', tags: [] }),
    ]

    expect(store.allTags).toEqual(['2026', 'Альфа'])
    store.typeFilter = 'invoice'
    expect(store.filteredDocuments.map((doc) => doc.id)).toEqual([2])
    store.typeFilter = 'all'
    store.tagFilter = 'АЛЬФА'
    expect(store.filteredDocuments.map((doc) => doc.id)).toEqual([1, 2])
    store.clearFilters()

    const search = vi
      .spyOn(documentsApi, 'search')
      .mockResolvedValue([{ document_id: 3, filename: 'akt.pdf', snippet: '…неустойка…', match_count: 1 }])
    store.search = 'Неустойка'
    expect(store.filteredDocuments).toHaveLength(0)
    await store.searchContent('Неустойка')
    expect(search).toHaveBeenCalledWith('неустойка', undefined)
    expect(store.filteredDocuments.map((doc) => doc.id)).toEqual([3])
    expect(store.filtersActive).toBe(true)

    // Hits for an older query do not leak into a new one.
    store.search = 'другое'
    expect(store.filteredDocuments).toHaveLength(0)
  })
})

describe('document name and tags editor', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('renames and adds/removes tags through the API', async () => {
    i18n.global.locale.value = 'ru'
    const pinia = setup()
    const store = useDocumentsStore()
    const document = makeDocument({ id: 7, filename: 'scan_001.pdf', tags: ['Альфа'], doc_type: 'act' })
    store.documents = [document]
    const update = vi
      .spyOn(documentsApi, 'update')
      .mockImplementation(async (_id, payload) => ({ ...document, ...payload }))
    vi.spyOn(documentsApi, 'list').mockResolvedValue([document])
    const wrapper = mount(DocumentMetaEditor, { props: { document }, global: { plugins: [pinia, i18n] } })

    expect(wrapper.text()).toContain('Акт')
    await wrapper.get('[data-testid="rename"]').trigger('click')
    await wrapper.get('.rename-form input').setValue('Акт сверки март.pdf')
    await wrapper.get('.rename-form').trigger('submit')
    await flushPromises()
    expect(update).toHaveBeenCalledWith(7, { filename: 'Акт сверки март.pdf' })

    await wrapper.get('.tag-form input').setValue('#2026')
    await wrapper.get('.tag-form').trigger('submit')
    await flushPromises()
    expect(update).toHaveBeenLastCalledWith(7, { tags: ['Альфа', '2026'] })

    await wrapper.get('.tag-chip button').trigger('click')
    await flushPromises()
    expect(update).toHaveBeenLastCalledWith(7, { tags: [] })
  })
})
