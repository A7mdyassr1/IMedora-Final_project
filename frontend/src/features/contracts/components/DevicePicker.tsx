import { useState } from 'react'
import { Search } from 'lucide-react'

import LoadingState from '../../../components/ui/loading-state'
import { Dialog, DialogActions, Notice } from '../../../components/ui/form'
import { filterClass } from '../../../components/ui/form-styles'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { displayDepartmentName, displayDeviceName } from '../../../locales/displayLabels'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import type { DeviceResponse } from '../../../types/device.types'

/** Choose devices of ONE hospital. `exclude`: already listed. */
export default function DevicePicker({ hospitalId, exclude, busy, error, onClose, onChoose }: {
  hospitalId: string; exclude: string[]; busy?: boolean; error?: string; onClose: () => void; onChoose: (devices: DeviceResponse[]) => void
}) {
  const { language, text } = useLanguage()
  const { data, loading, error: loadError, reload } = useLoad(hospitalId, () => contractService.hospitalDevices(hospitalId))
  const [search, setSearch] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const query = search.trim().toLocaleLowerCase()
  const free = (data ?? []).filter((device) => !device.is_archived && !exclude.includes(device.id))
  const shown = free.filter((device) => [device.name, displayDeviceName(device.name, language), device.device_code, device.serial_number, device.model_name, device.department_name].join(' ').toLocaleLowerCase().includes(query))
  const all = shown.length > 0 && shown.every((device) => chosen.includes(device.id))

  return (
    <Dialog wide busy={busy} onClose={onClose} title={text('اختيار الأجهزة', 'Choose devices')} description={text('تظهر أجهزة مستشفى العقد فقط.', 'Only devices of the contract’s hospital are listed.')}>
      <label className="relative block"><Search size={16} aria-hidden="true" className="absolute start-3 top-3 text-slate-400" /><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={text('ابحث بالاسم أو الكود أو القسم', 'Search by name, code or department')} aria-label={text('بحث في الأجهزة', 'Search devices')} className={`${filterClass} ps-9`} /></label>
      <div className="mt-3 max-h-[46dvh] overflow-y-auto rounded-lg border border-slate-200">
        {loading && !data ? <LoadingState label={text('جارٍ تحميل الأجهزة...', 'Loading devices...')} count={3} />
          : loadError ? <div className="p-3"><Notice tone="error" action={<button type="button" className="font-bold underline" onClick={reload}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(loadError, language)}</Notice></div>
          : shown.length === 0 ? <p className="p-6 text-center text-sm text-slate-500">{text('لا توجد أجهزة متاحة.', 'No devices available.')}</p>
          : <ul className="divide-y divide-slate-100">
            <li><label className="flex min-h-11 cursor-pointer items-center gap-3 bg-slate-50 px-4 py-2 text-sm font-bold text-slate-700"><input type="checkbox" checked={all} onChange={() => setChosen(all ? chosen.filter((id) => !shown.some((d) => d.id === id)) : [...new Set([...chosen, ...shown.map((d) => d.id)])])} className="h-4 w-4 accent-teal-700" />{text('تحديد الكل', 'Select all')} ({shown.length})</label></li>
            {shown.map((device) => <li key={device.id}><label className="flex min-h-12 cursor-pointer items-center gap-3 px-4 py-2 text-sm hover:bg-slate-50">
              <input type="checkbox" checked={chosen.includes(device.id)} onChange={() => setChosen((ids) => ids.includes(device.id) ? ids.filter((id) => id !== device.id) : [...ids, device.id])} className="h-4 w-4 shrink-0 accent-teal-700" />
              <span className="min-w-0"><span className="block font-semibold text-slate-800">{displayDeviceName(device.name, language)}</span><span className="block text-xs text-slate-500"><span dir="ltr">{device.device_code}</span> · {displayDepartmentName(device.department_name, language)} · {device.model_name}</span></span>
            </label></li>)}
          </ul>}
      </div>
      {error && <div className="mt-3"><Notice tone="error">{error}</Notice></div>}
      <DialogActions busy={busy} disabled={chosen.length === 0} onCancel={onClose} onSubmit={() => onChoose(free.filter((device) => chosen.includes(device.id)))} submitLabel={text(`إضافة ${chosen.length || ''} جهاز`, `Add ${chosen.length || ''} devices`)} />
    </Dialog>
  )
}
