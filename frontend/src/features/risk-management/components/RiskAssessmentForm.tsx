import { useEffect, useMemo, useState } from 'react'
import { RotateCw, Save } from 'lucide-react'
import { useAuth } from '../../auth/context/AuthContext'
import { deviceService } from '../../../services/device.service'
import { riskService } from '../../../services/risk.service'
import type { DeviceResponse } from '../../../types/device.types'
import type { RiskAssessment, RiskCallerContext, RiskLevel } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import type { Language } from '../../../locales/translations'
import { displayDepartmentName, displayDeviceName, displayHospitalName } from '../../../locales/displayLabels'
import { getRiskLabel, riskLevels } from '../data/riskLabels'

function toLocalDateTime(value: string) {
  const date = new Date(value)
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 19)
}

function currentLocalDateTime() {
  return toLocalDateTime(new Date().toISOString())
}

function localizedError(reason: unknown, language: Language) {
  const isEn = language === 'en'
  const message = reason instanceof Error ? reason.message : ''
  if (message.includes('future')) return isEn ? 'The assessment date cannot be in the future.' : 'لا يمكن أن يكون تاريخ التقييم في المستقبل.'
  if (message.includes('4000')) return isEn ? 'Notes must not exceed 4000 characters.' : 'يجب ألا تتجاوز الملاحظات 4000 حرف.'
  if (message.includes('exactly this time')) return isEn ? 'An assessment already exists for this device at this exact date and time.' : 'يوجد تقييم مسجل لهذا الجهاز في التاريخ والوقت نفسيهما.'
  if (message.includes('archived')) return isEn ? 'Cannot add or correct an assessment for an archived device.' : 'لا يمكن إضافة تقييم أو تصحيح تقييم لجهاز مؤرشف.'
  if (message.includes('not found')) return isEn ? 'The device or assessment is unavailable within your scope.' : 'الجهاز أو التقييم غير متاح ضمن نطاق صلاحيتك.'
  if (message.includes('Only') || message.includes('available')) return isEn ? 'You do not have permission to perform this action.' : 'لا تملك الصلاحية اللازمة لتنفيذ هذا الإجراء.'
  return isEn ? 'Could not save the assessment. Check the details and try again.' : 'تعذر حفظ التقييم. تحقق من البيانات ثم حاول مرة أخرى.'
}

export default function RiskAssessmentForm({
  initialDeviceId,
  assessment,
  onSaved,
}: {
  initialDeviceId?: string
  assessment?: RiskAssessment
  onSaved: (assessment: RiskAssessment) => void
}) {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const caller = useMemo<RiskCallerContext | null>(() => user ? ({
    user_id: user.id,
    full_name: user.full_name,
    organization_id: user.organization_id,
    hospital_id: user.hospital_id,
    role: user.role,
  }) : null, [user])
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [devicesLoading, setDevicesLoading] = useState(false)
  const [devicesError, setDevicesError] = useState(false)
  const [deviceRetry, setDeviceRetry] = useState(0)
  const [deviceId, setDeviceId] = useState(assessment?.device.id ?? initialDeviceId ?? '')
  const [riskLevel, setRiskLevel] = useState<RiskLevel>(assessment?.risk_level ?? 'medium')
  const [notes, setNotes] = useState(assessment?.notes ?? '')
  const [assessedAt, setAssessedAt] = useState(assessment ? toLocalDateTime(assessment.assessed_at) : currentLocalDateTime())
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    if (!caller || !['admin', 'biomedical_engineer'].includes(caller.role) || assessment) {
      return () => { active = false }
    }

    async function loadDevices() {
      setDevicesLoading(true)
      setDevicesError(false)

      try {
        const pageSize = 100
        const params = {
          page: 1,
          page_size: pageSize,
          hospital_id: caller!.hospital_id,
        }

        const first = await deviceService.listDevices(params)

        const rest = await Promise.all(
          Array.from(
            { length: Math.ceil(first.total / pageSize) - 1 },
            (_, index) =>
              deviceService.listDevices({
                ...params,
                page: index + 2,
              }),
          ),
        )

        if (active) {
          setDevices(
            [...first.items, ...rest.flatMap((page) => page.items)].filter(
              (device) =>
                !device.is_archived &&
                device.organization_id === caller!.organization_id &&
                device.hospital_id === caller!.hospital_id,
            ),
          )
        }
      } catch {
        if (active) setDevicesError(true)
      } finally {
        if (active) setDevicesLoading(false)
      }
    }

    void loadDevices()
    return () => { active = false }
  }, [caller, assessment, deviceRetry])


  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!caller || saving) return
    if (!assessment && !deviceId) {
      setError(text('يرجى اختيار الجهاز المراد تقييمه.', 'Please select a device to assess.'))
      return
    }
    if (Array.from(notes.trim()).length > 4000) {
      setError(text('يجب ألا تتجاوز الملاحظات 4000 حرف.', 'Notes must not exceed 4000 characters.'))
      return
    }
    const assessedAtDate = assessedAt ? new Date(assessedAt) : null
    if (assessedAtDate && !Number.isFinite(assessedAtDate.getTime())) {
      setError(text('أدخل تاريخًا ووقتًا صالحين للتقييم.', 'Enter a valid assessment date and time.'))
      return
    }
    const assessedAtIso = assessedAtDate?.toISOString()
    if (assessedAtIso && new Date(assessedAtIso).getTime() > Date.now() + 5 * 60 * 1000) {
      setError(text('لا يمكن أن يكون تاريخ التقييم في المستقبل.', 'The assessment date cannot be in the future.'))
      return
    }

    setSaving(true)
    setError('')
    try {
      const saved = assessment
        ? await riskService.correctAssessment(assessment.id, {
            risk_level: riskLevel,
            notes: notes.trim() || null,
            ...(assessedAtIso ? { assessed_at: assessedAtIso } : {}),
          }, caller)
        : await riskService.createAssessment({
            device_id: deviceId,
            risk_level: riskLevel,
            notes: notes.trim() || null,
            ...(assessedAtIso ? { assessed_at: assessedAtIso } : {}),
          }, caller)
      onSaved(saved)
    } catch (reason) {
      setError(localizedError(reason, language))
    } finally {
      setSaving(false)
    }
  }

  const selectedDevice = assessment?.device ?? devices.find((device) => device.id === deviceId)
  const inputClass = 'mt-1.5 h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100 disabled:bg-slate-50'

  return <form onSubmit={(event) => void submit(event)} className="space-y-4" dir={getLanguageDirection(language)}>
    {!assessment && <label className="block text-sm font-semibold text-slate-700">{text('الجهاز', 'Device')} <span className="text-rose-600">*</span>
      <select required value={deviceId} onChange={(event) => setDeviceId(event.target.value)} disabled={devicesLoading || devicesError || saving} className={inputClass}>
        <option value="">{text('اختر الجهاز', 'Select device')}</option>
        {devices.map((device) => <option key={device.id} value={device.id}>{device.device_code} — {displayDeviceName(device.name, language)} · {displayHospitalName(device.hospital_name, language)}</option>)}
      </select>
    </label>}

    {devicesLoading && <p role="status" className="text-xs text-slate-500">{text('جارٍ تحميل الأجهزة المتاحة...', 'Loading available devices...')}</p>}
    {devicesError && <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800"><span>{text('تعذر تحميل الأجهزة.', 'Could not load devices.')}</span><button type="button" onClick={() => setDeviceRetry((value) => value + 1)} className="inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div>}
    {!assessment && !devicesLoading && !devicesError && devices.length === 0 && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">{text('لا توجد أجهزة متاحة للتقييم ضمن نطاق صلاحيتك.', 'No devices are available for assessment within your scope.')}</p>}

    {selectedDevice && <div className="grid grid-cols-1 gap-3 rounded-xl bg-slate-50 p-3 text-sm sm:grid-cols-3">
      <div><p className="text-xs text-slate-500">{text('الجهاز', 'Device')}</p><p className="mt-1 font-bold text-slate-800">{displayDeviceName(selectedDevice.name, language)}</p></div>
      <div><p className="text-xs text-slate-500">{text('رمز الجهاز', 'Device code')}</p><p dir="ltr" className="mt-1 text-start font-mono font-semibold text-slate-800">{selectedDevice.device_code}</p></div>
      <div><p className="text-xs text-slate-500">{text('القسم', 'Department')}</p><p className="mt-1 font-semibold text-slate-800">{displayDepartmentName(selectedDevice.department_name, language)}</p></div>
    </div>}

    <label className="block text-sm font-semibold text-slate-700">{text('مستوى الخطورة', 'Risk level')} <span className="text-rose-600">*</span>
      <select required value={riskLevel} onChange={(event) => setRiskLevel(event.target.value as RiskLevel)} disabled={saving} className={inputClass}>
        {riskLevels.map((level) => <option key={level} value={level}>{getRiskLabel(level, language)}</option>)}
      </select>
    </label>

    <label className="block text-sm font-semibold text-slate-700">{text('تاريخ ووقت التقييم', 'Assessment date & time')} <span className="font-normal text-slate-400">{text('(اختياري، افتراضيًا الآن)', '(optional, defaults to now)')}</span>
      <input type="datetime-local" step="1" value={assessedAt} onChange={(event) => setAssessedAt(event.target.value)} disabled={saving} className={inputClass} />
    </label>

    <label className="block text-sm font-semibold text-slate-700">{text('ملاحظات', 'Notes')} <span className="font-normal text-slate-400">{text('(اختياري، حتى 4000 حرف)', '(optional, up to 4000 characters)')}</span>
      <textarea value={notes} onChange={(event) => setNotes(event.target.value)} rows={5} disabled={saving} className="mt-1.5 w-full resize-y rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-6 text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100 disabled:bg-slate-50" />
      <span className="mt-1 block text-end text-xs text-slate-400" dir="ltr">{Array.from(notes).length} / 4000</span>
    </label>

    {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>}
    <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-start">
      <button type="submit" disabled={saving || devicesLoading || devicesError || (!assessment && devices.length === 0)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-5 text-sm font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"><Save size={16} aria-hidden="true" />{saving ? text('جارٍ الحفظ...', 'Saving...') : assessment ? text('حفظ التصحيح', 'Save correction') : text('تسجيل التقييم', 'Submit assessment')}</button>
    </div>
  </form>
}
