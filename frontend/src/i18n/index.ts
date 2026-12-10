import { createI18n } from 'vue-i18n'

import en from './en.json'
import kk from './kk.json'
import ru from './ru.json'
import sharedRefinementEn from './shared-refinement.en.json'
import sharedRefinementRu from './shared-refinement.ru.json'
import toolsRefinementEn from './tools-refinement.en.json'
import toolsRefinementRu from './tools-refinement.ru.json'
import { readStoredValue } from '@/utils/storage'

export type AppLocale = 'ru' | 'kk' | 'en'

export const supportedLocales: AppLocale[] = ['ru', 'kk', 'en']

export const localeLabels: Record<AppLocale, { short: string; full: string }> = {
  ru: { short: 'RUS', full: 'Русский' },
  kk: { short: 'ҚАЗ', full: 'Қазақша' },
  en: { short: 'ENG', full: 'English' },
}

function initialLocale(): AppLocale {
  const stored = readStoredValue('document-console-language')
  return supportedLocales.includes(stored as AppLocale) ? (stored as AppLocale) : 'ru'
}

export const i18n = createI18n({
  legacy: false,
  locale: initialLocale(),
  // kk.json is a partial translation (to be reviewed by a native speaker); missing keys fall back to Russian.
  fallbackLocale: { kk: ['ru'], default: ['en'] },
  fallbackWarn: false,
  missingWarn: false,
  messages: {
    ru: { ...ru, ...sharedRefinementRu, ...toolsRefinementRu },
    kk,
    en: { ...en, ...sharedRefinementEn, ...toolsRefinementEn },
  },
})
