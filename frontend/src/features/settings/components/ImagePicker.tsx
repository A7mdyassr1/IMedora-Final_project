import { useEffect, useId, useState, type ReactNode } from 'react'
import { Trash2, Upload } from 'lucide-react'

import { secondaryButton } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'

/** `undefined` = unchanged, a file = replace, `null` = remove. */
export type ImageChange = File | null | undefined

const MAX_MB = 5

/** Choose, preview or remove one picture. Nothing is sent until the form is saved. */
export default function ImagePicker({ label, hint, current, hasCurrent, change, onChange, disabled, maxMb = MAX_MB, round = false }: {
  label: string; hint?: string; current: ReactNode; hasCurrent: boolean; change: ImageChange; onChange: (next: ImageChange) => void
  disabled?: boolean; maxMb?: number; round?: boolean
}) {
  const { text } = useLanguage()
  const id = useId()
  const [error, setError] = useState('')
  const [preview, setPreview] = useState<string | null>(null)

  useEffect(() => {
    const url = change ? URL.createObjectURL(change) : null
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPreview(url)
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [change])

  function choose(file: File | undefined) {
    if (!file) return
    if (!['image/png', 'image/jpeg'].includes(file.type)) { setError(text('اختر صورة PNG أو JPEG فقط.', 'Choose a PNG or JPEG picture.')); return }
    if (file.size > maxMb * 1024 * 1024) { setError(text(`حجم الصورة أكبر من ${maxMb} ميجابايت.`, `The picture is larger than ${maxMb} MB.`)); return }
    setError('')
    onChange(file)
  }

  const shown = change === undefined ? hasCurrent : change !== null
  return (
    <div className="flex flex-wrap items-center gap-4">
      <div className={`grid shrink-0 place-items-center overflow-hidden border border-slate-200 bg-white ${round ? 'h-20 w-20 rounded-full' : 'h-20 w-32 rounded-lg p-2'}`}>
        {change === undefined ? current : preview
          ? <img src={preview} alt="" className={round ? 'h-full w-full object-cover' : 'max-h-full max-w-full object-contain'} />
          : <span className="px-1 text-center text-xs text-slate-500">{text('ستُحذف عند الحفظ', 'Removed when saved')}</span>}
      </div>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-slate-700">{label}</p>
        <p className="mt-0.5 text-xs leading-5 text-slate-500">{hint ?? text(`PNG أو JPEG، حتى ${maxMb} ميجابايت.`, `PNG or JPEG, up to ${maxMb} MB.`)}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <label htmlFor={id} className={`${secondaryButton} cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-teal-700 ${disabled ? 'pointer-events-none opacity-55' : ''}`}>
            <Upload size={16} aria-hidden="true" />{shown ? text('استبدال', 'Replace') : text('اختيار صورة', 'Choose picture')}
            <input id={id} type="file" accept="image/png,image/jpeg" className="sr-only" disabled={disabled} aria-label={`${label}: ${text('اختيار صورة', 'Choose picture')}`}
              onChange={(event) => { choose(event.target.files?.[0]); event.target.value = '' }} />
          </label>
          {shown && <button type="button" className={secondaryButton} disabled={disabled} onClick={() => onChange(hasCurrent ? null : undefined)}><Trash2 size={16} aria-hidden="true" />{text('إزالة', 'Remove')}</button>}
          {change !== undefined && <button type="button" className="min-h-10 px-2 text-sm font-semibold text-slate-600 underline" disabled={disabled} onClick={() => { setError(''); onChange(undefined) }}>{text('تراجع', 'Undo')}</button>}
        </div>
        {error && <p role="alert" className="mt-2 text-xs font-semibold text-rose-700">{error}</p>}
      </div>
    </div>
  )
}
