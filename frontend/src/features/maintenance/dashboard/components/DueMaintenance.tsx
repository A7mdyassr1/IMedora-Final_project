import { CalendarCheck, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { MaintenanceScheduleResponse } from '../../../../types/maintenance.types'
import { formatMaintenanceDate } from '../utils/maintenanceDate'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'
import { displayDepartmentName, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

interface DueMaintenanceProps {
  schedules: MaintenanceScheduleResponse[]
  isLoading: boolean
  error: string | null
}

function DueMaintenance({ schedules, isLoading, error }: DueMaintenanceProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)

  return (
    <section className="min-w-0 space-y-3" dir={direction} aria-labelledby="due-maintenance-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="due-maintenance-title" className="text-lg font-bold tracking-tight text-[#173b50]">{text('الصيانة المستحقة اليوم', 'Maintenance due today')}</h2>
            <span className="rounded-full bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800">{text('تحتاج متابعة', 'Needs follow-up')}</span>
          </div>
          <p className="mt-1 text-sm text-slate-500">{text('الجداول النشطة التي يوافق موعدها تاريخ اليوم.', 'Active schedules whose due date is today.')}</p>
        </div>
        <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978]">{text('كل الجداول', 'All schedules')}</Link>
      </div>

      <div className="overflow-hidden rounded-xl border border-amber-200 bg-white">
        {isLoading ? (
          <div role="status" className="flex items-center justify-center gap-2 p-5 text-sm text-slate-500">
            <LoaderCircle className="h-4 w-4 animate-spin text-amber-600" /> {text('جاري تحميل المواعيد...', 'Loading schedules...')}
          </div>
        ) : error ? (
          <p className="px-4 py-3 text-sm text-slate-500">{text('تعذر عرض المواعيد حاليًا.', 'Unable to display schedules right now.')}</p>
        ) : schedules.length === 0 ? (
          <div className="flex flex-wrap items-center gap-3 px-4 py-4">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-amber-50 text-amber-700"><CalendarCheck size={18} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-slate-800">{text('لا توجد صيانة مستحقة اليوم', 'No maintenance due today')}</p>
              <p className="mt-0.5 text-xs text-slate-500">{text('يمكنك مراجعة المواعيد القادمة من جدول الصيانة.', 'You can review upcoming dates in the maintenance schedules.')}</p>
            </div>
            <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline">{text('عرض الجداول', 'View schedules')}</Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-start">
              <thead className="bg-amber-50/70 text-xs text-amber-900">
                <tr>
                  <th className="px-4 py-3 font-semibold">{t('deviceColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{t('departmentColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{t('maintenanceTypeColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{text('تاريخ الاستحقاق', 'Due date')}</th>
                  <th className="px-4 py-3 font-semibold">{t('status')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {schedules.map((schedule) => (
                  <tr key={schedule.id} className="transition-colors hover:bg-amber-50/40">
                    <td className="px-4 py-3"><p className="font-semibold text-slate-800">{displayDeviceName(schedule.device.name, language)}</p><p dir="ltr" className="mt-0.5 text-end text-xs text-slate-400">{schedule.device.device_code}</p></td>
                    <td className="px-4 py-3 text-sm text-slate-600">{displayDepartmentName(schedule.device.department_name, language)}</td>
                    <td className="px-4 py-3 text-sm font-medium text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</td>
                    <td className="px-4 py-3 text-sm text-slate-600">{formatMaintenanceDate(schedule.next_due_date, language)}</td>
                    <td className="px-4 py-3"><span className="inline-flex rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-800">{t('dueToday')}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {!isLoading && !error && schedules.length > 0 && <p className="text-xs text-slate-500">{text(`عدد الجداول المستحقة اليوم: ${schedules.length}`, `Schedules due today: ${schedules.length}`)}</p>}
    </section>
  )
}

export default DueMaintenance
