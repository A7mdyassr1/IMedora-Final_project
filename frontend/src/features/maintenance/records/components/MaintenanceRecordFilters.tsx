import { Search, SlidersHorizontal, X } from 'lucide-react'

import type {
  MaintenanceDeviceSummary,
  MaintenanceRecordResponse,
  MaintenanceTypeResponse,
} from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import { displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

export interface MaintenanceRecordFilterValue {
  search: string
  deviceId: string
  typeId: string
  performerId: string
  performedFrom: string
  performedTo: string
}

interface MaintenanceRecordFiltersProps {
  value: MaintenanceRecordFilterValue
  devices: MaintenanceDeviceSummary[]
  types: MaintenanceTypeResponse[]
  records: MaintenanceRecordResponse[]
  onChange: (value: MaintenanceRecordFilterValue) => void
  onReset: () => void
}

const controlClass = 'mt-1.5 h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-slate-50/70 px-3 text-sm text-slate-700 outline-none transition focus:border-[#149978] focus:bg-white focus:ring-2 focus:ring-[#149978]/10'

function MaintenanceRecordFilters({ value, devices, types, records, onChange, onReset }: MaintenanceRecordFiltersProps) {
  const { language, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const performers = Array.from(new Map(records.map((record) => [record.performed_by.id, record.performed_by])).values())
    .sort((left, right) => left.name.localeCompare(right.name, getLanguageLocale(language)))
  const hasFilters = Object.values(value).some(Boolean)
  const invalidDateRange = Boolean(value.performedFrom && value.performedTo && value.performedFrom > value.performedTo)

  function update<K extends keyof MaintenanceRecordFilterValue>(key: K, next: MaintenanceRecordFilterValue[K]) {
    onChange({ ...value, [key]: next })
  }

  return (
    <section aria-label={text('البحث وتصفية سجلات الصيانة', 'Search and filter maintenance records')} className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5" dir={direction}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-[#e8f8f6] text-[#0e7560]"><SlidersHorizontal size={16} aria-hidden="true" /></span>
          <div>
            <h2 className="text-sm font-bold text-[#173b50]">{text('البحث وتصفية النتائج', 'Search and filter results')}</h2>
            <p className="mt-0.5 text-xs text-slate-500">{text('ابحث في الجهاز أو وصف العمل، أو حدّد معايير السجل.', 'Search by device or work description, or choose record criteria.')}</p>
          </div>
        </div>
        {hasFilters && <button type="button" onClick={onReset} className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0e7560] hover:underline"><X size={14} aria-hidden="true" />{text('مسح الفلاتر', 'Clear filters')}</button>}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <label className="block text-xs font-semibold text-slate-600">
          {text('بحث عام', 'Search')}
          <span className="relative mt-1.5 block">
            <Search size={16} aria-hidden="true" className={`pointer-events-none absolute ${direction === 'rtl' ? 'right-3' : 'left-3'} top-1/2 -translate-y-1/2 text-slate-400`} />
            <input value={value.search} onChange={(event) => update('search', event.target.value)} placeholder={text('الجهاز، الرمز، المنفذ أو وصف العمل', 'Device, code, technician, or work description')} className={`${controlClass} !mt-0 ${direction === 'rtl' ? 'pr-9' : 'pl-9'}`} />
          </span>
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          {text('الجهاز', 'Device')}
          <select value={value.deviceId} onChange={(event) => update('deviceId', event.target.value)} className={controlClass}>
            <option value="">{text('كل الأجهزة', 'All devices')}</option>
            {devices.map((device) => <option key={device.id} value={device.id}>{displayDeviceName(device.name, language)} · {device.device_code}</option>)}
          </select>
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          {text('نوع الصيانة', 'Maintenance type')}
          <select value={value.typeId} onChange={(event) => update('typeId', event.target.value)} className={controlClass}>
            <option value="">{text('كل الأنواع', 'All types')}</option>
            {types.map((type) => <option key={type.id} value={type.id}>{displayMaintenanceType(type.name, language)}</option>)}
          </select>
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          {text('منفذ الصيانة', 'Performed by')}
          <select value={value.performerId} onChange={(event) => update('performerId', event.target.value)} className={controlClass}>
            <option value="">{text('كل المنفذين', 'All technicians')}</option>
            {performers.map((performer) => <option key={performer.id} value={performer.id}>{performer.name}</option>)}
          </select>
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          {text('من تاريخ', 'From date')}
          <input type="date" value={value.performedFrom} onChange={(event) => update('performedFrom', event.target.value)} className={controlClass} />
        </label>
        <label className="block text-xs font-semibold text-slate-600">
          {text('إلى تاريخ', 'To date')}
          <input type="date" value={value.performedTo} onChange={(event) => update('performedTo', event.target.value)} className={controlClass} />
        </label>
      </div>
      {invalidDateRange && <p role="alert" className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">{text('تاريخ البداية يجب أن يسبق تاريخ النهاية أو يساويه.', 'The start date must be earlier than or equal to the end date.')}</p>}
    </section>
  )
}

export default MaintenanceRecordFilters
