import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import { casesApi } from '@/api/cases'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import type { CaseDeadline, CaseDetail, CaseReview } from '@/types/document'
import CasesView from '@/views/CasesView.vue'

const sampleDetail: CaseDetail = {
  id: 7,
  name: 'Supply case',
  created_at: '2026-12-10T00:00:00Z',
  documents: [
    { document_id: 1, filename: 'contract.pdf', status: 'processed', facts_extracted: false },
    { document_id: 2, filename: 'invoice.pdf', status: 'processed', facts_extracted: false },
  ],
  parties: [],
  facts: [],
  timeline: [],
  contradictions: [],
}

const sampleReview: CaseReview = {
  case_id: 7,
  findings: [
    {
      code: 'invoice_exceeds_contract',
      severity: 'high',
      primary_document_id: 1,
      primary_document_name: 'contract.pdf',
      primary_page: 1,
      primary_quote: 'Сумма договора 1 000 000 тенге',
      secondary_document_id: 2,
      secondary_document_name: 'invoice.pdf',
      secondary_page: 2,
      secondary_quote: 'Итого к оплате: 1 500 000 тенге',
      params: { invoice_amount: '1500000', contract_amount: '1000000' },
    },
  ],
}

async function mountCaseDetail() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useDocumentsStore()
  store.documents = []
  vi.spyOn(store, 'load').mockResolvedValue()

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/cases/:id?', component: CasesView }],
  })
  await router.push('/cases/7')
  await router.isReady()

  const wrapper = mount(CasesView, { global: { plugins: [pinia, i18n, router] } })
  await flushPromises()
  return wrapper
}

describe('CasesView cross-document review', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('renders cross-document findings with quotes from both documents', async () => {
    i18n.global.locale.value = 'ru'
    vi.spyOn(casesApi, 'get').mockResolvedValue(sampleDetail)
    const reviewSpy = vi.spyOn(casesApi, 'review').mockResolvedValue(sampleReview)

    const wrapper = await mountCaseDetail()
    expect(reviewSpy).toHaveBeenCalledWith(7)
    expect(wrapper.text()).toContain('Сверка документов дела (без ИИ)')
    expect(wrapper.text()).toContain('Сумма в счёте/акте (1500000) превышает сумму договора (1000000)')
    expect(wrapper.text()).toContain('contract.pdf')
    expect(wrapper.text()).toContain('Сумма договора 1 000 000 тенге')
    expect(wrapper.text()).toContain('invoice.pdf')
    expect(wrapper.text()).toContain('Итого к оплате: 1 500 000 тенге')
  })

  it('shows empty review message when no discrepancies are found', async () => {
    vi.spyOn(casesApi, 'get').mockResolvedValue(sampleDetail)
    vi.spyOn(casesApi, 'review').mockResolvedValue({ case_id: 7, findings: [] })

    const wrapper = await mountCaseDetail()
    expect(wrapper.text()).toContain('No cross-document discrepancies found between the contract and invoices/acts.')
    const link = wrapper.find('a[download]')
    expect(link.exists()).toBe(true)
    expect(link.attributes('href')).toBe('/api/cases/7/report?format=html')
    expect(link.text()).toContain('Download report')
  })

  it('renders deadlines calendar on the cases list page', async () => {
    i18n.global.locale.value = 'ru'
    const deadlines: CaseDeadline[] = [
      {
        case_id: 7,
        case_name: 'Supply case',
        document_id: 1,
        document_name: 'contract.pdf',
        key: 'due_date',
        label: 'Срок исполнения / оплаты',
        date: '2025-03-05',
        status: 'overdue',
        days_remaining: -5,
        page: 1,
        quote: 'оплата до 05.03.2025',
      },
      {
        case_id: 8,
        case_name: 'Delivery case',
        document_id: 2,
        document_name: 'supply.pdf',
        key: 'delivery_date',
        label: 'Срок поставки',
        date: '2025-03-12',
        status: 'soon',
        days_remaining: 2,
        page: 2,
        quote: 'поставка 12.03.2025',
      },
    ]
    vi.spyOn(casesApi, 'list').mockResolvedValue([])
    vi.spyOn(casesApi, 'deadlines').mockResolvedValue(deadlines)

    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useDocumentsStore()
    store.documents = []
    vi.spyOn(store, 'load').mockResolvedValue()

    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/cases/:id?', component: CasesView }],
    })
    await router.push('/cases')
    await router.isReady()

    const wrapper = mount(CasesView, { global: { plugins: [pinia, i18n, router] } })
    await flushPromises()

    expect(wrapper.text()).toContain('Календарь сроков')
    expect(wrapper.text()).toContain('Просрочено')
    expect(wrapper.text()).toContain('≤ 7 дней')
    expect(wrapper.text()).toContain('2025-03-05')
    expect(wrapper.text()).toContain('Supply case')
  })
})
