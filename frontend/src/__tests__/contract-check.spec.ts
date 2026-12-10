import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

import { documentsApi } from '@/api/documents'
import ContractCheckPanel from '@/components/analysis/ContractCheckPanel.vue'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import type { ContractReview } from '@/types/document'
import { makeDocument } from './fixtures'

const review: ContractReview = {
  document_id: 1,
  kind: 'contract',
  checks: ['amount_words', 'identifiers', 'sections'],
  findings: [
    { code: 'amount_words_mismatch', severity: 'high', page: 2,
      quote: '1 200 000 (один миллион сто тысяч) тенге', params: { digits: '1200000', words: '1100000' } },
    { code: 'missing_section', severity: 'low', page: null, quote: '', params: { section: 'force_majeure' } },
  ],
}

async function mountPanel(status = 'processed') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useDocumentsStore()
  store.documents = [makeDocument({ status } as never)]
  store.selectedId = 1
  const wrapper = mount(ContractCheckPanel, { global: { plugins: [pinia, i18n] } })
  await flushPromises()
  return wrapper
}

describe('contract check panel', () => {
  afterEach(() => { vi.restoreAllMocks(); i18n.global.locale.value = 'en' })

  it('shows translated findings with their quotes and what was checked', async () => {
    i18n.global.locale.value = 'ru'
    const check = vi.spyOn(documentsApi, 'checkContract').mockResolvedValue(review)
    const wrapper = await mountPanel()

    expect(check).toHaveBeenCalledWith(1)
    const items = wrapper.findAll('.finding')
    expect(items).toHaveLength(2)
    expect(items[0]!.classes()).toContain('high')
    expect(items[0]!.text()).toContain('Сумма цифрами (1200000) не совпадает с суммой прописью (1100000)')
    expect(items[0]!.text()).toContain('один миллион сто тысяч')
    expect(items[0]!.text()).toContain('стр. 2')
    expect(items[1]!.text()).toContain('Не найден раздел: форс-мажор')
    expect(wrapper.text()).toContain('критичных: 1, предупреждений: 0, замечаний: 1')
    expect(wrapper.text()).toContain('Проверено: суммы прописью, ИИН/БИН, разделы договора')
  })

  it('does not call the API before the document is processed', async () => {
    const check = vi.spyOn(documentsApi, 'checkContract')
    const wrapper = await mountPanel('uploaded')
    expect(check).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('Process the document first.')
  })

  it('says that no findings is not a legal opinion', async () => {
    vi.spyOn(documentsApi, 'checkContract').mockResolvedValue({ ...review, findings: [] })
    const wrapper = await mountPanel()
    expect(wrapper.text()).toContain('This is not a legal opinion.')
  })
})
