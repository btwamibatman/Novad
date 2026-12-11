import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

import { documentsApi } from '@/api/documents'
import ContractCheckPanel from '@/components/analysis/ContractCheckPanel.vue'
import DocumentViewer from '@/components/documents/DocumentViewer.vue'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import { useViewerStore } from '@/stores/viewer'
import { highlightQuote, normalizeQuote } from '@/utils/quote'
import { makeDocument } from './fixtures'

const pages = {
  document_id: 1,
  page_count: 3,
  pages: [
    { page: 1, text: 'Договор № 15' },
    { page: 2, text: 'Покупатель оплачивает\nв течение 30 дней.' },
  ],
}

function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useDocumentsStore()
  store.documents = [makeDocument({ filename: 'contract.pdf' } as never)]
  store.selectedId = 1
  return pinia
}

describe('quote highlighting', () => {
  it('normalizes marks, ellipses and whitespace', () => {
    expect(normalizeQuote('«…оплачивает  в\nтечение…»')).toBe('оплачивает в течение')
  })

  it('matches across line breaks and case', () => {
    const result = highlightQuote('Покупатель оплачивает\nв течение 30 дней.', 'ОПЛАЧИВАЕТ в течение')
    expect(result.found).toBe(true)
    expect(result.parts.find((part) => part.mark)?.text).toBe('оплачивает\nв течение')
  })

  it('falls back to the first words when the tail was paraphrased', () => {
    const text = 'один два три четыре пять шесть семь восемь'
    const result = highlightQuote(text, 'один два три четыре пять шесть совсем другое окончание')
    expect(result.found).toBe(true)
    expect(result.parts.find((part) => part.mark)?.text).toBe('один два три четыре пять шесть')
  })

  it('reports a miss without marking anything', () => {
    expect(highlightQuote('abc', 'xyz')).toEqual({ parts: [{ text: 'abc', mark: false }], found: false })
  })
})

describe('document viewer', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('opens on the page where the quote was located and draws the highlight', async () => {
    i18n.global.locale.value = 'ru'
    const pinia = setup()
    vi.spyOn(documentsApi, 'pages').mockResolvedValue(pages)
    const locate = vi
      .spyOn(documentsApi, 'locate')
      .mockResolvedValue({ page: 2, matched: true, rects: [[0.1, 0.2, 0.5, 0.25]] })
    const wrapper = mount(DocumentViewer, { global: { plugins: [pinia, i18n] }, attachTo: document.body })

    useViewerStore().open({ documentId: 1, page: 1, quote: 'оплачивает в течение' })
    await flushPromises()

    expect(locate).toHaveBeenCalledWith(1, 'оплачивает в течение', 1)
    expect(wrapper.text()).toContain('contract.pdf')
    expect(wrapper.text()).toContain('Стр. 2 из 3')
    expect(wrapper.find('img').attributes('src')).toBe('/api/documents/1/pages/2')
    const highlight = wrapper.get('[data-testid="viewer-highlight"]')
    expect(highlight.attributes('style')).toContain('left: 10%')
    expect(wrapper.find('mark').text()).toBe('оплачивает\nв течение')
    expect(wrapper.text()).toContain('Цитата выделена на странице')

    // Paging away hides the rectangles of page 2.
    await wrapper.get('button[aria-label="Следующая страница"]').trigger('click')
    expect(wrapper.find('img').attributes('src')).toBe('/api/documents/1/pages/3')
    expect(wrapper.find('[data-testid="viewer-highlight"]').exists()).toBe(false)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await flushPromises()
    expect(useViewerStore().isOpen).toBe(false)
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('says so when the quote is not on the page image or in the text', async () => {
    const pinia = setup()
    vi.spyOn(documentsApi, 'pages').mockResolvedValue(pages)
    vi.spyOn(documentsApi, 'locate').mockResolvedValue({ page: 2, matched: false, rects: [] })
    const wrapper = mount(DocumentViewer, { global: { plugins: [pinia, i18n] } })

    useViewerStore().open({ documentId: 1, page: 2, quote: 'nothing like it' })
    await flushPromises()

    expect(wrapper.text()).toContain('was not found word for word')
    expect(wrapper.find('mark').exists()).toBe(false)
    wrapper.unmount()
  })

  it('opens from a contract check finding', async () => {
    const pinia = setup()
    useDocumentsStore().documents = [makeDocument({ status: 'processed', filename: 'contract.pdf' } as never)]
    vi.spyOn(documentsApi, 'checkContract').mockResolvedValue({
      document_id: 1,
      kind: 'contract',
      checks: ['dates'],
      findings: [{ code: 'impossible_date', severity: 'high', quote: '31.02.2026', page: 4, params: {} }],
    })
    const wrapper = mount(ContractCheckPanel, { global: { plugins: [pinia, i18n] } })
    await flushPromises()

    await wrapper.get('.show-in-document').trigger('click')

    expect(useViewerStore().target).toEqual({ documentId: 1, page: 4, quote: '31.02.2026', name: 'contract.pdf' })
  })
})
