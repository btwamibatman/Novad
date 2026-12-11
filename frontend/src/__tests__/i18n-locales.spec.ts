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

  it('kk translates every key except brand names and symbols', () => {
    const untranslated = ['page.title', 'header.title', 'theme.sun', 'theme.moon']
    const kkKeys = new Set(Object.keys(kk))
    expect(Object.keys(ru).filter((key) => !kkKeys.has(key) && !untranslated.includes(key))).toEqual([])
  })

  it('kk keeps the same placeholders as ru', () => {
    const placeholders = (value: string) => (value.match(/\{\w+\}/g) ?? []).sort()
    const source = ru as Record<string, string>
    const mismatched = Object.entries(kk as Record<string, string>).filter(
      ([key, value]) => JSON.stringify(placeholders(value)) !== JSON.stringify(placeholders(source[key] ?? '')),
    )
    expect(mismatched).toEqual([])
  })

  it('kk falls back to Russian only for untranslated keys', () => {
    const { t } = i18n.global
    expect(t('nav.cases', {}, { locale: 'kk' })).toBe('Істер')
    expect(t('tools.editor.undo', {}, { locale: 'kk' })).toBe('Болдырмау')
    expect(t('header.title', {}, { locale: 'kk' })).toBe('Novad')
  })

  it('offers Russian first', () => {
    expect(supportedLocales[0]).toBe('ru')
  })
})
