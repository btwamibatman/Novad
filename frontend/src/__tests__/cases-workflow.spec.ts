import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import { casesApi } from '@/api/cases'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import type { CaseDetail } from '@/types/document'
import CasesView from '@/views/CasesView.vue'

function detail(overrides: Partial<CaseDetail> = {}): CaseDetail {
  return {
    id: 7,
    name: 'Supply case',
    created_at: '2026-12-10T00:00:00Z',
    documents: [{ document_id: 1, filename: 'contract.pdf', status: 'processed', facts_extracted: false }],
    parties: [],
    facts: [],
    timeline: [],
    contradictions: [],
    ...overrides,
  }
}

async function mountCase() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useDocumentsStore()
  store.documents = []
  vi.spyOn(store, 'load').mockResolvedValue()
  vi.spyOn(casesApi, 'review').mockResolvedValue({ case_id: 7, findings: [] })
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/cases/:id?', component: CasesView }] })
  await router.push('/cases/7')
  await router.isReady()
  const wrapper = mount(CasesView, { global: { plugins: [pinia, i18n, router] } })
  await flushPromises()
  return wrapper
}

describe('CasesView workflow', () => {
  beforeEach(() => {
    i18n.global.locale.value = 'en'
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('queues extraction and polls until the worker finishes', async () => {
    const running = detail({
      documents: [{ document_id: 1, filename: 'contract.pdf', status: 'processed', facts_extracted: false, extract_status: 'running', extract_progress: 40 }],
    })
    const done = detail({
      documents: [{ document_id: 1, filename: 'contract.pdf', status: 'processed', facts_extracted: true, extract_status: 'done', extract_progress: 100 }],
    })
    const get = vi.spyOn(casesApi, 'get').mockResolvedValueOnce(detail()).mockResolvedValueOnce(done)
    const extract = vi.spyOn(casesApi, 'extract').mockResolvedValue(running)

    const wrapper = await mountCase()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await wrapper.findAll('button').find((b) => b.text() === 'Analyze case')!.trigger('click')
    await flushPromises()
    expect(extract).toHaveBeenCalledWith(7, 1)
    expect(wrapper.text()).toContain('reading… 40%')

    await vi.advanceTimersByTimeAsync(2100)
    await flushPromises()
    expect(get).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('terms read')
    expect(wrapper.text()).not.toContain('reading…')
  })

  it('shows the worker error for a failed document', async () => {
    vi.spyOn(casesApi, 'get').mockResolvedValue(detail({
      documents: [{ document_id: 1, filename: 'contract.pdf', status: 'processed', facts_extracted: false, extract_status: 'failed', extract_error: 'Local AI is unavailable' }],
    }))
    const wrapper = await mountCase()
    expect(wrapper.get('[role="alert"]').text()).toContain('Local AI is unavailable')
  })

  it('renames the case and adds a manual term', async () => {
    vi.spyOn(casesApi, 'get').mockResolvedValue(detail())
    const rename = vi.spyOn(casesApi, 'rename').mockResolvedValue(detail({ name: 'Claim vs Alpha' }))
    const addFact = vi.spyOn(casesApi, 'addFact').mockResolvedValue(detail())
    const wrapper = await mountCase()

    await wrapper.get('[data-testid="rename-case"]').trigger('click')
    await wrapper.get('#case-rename').setValue('Claim vs Alpha')
    await wrapper.get('#case-rename').element.closest('form')!.dispatchEvent(new Event('submit'))
    await flushPromises()
    expect(rename).toHaveBeenCalledWith(7, 'Claim vs Alpha')
    expect(wrapper.find('h2').text()).toBe('Claim vs Alpha')

    await wrapper.get('[data-testid="add-fact"]').trigger('click')
    const form = wrapper.get('[data-testid="fact-form"]')
    await form.get('input[type="date"]').setValue('2026-12-20')
    await form.trigger('submit')
    await flushPromises()
    expect(addFact).toHaveBeenCalledWith(7, expect.objectContaining({ document_id: 1, key: 'due_date', value: '2026-12-20', page: null }))
    expect(wrapper.find('[data-testid="fact-form"]').exists()).toBe(false)
  })
})
