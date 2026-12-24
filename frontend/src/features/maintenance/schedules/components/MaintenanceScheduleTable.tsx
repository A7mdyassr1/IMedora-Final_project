import { AlertCircle, CalendarClock, ClipboardList, LoaderCircle, Pencil, Search } from 'lucide-react'

import type { MaintenanceScheduleResponse } from '../../../../types/maintenance.types'
import { getLocalDateString } from '../../dashboard/utils/maintenanceDate'
import MaintenanceScheduleStatusAction from './MaintenanceScheduleStatusAction'
import { useLanguage } from '../../../../locales/languageStore'
import { displayDepartmentName, displayDeviceName, displayMaintenanceType } from '../../../../locales/displayLabels'

interface MaintenanceScheduleTableProps {
  schedules: MaintenanceScheduleResponse[]
  hasSchedules: boolean
  hasFilters: boolean
  loading: boolean
  error: string | null
  canManage: boolean
  pendingScheduleId: string | null
  onRetry: () => void
  onClearFilters: () => void
  onCreate: () => void
  onEdit: (schedule: MaintenanceScheduleResponse) => void
  onToggle: (schedule: MaintenanceScheduleResponse) => void
}

function formatDate(value: string | null, language: 'ar' | 'en') {
  if (!value) return language === 'ar' ? 'لا يوجد تاريخ سابق' : 'No previous date'
  return new Intl.DateTimeFormat(language === 'ar' ? 'ar-EG' : 'en-US', { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(`${value}T00:00:00.000Z`))
}

function scheduleStatus(schedule: MaintenanceScheduleResponse, today: string, language: 'ar' | 'en') {
  if (!schedule.is_active) return { label: language === 'ar' ? 'متوقف' : 'Inactive', className: 'bg-slate-100 text-slate-600', row: '' }
  if (schedule.is_overdue) return { label: language === 'ar' ? 'متأخر' : 'Overdue', className: 'bg-rose-100 text-rose-800', row: 'border-s-2 border-s-rose-400 bg-rose-50/30' }
  if (schedule.next_due_date === today) return { label: language === 'ar' ? 'مستحق اليوم' : 'Due today', className: 'bg-amber-100 text-amber-800', row: 'border-s-2 border-s-amber-400 bg-amber-50/30' }
  if (schedule.next_due_date > today) return { label: language === 'ar' ? 'قادمة' : 'Upcoming', className: 'bg-sky-100 text-sky-800', row: 'border-s-2 border-s-sky-300 bg-sky-50/30' }
  return { label: language === 'ar' ? 'نشط' : 'Active', className: 'bg-emerald-50 text-emerald-700', row: '' }
}

function MaintenanceScheduleTable({
  schedules,
  hasSchedules,
  hasFilters,
  loading,
  error,
  canManage,
  pendingScheduleId,
  onRetry,
  onClearFilters,
  onCreate,
  onEdit,
  onToggle,
}: MaintenanceScheduleTableProps) {
  const { language, t } = useLanguage()
  const today = getLocalDateString()

  return (
    <section aria-label={t('scheduleTitle')} className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]" dir={language === 'ar' ? 'rtl' : 'ltr'}>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
        <div>
          <h2 className="text-base font-bold text-slate-900">{t('scheduleList')}</h2>
          <p className="mt-1 text-xs text-slate-500">{t('scheduleListHelp')}</p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1.5 text-xs font-semibold tabular-nums text-slate-600">
          <ClipboardList size={14} aria-hidden="true" />
          {loading ? '\u2026' : language === 'ar' ? `${schedules.length} جدول` : `${schedules.length} schedules`}
        </span>
      </div>

      {error && schedules.length > 0 && (
        <div role="alert" className="m-4 flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700 sm:flex-row sm:items-center sm:justify-between">
          <span className="inline-flex items-center gap-2"><AlertCircle size={17} aria-hidden="true" />{t('scheduleLoadError')}</span>
          <button type="button" onClick={onRetry} className="shrink-0 font-semibold underline underline-offset-2">{t('scheduleRetry')}</button>
        </div>
      )}

      {loading ? (
        <div role="status" className="flex min-h-52 flex-col items-center justify-center gap-3 p-8 text-sm text-slate-500">
          <LoaderCircle size={24} className="animate-spin text-teal-700" aria-hidden="true" />
          {t('loadingSchedules')}
        </div>
      ) : error && schedules.length === 0 ? (
        <div className="flex min-h-44 flex-col items-center justify-center px-5 py-9 text-center">
          <AlertCircle size={25} className="mb-3 text-rose-600" aria-hidden="true" />
          <p className="font-semibold text-slate-800">{t('scheduleDisplayError')}</p>
          <button type="button" onClick={onRetry} className="mt-3 text-sm font-semibold text-teal-700 hover:text-teal-900">{t('scheduleRetry')}</button>
        </div>
      ) : schedules.length === 0 ? (
        <div className="flex min-h-56 flex-col items-center justify-center px-5 py-10 text-center">
          <span className={`mb-3 grid h-12 w-12 place-items-center rounded-xl ${hasSchedules ? 'bg-amber-50 text-amber-700' : 'bg-teal-50 text-teal-700'}`}>
            {hasSchedules ? <Search size={22} aria-hidden="true" /> : <CalendarClock size={22} aria-hidden="true" />}
          </span>
          <h3 className="font-bold text-slate-800">
            {hasSchedules && hasFilters ? t('noFilteredSchedules') : t('noSchedulesYet')}
          </h3>
          <p className="mt-1 max-w-md text-sm leading-6 text-slate-500">
            {hasSchedules && hasFilters
              ? t('adjustScheduleFilters')
              : t('createScheduleHint')}
          </p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {hasSchedules && hasFilters && <button type="button" onClick={onClearFilters} className="h-9 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600 transition hover:bg-slate-50">{t('clearFilters')}</button>}
            {!hasSchedules && canManage && <button type="button" onClick={onCreate} className="h-9 rounded-lg bg-teal-700 px-3 text-xs font-semibold text-white transition hover:bg-teal-800">{t('addSchedule')}</button>}
            {!hasSchedules && !canManage && <p className="text-xs text-slate-400">{t('contactMaintenanceAdmin')}</p>}
          </div>
        </div>
      ) : (
        <div className="hidden max-w-full overflow-x-auto overscroll-x-contain md:block">
          <table className="w-full min-w-[1120px] text-start text-sm">
            <thead className="bg-slate-50 text-xs font-bold text-slate-500">
              <tr>
                <th scope="col" className="px-4 py-3.5">{t('deviceColumn')}</th>
                <th scope="col" className="px-4 py-3.5">{t('departmentColumn')}</th>
                <th scope="col" className="px-4 py-3.5">{t('maintenanceTypeColumn')}</th>
                <th scope="col" className="px-4 py-3.5">{t('frequency')}</th>
                <th scope="col" className="px-4 py-3.5">{t('lastMaintenance')}</th>
                <th scope="col" className="px-4 py-3.5">{t('nextDue')}</th>
                <th scope="col" className="px-4 py-3.5">{t('status')}</th>
                {canManage && <th scope="col" className="px-4 py-3.5">{t('actions')}</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {schedules.map((schedule) => {
                const status = scheduleStatus(schedule, today, language)
                const pending = pendingScheduleId === schedule.id
                return (
                  <tr key={schedule.id} className={`${status.row} transition-colors hover:bg-slate-50/70`}>
                    <td className="px-4 py-4">
                      <p className="font-semibold text-slate-800">{displayDeviceName(schedule.device.name, language)}</p>
                      <p dir="ltr" className="mt-1 text-end text-xs text-slate-400">{schedule.device.device_code}</p>
                    </td>
                    <td className="px-4 py-4 text-slate-600">{displayDepartmentName(schedule.device.department_name, language)}</td>
                    <td className="px-4 py-4 font-medium text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</td>
                    <td className="px-4 py-4"><span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">{language === 'ar' ? `كل ${schedule.frequency_days} يوم` : `Every ${schedule.frequency_days} days`}</span></td>
                    <td className="whitespace-nowrap px-4 py-4 text-sm text-slate-600">{formatDate(schedule.last_performed_date, language)}</td>
                    <td className="whitespace-nowrap px-4 py-4 font-semibold tabular-nums text-slate-700">{formatDate(schedule.next_due_date, language)}</td>
                    <td className="px-4 py-4"><span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-bold ${status.className}`}>{status.label}</span></td>
                    {canManage && <td className="px-4 py-4"><div className="flex items-center gap-2">
                      <button type="button" onClick={() => onEdit(schedule)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 transition hover:border-teal-200 hover:bg-teal-50 hover:text-teal-800"><Pencil size={14} aria-hidden="true" />{t('edit')}</button>
                      <MaintenanceScheduleStatusAction schedule={schedule} pending={pending} onToggle={() => onToggle(schedule)} />
                    </div></td>}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {!loading && schedules.length > 0 && <div className="divide-y divide-slate-100 md:hidden">
        {schedules.map((schedule) => {
          const status = scheduleStatus(schedule, today, language)
          const pending = pendingScheduleId === schedule.id
          return <article key={schedule.id} className={`space-y-3 p-4 ${status.row}`}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="truncate font-semibold text-slate-800">{displayDeviceName(schedule.device.name, language)}</h3>
                <p dir="ltr" className="mt-1 text-end text-xs text-slate-400">{schedule.device.device_code}</p>
              </div>
              <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${status.className}`}>{status.label}</span>
            </div>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
              <div><dt className="text-slate-400">{t('departmentColumn')}</dt><dd className="mt-0.5 font-medium text-slate-700">{displayDepartmentName(schedule.device.department_name, language)}</dd></div>
              <div><dt className="text-slate-400">{t('maintenanceTypeColumn')}</dt><dd className="mt-0.5 font-medium text-slate-700">{displayMaintenanceType(schedule.maintenance_type.name, language)}</dd></div>
              <div><dt className="text-slate-400">{t('frequency')}</dt><dd className="mt-0.5 font-medium text-slate-700">{language === 'ar' ? `كل ${schedule.frequency_days} يوم` : `Every ${schedule.frequency_days} days`}</dd></div>
              <div><dt className="text-slate-400">{t('lastMaintenance')}</dt><dd className="mt-0.5 font-medium text-slate-700">{formatDate(schedule.last_performed_date, language)}</dd></div>
              <div className="col-span-2"><dt className="text-slate-400">{t('nextDue')}</dt><dd className="mt-0.5 font-semibold text-slate-800">{formatDate(schedule.next_due_date, language)}</dd></div>
            </dl>
            {canManage && <div className="flex items-center gap-2 border-t border-slate-100 pt-3">
              <button type="button" onClick={() => onEdit(schedule)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600"><Pencil size={14} aria-hidden="true" />{t('edit')}</button>
              <MaintenanceScheduleStatusAction schedule={schedule} pending={pending} onToggle={() => onToggle(schedule)} />
            </div>}
          </article>
        })}
      </div>}

      {!loading && schedules.length > 0 && <footer className="border-t border-slate-100 px-4 py-3 text-xs text-slate-400">{language === 'ar' ? `يتم عرض ${schedules.length} من الجداول المتاحة ضمن الفلاتر الحالية.` : `Showing ${schedules.length} schedules matching the current filters.`}</footer>}
    </section>
  )
}

export default MaintenanceScheduleTable
