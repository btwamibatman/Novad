import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import StatusBadge from '@/components/common/StatusBadge.vue'
import {
  aiJobStatusTone,
  artifactStatusTone,
  deadlineStatusTone,
  documentStatusTone,
  toolJobStatusTone,
} from '@/utils/status'

describe('StatusBadge', () => {
  it('renders the tone class and keeps status hook classes from the parent', () => {
    const wrapper = mount(StatusBadge, { props: { tone: 'danger' }, attrs: { class: 'failed' }, slots: { default: 'Ошибка' } })
    expect(wrapper.classes()).toEqual(expect.arrayContaining(['badge', 'tone-danger', 'failed']))
    expect(wrapper.text()).toBe('Ошибка')
  })

  it('defaults to neutral', () => {
    expect(mount(StatusBadge).classes()).toContain('tone-neutral')
  })
})

describe('status tones', () => {
  it('maps every family consistently: done is success, broken is danger, attention is warning', () => {
    expect(documentStatusTone('processed')).toBe('success')
    expect(toolJobStatusTone('completed')).toBe('success')
    expect(artifactStatusTone('ready_for_ai')).toBe('success')
    expect(aiJobStatusTone('completed')).toBe('success')

    expect(documentStatusTone('failed')).toBe('danger')
    expect(toolJobStatusTone('failed')).toBe('danger')
    expect(artifactStatusTone('failed')).toBe('danger')
    expect(aiJobStatusTone('failed')).toBe('danger')
    expect(deadlineStatusTone('overdue')).toBe('danger')

    expect(toolJobStatusTone('review')).toBe('warning')
    expect(artifactStatusTone('needs_review')).toBe('warning')
    expect(deadlineStatusTone('soon')).toBe('warning')

    expect(documentStatusTone('analyzing')).toBe('info')
    expect(aiJobStatusTone('cancelled')).toBe('neutral')
  })
})
