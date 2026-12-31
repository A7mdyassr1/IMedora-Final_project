import { useState } from 'react'

import { Field } from '../../../components/ui/form'
import { inputClass } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { ApiError } from '../../../services/apiClient'
import { authService } from '../../../services/auth.service'
import { useAuth } from '../../auth/context/AuthContext'
import SettingsSection, { type Feedback } from './SettingsSection'

const EMPTY = { current: '', next: '', again: '' }

export default function SecuritySection({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { user, login } = useAuth()
  const { language, text } = useLanguage()
  const [form, setForm] = useState(EMPTY)
  const [errors, setErrors] = useState<Partial<typeof EMPTY>>({})
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<Feedback>(null)

  function set(key: keyof typeof EMPTY, value: string) {
    const next = { ...form, [key]: value }
    setForm(next); setErrors({ ...errors, [key]: undefined }); setFeedback(null)
    onDirty(Object.values(next).some(Boolean))
  }

  async function save() {
    const wrong: Partial<typeof EMPTY> = {}
    if (!form.current) wrong.current = text('اكتب كلمة المرور الحالية.', 'Enter your current password.')
    if (form.next.length < 10 || form.next.length > 128) wrong.next = text('من 10 إلى 128 حرفًا.', 'Use 10 to 128 characters.')
    else if (form.next === form.current) wrong.next = text('اختر كلمة مرور مختلفة عن الحالية.', 'Choose a password different from the current one.')
    if (form.again !== form.next) wrong.again = text('كلمتا المرور غير متطابقتين.', 'The two passwords do not match.')
    setErrors(wrong)
    if (Object.keys(wrong).length || !user) return
    setBusy(true)
    try {
      await authService.changePassword(form.current, form.next)
      // The old sign-in stops working with the old password: continue with a new one.
      await login({ identifier: user.email, password: form.next })
      setForm(EMPTY); onDirty(false)
      setFeedback({ tone: 'success', text: text('تم تغيير كلمة المرور. تم تسجيل خروجك من الأجهزة الأخرى.', 'Your password was changed. You were signed out on other devices.') })
    } catch (reason) {
      if (reason instanceof ApiError && reason.message.startsWith('Current password')) setErrors({ current: text('كلمة المرور الحالية غير صحيحة.', 'The current password is not correct.') })
      else setFeedback({ tone: 'error', text: apiErrorText(reason, language) })
    } finally { setBusy(false) }
  }

  const input = (key: keyof typeof EMPTY, autoComplete: string) => (
    <input type="password" dir="ltr" autoComplete={autoComplete} value={form[key]} disabled={busy} aria-invalid={Boolean(errors[key])} onChange={(event) => set(key, event.target.value)} className={inputClass} />
  )
  return (
    <SettingsSection title={text('الأمان', 'Security')} dirty={Object.values(form).some(Boolean)} busy={busy} feedback={feedback} onSave={() => void save()} saveLabel={text('تغيير كلمة المرور', 'Change password')}
      description={text('غيّر كلمة مرورك. ستحتاج إلى كلمة المرور الحالية.', 'Change your password. You need your current one.')}>
      <div className="grid max-w-md gap-5">
        <Field label={text('كلمة المرور الحالية', 'Current password')} required error={errors.current}>{input('current', 'current-password')}</Field>
        <Field label={text('كلمة المرور الجديدة', 'New password')} required error={errors.next} hint={text('10 أحرف على الأقل.', 'At least 10 characters.')}>{input('next', 'new-password')}</Field>
        <Field label={text('تأكيد كلمة المرور الجديدة', 'Confirm new password')} required error={errors.again}>{input('again', 'new-password')}</Field>
      </div>
    </SettingsSection>
  )
}
