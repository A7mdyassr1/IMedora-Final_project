import { CalendarClock, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { MaintenanceScheduleResponse } from '../../../../types/maintenance.types'
import { formatMaintenanceDate } from '../utils/maintenanceDate'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'
import { displayDepartmentName, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

interface UpcomingMaintenanceProps {
  schedules: MaintenanceScheduleResponse[]
  isLoading: boolean
  error: string | null
}

function UpcomingMaintenance({ schedules, isLoading, error }: UpcomingMaintenanceProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)

  return (
    <section className="min-w-0 space-y-3" dir={direction} aria-labelledby="upcoming-maintenance-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="upcoming-maintenance-title" className="text-lg font-bold tracking-tight text-[#173b50]">{text('الصيانة القادمة', 'Upcoming maintenance')}</h2>
            <span className="rounded-full bg-sky-50 px-2.5 py-1 text-[11px] font-semibold text-sky-700">{text('للتخطيط', 'Planning')}</span>
          </div>
          <p className="mt-1 text-sm text-slate-500">{text('أقرب مواعيد الجداول النشطة التي لم يحن موعدها بعد.', 'Nearest active schedule dates not yet due.')}</p>
        </div>
        <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978]">{text('كل الجداول', 'All schedules')}</Link>
      </div>

      <div className="overflow-hidden rounded-xl border border-sky-200 bg-white">
        {isLoading ? (
          <div role="status" className="flex items-center justify-center gap-2 p-5 text-sm text-slate-500"><LoaderCircle className="h-4 w-4 animate-spin text-sky-600" /> {text('جاري تحميل المواعيد...', 'Loading schedules...')}</div>
        ) : error ? (
          <p className="px-4 py-3 text-sm text-slate-500">{text('تعذر عرض المواعيد حاليًا.', 'Unable to display schedules right now.')}</p>
        ) : schedules.length === 0 ? (
          <div className="flex flex-wrap items-center gap-3 px-4 py-4">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-sky-50 text-sky-700"><CalendarClock size={18} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-slate-800">{text('لا توجد مواعيد صيانة قادمة', 'No upcoming maintenance schedules')}</p>
              <p className="mt-0.5 text-xs text-slate-500">{text('ستظهر هنا المواعيد النشطة بعد اليوم.', 'Active schedules due after today will appear here.')}</p>
            </div>
            <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline">{text('استعرض الجداول', 'Browse schedules')}</Link>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[650px] text-start">
                <thead className="bg-sky-50/70 text-xs text-sky-900">
                  <tr>
                    <th className="px-4 py-3 font-semibold">{t('deviceColumn')}</th>
                    <th className="px-4 py-3 font-semibold">{t('departmentColumn')}</th>
                    <th className="px-4 py-3 font-semibold">{t('maintenanceTypeColumn')}</th>
                    <th className="px-4 py-3 font-semibold">{text('موعد الصيانة', 'Maintenance date')}</th>
                    <th className="px-4 py-3 font-semibold">{t('status')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {schedules.map((schedule) => (
                    <tr key={schedule.id} className="transition-colors hover:bg-sky-50/40">
                      <td className="px-4 py-3"><p className="font-semibold text-slate-800">{displayDeviceName(schedule.device.name, language)}</p><p dir="ltr" className="mt-0.5 text-end text-xs text-slate-400">{schedule.device.device_code}</p></td>
                      <td className="px-4 py-3 text-sm text-slate-600">{displayDepartmentName(schedule.device.department_name, language)}</td>
                      <td className="px-4 py-3 text-sm font-medium text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</td>
                      <td className="px-4 py-3 text-sm text-slate-600">{formatMaintenanceDate(schedule.next_due_date, language)}</td>
                      <td className="px-4 py-3"><span className="inline-flex rounded-full bg-sky-100 px-2.5 py-1 text-xs font-semibold text-sky-800">{t('upcoming')}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500">{text(`يتم عرض أقرب ${schedules.length} مواعيد صيانة نشطة`, `Showing the next ${schedules.length} active schedules`)}</div>
          </>
        )}
      </div>
    </section>
  )
}

export default UpcomingMaintenance
