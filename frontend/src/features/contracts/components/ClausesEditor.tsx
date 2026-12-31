import { useState } from 'react'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'

import { Field, Notice, Tabs } from '../../../components/ui/form'
import { inputClass, primaryButton, secondaryButton } from '../../../components/ui/form-styles'
import UnsavedChanges from '../../../components/ui/UnsavedChanges'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import type { Clause, ClauseSet, ClausesResponse } from '../../../types/contract.types'

/** Edits numbered clauses in both languages. `onReset` returns to the parent template. */
export default function ClausesEditor({ data, onSave, onReset, resetLabel }: {
  data: ClausesResponse; onSave: (clauses: ClauseSet) => Promise<ClausesResponse>; onReset?: () => Promise<ClausesResponse>; resetLabel?: string
}) {
  const { language, text } = useLanguage()
  const [current, setCurrent] = useState(data)
  const [draft, setDraft] = useState<ClauseSet>(data.clauses)
  const [side, setSide] = useState<'ar' | 'en'>(language)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const dirty = draft !== current.clauses
  const list = draft[side]
  const locked = !current.editable || busy

  function change(next: Clause[]) { setDraft({ ...draft, [side]: next }); setFeedback(null) }
  function move(index: number, step: number) { const next = [...list]; [next[index], next[index + step]] = [next[index + step], next[index]]; change(next) }
  async function run(action: () => Promise<ClausesResponse>, done: string) {
    setBusy(true); setFeedback(null)
    try { const saved = await action(); setCurrent(saved); setDraft(saved.clauses); setFeedback({ tone: 'success', text: done }) }
    catch (reason) { setFeedback({ tone: 'error', text: apiErrorText(reason, language) }) } finally { setBusy(false) }
  }
  function save() {
    if ([...draft.ar, ...draft.en].some((clause) => !clause.title.trim() || !clause.text.trim())) { setFeedback({ tone: 'error', text: text('لكل بند عنوان ونص.', 'Every clause needs a title and a text.') }); return }
    void run(() => onSave(draft), text('تم حفظ البنود.', 'The clauses were saved.'))
  }
  return (
    <div className="space-y-4">
      <UnsavedChanges when={dirty} />
      <Tabs label={text('لغة البنود', 'Language of the clauses')} tabs={[{ id: 'ar', label: 'العربية' }, { id: 'en', label: 'English' }]} value={side} onChange={setSide} />
      {current.editable && <p className="text-xs leading-6 text-slate-500">{text('تُملأ الكلمات بين القوسين { } من بيانات العقد: ', 'Words in braces { } are filled in from the contract: ')}<span dir="ltr">{current.placeholders.map((name) => `{${name}}`).join(' ')}</span></p>}
      <ol dir={side === 'ar' ? 'rtl' : 'ltr'} className="space-y-3">
        {list.map((clause, index) => (
          <li key={index} className="rounded-lg border border-slate-200 p-4">
            {locked && !busy ? <><h3 className="text-sm font-bold text-[#173b50]">{index + 1}. {clause.title}</h3><p className="mt-1 whitespace-pre-wrap text-sm leading-7 text-slate-700">{clause.text}</p></> : <>
              <div className="flex items-end gap-2">
                <Field label={`${index + 1}. ${text('عنوان البند', 'Clause title')}`} className="flex-1"><input maxLength={255} value={clause.title} disabled={busy} onChange={(event) => change(list.map((c, i) => i === index ? { ...c, title: event.target.value } : c))} className={inputClass} /></Field>
                {([[ArrowUp, -1, text('تحريك لأعلى', 'Move up'), index === 0], [ArrowDown, 1, text('تحريك لأسفل', 'Move down'), index === list.length - 1]] as const).map(([Icon, step, label, off]) => <button key={step} type="button" aria-label={label} title={label} disabled={off || busy} onClick={() => move(index, step)} className="grid h-11 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 disabled:opacity-40"><Icon size={16} /></button>)}
                <button type="button" aria-label={text('حذف البند', 'Delete clause')} title={text('حذف البند', 'Delete clause')} disabled={list.length === 1 || busy} onClick={() => change(list.filter((_, i) => i !== index))} className="grid h-11 w-9 place-items-center rounded-lg text-rose-700 hover:bg-rose-50 disabled:opacity-40"><Trash2 size={16} /></button>
              </div>
              <textarea aria-label={text(`نص البند ${index + 1}`, `Text of clause ${index + 1}`)} rows={3} maxLength={4000} value={clause.text} disabled={busy} onChange={(event) => change(list.map((c, i) => i === index ? { ...c, text: event.target.value } : c))} className={`${inputClass} leading-7`} />
            </>}
          </li>
        ))}
      </ol>
      {feedback && <Notice tone={feedback.tone}>{feedback.text}</Notice>}
      {current.editable && <div className="flex flex-wrap justify-between gap-2">
        <button type="button" className={secondaryButton} disabled={busy || list.length >= 40} onClick={() => change([...list, { title: '', text: '' }])}><Plus size={16} aria-hidden="true" />{text('إضافة بند', 'Add clause')}</button>
        <div className="flex flex-wrap gap-2">
          {onReset && <button type="button" className={secondaryButton} disabled={busy} onClick={() => void run(onReset, text('تمت استعادة البنود.', 'The clauses were restored.'))}>{resetLabel}</button>}
          <button type="button" className={primaryButton} disabled={busy || !dirty} onClick={save}>{busy ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ البنود', 'Save clauses')}</button>
        </div>
      </div>}
    </div>
  )
}
