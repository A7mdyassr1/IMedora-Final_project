import { Search, SlidersHorizontal, X } from 'lucide-react'

import type { DeviceResponse } from '../../../../types/device.types'
import type { MaintenanceTypeResponse } from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'
import { displayDepartmentName, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

export type ScheduleStatusFilter = 'all' | 'active' | 'inactive' | 'upcoming' | 'due_today' | 'overdue'

export interface ScheduleFiltersValue {
  search: string
  deviceId: string
  departmentId: string
  maintenanceTypeId: string
  status: ScheduleStatusFilter
}

interface MaintenanceScheduleFiltersProps {
  value: ScheduleFiltersValue
  devices: DeviceResponse[]
  maintenanceTypes: MaintenanceTypeResponse[]
  onChange: (value: ScheduleFiltersValue) => void
  onReset: () => void
}

const selectClassName = 'mt-1.5 h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-slate-50/70 px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:bg-white focus:ring-2 focus:ring-teal-600/10'

function MaintenanceScheduleFilters({ value, devices, maintenanceTypes, onChange, onReset }: MaintenanceScheduleFiltersProps) {
  const { language, t } = useLanguage()
  const departments = Array.from(
    new Map(devices.map((device) => [device.department_id, { id: device.department_id, name: device.department_name }])).values(),
  ).sort((left, right) => left.name.localeCompare(right.name, language === 'ar' ? 'ar' : 'en'))
  const hasFilters = Object.values(value).some((item) => item !== '' && item !== 'all')

  function update<K extends keyof ScheduleFiltersValue>(key: K, nextValue: ScheduleFiltersValue[K]) {
    onChange({ ...value, [key]: nextValue })
  }

  return (
    <section aria-label={t('scheduleFiltersLabel')} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5" dir={language === 'ar' ? 'rtl' : 'ltr'}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-teal-50 text-teal-700"><SlidersHorizontal size={16} aria-hidden="true" /></span>
          <div>
            <h2 className="text-sm font-bold text-slate-800">{t('scheduleFiltersTitle')}</h2>
            <p className="mt-0.5 text-xs text-slate-500">{t('scheduleFiltersHelp')}</p>
          </div>
        </div>
        {hasFilters && (
          <button type="button" onClick={onReset} className="inline-flex items-center gap-1.5 text-xs font-semibold text-teal-700 transition hover:text-teal-900">
            <X size={14} aria-hidden="true" />{t('clearFilters')}
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <label className="block text-xs font-semibold text-slate-600 sm:col-span-2 xl:col-span-1">
          {t('searchDevice')}
          <span className="relative mt-1.5 block">
            <Search size={16} aria-hidden="true" className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input value={value.search} onChange={(event) => update('search', event.target.value)} placeholder={t('deviceNameOrCode')} className={`${selectClassName} !mt-0 ps-9`} />
          </span>
        </label>

        <label className="block text-xs font-semibold text-slate-600">
          {t('device')}
          <select value={value.deviceId} onChange={(event) => update('deviceId', event.target.value)} className={selectClassName}>
            <option value="">{t('allDevices')}</option>
            {devices.map((device) => <option key={device.id} value={device.id}>{displayDeviceName(device.name, language)} · {device.device_code}</option>)}
          </select>
        </label>

        <label className="block text-xs font-semibold text-slate-600">
          {t('department')}
          <select value={value.departmentId} onChange={(event) => update('departmentId', event.target.value)} className={selectClassName}>
            <option value="">{t('allDepartments')}</option>
            {departments.map((department) => <option key={department.id} value={department.id}>{displayDepartmentName(department.name, language)}</option>)}
          </select>
        </label>

        <label className="block text-xs font-semibold text-slate-600">
          {t('maintenanceType')}
          <select value={value.maintenanceTypeId} onChange={(event) => update('maintenanceTypeId', event.target.value)} className={selectClassName}>
            <option value="">{t('allMaintenanceTypes')}</option>
            {maintenanceTypes.map((type) => <option key={type.id} value={type.id}>{displayMaintenanceType(type.name, language)}</option>)}
          </select>
        </label>

        <label className="block text-xs font-semibold text-slate-600">
          {t('scheduleStatus')}
          <select value={value.status} onChange={(event) => update('status', event.target.value as ScheduleStatusFilter)} className={selectClassName}>
            <option value="upcoming">{t('upcoming')}</option>
            <option value="all">{t('allStatuses')}</option>
            <option value="active">{t('active')}</option>
            <option value="inactive">{t('inactive')}</option>
            <option value="due_today">{t('dueToday')}</option>
            <option value="overdue">{t('overdue')}</option>
          </select>
        </label>
      </div>
    </section>
  )
}

export default MaintenanceScheduleFilters
