import { useEffect, useRef, useState } from 'react'
import { ChevronDown, Globe } from 'lucide-react'
import { useLanguage } from '../locales/languageStore'

export default function LanguageSwitcher() {
  const { language, setLanguage } = useLanguage()
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const closeOnOutsideClick = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', closeOnOutsideClick)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('mousedown', closeOnOutsideClick)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])

  return (
    <div className="language-control" ref={rootRef}>
      <button
        type="button"
        className="language-switcher"
        onClick={() => setOpen((value) => !value)}
        aria-label={language === 'ar' ? 'اختيار اللغة، الحالية العربية' : 'Choose language, currently English'}
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <Globe size={16} aria-hidden="true" />
        <span>{language === 'ar' ? 'العربية' : 'English'}</span>
        <ChevronDown size={16} className="language-chevron" aria-hidden="true" />
      </button>
      {open && (
        <div className="language-menu" role="menu" aria-label={language === 'ar' ? 'اختيار اللغة' : 'Choose language'}>
          <button type="button" role="menuitemradio" aria-checked={language === 'ar'} onClick={() => { setLanguage('ar'); setOpen(false) }}>العربية</button>
          <button type="button" role="menuitemradio" aria-checked={language === 'en'} onClick={() => { setLanguage('en'); setOpen(false) }}>English</button>
        </div>
      )}
    </div>
  )
}
