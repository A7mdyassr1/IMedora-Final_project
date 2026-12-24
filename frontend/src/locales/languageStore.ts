import { createContext, useContext } from 'react'
import { translations, type Language, type TranslationKey } from './translations'

export interface LanguageContextValue {
  language: Language
  setLanguage: (language: Language) => void
  t: (key: TranslationKey) => string
  text: (arabic: string, english: string) => string
}

const defaultLanguageContext: LanguageContextValue = {
  language: 'ar',
  setLanguage: () => {},
  t: (key) => translations.ar[key],
  text: (arabic) => arabic,
}

export const LanguageContext = createContext<LanguageContextValue>(defaultLanguageContext)

export function useLanguage() {
  return useContext(LanguageContext)
}
