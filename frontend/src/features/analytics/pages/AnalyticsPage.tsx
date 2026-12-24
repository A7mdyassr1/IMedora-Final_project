import { useState } from 'react'
import { Building2, CalendarDays, Download, RotateCw, SlidersHorizontal } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import type { AnalyticsDatePreset, AnalyticsFilters } from '../../../types/analytics.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import { displayHospitalName } from '../../../locales/displayLabels'
import {
  DonutChartCard,
  HorizontalBarChartCard,
  PartsConsumptionCard,
  TrendChartCard,
} from '../components/AnalyticsCharts'
import AnalyticsKpiGrid from '../components/AnalyticsKpiGrid'
import ReportsTable from '../components/ReportsTable'
import { useAnalytics } from '../hooks/useAnalytics'
import { buildCsvContent, downloadCsvFile } from '../utils/csvExport'

export default function AnalyticsPage() {
  const { language, text } = useLanguage()
  const [filters, setFilters] = useState<AnalyticsFilters>({
    date_preset: 'all',
    date_from: '',
    date_to: '',
    department_id: '',
  })

  const datePresetOptions: Array<{ value: AnalyticsDatePreset; label: string }> = [
    { value: 'all', label: text('كل الفترات', 'All periods') },
    { value: 'last_7_days', label: text('آخر ٧ أيام', 'Last 7 days') },
    { value: 'last_30_days', label: text('آخر ٣٠ يومًا', 'Last 30 days') },
    { value: 'last_90_days', label: text('آخر ٩٠ يومًا', 'Last 90 days') },
    { value: 'custom', label: text('نطاق مخصص', 'Custom range') },
  ]

  const { caller, canRead, snapshot, loading, error, retry } = useAnalytics(filters)
  const dir = getLanguageDirection(language)

  if (!canRead) {
    return (
      <main
        dir={dir}
        className="mx-auto max-w-[1600px] rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900"
      >
        {text('لا تملك صلاحية الاطلاع على التقارير والتحليلات.', 'You do not have permission to view reports and analytics.')}
      </main>
    )
  }

  function handleExportSummaryCsv() {
    if (!snapshot) return
    const headers = language === 'en'
      ? ['Metric', 'Value', 'Hospital', 'Date Range']
      : ['المؤشر', 'القيمة', 'المستشفى', 'النطاق الزمني']
    const rows: Array<Array<string | number>> = [
      [text('إجمالي الأجهزة الطبية', 'Total medical devices'), snapshot.kpis.total_devices, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('الأجهزة النشطة', 'Active devices'), snapshot.kpis.active_devices, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('الأجهزة خارج الخدمة', 'Out-of-service devices'), snapshot.kpis.out_of_service_devices, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('إجمالي طلبات الصيانة', 'Total tickets'), snapshot.kpis.total_tickets, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('طلبات الصيانة المفتوحة', 'Open tickets'), snapshot.kpis.open_tickets, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('طلبات الصيانة المغلقة', 'Closed tickets'), snapshot.kpis.closed_tickets, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('الصيانة المتأخرة', 'Overdue maintenance'), snapshot.kpis.overdue_maintenance, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('سجلات الصيانة', 'Maintenance records'), snapshot.kpis.maintenance_records, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('قطع الغيار والمخزون', 'Spare parts & inventory'), snapshot.kpis.inventory_items_total, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('تقييمات المخاطر', 'Risk assessments'), snapshot.kpis.risk_assessments, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
      [text('سجلات ضمان الجودة', 'Quality assurance records'), snapshot.kpis.qa_records, snapshot.hospital_name, snapshot.applied_filters.date_range_label],
    ]
    const csv = buildCsvContent(headers, rows)
    downloadCsvFile('imedora-analytics-summary', csv)
  }

  const hasActiveFilter =
    filters.date_preset !== 'all' || Boolean(filters.department_id)

  const inputClass =
    'h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100'

  return (
    <main
      dir={dir}
      className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6"
    >
      <PageHeader
        section={text('الجودة والمتابعة', 'Quality & compliance')}
        current={text('التقارير والتحليلات', 'Reports & analytics')}
        title={text('التقارير والتحليلات', 'Reports & analytics')}
        description={text('لوحة تحليلية موحدة لمؤشرات الأجهزة الطبية وطلبات الصيانة والمخزون والمخاطر وضمان الجودة.', 'Unified analytics dashboard for devices, tickets, inventory, risk, and quality assurance.')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {caller && (
              <span className="inline-flex h-10 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-bold text-[#173b50]">
                <Building2 size={15} className="text-[#149978]" aria-hidden="true" />
                <span>{text('نطاق المستشفى:', 'Hospital scope:')} {displayHospitalName(caller.hospital_name, language)}</span>
              </span>
            )}
            <button
              type="button"
              disabled={loading || !snapshot}
              onClick={handleExportSummaryCsv}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-[#149978] px-4 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Download size={15} aria-hidden="true" />
              <span>{text('تصدير الملخص CSV', 'Export summary CSV')}</span>
            </button>
          </div>
        }
      />

      <section
        aria-label={text('فلاتر التحليلات', 'Analytics filters')}
        className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-extrabold text-[#173b50]">
            <SlidersHorizontal size={15} className="text-[#149978]" aria-hidden="true" />
            <span>{text('تصفية البيانات', 'Filter data')}</span>
          </div>
          {hasActiveFilter && (
            <button
              type="button"
              onClick={() =>
                setFilters({ date_preset: 'all', date_from: '', date_to: '', department_id: '' })
              }
              className="text-xs font-bold text-[#149978] underline"
            >
              {text('إعادة تعيين الفلاتر', 'Reset filters')}
            </button>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="min-w-0 text-xs font-bold text-slate-600">
            <span className="inline-flex items-center gap-1">
              <CalendarDays size={13} aria-hidden="true" />
              {text('النطاق الزمني', 'Date range')}
            </span>
            <select
              value={filters.date_preset}
              onChange={(event) => {
                const preset = event.target.value as AnalyticsDatePreset
                setFilters((prev) => ({
                  ...prev,
                  date_preset: preset,
                  ...(preset !== 'custom' ? { date_from: '', date_to: '' } : {}),
                }))
              }}
              className={`${inputClass} mt-1`}
            >
              {datePresetOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          {filters.date_preset === 'custom' && (
            <>
              <label className="min-w-0 text-xs font-bold text-slate-600">
                {text('من تاريخ', 'From date')}
                <input
                  type="date"
                  value={filters.date_from ?? ''}
                  onChange={(event) =>
                    setFilters((prev) => ({ ...prev, date_from: event.target.value }))
                  }
                  className={`${inputClass} mt-1`}
                />
              </label>
              <label className="min-w-0 text-xs font-bold text-slate-600">
                {text('إلى تاريخ', 'To date')}
                <input
                  type="date"
                  value={filters.date_to ?? ''}
                  onChange={(event) =>
                    setFilters((prev) => ({ ...prev, date_to: event.target.value }))
                  }
                  className={`${inputClass} mt-1`}
                />
              </label>
            </>
          )}

          <label className="min-w-0 text-xs font-bold text-slate-600">
            {text('القسم الطبي', 'Department')}
            <select
              value={filters.department_id ?? ''}
              disabled={!snapshot}
              onChange={(event) =>
                setFilters((prev) => ({ ...prev, department_id: event.target.value }))
              }
              className={`${inputClass} mt-1`}
            >
              <option value="">{text('كل الأقسام', 'All departments')}</option>
              {(snapshot?.departments ?? []).map((dept) => (
                <option key={dept.id} value={dept.id}>
                  {dept.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      {loading ? (
        <div
          role="status"
          aria-live="polite"
          className="flex min-h-60 flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white text-center shadow-sm"
        >
          <span
            className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-teal-100 border-t-teal-700"
            aria-hidden="true"
          />
          <span className="text-sm font-semibold text-slate-600">{text('جارٍ تجميع مؤشرات التحليلات...', 'Aggregating analytics metrics...')}</span>
        </div>
      ) : error ? (
        <section
          role="alert"
          className="flex min-h-56 flex-col items-center justify-center rounded-2xl border border-rose-200 bg-rose-50/70 px-5 text-center"
        >
          <p className="text-sm font-semibold text-rose-800">{error}</p>
          <button
            type="button"
            onClick={retry}
            className="mt-4 inline-flex h-10 items-center gap-2 rounded-lg bg-[#149978] px-4 text-sm font-semibold text-white transition hover:bg-[#0e7560]"
          >
            <RotateCw size={16} aria-hidden="true" />
            <span>{text('إعادة المحاولة', 'Retry')}</span>
          </button>
        </section>
      ) : snapshot ? (
        <>
          <AnalyticsKpiGrid kpis={snapshot.kpis} />

          <section
            aria-label={text('الرسوم البيانية والتحليلات', 'Charts & analytics')}
            className="grid grid-cols-1 gap-4 lg:grid-cols-2"
          >
            <DonutChartCard
              title={text('توزيع الأجهزة حسب الحالة', 'Devices by status')}
              subtitle={text('الحالة التشغيلية للأجهزة النشطة ضمن نطاق المستشفى', 'Operational status of devices within hospital scope')}
              data={snapshot.devices_by_status}
              centerLabel={text('إجمالي الأجهزة', 'Total devices')}
            />

            <HorizontalBarChartCard
              title={text('توزيع الأجهزة حسب الفئة', 'Devices by category')}
              subtitle={text('عدد الأجهزة الطبية المصنفة في كل فئة', 'Medical devices count per category')}
              data={snapshot.devices_by_category}
              unitLabel={text('جهاز', 'devices')}
            />

            <HorizontalBarChartCard
              title={text('طلبات الصيانة حسب الحالة', 'Tickets by status')}
              subtitle={`${text('توزيع البلاغات', 'Ticket distribution')} (${snapshot.applied_filters.date_range_label})`}
              data={snapshot.tickets_by_status}
              unitLabel={text('بلاغ', 'tickets')}
            />

            <TrendChartCard
              title={text('اتجاه طلبات الصيانة خلال الوقت', 'Ticket trend over time')}
              subtitle={`${text('تطور البلاغات الواردة والمغلقة', 'Incoming vs closed/resolved tickets')} (${snapshot.applied_filters.date_range_label})`}
              points={snapshot.tickets_trend}
              granularity={snapshot.tickets_trend_granularity}
            />

            <DonutChartCard
              title={text('الصيانة الوقائية مقابل التصحيحية', 'Preventive vs corrective maintenance')}
              subtitle={`${text('توزيع سجلات الصيانة المنفذة', 'Completed maintenance records')} (${snapshot.applied_filters.date_range_label})`}
              data={snapshot.maintenance_by_type}
              centerLabel={text('سجل صيانة', 'Records')}
              emptyMessage={text('لا توجد سجلات صيانة مسجلة ضمن النطاق المحدد.', 'No maintenance records found in the selected range.')}
            />

            <DonutChartCard
              title={text('الأجهزة حسب مستوى المخاطر', 'Devices by risk level')}
              subtitle={text('التوزيع الحالي لمستوى الخطورة للأجهزة', 'Current risk level distribution across devices')}
              data={snapshot.devices_by_risk_level}
              centerLabel={text('جهاز', 'Devices')}
            />

            <HorizontalBarChartCard
              title={text('نتائج سجلات ضمان الجودة', 'Quality assurance check results')}
              subtitle={`${text('نتائج الفحص والمعايرة والامتثال', 'Inspection, calibration & compliance results')} (${snapshot.applied_filters.date_range_label})`}
              data={snapshot.qa_by_status}
              unitLabel={text('سجل', 'records')}
              emptyMessage={text(
                'لا توجد سجلات ضمان جودة مسجلة ضمن النطاق المحدد؛ لا تُستنتج النتائج من بيانات الأجهزة أو الصيانة.',
                'No quality-assurance records are recorded in this range. Results are not inferred from device or maintenance data.',
              )}
            />

            <PartsConsumptionCard
              items={snapshot.parts_consumption}
              emptyMessage={text(
                'لم يُسجل استخدام قطع غيار في سجلات الصيانة ضمن النطاق المحدد؛ كميات المخزون لا تعني الاستهلاك.',
                'No parts usage is recorded in maintenance records for this range. Stock on hand is not consumption.',
              )}
            />
          </section>

          <ReportsTable reports={snapshot.reports} />
        </>
      ) : null}
    </main>
  )
}
