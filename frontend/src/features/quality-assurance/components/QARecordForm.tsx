import { useEffect, useMemo, useState } from 'react'
import { RotateCw, Save } from 'lucide-react'

import { deviceService } from '../../../services/device.service'
import { qualityAssuranceService } from '../../../services/qualityAssurance.service'
import type { DeviceResponse } from '../../../types/device.types'
import type { QARecord, QARecordType, QAStatus } from '../../../types/qualityAssurance.types'
import { useQACaller } from '../hooks/useQAData'
import { getQAStatusLabel, getQATypeLabel, qaTypes } from '../data/qaLabels'
import QAStatusBadge from './QAStatusBadge'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import type { Language } from '../../../locales/translations'
import { displayDepartmentName, displayDeviceName, displayDeviceStatus, displayHospitalName } from '../../../locales/displayLabels'

function toLocalDateTime(value: string): string {
  const date = new Date(value)
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

function localDateTimeNow(): string {
  return toLocalDateTime(new Date().toISOString())
}

function localizedError(reason: unknown, language: Language): string {
  const isEn = language === 'en'
  const message = reason instanceof Error ? reason.message : ''
  if (message.includes('future')) return isEn ? 'The check date cannot be in the future.' : 'لا يمكن أن يكون تاريخ الفحص في المستقبل.'
  if (message.includes('next due date')) return isEn ? 'The next due date must be on or after the check date.' : 'يجب أن يكون موعد الفحص التالي في يوم الفحص أو بعده.'
  if (message.includes('4000') || message.includes('findings')) return isEn ? 'Enter findings or notes within 4000 characters.' : 'أدخل نتيجة أو ملاحظات لا تتجاوز 4000 حرف.'
  if (message.includes('Archived')) return isEn ? 'Cannot add or correct a record for an archived device.' : 'لا يمكن إضافة سجل أو تصحيحه لجهاز مؤرشف.'
  if (message.includes('status')) return isEn ? 'Finalized check results cannot be changed; you may only correct dates and notes.' : 'لا يمكن تغيير نتيجة فحص نهائي. يمكن تصحيح بياناته فقط.'
  if (message.includes('not found')) return isEn ? 'The device or QA record is unavailable within your scope.' : 'الجهاز أو سجل ضمان الجودة غير متاح ضمن نطاق صلاحيتك.'
  if (message.includes('Only') || message.includes('available')) return isEn ? 'You do not have permission to perform this action.' : 'لا تملك الصلاحية اللازمة لتنفيذ هذا الإجراء.'
  return isEn ? 'Could not save QA record. Review the details and try again.' : 'تعذر حفظ سجل ضمان الجودة. راجع البيانات ثم حاول مرة أخرى.'
}

export default function QARecordForm({
  initialDeviceId,
  record,
  onSaved,
}: {
  initialDeviceId?: string
  record?: QARecord
  onSaved: (saved: QARecord) => void
}) {
  const { language, text } = useLanguage()
  const { caller, canWrite } = useQACaller()
  const [devices, setDevices] = useState<DeviceResponse[]>([])
  const [devicesLoading, setDevicesLoading] = useState(false)
  const [devicesError, setDevicesError] = useState(false)
  const [deviceRetry, setDeviceRetry] = useState(0)
  const [deviceId, setDeviceId] = useState(initialDeviceId ?? '')
  const [recordType, setRecordType] = useState<QARecordType>(record?.record_type ?? 'inspection')
  const [status, setStatus] = useState<QAStatus>(record?.status ?? 'pending')
  const [findings, setFindings] = useState(record?.findings ?? '')
  const [performedAt, setPerformedAt] = useState(record ? toLocalDateTime(record.performed_at) : localDateTimeNow())
  const [nextDueDate, setNextDueDate] = useState(record?.next_due_date ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const inputClass = 'mt-1.5 h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100 disabled:bg-slate-50'

  useEffect(() => {
    let active = true
    if (!caller || !canWrite || record) return () => { active = false }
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

const remaining = await Promise.all(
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
    [...first.items, ...remaining.flatMap((page) => page.items)].filter(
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
  }, [caller, canWrite, record, deviceRetry])

  const selectedDevice = useMemo(() => devices.find((device) => device.id === deviceId), [devices, deviceId])

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!caller || !canWrite || saving) return
    if (!record && !deviceId) {
      setError(text('يرجى اختيار الجهاز المرتبط بالفحص.', 'Please select the device for this check.'))
      return
    }
    if (Array.from(findings.trim()).length > 4000) {
      setError(text('يجب ألا تتجاوز النتيجة أو الملاحظات 4000 حرف.', 'Findings or notes must not exceed 4000 characters.'))
      return
    }
    const performedDate = performedAt ? new Date(performedAt) : null
    if (performedDate && !Number.isFinite(performedDate.getTime())) {
      setError(text('أدخل تاريخًا ووقتًا صالحين للفحص.', 'Enter a valid check date and time.'))
      return
    }
    if (performedDate && performedDate.getTime() > Date.now() + 5 * 60 * 1000) {
      setError(text('لا يمكن أن يكون تاريخ الفحص في المستقبل.', 'The check date cannot be in the future.'))
      return
    }
    if (nextDueDate && performedDate) {
      const performedDay = `${performedDate.getFullYear()}-${String(performedDate.getMonth() + 1).padStart(2, '0')}-${String(performedDate.getDate()).padStart(2, '0')}`
      if (nextDueDate < performedDay) {
        setError(text('يجب أن يكون موعد الفحص التالي في يوم الفحص أو بعده.', 'The next due date must be on or after the check date.'))
        return
      }
    }

    setSaving(true)
    setError('')
    try {
      const saved = record
        ? await qualityAssuranceService.updateRecord(record.id, {
            ...(record.status === 'pending' ? { status } : {}),
            findings: findings.trim() || null,
            ...(performedDate ? { performed_at: performedDate.toISOString() } : {}),
            next_due_date: nextDueDate || null,
          }, caller)
        : await qualityAssuranceService.createRecord({
            device_id: deviceId,
            record_type: recordType,
            status,
            findings: findings.trim() || null,
            ...(performedDate ? { performed_at: performedDate.toISOString() } : {}),
            next_due_date: nextDueDate || null,
          }, caller)
      onSaved(saved)
    } catch (reason) {
      setError(localizedError(reason, language))
    } finally {
      setSaving(false)
    }
  }

  return <form onSubmit={(event) => void submit(event)} className="space-y-4" dir={getLanguageDirection(language)}>
    {!record && <label className="block text-sm font-semibold text-slate-700">{text('الجهاز', 'Device')} <span className="text-rose-600">*</span>
      <select required value={deviceId} onChange={(event) => setDeviceId(event.target.value)} disabled={devicesLoading || devicesError || saving} className={inputClass}>
        <option value="">{text('اختر الجهاز', 'Select device')}</option>
        {devices.map((device) => <option key={device.id} value={device.id}>{device.device_code} — {displayDeviceName(device.name, language)}{caller?.role === 'admin' ? ` · ${displayHospitalName(device.hospital_name, language)}` : ''}</option>)}
      </select>
    </label>}
    {devicesLoading && <p role="status" className="text-xs text-slate-500">{text('جارٍ تحميل الأجهزة المتاحة...', 'Loading available devices...')}</p>}
    {devicesError && <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800"><span>{text('تعذر تحميل الأجهزة.', 'Could not load devices.')}</span><button type="button" onClick={() => setDeviceRetry((value) => value + 1)} className="inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div>}
    {!record && !devicesLoading && !devicesError && devices.length === 0 && <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">{text('لا توجد أجهزة متاحة لإجراء فحص ضمن نطاق صلاحيتك.', 'No devices available for check within your scope.')}</p>}

    {!record && <label className="block text-sm font-semibold text-slate-700">{text('نوع السجل', 'Record type')} <span className="text-rose-600">*</span>
      <select required value={recordType} onChange={(event) => setRecordType(event.target.value as QARecordType)} disabled={saving} className={inputClass}>
        {qaTypes.map((type) => <option key={type} value={type}>{getQATypeLabel(type, language)}</option>)}
      </select>
    </label>}
    {record && <div className="grid gap-3 rounded-xl bg-slate-50 p-3 text-sm sm:grid-cols-2"><div><p className="text-xs text-slate-500">{text('الجهاز', 'Device')}</p><p className="mt-1 font-bold text-slate-800">{displayDeviceName(record.device.name, language)} · {record.device.device_code}</p></div><div><p className="text-xs text-slate-500">{text('نوع السجل', 'Record type')}</p><p className="mt-1 font-semibold text-slate-800">{getQATypeLabel(record.record_type, language)}</p></div></div>}
    {!record && selectedDevice && <div className="grid gap-3 rounded-xl bg-slate-50 p-3 text-sm sm:grid-cols-3"><div><p className="text-xs text-slate-500">{text('القسم', 'Department')}</p><p className="mt-1 font-semibold text-slate-800">{displayDepartmentName(selectedDevice.department_name, language)}</p></div><div><p className="text-xs text-slate-500">{text('المستشفى', 'Hospital')}</p><p className="mt-1 font-semibold text-slate-800">{displayHospitalName(selectedDevice.hospital_name, language)}</p></div><div><p className="text-xs text-slate-500">{text('حالة الجهاز', 'Device status')}</p><p className="mt-1 font-semibold text-slate-800">{displayDeviceStatus(selectedDevice.status, language)}</p></div></div>}

    {!record && <label className="block text-sm font-semibold text-slate-700">{text('النتيجة', 'Result')} <span className="font-normal text-slate-400">{text('(يمكن تركها قيد الانتظار)', '(can be left pending)')}</span>
      <select value={status} onChange={(event) => setStatus(event.target.value as QAStatus)} disabled={saving} className={inputClass}>
        {(['pending', 'pass', 'fail'] as QAStatus[]).map((value) => <option key={value} value={value}>{getQAStatusLabel(value, language)}</option>)}
      </select>
    </label>}
    {record && <div className="flex flex-wrap items-center gap-3"><span className="text-sm font-semibold text-slate-700">{text('النتيجة الحالية', 'Current result')}</span><QAStatusBadge status={record.status} />{record.status === 'pending' && <label className="min-w-48 flex-1 text-sm font-semibold text-slate-700">{text('تسجيل النتيجة', 'Record result')}<select value={status} onChange={(event) => setStatus(event.target.value as QAStatus)} disabled={saving} className={inputClass}><option value="pending">{getQAStatusLabel('pending', language)}</option><option value="pass">{getQAStatusLabel('pass', language)}</option><option value="fail">{getQAStatusLabel('fail', language)}</option></select></label>}</div>}

    <label className="block text-sm font-semibold text-slate-700">{text('النتائج والملاحظات', 'Findings & notes')} <span className="font-normal text-slate-400">{text('(اختياري، حتى 4000 حرف)', '(optional, up to 4000 characters)')}</span>
      <textarea value={findings} onChange={(event) => setFindings(event.target.value)} maxLength={4000} rows={5} disabled={saving} className="mt-1.5 w-full resize-y rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-6 text-slate-800 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100 disabled:bg-slate-50" />
      <span dir="ltr" className="mt-1 block text-end text-xs text-slate-400">{Array.from(findings).length} / 4000</span>
    </label>
    <label className="block text-sm font-semibold text-slate-700">{text('تاريخ ووقت الفحص', 'Check date & time')}<input type="datetime-local" step="60" value={performedAt} onChange={(event) => setPerformedAt(event.target.value)} disabled={saving} className={inputClass} /></label>
    <label className="block text-sm font-semibold text-slate-700">{text('موعد الفحص التالي', 'Next due date')} <span className="font-normal text-slate-400">{text('(اختياري)', '(optional)')}</span><input type="date" value={nextDueDate} onChange={(event) => setNextDueDate(event.target.value)} disabled={saving} className={inputClass} /></label>

    {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>}
    <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row sm:justify-start">
      <button type="submit" disabled={saving || devicesLoading || devicesError || (!record && devices.length === 0)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-5 text-sm font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70"><Save size={16} aria-hidden="true" />{saving ? text('جارٍ الحفظ...', 'Saving...') : record ? text('حفظ التعديلات', 'Save changes') : text('حفظ سجل ضمان الجودة', 'Save QA record')}</button>
    </div>
  </form>
}
