import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import { casesApi } from '@/api/cases'
import { libraryApi } from '@/api/library'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import type { CaseDetail } from '@/types/document'
import CasesView from '@/views/CasesView.vue'
import LibraryView from '@/views/LibraryView.vue'
import { makeDocument } from './fixtures'

describe('chat history in LibraryView and CasesView', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('sends recent conversation history on subsequent LibraryView questions and caps at 10 messages', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useDocumentsStore()
    store.documents = [makeDocument({ status: 'processed' } as never)]

    const askSpy = vi.spyOn(libraryApi, 'ask').mockImplementation(async (payload) => ({
      answer: `Answer to ${payload.question}`,
      conclusions: [],
      sources: [],
      documents_searched: 1,
      documents_total: 1,
      model: 'test',
      truncated_context: false,
      privacy_applied: false,
      masked_entity_count: 0,
    }))

    const wrapper = mount(LibraryView, { global: { plugins: [pinia, i18n] } })
    await flushPromises()

    for (let i = 1; i <= 7; i += 1) {
      await wrapper.find('#library-question').setValue(`Q${i}`)
      await wrapper.find('form.library-form').trigger('submit.prevent')
      await flushPromises()
    }

    expect(askSpy).toHaveBeenCalledTimes(7)
    expect(askSpy.mock.calls[0]![0].history).toEqual([])
    expect(askSpy.mock.calls[1]![0].history).toEqual([
      { role: 'user', content: 'Q1' },
      { role: 'assistant', content: 'Answer to Q1' },
    ])
    // 7th call has 6 previous turns (12 messages), capped to last 10
    expect(askSpy.mock.calls[6]![0].history).toHaveLength(10)
    expect(askSpy.mock.calls[6]![0].history[0]).toEqual({ role: 'user', content: 'Q2' })
  })

  it('sends conversation history on subsequent CasesView questions', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useDocumentsStore()
    store.documents = []
    vi.spyOn(store, 'load').mockResolvedValue()

    const detail: CaseDetail = {
      id: 3,
      name: 'Test case',
      created_at: '2026-12-10T00:00:00Z',
      documents: [{ document_id: 1, filename: 'a.pdf', status: 'processed', facts_extracted: false }],
      parties: [],
      facts: [],
      timeline: [],
      contradictions: [],
    }
    vi.spyOn(casesApi, 'get').mockResolvedValue(detail)
    vi.spyOn(casesApi, 'review').mockResolvedValue({ case_id: 3, findings: [] })
    const askSpy = vi.spyOn(casesApi, 'ask').mockImplementation(async (_id, q) => ({
      answer: `Case answer: ${q}`,
      conclusions: [],
      sources: [],
      documents_searched: 1,
      documents_total: 1,
      model: 'test',
      truncated_context: false,
      privacy_applied: false,
      masked_entity_count: 0,
    }))

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/cases/:id?', component: CasesView }],
    })
    await router.push('/cases/3')
    await router.isReady()

    const wrapper = mount(CasesView, { global: { plugins: [pinia, i18n, router] } })
    await flushPromises()

    await wrapper.find('#case-question').setValue('Deadline?')
    await wrapper.find('form.library-form').trigger('submit.prevent')
    await flushPromises()

    await wrapper.find('#case-question').setValue('Penalty?')
    await wrapper.find('form.library-form').trigger('submit.prevent')
    await flushPromises()

    expect(askSpy.mock.calls[0]![3]).toEqual([])
    expect(askSpy.mock.calls[1]![3]).toEqual([
      { role: 'user', content: 'Deadline?' },
      { role: 'assistant', content: 'Case answer: Deadline?' },
    ])
  })
})
