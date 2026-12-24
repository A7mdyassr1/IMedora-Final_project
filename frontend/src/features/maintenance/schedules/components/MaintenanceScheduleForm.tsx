import { useState, type FormEvent } from 'react'
import { LoaderCircle, X } from 'lucide-react'

import type { DeviceResponse } from '../../../../types/device.types'
import type {
  MaintenanceScheduleCreate,
  MaintenanceScheduleResponse,
  MaintenanceScheduleUpdate,
  MaintenanceTypeResponse,
} from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'
import { displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

interface MaintenanceScheduleFormProps {
  schedule: MaintenanceScheduleResponse | null
  devices: DeviceResponse[]
  maintenanceTypes: MaintenanceTypeResponse[]
  saving: boolean
  error: string | null
  onCancel: () => void
  onSubmit: (values: MaintenanceScheduleCreate | MaintenanceScheduleUpdate) => void
}

const inputClassName = 'mt-1.5 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-600/10 disabled:bg-slate-50 disabled:text-slate-500'

function MaintenanceScheduleForm({ schedule, devices, maintenanceTypes, saving, error, onCancel, onSubmit }: MaintenanceScheduleFormProps) {
  const { language, t } = useLanguage()
  const [deviceId, setDeviceId] = useState(schedule?.device.id ?? '')
  const [maintenanceTypeId, setMaintenanceTypeId] = useState(schedule?.maintenance_type.id ?? '')
  const [frequencyDays, setFrequencyDays] = useState(String(schedule?.frequency_days ?? 90))
  const [nextDueDate, setNextDueDate] = useState(schedule?.next_due_date ?? '')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (schedule) {
      onSubmit({ frequency_days: Number(frequencyDays), next_due_date: nextDueDate })
      return
    }
    onSubmit({
      device_id: deviceId,
      maintenance_type_id: maintenanceTypeId,
      frequency_days: Number(frequencyDays),
      next_due_date: nextDueDate,
    })
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/40 p-0 sm:items-center sm:p-5" dir={language === 'ar' ? 'rtl' : 'ltr'}>
      <section role="dialog" aria-modal="true" aria-labelledby="schedule-form-title" className="max-h-[92dvh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-xl sm:rounded-2xl sm:p-6">
        <div className="mb-5 flex items-start justify-between gap-4">
          <div>
            <h2 id="schedule-form-title" className="text-lg font-bold text-slate-900">
              {schedule ? t('editSchedule') : t('addSchedule')}
            </h2>
            <p className="mt-1 text-sm text-slate-500">{t('scheduleFormHelp')}</p>
          </div>
          <button type="button" onClick={onCancel} disabled={saving} aria-label={t('closeForm')} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50">
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={submit} className="space-y-4">
          {schedule ? (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-400">{t('deviceColumn')}</p>
                  <p className="mt-1 text-sm font-semibold text-slate-700">{displayDeviceName(schedule.device.name, language)}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-400">{t('maintenanceTypeColumn')}</p>
                  <p className="mt-1 text-sm font-semibold text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</p>
                </div>
              </div>
            </>
          ) : (
            <>
              <label className="block text-sm font-semibold text-slate-700">
                {t('deviceColumn')}
                <select required value={deviceId} onChange={(event) => setDeviceId(event.target.value)} className={inputClassName}>
                  <option value="">{t('selectDevice')}</option>
                  {devices.map((device) => <option key={device.id} value={device.id}>{displayDeviceName(device.name, language)} · {device.device_code}</option>)}
                </select>
              </label>
              <label className="block text-sm font-semibold text-slate-700">
                {t('maintenanceTypeColumn')}
                <select required value={maintenanceTypeId} onChange={(event) => setMaintenanceTypeId(event.target.value)} className={inputClassName}>
                  <option value="">{t('selectMaintenanceType')}</option>
                  {maintenanceTypes.map((type) => <option key={type.id} value={type.id}>{displayMaintenanceType(type.name, language)}</option>)}
                </select>
              </label>
            </>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block text-sm font-semibold text-slate-700">
              {t('frequencyDays')}
              <input required min={1} max={3650} step={1} type="number" inputMode="numeric" value={frequencyDays} onChange={(event) => setFrequencyDays(event.target.value)} className={inputClassName} />
              <span className="mt-1 block text-xs font-normal text-slate-400">{t('frequencyRange')}</span>
            </label>
            <label className="block text-sm font-semibold text-slate-700">
              {t('nextMaintenanceDate')}
              <input required type="date" value={nextDueDate} onChange={(event) => setNextDueDate(event.target.value)} className={inputClassName} />
            </label>
          </div>

          {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}

          <div className="flex flex-col-reverse gap-2 border-t border-slate-100 pt-4 sm:flex-row">
            <button type="submit" disabled={saving || !devices.length && !schedule || !maintenanceTypes.length && !schedule} className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-teal-700 px-5 text-sm font-semibold text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-60">
              {saving && <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />}
              {saving ? t('saving') : schedule ? t('saveChanges') : t('addScheduleAction')}
            </button>
            <button type="button" onClick={onCancel} disabled={saving} className="h-10 rounded-lg border border-slate-200 px-5 text-sm font-semibold text-slate-600 transition hover:bg-slate-50 disabled:opacity-60">{t('cancel')}</button>
          </div>
        </form>
      </section>
    </div>
  )
}

export default MaintenanceScheduleForm
