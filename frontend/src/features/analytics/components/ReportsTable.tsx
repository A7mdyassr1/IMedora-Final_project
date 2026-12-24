import { useEffect, useState } from 'react'
import { Download, Eye, FileSpreadsheet, X } from 'lucide-react'

import type { AnalyticsReportSummary } from '../../../types/analytics.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { buildCsvContent, downloadCsvFile } from '../utils/csvExport'

function formatDate(value: string, locale: string, fallback: string): string {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return fallback
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

function ReportDetailsModal({
  report,
  onClose,
  onExportCsv,
}: {
  report: AnalyticsReportSummary | null
  onClose: () => void
  onExportCsv: (report: AnalyticsReportSummary) => void
}) {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)

  useEffect(() => {
    if (!report) return
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [report, onClose])

  if (!report) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-950/45 p-0 sm:items-center sm:p-5"
      dir={getLanguageDirection(language)}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="report-details-title"
        className="max-h-[90dvh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-2xl sm:rounded-2xl sm:p-6"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
          <div>
            <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-[11px] font-bold text-[#149978]">
              {report.category}
            </span>
            <h2 id="report-details-title" className="mt-2 text-lg font-extrabold text-[#173b50]">
              {report.name}
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              {text('النطاق:', 'Range:')} {report.date_range_label} · {text('تاريخ التوليد:', 'Generated:')} {formatDate(report.generated_at, locale, text('غير محدد', 'Not set'))}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={text('إغلاق تفاصيل التقرير', 'Close report details')}
            className="grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div className="mt-4 space-y-4">
          <p className="rounded-xl bg-slate-50 p-3 text-sm leading-6 text-slate-700">
            {report.summary}
          </p>

          {report.detail_rows.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-200 p-6 text-center text-sm text-slate-500">
              {text('لا توجد بيانات تفصيلية ضمن النطاق المحدد.', 'No detailed data available for the selected range.')}
            </p>
          ) : (
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-start text-sm">
                <thead className="bg-slate-50 text-xs font-bold text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">{text('البند', 'Item')}</th>
                    <th className="px-4 py-2.5">{text('القيمة', 'Value')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {report.detail_rows.map((row) => (
                    <tr key={row.id}>
                      <td className="px-4 py-2.5 font-semibold text-slate-700">{row.header}</td>
                      <td className="px-4 py-2.5 font-bold tabular-nums text-[#173b50]">
                        {row.value}
                        {row.extra && (
                          <span className="ms-2 text-xs font-normal text-slate-500">({row.extra})</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <footer className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
          <button
            type="button"
            disabled={report.csv_rows.length === 0}
            onClick={() => onExportCsv(report)}
            className="inline-flex h-10 items-center gap-2 rounded-lg bg-[#149978] px-4 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Download size={15} aria-hidden="true" />
            <span>{text('تصدير بيانات التقرير (CSV)', 'Export report data (CSV)')}</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            className="h-10 rounded-lg border border-slate-200 px-4 text-xs font-bold text-slate-600 hover:bg-slate-50"
          >
            {text('إغلاق', 'Close')}
          </button>
        </footer>
      </section>
    </div>
  )
}

export default function ReportsTable({ reports }: { reports: AnalyticsReportSummary[] }) {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const [selectedReport, setSelectedReport] = useState<AnalyticsReportSummary | null>(null)

  function handleExportCsv(report: AnalyticsReportSummary) {
    const csv = buildCsvContent(report.csv_headers, report.csv_rows)
    downloadCsvFile(`imedora-${report.id}`, csv)
  }

  return (
    <>
      <section
        aria-label={text('التقارير التشغيلية', 'Operational reports')}
        className="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.025]"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
          <div className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-teal-50 text-[#149978]">
              <FileSpreadsheet size={18} aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-base font-extrabold text-[#173b50]">{text('التقارير التشغيلية', 'Operational reports')}</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                {text('تقارير مجمعة من بيانات المستشفى المفلترة مع إمكانية العرض التفصيلي والتصدير بصيغة CSV.', 'Aggregated reports from filtered hospital data with detailed view and CSV export.')}
              </p>
            </div>
          </div>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">
            {text(`${reports.length} تقارير`, `${reports.length} reports`)}
          </span>
        </div>

        <div className="hidden overflow-x-auto lg:block">
          <table className="w-full min-w-[920px] text-start text-sm">
            <thead className="bg-slate-50 text-[11px] font-bold text-slate-500">
              <tr>
                <th className="px-4 py-3">{text('اسم التقرير', 'Report name')}</th>
                <th className="px-4 py-3">{text('التصنيف', 'Category')}</th>
                <th className="px-4 py-3">{text('النطاق الزمني', 'Date range')}</th>
                <th className="px-4 py-3">{text('تاريخ الإنشاء', 'Generated at')}</th>
                <th className="px-4 py-3">{text('الملخص', 'Summary')}</th>
                <th className="px-4 py-3">{text('الإجراءات', 'Actions')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {reports.map((report) => (
                <tr key={report.id} className="transition-colors hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-extrabold text-[#173b50]">{report.name}</td>
                  <td className="px-4 py-3">
                    <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-bold text-slate-700">
                      {report.category}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                    {report.date_range_label}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                    {formatDate(report.generated_at, locale, text('غير محدد', 'Not set'))}
                  </td>
                  <td className="max-w-xs px-4 py-3 text-xs leading-5 text-slate-600">
                    {report.summary}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setSelectedReport(report)}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-bold text-[#173b50] hover:bg-slate-50"
                      >
                        <Eye size={13} aria-hidden="true" />
                        <span>{text('عرض التفاصيل', 'View details')}</span>
                      </button>
                      <button
                        type="button"
                        disabled={report.csv_rows.length === 0}
                        onClick={() => handleExportCsv(report)}
                        className="inline-flex h-8 items-center gap-1 rounded-lg bg-[#149978] px-2.5 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        <Download size={13} aria-hidden="true" />
                        <span>CSV</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <ul className="space-y-3 p-3 lg:hidden">
          {reports.map((report) => (
            <li key={report.id} className="rounded-xl border border-slate-200 p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <h3 className="text-sm font-extrabold text-[#173b50]">{report.name}</h3>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-bold text-slate-700">
                  {report.category}
                </span>
              </div>
              <p className="mt-2 text-xs leading-5 text-slate-600">{report.summary}</p>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-[11px] text-slate-500">
                <div>
                  <dt className="font-semibold">{text('النطاق', 'Range')}</dt>
                  <dd className="mt-0.5 text-slate-700">{report.date_range_label}</dd>
                </div>
                <div>
                  <dt className="font-semibold">{text('تاريخ الإنشاء', 'Generated at')}</dt>
                  <dd className="mt-0.5 text-slate-700">{formatDate(report.generated_at, locale, text('غير محدد', 'Not set'))}</dd>
                </div>
              </dl>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedReport(report)}
                  className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50]"
                >
                  <Eye size={14} aria-hidden="true" />
                  <span>{text('عرض التفاصيل', 'View details')}</span>
                </button>
                <button
                  type="button"
                  disabled={report.csv_rows.length === 0}
                  onClick={() => handleExportCsv(report)}
                  className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[#149978] px-3 text-xs font-bold text-white disabled:opacity-45"
                >
                  <Download size={14} aria-hidden="true" />
                  <span>{text('تصدير CSV', 'Export CSV')}</span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <ReportDetailsModal
        report={selectedReport}
        onClose={() => setSelectedReport(null)}
        onExportCsv={handleExportCsv}
      />
    </>
  )
}
