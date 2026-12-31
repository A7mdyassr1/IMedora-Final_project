import { useMemo, useState, type FormEvent } from 'react'
import { LoaderCircle, X } from 'lucide-react'

import type { DeviceResponse } from '../../../../types/device.types'
import type {
  MaintenanceRecordCreate,
  MaintenanceRecordResponse,
  MaintenanceRecordUpdate,
  MaintenanceScheduleResponse,
  MaintenanceTypeResponse,
} from '../../../../types/maintenance.types'
import { getLocalDateString } from '../../dashboard/utils/maintenanceDate'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'
import { displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'
import { CompanyVisitFields, type CompanyVisit } from '../../../contracts/components/Coverage'
import { visitInput } from '../../../contracts/visit'

interface MaintenanceRecordFormProps {
  record: MaintenanceRecordResponse | null
  devices: DeviceResponse[]
  schedules: MaintenanceScheduleResponse[]
  types: MaintenanceTypeResponse[]
  saving: boolean
  error: string | null
  onCancel: () => void
  onSubmit: (value: MaintenanceRecordCreate | MaintenanceRecordUpdate) => void
}

const inputClass = 'mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10 disabled:bg-slate-50 disabled:text-slate-500'

function toLocalDate(value: string) {
  return getLocalDateString(new Date(value))
}

/** Noon of that day in the user's time zone, so the date reads the same after saving. */
function dateToInstant(date: string) {
  return new Date(`${date}T12:00:00`).toISOString()
}

function MaintenanceRecordForm({ record, devices, schedules, types, saving, error, onCancel, onSubmit }: MaintenanceRecordFormProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)

  const [deviceId, setDeviceId] = useState(record?.device.id ?? '')
  const [typeId, setTypeId] = useState(record?.maintenance_type.id ?? '')
  const [scheduleId, setScheduleId] = useState('')
  const [workPerformed, setWorkPerformed] = useState(record?.description ?? '')
  const [performedDate, setPerformedDate] = useState(record ? toLocalDate(record.performed_at) : getLocalDateString())
  const [visit, setVisit] = useState<CompanyVisit>({})
  const canEditDate = !record?.schedule_id
  const matchingSchedules = useMemo(
    () => schedules.filter((schedule) => schedule.is_active && schedule.device.id === deviceId && schedule.maintenance_type.id === typeId),
    [deviceId, schedules, typeId],
  )

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const normalizedWork = workPerformed.trim()
    if (record) {
      const dateChanged = performedDate !== toLocalDate(record.performed_at)
      onSubmit({
        description: normalizedWork,
        ...(canEditDate && dateChanged ? { performed_at: dateToInstant(performedDate) } : {}),
      } satisfies MaintenanceRecordUpdate)
      return
    }
    onSubmit({
      device_id: deviceId,
      maintenance_type_id: typeId,
      description: normalizedWork,
      // Today: the server records the current time.
      ...(performedDate === getLocalDateString() ? {} : { performed_at: dateToInstant(performedDate) }),
      schedule_id: scheduleId || null,
      ...visitInput(visit),
    } satisfies MaintenanceRecordCreate)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/40 p-0 sm:items-center sm:p-5" dir={direction} onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onCancel() }}>
      <section role="dialog" aria-modal="true" aria-labelledby="maintenance-record-form-title" className="max-h-[92dvh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-xl sm:rounded-2xl sm:p-6">
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <h2 id="maintenance-record-form-title" className="text-lg font-bold text-[#173b50]">{record ? text('تعديل سجل الصيانة', 'Edit maintenance record') : text('تسجيل صيانة منفذة', 'Log maintenance record')}</h2>
            <p className="mt-1 text-sm text-slate-500">{record ? text('يمكن تعديل وصف العمل وتاريخ التنفيذ وفق ارتباط السجل.', 'You can edit the work description and execution date based on schedule linkage.') : text('أدخل بيانات الجهاز والعمل المنفذ وتاريخه.', 'Enter the device, work performed, and date.')}</p>
          </div>
          <button type="button" onClick={onCancel} disabled={saving} aria-label={t('closeForm')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-slate-100 disabled:opacity-70"><X size={18} aria-hidden="true" /></button>
        </div>

        <form onSubmit={submit} className="space-y-4">
          {record ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg bg-slate-50 p-3"><p className="text-xs text-slate-500">{t('deviceColumn')}</p><p className="mt-1 text-sm font-semibold text-slate-700">{displayDeviceName(record.device.name, language)} · {record.device.device_code}</p></div>
              <div className="rounded-lg bg-slate-50 p-3"><p className="text-xs text-slate-500">{t('maintenanceTypeColumn')}</p><p className="mt-1 text-sm font-semibold text-slate-700">{displayMaintenanceType(record.maintenance_type.name, language)}</p></div>
            </div>
          ) : (
            <>
              <label className="block text-sm font-semibold text-slate-700">{t('deviceColumn')}
                <select required value={deviceId} onChange={(event) => { setDeviceId(event.target.value); setScheduleId(''); setVisit({}) }} className={inputClass}>
                  <option value="">{t('selectDevice')}</option>
                  {devices.map((device) => <option key={device.id} value={device.id}>{displayDeviceName(device.name, language)} · {device.device_code}</option>)}
                </select>
              </label>
              <label className="block text-sm font-semibold text-slate-700">{t('maintenanceTypeColumn')}
                <select required value={typeId} onChange={(event) => { setTypeId(event.target.value); setScheduleId('') }} className={inputClass}>
                  <option value="">{t('selectMaintenanceType')}</option>
                  {types.map((type) => <option key={type.id} value={type.id}>{displayMaintenanceType(type.name, language)}</option>)}
                </select>
              </label>
            </>
          )}

          {!record && <label className="block text-sm font-semibold text-slate-700">{text('جدول الصيانة (اختياري)', 'Maintenance schedule (optional)')}
            <select value={scheduleId} onChange={(event) => setScheduleId(event.target.value)} disabled={saving || !deviceId || !typeId} className={inputClass}>
              <option value="">{text('بدون ربط بجدول صيانة', 'Not linked to a schedule')}</option>
              {matchingSchedules.map((schedule) => <option key={schedule.id} value={schedule.id}>{schedule.next_due_date} · {language === 'ar' ? `كل ${schedule.frequency_days} يوم` : `Every ${schedule.frequency_days} days`}</option>)}
            </select>
            {deviceId && typeId && matchingSchedules.length === 0 && <span className="mt-1 block text-xs font-normal text-slate-500">{text('لا يوجد جدول نشط لهذا الجهاز ونوع الصيانة.', 'No active schedule exists for this device and maintenance type.')}</span>}
          </label>}

          <label className="block text-sm font-semibold text-slate-700">{text('تاريخ التنفيذ', 'Execution date')}
            <input type="date" required max={getLocalDateString()} value={performedDate} onChange={(event) => setPerformedDate(event.target.value)} disabled={!canEditDate || saving} className={inputClass} />
            {record?.schedule_id && <span className="mt-1 block text-xs font-normal text-slate-500">{text('لا يمكن تغيير تاريخ سجل مرتبط بجدول صيانة.', 'Cannot change the date of a record linked to a schedule.')}</span>}
          </label>

          <label className="block text-sm font-semibold text-slate-700">{text('العمل المنفذ', 'Work performed')}
            <textarea required maxLength={4000} rows={4} value={workPerformed} onChange={(event) => setWorkPerformed(event.target.value)} disabled={saving} placeholder={text('اكتب ملخص الفحص أو الإصلاح المنفذ', 'Describe the inspection or repair performed')} className="mt-1.5 w-full resize-y rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm leading-6 text-slate-700 outline-none transition focus:border-[#149978] focus:ring-2 focus:ring-[#149978]/10 disabled:bg-slate-50" />
            <span className="mt-1 block text-end text-xs font-normal text-slate-400" dir="ltr">{workPerformed.length} / 4000</span>
          </label>

          {!record && <CompanyVisitFields key={deviceId} deviceId={deviceId} value={visit} onChange={setVisit} disabled={saving} />}

          <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-500">{text('يمكن رفع الملفات من تفاصيل السجل بعد حفظه.', 'Files can be uploaded from the record details after saving.')}</p>

          {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
          {!record && (!devices.length || !types.length) && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-800">{text('يلزم توفر جهاز ونوع صيانة لإضافة السجل.', 'A device and maintenance type are required to add a record.')}</p>}

          <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row">
            <button type="submit" disabled={saving || !workPerformed.trim() || (!record && (!devices.length || !types.length))} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-5 text-sm font-semibold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-70">
              {saving && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}
              {saving ? t('saving') : record ? t('saveChanges') : text('تسجيل الصيانة', 'Save record')}
            </button>
            <button type="button" onClick={onCancel} disabled={saving} className="h-10 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 transition hover:bg-slate-50 disabled:opacity-70">{t('cancel')}</button>
          </div>
        </form>
      </section>
    </div>
  )
}

export default MaintenanceRecordForm
