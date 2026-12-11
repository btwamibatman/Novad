import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { h } from 'vue'

import { feedbackApi } from '@/api/feedback'
import AnswerFeedback from '@/components/common/AnswerFeedback.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { i18n } from '@/i18n'
import { answerText, citedDocumentIds } from '@/utils/answerText'

const conclusions = [
  {
    observation: 'Срок оплаты 45 дней',
    suggestion: '',
    requires_review: false,
    citations: [
      { chunk_index: 0, quote: 'в течение 45 дней', page: 2, text_matched: true, document_id: 4 },
      { chunk_index: 1, quote: 'счёт № 7', page: null, text_matched: true, document_id: 9 },
      { chunk_index: 2, quote: 'повтор', page: 1, text_matched: true, document_id: 4 },
    ],
  },
]

describe('answer feedback', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('builds answer text with quotes and the cited documents', () => {
    expect(answerText('', conclusions)).toBe('Срок оплаты 45 дней\n  «в течение 45 дней» (p. 2)\n  «счёт № 7»\n  «повтор» (p. 1)')
    expect(citedDocumentIds(conclusions)).toEqual([4, 9])
  })

  it('sends "wrong" with a comment and thanks the user', async () => {
    i18n.global.locale.value = 'ru'
    const create = vi.spyOn(feedbackApi, 'create').mockResolvedValue({} as never)
    const wrapper = mount(AnswerFeedback, {
      props: { scope: 'case', question: 'Срок оплаты?', answer: '45 дней', caseId: 3, sourceDocumentIds: [4] },
      global: { plugins: [createPinia(), i18n] },
    })

    await wrapper.get('[data-testid="feedback-wrong"]').trigger('click')
    await wrapper.get('textarea').setValue('В договоре 30 дней')
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(create).toHaveBeenCalledWith({
      scope: 'case',
      verdict: 'wrong',
      question: 'Срок оплаты?',
      answer: '45 дней',
      comment: 'В договоре 30 дней',
      document_id: null,
      case_id: 3,
      source_document_ids: [4],
    })
    expect(wrapper.text()).toContain('Спасибо — сохранено')

    // A new answer resets the control.
    await wrapper.setProps({ answer: '30 дней' })
    expect(wrapper.find('[data-testid="feedback-wrong"]').exists()).toBe(true)
  })

  it('sends "helpful" in one click and keeps the buttons if saving fails', async () => {
    const create = vi.spyOn(feedbackApi, 'create').mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({} as never)
    const wrapper = mount(AnswerFeedback, {
      props: { scope: 'document_chat', question: 'Q', answer: 'A', documentId: 1 },
      global: { plugins: [createPinia(), i18n] },
    })

    await wrapper.get('.feedback-actions .button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="feedback-wrong"]').exists()).toBe(true)
    await wrapper.get('.feedback-actions .button').trigger('click')
    await flushPromises()

    expect(create).toHaveBeenLastCalledWith(expect.objectContaining({ verdict: 'helpful', comment: '', document_id: 1 }))
    expect(wrapper.text()).toContain('Thanks for the feedback.')
  })
})

describe('empty state', () => {
  it('shows title, steps and actions', () => {
    const wrapper = mount({
      render: () =>
        h(EmptyState, { title: 'Nothing yet', steps: ['one', 'two'] }, { default: () => h('button', { class: 'button' }, 'Go') }),
    })
    expect(wrapper.findAll('li').map((li) => li.text())).toEqual(['one', 'two'])
    expect(wrapper.get('.empty-actions button').text()).toBe('Go')
  })
})
