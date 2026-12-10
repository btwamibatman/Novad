import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

import { libraryApi } from '@/api/library'
import { i18n } from '@/i18n'
import { useDocumentsStore } from '@/stores/documents'
import LibraryView from '@/views/LibraryView.vue'
import { makeDocument } from './fixtures'

describe('pseudonymization key download warning', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('requires explicit confirmation before downloading the pseudonymization key', async () => {
    i18n.global.locale.value = 'ru'
    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useDocumentsStore()
    store.documents = [makeDocument({ id: 5, filename: 'contract.pdf', status: 'processed' } as never)]

    vi.spyOn(libraryApi, 'pseudonymize').mockResolvedValue({
      document_id: 5,
      filename: 'contract.pdf',
      text: '[PERSON_1]',
      mapping: { '[PERSON_1]': 'Иванов И.И.' },
      entity_count: 1,
      categories: { PERSON: 1 },
    })

    const createObjectURL = vi.fn(() => 'blob:mock')
    const revokeObjectURL = vi.fn()
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL })
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    const wrapper = mount(LibraryView, { global: { plugins: [pinia, i18n] } })
    await flushPromises()

    await wrapper.find('#pseudo-document').setValue(5)
    await wrapper.findAll('button').find((b) => b.text().includes('Создать копию'))!.trigger('click')
    await flushPromises()

    // Clicking "Download key" does NOT download yet; shows warning alert instead
    await wrapper.find('[data-testid="request-key-download"]').trigger('click')
    expect(clickSpy).not.toHaveBeenCalled()
    const alert = wrapper.find('[role="alert"]')
    expect(alert.exists()).toBe(true)
    expect(alert.text()).toContain('ключ раскрывает все скрытые персональные данные')

    // Confirming triggers the download and hides the warning
    await wrapper.find('[data-testid="confirm-key-download"]').trigger('click')
    expect(clickSpy).toHaveBeenCalledTimes(1)
    expect(createObjectURL).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    vi.unstubAllGlobals()
  })
})
