import { useCallback, useLayoutEffect, useMemo, useState, type ReactNode } from 'react'
import { translations, type Language } from './translations'
import { LanguageContext, type LanguageContextValue } from './languageStore'
import { getLanguageDirection } from './direction.utils'

function getSavedLanguage(): Language {
  return localStorage.getItem('imedora-language') === 'en' ? 'en' : 'ar'
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(getSavedLanguage)

  const changeLanguage = useCallback((nextLanguage: Language) => {
    document.documentElement.lang = nextLanguage
    document.documentElement.dir = getLanguageDirection(nextLanguage)
    document.documentElement.dataset.language = nextLanguage
    localStorage.setItem('imedora-language', nextLanguage)
    setLanguage(nextLanguage)
  }, [])

  useLayoutEffect(() => {
    const direction = getLanguageDirection(language)
    document.documentElement.lang = language
    document.documentElement.dir = direction
    document.documentElement.dataset.language = language
    localStorage.setItem('imedora-language', language)
  }, [language])

  const value = useMemo<LanguageContextValue>(() => ({
    language,
    setLanguage: changeLanguage,
    t: (key) => translations[language][key],
    text: (arabic, english) => language === 'ar' ? arabic : english,
  }), [language, changeLanguage])

  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

