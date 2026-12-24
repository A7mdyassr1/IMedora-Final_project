import { useEffect, useRef, useState } from 'react'
import { ClipboardList, LoaderCircle } from 'lucide-react'

import { useAuth } from '../../../auth/context/AuthContext'
import { maintenanceService } from '../../../../services/maintenance.service'
import type {
  MaintenanceCallerContext,
  MaintenanceRecordResponse,
} from '../../../../types/maintenance.types'
import MaintenanceRecordDetails from '../../records/components/MaintenanceRecordDetails'
import { useLanguage } from '../../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../../locales/direction.utils'
import {
  displayDemoMaintenanceText,
  displayDemoPersonName,
  displayDeviceName,
  displayMaintenanceType,
} from '../../../../locales/displayLabels'

interface RecentMaintenanceRecordsProps {
  reloadKey: number
  onRetry: () => void
}

function RecentMaintenanceRecords({ reloadKey, onRetry }: RecentMaintenanceRecordsProps) {
  const { user } = useAuth()
  const { language, text, t } = useLanguage()
  const direction = getLanguageDirection(language)
  const locale = getLanguageLocale(language)

  const [recordResult, setRecordResult] = useState<{ key: string; records: MaintenanceRecordResponse[]; error: string | null } | null>(null)
  const requestKey = `${user?.id ?? ''}:${reloadKey}`
  const records = recordResult?.key === requestKey ? recordResult.records : []
  const error = recordResult?.key === requestKey ? recordResult.error : null
  const isLoading = Boolean(user) && recordResult?.key !== requestKey
  const [selectedRecordId, setSelectedRecordId] = useState<string | null>(null)
  const [selectedRecord, setSelectedRecord] = useState<MaintenanceRecordResponse | null>(null)
  const [detailsLoading, setDetailsLoading] = useState(false)
  const [detailsError, setDetailsError] = useState<string | null>(null)
  const detailsRequestId = useRef(0)

  useEffect(() => {
    if (!user) return

    let isMounted = true

    async function loadRecentRecords() {
      try {
        const caller: MaintenanceCallerContext = {
          user_id: user!.id,
          full_name: user!.full_name,
          organization_id: user!.organization_id,
          hospital_id: user!.hospital_id,
          role: user!.role,
        }

        const result = await maintenanceService.listRecords(
          {
            page: 1,
            page_size: 5,
            sort: 'performed_at',
            order: 'desc',
          },
          caller,
        )

        if (isMounted) {
          setRecordResult({ key: requestKey, records: result.items, error: null })
        }
      } catch (err) {
        if (isMounted) {
          setRecordResult({
            key: requestKey,
            records: [],
            error: err instanceof Error ? err.message : text('حدث خطأ أثناء تحميل سجلات الصيانة.', 'An error occurred while loading maintenance records.'),
          })
        }
      }
    }

    loadRecentRecords()

    return () => {
      isMounted = false
    }
  }, [user, reloadKey, requestKey, text])

  async function openRecordDetails(recordId: string) {
    if (!user) return
    const requestId = ++detailsRequestId.current
    const caller: MaintenanceCallerContext = {
      user_id: user.id,
      full_name: user.full_name,
      organization_id: user.organization_id,
      hospital_id: user.hospital_id,
      role: user.role,
    }

    setSelectedRecordId(recordId)
    setSelectedRecord(null)
    setDetailsError(null)
    setDetailsLoading(true)
    try {
      const detail = await maintenanceService.getRecord(recordId, caller)
      if (requestId === detailsRequestId.current) setSelectedRecord(detail)
    } catch (reason) {
      if (requestId === detailsRequestId.current) {
        setDetailsError(reason instanceof Error ? reason.message : text('تعذر تحميل سجل الصيانة.', 'Unable to load the maintenance record.'))
      }
    } finally {
      if (requestId === detailsRequestId.current) setDetailsLoading(false)
    }
  }

  function closeRecordDetails() {
    detailsRequestId.current += 1
    setSelectedRecordId(null)
    setSelectedRecord(null)
    setDetailsError(null)
    setDetailsLoading(false)
  }

  function formatDate(date: string) {
    return new Date(date).toLocaleDateString(locale, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    })
  }

  return (
    <section className="min-w-0 space-y-3" dir={direction}>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight text-slate-900">{text('سجلات الصيانة الأخيرة', 'Recent maintenance records')}</h2>
          <p className="mt-1 text-sm text-slate-500">{text('آخر عمليات الصيانة المسجلة على الأجهزة.', 'Latest maintenance operations recorded on devices.')}</p>
        </div>
        <span className="rounded-full bg-teal-50 px-2.5 py-1 text-[11px] font-semibold text-teal-800">{text('سجل النشاط', 'Activity log')}</span>
      </div>

      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]">
        {isLoading ? (
          <div role="status" className="flex items-center justify-center gap-2 p-8 text-sm text-slate-500">
            <LoaderCircle className="h-5 w-5 animate-spin text-teal-700" />
            {text('جاري تحميل سجلات الصيانة...', 'Loading maintenance records...')}
          </div>
        ) : error ? (
          <div role="alert" className="flex flex-col items-center gap-3 p-6 text-center text-sm text-rose-700">
            <p>{error}</p>
            <button type="button" onClick={onRetry} className="rounded-md px-3 py-2 font-semibold text-rose-800 underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-600">{t('retry')}</button>
          </div>
        ) : records.length === 0 ? (
          <div className="flex flex-col items-center justify-center px-5 py-5 text-center">
            <span className="mb-2 grid h-9 w-9 place-items-center rounded-lg bg-teal-50 text-teal-700"><ClipboardList size={18} aria-hidden="true" /></span>
            <p className="font-semibold text-slate-800">{text('لا توجد سجلات صيانة حتى الآن', 'No maintenance records yet')}</p>
            <p className="mt-1 max-w-sm text-xs leading-5 text-slate-500">{text('ستظهر هنا تفاصيل الأعمال عند توفر تسجيل الصيانة المنفذة.', 'Work details will appear here once maintenance records are logged.')}</p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[750px] text-start">
                <thead className="bg-slate-50 text-xs text-slate-500">
                  <tr>
                    <th className="px-5 py-4 font-medium">{t('deviceColumn')}</th>
                    <th className="px-5 py-4 font-medium">{t('maintenanceTypeColumn')}</th>
                    <th className="px-5 py-4 font-medium">{text('القائم بالصيانة', 'Performed by')}</th>
                    <th className="px-5 py-4 font-medium">{text('تاريخ التنفيذ', 'Date performed')}</th>
                    <th className="px-5 py-4 font-medium">{text('تفاصيل العمل', 'Work details')}</th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-border">
                  {records.map((record) => {
                    const deviceName = displayDeviceName(record.device.name, language)
                    return (
                      <tr
                        key={record.id}
                        className="transition-colors hover:bg-teal-50/30"
                      >
                        <td className="px-5 py-4">
                          <button type="button" onClick={() => void openRecordDetails(record.id)} aria-label={text(`عرض تفاصيل صيانة ${deviceName}`, `View maintenance details for ${deviceName}`)} className="text-start focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:ring-offset-2">
                            <span className="block font-semibold text-slate-800 hover:text-teal-800">{deviceName}</span>
                            <span dir="ltr" className="mt-1 block text-end text-xs text-slate-400">{record.device.device_code}</span>
                          </button>
                        </td>

                        <td className="px-5 py-4 text-sm font-medium text-slate-700">
                          {displayMaintenanceType(record.maintenance_type.name, language)}
                        </td>

                        <td className="px-5 py-4 text-sm font-medium text-slate-700">
                          {displayDemoPersonName(record.performed_by.name, language)}
                        </td>

                        <td className="px-5 py-4 text-sm text-slate-500">
                          {formatDate(record.performed_at)}
                        </td>

                        <td className="max-w-[220px] px-5 py-4">
                          <p className="truncate text-sm text-slate-500">
                            {displayDemoMaintenanceText(record.description, language)}
                          </p>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="border-t border-slate-100 px-5 py-3 text-xs text-slate-400">
              {text(`يتم عرض آخر ${records.length} عمليات صيانة مسجلة`, `Showing the latest ${records.length} maintenance records`)}
            </div>
          </>
        )}
      </div>
      {selectedRecordId && <MaintenanceRecordDetails record={selectedRecord} loading={detailsLoading} error={detailsError} canCorrect={false} onClose={closeRecordDetails} onEdit={() => undefined} />}
    </section>
  )
}

export default RecentMaintenanceRecords
