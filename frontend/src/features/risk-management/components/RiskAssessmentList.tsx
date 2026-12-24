import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight, FileSearch } from 'lucide-react'
import type { RiskAssessment } from '../../../types/risk.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageLocale } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayDeviceName } from '../../../locales/displayLabels'
import RiskLevelBadge from './RiskLevelBadge'

function formatDate(value: string, locale: string) {
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function shortId(value: string) {
  return value.slice(0, 8).toUpperCase()
}

export default function RiskAssessmentList({ items, loading, emptyMessage }: {
  items: RiskAssessment[]
  loading: boolean
  emptyMessage?: string
}) {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const resolvedEmpty = emptyMessage ?? text('لا توجد تقييمات مخاطر مسجلة حتى الآن.', 'No risk assessments recorded yet.')
  const ChevronIcon = language === 'ar' ? ChevronLeft : ChevronRight

  if (loading) return <div role="status" className="flex min-h-36 items-center justify-center text-sm font-semibold text-slate-500">{text('جارٍ تحميل سجلات التقييم...', 'Loading assessment records...')}</div>

  return <>
    <div data-risk-assessment-table className="hidden min-w-0 overflow-x-auto xl:block">
      <table className="w-full min-w-[900px] table-fixed border-separate border-spacing-0 text-start">
        <thead><tr className="bg-slate-50/70 text-[11px] text-slate-500">
          <th scope="col" className="w-[105px] rounded-s-lg border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('رقم التقييم', 'Assessment ID')}</th>
          <th scope="col" className="w-[160px] border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('الجهاز', 'Device')}</th>
          <th scope="col" className="border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('الخطر / الملاحظات', 'Risk / Notes')}</th>
          <th scope="col" className="w-[110px] border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('مستوى الخطورة', 'Risk level')}</th>
          <th scope="col" className="w-[145px] border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('تاريخ التقييم', 'Assessed at')}</th>
          <th scope="col" className="w-[130px] border-b border-slate-100 px-2.5 py-2.5 font-semibold">{text('القائم بالتقييم', 'Assessed by')}</th>
          <th scope="col" className="w-[95px] rounded-e-lg border-b border-slate-100 px-2.5 py-2.5 text-center font-semibold">{text('الإجراءات', 'Actions')}</th>
        </tr></thead>
        <tbody>{items.length ? items.map((item) => {
          const deviceName = displayDeviceName(item.device.name, language)
          const assessorName = displayDemoPersonName(item.assessed_by.name, language)
          const noteText = item.notes || text('لا توجد ملاحظات', 'No notes')
          return <tr key={item.id} className="text-xs transition hover:bg-slate-50/70">
            <td className="border-b border-slate-100 px-3 py-3"><span dir="ltr" title={item.id} className="font-mono text-[11px] text-slate-500">{shortId(item.id)}</span></td>
            <td className="max-w-[190px] border-b border-slate-100 px-3 py-3"><p className="truncate font-bold text-slate-800" title={deviceName}>{deviceName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[10px] text-slate-400">{item.device.device_code}</p></td>
            <td className="max-w-[220px] border-b border-slate-100 px-3 py-3"><p className="truncate text-slate-700" title={noteText}>{noteText}</p></td>
            <td className="border-b border-slate-100 px-3 py-3"><RiskLevelBadge level={item.risk_level} /></td>
            <td className="whitespace-nowrap border-b border-slate-100 px-3 py-3 text-slate-600">{formatDate(item.assessed_at, locale)}</td>
            <td className="max-w-[140px] truncate border-b border-slate-100 px-3 py-3 text-slate-600" title={assessorName}>{assessorName}</td>
            <td className="border-b border-slate-100 px-3 py-3 text-center"><Link aria-label={text(`عرض التقييم ${shortId(item.id)}`, `View assessment ${shortId(item.id)}`)} to={`/risk-management/assessments/${encodeURIComponent(item.id)}`} className="inline-flex min-h-8 items-center gap-1 rounded-md border border-slate-200 px-2.5 font-bold text-teal-800 transition hover:border-teal-200 hover:bg-teal-50">{text('عرض', 'View')} <ChevronIcon size={14} aria-hidden="true" /></Link></td>
          </tr>
        }) : <tr><td colSpan={7} className="border-b border-slate-100 px-3 py-8"><div className="text-center"><FileSearch size={22} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm text-slate-500">{resolvedEmpty}</p></div></td></tr>}</tbody>
      </table>
    </div>
    <ul data-risk-assessment-cards className="space-y-2.5 xl:hidden">{items.length ? items.map((item) => {
      const deviceName = displayDeviceName(item.device.name, language)
      const assessorName = displayDemoPersonName(item.assessed_by.name, language)
      return <li key={item.id} className="rounded-lg border border-slate-100 p-3.5">
        <div className="flex flex-wrap items-start justify-between gap-2"><div className="min-w-0"><p dir="ltr" title={item.id} className="text-start font-mono text-[10px] text-slate-400">{shortId(item.id)}</p><p className="mt-1 break-words text-sm font-bold text-slate-800">{deviceName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[10px] text-slate-500">{item.device.device_code}</p></div><RiskLevelBadge level={item.risk_level} /></div>
        <p className="mt-2 line-clamp-2 text-xs leading-5 text-slate-600">{item.notes || text('لا توجد ملاحظات مسجلة.', 'No notes recorded.')}</p>
        <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-[11px]"><div><dt className="text-slate-400">{text('تاريخ التقييم', 'Assessed at')}</dt><dd className="mt-0.5 text-slate-700">{formatDate(item.assessed_at, locale)}</dd></div><div><dt className="text-slate-400">{text('القائم بالتقييم', 'Assessed by')}</dt><dd className="mt-0.5 break-words text-slate-700">{assessorName}</dd></div></dl>
        <Link to={`/risk-management/assessments/${encodeURIComponent(item.id)}`} className="mt-3 inline-flex min-h-9 w-full items-center justify-center gap-1 rounded-lg border border-slate-200 text-xs font-bold text-[#173b50]">{text('عرض التقييم', 'View assessment')} <ChevronIcon size={15} aria-hidden="true" /></Link>
      </li>
    }) : <li className="rounded-lg border border-dashed border-slate-200 px-4 py-8 text-center"><FileSearch size={22} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm text-slate-500">{resolvedEmpty}</p></li>}</ul>
  </>
}
