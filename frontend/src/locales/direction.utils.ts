import type { Language } from './translations'

export function getLanguageDirection(language: Language): 'rtl' | 'ltr' {
  return language === 'ar' ? 'rtl' : 'ltr'
}

export function getLanguageLocale(language: Language): 'ar-EG' | 'en-US' {
  return language === 'ar' ? 'ar-EG' : 'en-US'
}

export function getLanguageFont(language: Language): 'Cairo' | 'Inter' {
  return language === 'ar' ? 'Cairo' : 'Inter'
}
