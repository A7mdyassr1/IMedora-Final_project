import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import LoadingState from '../../../components/ui/loading-state'
import PrivateImage from '../../../components/ui/PrivateImage'
import { Field, Notice } from '../../../components/ui/form'
import { cardClass, inputClass, secondaryButton } from '../../../components/ui/form-styles'
import { useLanguage } from '../../../locales/languageStore'
import { displayHospitalName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { settingsService } from '../services/settingsService'
import type { CurrentOrganization, HospitalRecord } from '../types'
import ImagePicker, { type ImageChange } from '../../../components/ui/ImagePicker'
import SettingsSection, { type Feedback } from './SettingsSection'

const noLogo = (label: string) => <span className="text-xs text-slate-500">{label}</span>

export default function OrganizationSection({ onDirty }: { onDirty: (dirty: boolean) => void }) {
  const { language, text } = useLanguage()
  const [organization, setOrganization] = useState<CurrentOrganization | null>(null)
  const [hospitals, setHospitals] = useState<HospitalRecord[]>([])
  const [name, setName] = useState('')
  const [logos, setLogos] = useState<Record<string, ImageChange>>({}) // 'organization' or a hospital id
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState<Feedback>(null)
  const [loadError, setLoadError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let active = true
    Promise.all([settingsService.getOrganization(), settingsService.listHospitals()])
      .then(([org, list]) => { if (active) { setOrganization(org); setName(org.name); setHospitals(list); setLoadError('') } })
      .catch((reason: unknown) => { if (active) setLoadError(apiErrorText(reason, language)) })
    return () => { active = false }
  }, [attempt, language])

  if (loadError) return <div className={cardClass}><Notice tone="error" action={<button type="button" className={secondaryButton} onClick={() => setAttempt(attempt + 1)}>{text('إعادة المحاولة', 'Retry')}</button>}>{loadError}</Notice></div>
  if (!organization) return <div className={cardClass}><LoadingState label={text('جارٍ تحميل بيانات المؤسسة...', 'Loading the organization...')} count={3} /></div>

  const isDirty = (nextName: string, nextLogos: typeof logos) => nextName.trim() !== organization.name || Object.values(nextLogos).some((value) => value !== undefined)
  function changeLogo(key: string, value: ImageChange) { const next = { ...logos, [key]: value }; setLogos(next); setFeedback(null); onDirty(isDirty(name, next)) }

  async function save() {
    if (!name.trim()) { setFeedback({ tone: 'error', text: text('اكتب اسم المؤسسة.', 'Enter the organization name.') }); return }
    setBusy(true)
    let current = organization!
    const pending = { ...logos }
    try {
      if (name.trim() !== current.name) { current = await settingsService.updateOrganization(name); setOrganization(current); setName(current.name) }
      for (const [key, value] of Object.entries(logos)) {
        if (value === undefined) continue
        if (key === 'organization') {
          current = value ? await settingsService.uploadOrganizationLogo(value) : await settingsService.deleteOrganizationLogo()
          setOrganization(current)
        } else {
          const saved = value ? await settingsService.uploadHospitalLogo(key, value) : await settingsService.deleteHospitalLogo(key)
          setHospitals((list) => list.map((item) => item.id === key ? saved : item))
        }
        delete pending[key]
        setLogos({ ...pending })
      }
      onDirty(false)
      setFeedback({ tone: 'success', text: text('تم حفظ بيانات المؤسسة.', 'The organization was saved.') })
    } catch (reason) {
      setFeedback({ tone: 'error', text: apiErrorText(reason, language) })
    } finally { setBusy(false) }
  }

  return (
    <SettingsSection title={text('المؤسسة', 'Organization')} dirty={isDirty(name, logos)} busy={busy} feedback={feedback} onSave={() => void save()}
      description={text('الاسم والشعارات التي تُطبع على العقود والتقارير.', 'The name and logos printed on contracts and reports.')}>
      <Field label={text('اسم المؤسسة', 'Organization name')} required className="max-w-md"><input value={name} maxLength={255} disabled={busy} onChange={(event) => { setName(event.target.value); setFeedback(null); onDirty(isDirty(event.target.value, logos)) }} className={inputClass} dir="auto" /></Field>
      <ImagePicker label={text('شعار المؤسسة', 'Organization logo')} hasCurrent={Boolean(organization.logo_version)} change={logos.organization} onChange={(value) => changeLogo('organization', value)} disabled={busy}
        current={<PrivateImage path="/organizations/current/logo" version={organization.logo_version} alt="" className="max-h-full max-w-full object-contain" fallback={noLogo(text('بدون شعار', 'No logo'))} />} />
      <div className="space-y-5 border-t border-slate-100 pt-5">
        <p className="text-sm leading-6 text-slate-500">{text('شعار المستشفى اختياري. إذا لم تضفه يُستخدم شعار المؤسسة.', 'A hospital logo is optional. Without one, the organization logo is used.')}</p>
        {hospitals.map((hospital) => (
          <ImagePicker key={hospital.id} label={displayHospitalName(hospital.name, language)} hasCurrent={Boolean(hospital.logo_version)} change={logos[hospital.id]} onChange={(value) => changeLogo(hospital.id, value)} disabled={busy}
            current={<PrivateImage path={`/hospitals/${hospital.id}/logo`} version={hospital.logo_version} alt="" className="max-h-full max-w-full object-contain" fallback={noLogo(text('بدون شعار', 'No logo'))} />} />
        ))}
      </div>
      <p className="text-sm text-slate-500">{text('لإدارة الأقسام والمواقع افتح', 'To manage departments and locations, open')} <Link to="/admin/organization" className="font-bold text-teal-800 underline">{text('إدارة المؤسسة', 'Organization administration')}</Link>.</p>
    </SettingsSection>
  )
}
