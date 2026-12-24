import { CheckCircle2, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { MaintenanceScheduleResponse } from '../../../../types/maintenance.types'
import { formatMaintenanceDate, getCalendarDaysOverdue } from '../utils/maintenanceDate'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection } from '../../../../locales/direction.utils'
import { displayDepartmentName, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

interface OverdueMaintenanceProps {
  schedules: MaintenanceScheduleResponse[]
  isLoading: boolean
  error: string | null
}

function OverdueMaintenance({ schedules, isLoading, error }: OverdueMaintenanceProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)

  return (
    <section className="min-w-0 space-y-3" dir={direction} aria-labelledby="overdue-maintenance-title">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="overdue-maintenance-title" className="text-lg font-bold tracking-tight text-[#173b50]">{text('الصيانة المتأخرة', 'Overdue maintenance')}</h2>
            <span className="rounded-full bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700">{text('أولوية متابعة', 'Priority follow-up')}</span>
          </div>
          <p className="mt-1 text-sm text-slate-500">{text('جداول نشطة تجاوزت تاريخ الاستحقاق.', 'Active schedules that have passed their due date.')}</p>
        </div>
        <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978]">{text('متابعة الجداول', 'Track schedules')}</Link>
      </div>

      <div className="overflow-hidden rounded-xl border border-rose-200 bg-white">
        {isLoading ? (
          <div role="status" className="flex items-center justify-center gap-2 p-5 text-sm text-slate-500"><LoaderCircle className="h-4 w-4 animate-spin text-rose-600" /> {text('جاري تحميل المواعيد...', 'Loading schedules...')}</div>
        ) : error ? (
          <p className="px-4 py-3 text-sm text-slate-500">{text('تعذر عرض المواعيد حاليًا.', 'Unable to display schedules right now.')}</p>
        ) : schedules.length === 0 ? (
          <div className="flex flex-wrap items-center gap-3 px-4 py-4">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-emerald-50 text-emerald-700"><CheckCircle2 size={18} aria-hidden="true" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-slate-800">{text('لا توجد جداول صيانة متأخرة', 'No overdue maintenance schedules')}</p>
              <p className="mt-0.5 text-xs text-slate-500">{text('جميع الجداول النشطة ضمن مواعيدها أو مستحقة اليوم.', 'All active schedules are on track or due today.')}</p>
            </div>
            <Link to="/maintenance/schedules" className="text-xs font-semibold text-[#149978] hover:underline">{text('عرض الجداول', 'View schedules')}</Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[650px] text-start">
              <thead className="bg-rose-50/70 text-xs text-rose-900">
                <tr>
                  <th className="px-4 py-3 font-semibold">{t('deviceColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{t('departmentColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{t('maintenanceTypeColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{text('موعد الاستحقاق', 'Due date')}</th>
                  <th className="px-4 py-3 font-semibold">{text('مدة التأخير', 'Days overdue')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {schedules.map((schedule) => {
                  const daysOverdue = getCalendarDaysOverdue(schedule.next_due_date)
                  return (
                    <tr key={schedule.id} className="border-s-2 border-s-rose-300 transition-colors hover:bg-rose-50/40">
                      <td className="px-4 py-3"><p className="font-semibold text-slate-800">{displayDeviceName(schedule.device.name, language)}</p><p dir="ltr" className="mt-0.5 text-end text-xs text-slate-400">{schedule.device.device_code}</p></td>
                      <td className="px-4 py-3 text-sm text-slate-600">{displayDepartmentName(schedule.device.department_name, language)}</td>
                      <td className="px-4 py-3 text-sm font-medium text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</td>
                      <td className="px-4 py-3 text-sm text-slate-600">{formatMaintenanceDate(schedule.next_due_date, language)}</td>
                      <td className="px-4 py-3"><span className="inline-flex rounded-full bg-rose-100 px-2.5 py-1 text-xs font-semibold text-rose-800">{language === 'ar' ? `${daysOverdue} يوم` : `${daysOverdue} days`}</span></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {!isLoading && !error && schedules.length > 0 && <p className="text-xs text-slate-500">{text(`عدد الجداول المتأخرة: ${schedules.length}`, `Overdue schedules: ${schedules.length}`)}</p>}
    </section>
  )
}

export default OverdueMaintenance
