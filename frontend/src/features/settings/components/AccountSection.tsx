import { useState } from 'react'
import { UserRound } from 'lucide-react'

import { useLanguage } from '../../../locales/languageStore'
import { displayRoleLabel } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { authService } from '../../../services/auth.service'
import { useAuth } from '../../auth/context/AuthContext'
import ImagePicker, { type ImageChange } from '../../../components/ui/ImagePicker'
import SettingsSection, { type Feedback } from './SettingsSection'

export default function AccountSection({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { user, updateUser } = useAuth()
  const { language, text } = useLanguage()
  const [photo, setPhoto] = useState<ImageChange>(undefined)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<Feedback>(null)
  if (!user) return null

  function change(next: ImageChange) { setPhoto(next); setFeedback(null); onDirty(next !== undefined) }
  async function save() {
    setBusy(true)
    try {
      if (photo) updateUser(await authService.uploadAvatar(photo))
      else { await authService.deleteAvatar(); updateUser(await authService.currentUser()) }
      change(undefined)
      setFeedback({ tone: 'success', text: text('تم حفظ صورتك.', 'Your photo was saved.') })
    } catch (reason) {
      setFeedback({ tone: 'error', text: apiErrorText(reason, language) })
    } finally { setBusy(false) }
  }

  const facts = [
    [text('الاسم', 'Name'), user.full_name], [text('البريد الإلكتروني', 'Email'), user.email],
    [text('الدور', 'Role'), displayRoleLabel(user.role, language)], [text('المستشفى', 'Hospital'), user.hospital_name],
  ]
  return (
    <SettingsSection title={text('الحساب', 'Account')} dirty={photo !== undefined} busy={busy} feedback={feedback} onSave={() => void save()}
      description={text('بياناتك في النظام وصورتك الشخصية. الاسم والبريد والدور يغيّرها مسؤول النظام.', 'Your details and photo. Your name, email and role are changed by an administrator.')}>
      <ImagePicker label={text('الصورة الشخصية', 'Profile photo')} round maxMb={2} hasCurrent={Boolean(user.avatar_url)} change={photo} onChange={change} disabled={busy}
        current={user.avatar_url ? <img src={user.avatar_url} alt="" className="h-full w-full object-cover" /> : <UserRound size={32} aria-hidden="true" className="text-slate-400" />} />
      <dl className="grid gap-x-6 gap-y-5 sm:grid-cols-2">
        {facts.map(([label, value]) => <div key={label} className="min-w-0"><dt className="text-xs font-bold text-slate-500">{label}</dt><dd dir="auto" className="mt-1 break-words text-sm font-semibold text-slate-800 [text-align:start]">{value}</dd></div>)}
      </dl>
    </SettingsSection>
  )
}
