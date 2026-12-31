import { useEffect, useState, type FormEvent } from 'react'
import { X } from 'lucide-react'

import { Field } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { apiErrorText } from '../../../locales/apiErrors'
import { useLanguage } from '../../../locales/languageStore'
import type { ManagedUser } from '../types'

interface Props {
  user: ManagedUser
  onClose: () => void
  onReset: (id: string, password: string) => Promise<void>
}

/** An administrator sets a new password for someone who forgot theirs. Ends that person's sessions (backend). */
export default function ResetPasswordDialog({ user, onClose, onReset }: Props) {
  const { language, text } = useLanguage()
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [errors, setErrors] = useState<{ next?: string; again?: string; form?: string }>({})
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) { if (event.key === 'Escape' && !busy) onClose() }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy, onClose])

  async function submit(event: FormEvent) {
    event.preventDefault()
    const wrong: typeof errors = {}
    if (next.length < 10 || next.length > 128) wrong.next = text('من 10 إلى 128 حرفًا.', 'Use 10 to 128 characters.')
    if (again !== next) wrong.again = text('كلمتا المرور غير متطابقتين.', 'The two passwords do not match.')
    setErrors(wrong)
    if (Object.keys(wrong).length) return
    setBusy(true)
    try {
      await onReset(user.id, next)
    } catch (reason) {
      setErrors({ form: apiErrorText(reason, language) })
      setBusy(false)
    }
  }

  return <div className="fixed inset-0 z-[150] flex items-center justify-center bg-slate-950/40 p-3 sm:p-5" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section role="dialog" aria-modal="true" aria-labelledby="reset-password-title" dir={language === 'ar' ? 'rtl' : 'ltr'} className="max-h-[92dvh] w-full max-w-md overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-xl sm:p-6">
      <header className="mb-5 flex items-start justify-between gap-4">
        <div>
          <h2 id="reset-password-title" className="text-lg font-extrabold text-[#173b50]">{text('تعيين كلمة مرور جديدة', 'Set a new password')}</h2>
          <p className="mt-1 text-sm text-slate-500">{user.full_name} <span dir="ltr">({user.email})</span></p>
        </div>
        <button type="button" onClick={onClose} disabled={busy} aria-label={text('إغلاق', 'Close')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"><X size={18} /></button>
      </header>
      <form noValidate className="space-y-4" onSubmit={(event) => void submit(event)}>
        <Field label={text('كلمة المرور الجديدة', 'New password')} required error={errors.next} hint={text('10 أحرف على الأقل.', 'At least 10 characters.')}>
          <input type="password" dir="ltr" autoComplete="new-password" autoFocus value={next} disabled={busy} aria-invalid={Boolean(errors.next)} onChange={(event) => setNext(event.target.value)} className={inputClass} />
        </Field>
        <Field label={text('تأكيد كلمة المرور الجديدة', 'Confirm new password')} required error={errors.again}>
          <input type="password" dir="ltr" autoComplete="new-password" value={again} disabled={busy} aria-invalid={Boolean(errors.again)} onChange={(event) => setAgain(event.target.value)} className={inputClass} />
        </Field>
        <p className="text-xs text-slate-500">{text('سيتم تسجيل خروج المستخدم من كل أجهزته. سلّمه كلمة المرور بطريقة آمنة، واطلب منه تغييرها من الإعدادات.', 'The user is signed out everywhere. Hand over the password safely and ask them to change it in Settings.')}</p>
        {errors.form && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{errors.form}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} disabled={busy} className="min-h-10 rounded-lg border border-slate-200 px-4 text-sm font-bold text-slate-600">{text('إلغاء', 'Cancel')}</button>
          <button type="submit" disabled={busy} className="min-h-10 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white hover:bg-[#0e7560] disabled:opacity-70">{busy ? text('جارٍ الحفظ...', 'Saving...') : text('حفظ كلمة المرور', 'Save password')}</button>
        </div>
      </form>
    </section>
  </div>
}
