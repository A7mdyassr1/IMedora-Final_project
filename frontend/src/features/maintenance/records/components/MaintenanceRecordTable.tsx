import LoadingState from '../../../../components/ui/loading-state'
import { ArchivedBadge } from '../../../../components/ui/ArchivedDevices'
import { ChevronLeft, ChevronRight, Eye, Wrench } from 'lucide-react'

import type { MaintenanceRecordResponse } from '../../../../types/maintenance.types'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import {
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDeviceName,
  displayMaintenanceType,
} from '../../../../locales/displayLabels'

interface MaintenanceRecordTableProps {
  records: MaintenanceRecordResponse[]
  totalRecords: number
  totalPages: number
  page: number
  pageSize: number
  hasRecords: boolean
  loading: boolean
  error: string | null
  canCreate: boolean
  onRetry: () => void
  onResetFilters: () => void
  onCreate: () => void
  onPageChange: (page: number) => void
  onOpen: (record: MaintenanceRecordResponse) => void
}

function MaintenanceRecordTable({ records, totalRecords, totalPages, page, pageSize, hasRecords, loading, error, canCreate, onRetry, onResetFilters, onCreate, onPageChange, onOpen }: MaintenanceRecordTableProps) {
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)
  const locale = getLanguageLocale(language)
  const PrevChevron = language === 'ar' ? ChevronRight : ChevronLeft
  const NextChevron = language === 'ar' ? ChevronLeft : ChevronRight
  const firstItem = totalRecords === 0 ? 0 : (page - 1) * pageSize + 1
  const lastItem = Math.min(page * pageSize, totalRecords)

  function formatDate(value: string) {
    return new Date(value).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })
  }

  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white" dir={direction} aria-label={text('قائمة سجلات الصيانة', 'Maintenance records list')}>
      {loading ? (
        <LoadingState label={text('جارٍ تحميل سجلات الصيانة...', 'Loading maintenance records...')} />
      ) : error ? (
        <div className="flex flex-col items-center gap-2 p-8 text-center">
          <p role="alert" className="text-sm text-rose-700">{text('تعذر تحميل سجلات الصيانة.', 'Could not load maintenance records.')}</p>
          <button type="button" onClick={onRetry} className="text-sm font-semibold text-[#0e7560] hover:underline">{t('retry')}</button>
        </div>
      ) : !hasRecords ? (
        <div className="flex flex-col items-center gap-2 px-5 py-8 text-center">
          <span className="grid h-10 w-10 place-items-center rounded-lg bg-[#e8f8f6] text-[#0e7560]"><Wrench size={18} aria-hidden="true" /></span>
          <p className="text-sm font-bold text-[#173b50]">{text('لا توجد سجلات صيانة بعد', 'No maintenance records yet')}</p>
          <p className="text-xs text-slate-500">{canCreate ? text('سجّل العمل المنفذ لبدء حفظ سجل الصيانة.', 'Log completed work to start recording maintenance history.') : text('ستظهر السجلات هنا عند توفرها.', 'Records will appear here once available.')}</p>
          {canCreate && <button type="button" onClick={onCreate} className="mt-1 h-9 rounded-lg bg-[#117d64] px-3 text-xs font-semibold text-white hover:bg-[#0e7560]">{text('تسجيل صيانة منفذة', 'Log maintenance')}</button>}
        </div>
      ) : records.length === 0 ? (
        <div className="flex flex-col items-center gap-2 px-5 py-7 text-center">
          <p className="text-sm font-semibold text-slate-700">{text('لا توجد نتائج مطابقة', 'No matching results')}</p>
          <button type="button" onClick={onResetFilters} className="text-xs font-semibold text-[#0e7560] hover:underline">{t('clearFilters')}</button>
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[850px] text-start">
              <thead className="bg-[#e8f8f6] text-xs text-[#173b50]">
                <tr>
                  <th className="px-4 py-3 font-semibold">{t('deviceColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{t('maintenanceTypeColumn')}</th>
                  <th className="px-4 py-3 font-semibold">{text('المنفذ', 'Performed by')}</th>
                  <th className="px-4 py-3 font-semibold">{text('تاريخ التنفيذ', 'Date performed')}</th>
                  <th className="px-4 py-3 font-semibold">{text('وصف العمل', 'Work description')}</th>
                  <th className="px-4 py-3 font-semibold">{text('التفاصيل', 'Details')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {records.map((record) => {
                  const workText = displayDemoMaintenanceText(record.description, language)
                  return (
                    <tr key={record.id} className="transition-colors hover:bg-[#e8f8f6]/50">
                      <td className="px-4 py-3"><p className="font-semibold text-slate-800">{displayDeviceName(record.device.name, language)}</p><p dir="ltr" className="mt-0.5 text-end text-xs text-slate-400">{record.device.device_code}</p>{record.device.is_archived && <ArchivedBadge />}</td>
                      <td className="px-4 py-3 text-sm text-slate-700">{displayMaintenanceType(record.maintenance_type.name, language)}</td>
                      <td className="px-4 py-3 text-sm text-slate-700">{displayDemoPersonName(record.performed_by.name, language)}</td>
                      <td className="px-4 py-3 text-sm text-slate-600">{formatDate(record.performed_at)}</td>
                      <td className="max-w-[260px] px-4 py-3"><p className="truncate text-sm text-slate-600" title={workText}>{workText}</p></td>
                      <td className="px-4 py-3"><button type="button" onClick={() => onOpen(record)} className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-[#173b50] hover:border-[#5bd6c4] hover:bg-[#e8f8f6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#149978]"><Eye size={14} aria-hidden="true" />{text('عرض', 'View')}</button></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="flex flex-col gap-3 border-t border-slate-100 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-slate-500">{text(`عرض ${firstItem}–${lastItem} من ${totalRecords} سجل`, `Showing ${firstItem}–${lastItem} of ${totalRecords} records`)}</p>
            <nav aria-label={text('صفحات سجلات الصيانة', 'Maintenance records pagination')} className="flex items-center gap-2">
              <button type="button" onClick={() => onPageChange(page - 1)} disabled={page <= 1} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 disabled:cursor-not-allowed disabled:opacity-70"><PrevChevron size={16} aria-hidden="true" />{text('السابق', 'Previous')}</button>
              <span aria-live="polite" className="min-w-16 text-center text-xs text-slate-600">{text(`صفحة ${page} من ${totalPages}`, `Page ${page} of ${totalPages}`)}</span>
              <button type="button" onClick={() => onPageChange(page + 1)} disabled={page >= totalPages} className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-semibold text-slate-600 disabled:cursor-not-allowed disabled:opacity-70">{text('التالي', 'Next')}<NextChevron size={16} aria-hidden="true" /></button>
            </nav>
          </div>
        </>
      )}
    </section>
  )
}

export default MaintenanceRecordTable
