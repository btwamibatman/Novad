import { flushPromises, mount, RouterLinkStub, shallowMount } from '@vue/test-utils'
import { ref } from 'vue'

import ContentReviewPanel from '@/components/analysis/ContentReviewPanel.vue'
import LayoutReviewPanel from '@/components/analysis/LayoutReviewPanel.vue'
import SummaryPanel from '@/components/analysis/SummaryPanel.vue'
import AnalysisPanel from '@/components/analysis/AnalysisPanel.vue'
import AIChatWindow from '@/components/chat/AIChatWindow.vue'
import { i18n } from '@/i18n'
import { makeDocument } from '@/__tests__/fixtures'

const mocks = vi.hoisted(() => ({
  store: {
    selectedDocument: null as unknown,
    busy: false,
    isPending: vi.fn().mockReturnValue(false),
    summarize: vi.fn(),
    reviewContent: vi.fn(),
    reviewLayout: vi.fn(),
    load: vi.fn(),
    analyze: vi.fn(),
  },
  getProviderInfo: vi.fn(),
  useDocumentChat: vi.fn(),
  handle: vi.fn(),
  show: vi.fn(),
}))

vi.mock('@/stores/documents', () => ({
  useDocumentsStore: () => mocks.store,
}))

vi.mock('@/api/ai', () => ({
  aiAnalysisApi: { getProviderInfo: mocks.getProviderInfo },
}))

vi.mock('@/composables/useDocumentChat', () => ({
  useDocumentChat: mocks.useDocumentChat,
}))

vi.mock('@/composables/useApiErrorHandler', () => ({
  useApiErrorHandler: () => ({ handle: mocks.handle }),
}))

vi.mock('@/composables/useToasts', () => ({
  useToasts: () => ({ show: mocks.show }),
}))

const panelGlobal = {
  plugins: [i18n],
  stubs: { RouterLink: RouterLinkStub, MarkdownContent: true },
}

describe('protected AI entry points and disclosure', () => {
  afterEach(() => vi.restoreAllMocks())
  beforeEach(() => {
    vi.clearAllMocks()
    i18n.global.locale.value = 'en'
    mocks.store.selectedDocument = makeDocument({ id: 33 })
    mocks.store.busy = false
    mocks.getProviderInfo.mockResolvedValue({
      provider: 'Gemini',
      model: 'gemini-test',
      service_tier: 'paid',
      max_remote_retention_hours: 48,
      requires_verified_artifact: true,
    })
  })

  it('routes Summary to the protected flow with document and task intent', () => {
    const wrapper = shallowMount(SummaryPanel, { global: panelGlobal })
    const link = wrapper.getComponent(RouterLinkStub)

    expect(link.classes()).toContain('primary')
    expect(link.props('to')).toEqual({
      name: 'tools',
      query: { task: 'summary', document_id: '33' },
    })
    expect(wrapper.text()).toContain('Quick text summary')
    wrapper.unmount()
  })

  it.each([
    ['queued', 'В очереди'],
    ['extracting', 'Извлекаем текст'],
    ['ocr', 'Распознаём страницы'],
    ['quality', 'Вычисляем метрики'],
  ])('shows automatic processing stage %s without a manual start prompt', (stage, label) => {
    i18n.global.locale.value = 'ru'
    mocks.store.selectedDocument = makeDocument({
      status: 'analyzing', extracted_text: '',
      analysis_progress: { stage, completed_pages: 1, total_pages: 3 },
    })
    const wrapper = shallowMount(AnalysisPanel, { global: panelGlobal })
    expect(wrapper.get('[role="status"]').text()).toContain(label)
    expect(wrapper.text()).not.toContain('Запустите анализ')
    expect(wrapper.text()).toContain('1 из 3')
    expect(mocks.store.analyze).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('shows a saved-file error and retries the same document', async () => {
    mocks.store.selectedDocument = makeDocument({ id: 33, status: 'failed', error_message: 'OCR failed' })
    const wrapper = shallowMount(AnalysisPanel, { global: panelGlobal })
    expect(wrapper.get('[role="alert"]').text()).toContain('OCR failed')
    expect(wrapper.text()).toContain('Your uploaded file is saved')
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(mocks.store.analyze).toHaveBeenCalledWith(33)
    wrapper.unmount()
  })

  it.each([
    [SummaryPanel, 'summarize'],
    [ContentReviewPanel, 'reviewContent'],
  ] as const)('requires consent for external text actions', async (component, action) => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    const wrapper = shallowMount(component, { global: panelGlobal })
    expect(mocks.store[action]).not.toHaveBeenCalled()
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(mocks.store[action]).not.toHaveBeenCalled()
    confirm.mockReturnValue(true)
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(mocks.store[action]).toHaveBeenCalledWith(...(
      action === 'summarize' ? [33, true] : [33, 'quick', true]
    ))
    wrapper.unmount()
  })

  it('runs local text actions without external consent', async () => {
    mocks.getProviderInfo.mockResolvedValue({ provider: 'ollama' })
    const confirm = vi.spyOn(window, 'confirm')
    const wrapper = shallowMount(SummaryPanel, { global: panelGlobal })
    await wrapper.get('button').trigger('click')
    await flushPromises()
    expect(confirm).not.toHaveBeenCalled()
    expect(mocks.store.summarize).toHaveBeenCalledWith(33, false)
    wrapper.unmount()
  })

  it('routes Content Review to the protected flow and labels extracted-text review as legacy', () => {
    const wrapper = shallowMount(ContentReviewPanel, { global: panelGlobal })
    const link = wrapper.getComponent(RouterLinkStub)

    expect(link.classes()).toContain('primary')
    expect(link.props('to')).toEqual({
      name: 'tools',
      query: { task: 'content_review', document_id: '33' },
    })
    expect(wrapper.text()).toContain('Review extracted text')
    wrapper.unmount()
  })

  it('routes Layout Review to protected PDF and clearly labels the paid original path as legacy', async () => {
    const wrapper = shallowMount(LayoutReviewPanel, { global: panelGlobal })
    await flushPromises()
    const link = wrapper.getComponent(RouterLinkStub)

    expect(link.classes()).toContain('primary')
    expect(link.props('to')).toEqual({
      name: 'tools',
      query: { task: 'layout_review', document_id: '33' },
    })
    expect(wrapper.text()).toContain('Review original page layout')
    wrapper.unmount()
  })

  it('fails closed with an accurate message when Layout provider disclosure is unavailable', async () => {
    mocks.getProviderInfo.mockRejectedValue(new Error('offline'))
    const wrapper = shallowMount(LayoutReviewPanel, { global: panelGlobal })
    await flushPromises()

    expect(wrapper.text()).toContain('Provider details are unavailable')
    expect(wrapper.text()).not.toContain('blocked for the unpaid service tier')
    wrapper.unmount()
  })

  it('keeps chat grid structure intact and explains local processing without model names', async () => {
    const document = makeDocument({ id: 33 })
    mocks.useDocumentChat.mockReturnValue({
      open: ref(true),
      maximized: ref(false),
      position: ref(null),
      selectedDocumentId: ref(33),
      messages: ref([]),
      asking: ref(false),
      status: ref('idle'),
      elapsedSeconds: ref(0),
      errorMessage: ref(''),
      retry: vi.fn(),
      processedDocuments: ref([document]),
      selectedDocument: ref(document),
      ask: vi.fn(),
      abortRequest: vi.fn(),
      clearSessionMessages: vi.fn(),
    })

    const wrapper = mount(AIChatWindow, { global: { plugins: [i18n], stubs: { RouterLink: true } } })
    await flushPromises()

    expect(wrapper.get('.ai-chat-body').element.children).toHaveLength(3)
    expect(wrapper.text()).toContain('Text is processed locally.')
    expect(wrapper.text()).not.toContain('Gemini')
    expect(wrapper.text()).not.toContain('gemini-test')
    expect(wrapper.find('.ai-chat-context a').exists()).toBe(false)
    wrapper.unmount()
  })
})
