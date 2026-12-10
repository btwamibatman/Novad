import { describe, expect, it } from 'vitest'

import en from '@/i18n/en.json'
import kk from '@/i18n/kk.json'
import ru from '@/i18n/ru.json'
import { i18n, supportedLocales } from '@/i18n'

describe('locales', () => {
  it('ru and en define the same keys', () => {
    expect(Object.keys(ru).sort()).toEqual(Object.keys(en).sort())
  })

  it('kk only translates keys that exist in ru', () => {
    const ruKeys = new Set(Object.keys(ru))
    expect(Object.keys(kk).filter((key) => !ruKeys.has(key))).toEqual([])
  })

  it('kk falls back to Russian for untranslated keys', () => {
    const { t } = i18n.global
    expect(t('nav.cases', {}, { locale: 'kk' })).toBe('Істер')
    expect(t('common.pdf_only', {}, { locale: 'kk' })).toBe((ru as Record<string, string>)['common.pdf_only'])
  })

  it('offers Russian first', () => {
    expect(supportedLocales[0]).toBe('ru')
  })
})
