import type { FormEvent, ReactNode } from 'react'

import { Notice } from '../../../components/ui/form'
import { cardClass, primaryButton } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'

export type Feedback = { tone: 'success' | 'error'; text: string } | null

/** One settings section: title, one line of explanation, fields, and its own save button. */
export default function SettingsSection({ title, description, dirty, busy, feedback, onSave, saveLabel, children }: {
  title: string; description: string; dirty: boolean; busy: boolean; feedback: Feedback; onSave: () => void; saveLabel?: string; children: ReactNode
}) {
  const { text } = useLanguage()
  function submit(event: FormEvent) {
    event.preventDefault()
    if (dirty && !busy) onSave()
  }
  return (
    <form onSubmit={submit} className={cardClass} noValidate>
      <header className="mb-6 border-b border-slate-100 pb-4">
        <h2 className="text-lg font-extrabold text-[#173b50]">{title}</h2>
        <p className="mt-1 text-sm leading-6 text-slate-500">{description}</p>
      </header>
      <div className="space-y-6">{children}</div>
      <footer className="mt-7 space-y-3 border-t border-slate-100 pt-5">
        {feedback && <Notice tone={feedback.tone}>{feedback.text}</Notice>}
        <div className="flex flex-wrap items-center justify-end gap-3">
          {dirty && !busy && <span className="text-xs font-semibold text-amber-800">{text('تغييرات غير محفوظة', 'Unsaved changes')}</span>}
          <button type="submit" className={primaryButton} disabled={!dirty || busy}>{busy ? text('جارٍ الحفظ...', 'Saving...') : saveLabel ?? text('حفظ التغييرات', 'Save changes')}</button>
        </div>
      </footer>
    </form>
  )
}
