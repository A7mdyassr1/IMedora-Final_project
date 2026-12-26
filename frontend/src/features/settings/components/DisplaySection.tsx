import { useState } from 'react'

import { useLanguage } from '../../../locales/languageStore'
import type { Language } from '../../../locales/translations'
import type { ThemePreference } from '../context/preferencesStore'
import { usePreferences } from '../context/usePreferences'
import SettingsSection, { type Feedback } from './SettingsSection'

const themes: { value: ThemePreference; ar: string; en: string; surface: string; panel: string; line: string }[] = [
  { value: 'light', ar: 'فاتح', en: 'Light', surface: '#f4f7f8', panel: '#ffffff', line: '#dbe5e8' },
  { value: 'dark', ar: 'داكن', en: 'Dark', surface: '#102a35', panel: '#173b50', line: '#35515c' },
  { value: 'system', ar: 'حسب الجهاز', en: 'Same as device', surface: 'linear-gradient(90deg,#f4f7f8 50%,#102a35 50%)', panel: 'linear-gradient(90deg,#fff 50%,#173b50 50%)', line: '#8da1a8' },
]
const choice = (selected: boolean) => `rounded-xl border-2 p-3 text-start focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700 ${selected ? 'border-teal-600 bg-teal-50' : 'border-slate-200 hover:border-slate-300'}`

export default function DisplaySection({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { language, setLanguage, text } = useLanguage()
  const { theme, setTheme } = usePreferences()
  const [draft, setDraft] = useState<{ language?: Language; theme?: ThemePreference }>({})
  const [feedback, setFeedback] = useState<Feedback>(null)
  const chosen = { language: draft.language ?? language, theme: draft.theme ?? theme }
  const dirty = chosen.language !== language || chosen.theme !== theme

  function pick(next: typeof draft) {
    const all = { ...draft, ...next }
    setDraft(all); setFeedback(null)
    onDirty((all.language ?? language) !== language || (all.theme ?? theme) !== theme)
  }
  function save() {
    setLanguage(chosen.language); setTheme(chosen.theme); setDraft({}); onDirty(false)
    setFeedback({ tone: 'success', text: chosen.language === 'ar' ? 'تم حفظ اللغة والمظهر على هذا الجهاز.' : 'Language and display were saved on this device.' })
  }
  return (
    <SettingsSection title={text('اللغة والعرض', 'Language and display')} dirty={dirty} busy={false} feedback={feedback} onSave={save}
      description={text('لغة التطبيق ومظهره على هذا الجهاز.', 'The language and look of the app on this device.')}>
      <fieldset>
        <legend className="mb-3 text-sm font-semibold text-slate-700">{text('اللغة', 'Language')}</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {([['ar', 'العربية', 'من اليمين إلى اليسار'], ['en', 'English', 'Left to right']] as const).map(([value, title, detail]) => (
            <button key={value} type="button" lang={value} aria-pressed={chosen.language === value} onClick={() => pick({ language: value })} className={choice(chosen.language === value)}>
              <span className="block text-sm font-bold text-slate-800">{title}</span><span className="mt-1 block text-xs text-slate-500">{detail}</span>
            </button>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-3 text-sm font-semibold text-slate-700">{text('المظهر', 'Appearance')}</legend>
        <div className="grid gap-3 sm:grid-cols-3">
          {themes.map((option) => (
            <button key={option.value} type="button" aria-pressed={chosen.theme === option.value} onClick={() => pick({ theme: option.value })} className={choice(chosen.theme === option.value)}>
              <span aria-hidden="true" className="mb-3 block h-16 overflow-hidden rounded-lg border p-2" style={{ background: option.surface, borderColor: option.line }}>
                <span className="block h-3 w-1/2 rounded" style={{ background: option.panel, border: `1px solid ${option.line}` }} />
                <span className="mt-2 block h-6 w-4/5 rounded" style={{ background: option.panel, border: `1px solid ${option.line}` }} />
              </span>
              <span className="block text-sm font-bold text-slate-800">{text(option.ar, option.en)}</span>
            </button>
          ))}
        </div>
      </fieldset>
    </SettingsSection>
  )
}
