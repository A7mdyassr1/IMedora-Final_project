import ReportButton from '../../../components/ui/ReportButton'
import LoadingState from '../../../components/ui/loading-state'
import { Card, Notice } from '../../../components/ui/form'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import { formatDay, formatNumber } from '../../../utils/format'

/** What was done against what was agreed. All figures are calculated by the server. */
export default function PerformancePanel({ contractId }: { contractId: string }) {
  const { language, text } = useLanguage()
  const { data, error } = useLoad(contractId, () => contractService.performance(contractId), ['contracts', 'maintenance', 'tickets'])
  if (error) return <Notice tone="error">{apiErrorText(error, language)}</Notice>
  if (!data) return <LoadingState label={text('جارٍ حساب الأداء...', 'Calculating performance...')} count={2} />
  const n = (value: number | null) => value === null ? '—' : formatNumber(value, language)
  const hours = (value: number | null) => value === null ? text('غير محدد', 'Not agreed') : `${n(value)} ${text('ساعة', 'h')}`
  const tile = (label: string, value: string, lines: string[], share?: number | null) => (
    <div className="min-w-0 rounded-xl border border-slate-200 p-4">
      <h3 className="text-xs font-bold text-slate-500">{label}</h3><p className="mt-1 text-2xl font-extrabold text-[#173b50]">{value}</p>
      {share !== undefined && share !== null && <div role="img" aria-label={`${Math.round(share * 100)}%`} className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-teal-700" style={{ width: `${Math.min(100, share * 100)}%` }} /></div>}
      {lines.map((line) => <p key={line} className="mt-1 text-xs leading-5 text-slate-500">{line}</p>)}
    </div>
  )
  const time = (label: string, value: typeof data.response) => tile(label, value.average_hours === null ? '—' : hours(value.average_hours), [
    `${text('المتفق عليه', 'Agreed')}: ${hours(value.agreed_hours)}`,
    value.measured === 0 ? text('لا توجد أعطال مقاسة بعد.', 'No faults measured yet.') : value.within === null ? text(`أعطال مقاسة: ${n(value.measured)}`, `Faults measured: ${n(value.measured)}`) : text(`ضمن الاتفاق: ${n(value.within)} من ${n(value.measured)}`, `Within the agreement: ${n(value.within)} of ${n(value.measured)}`),
  ], value.within === null || !value.measured ? null : value.within / value.measured)
  return (
    <Card title={text('الأداء مقابل الاتفاق', 'Performance against the agreement')} actions={<ReportButton type="contract_performance" title={text('تقرير أداء عقد الصيانة', 'Maintenance contract performance')} filters={{ contract_id: contractId }} />}>
      <div className="grid gap-3 p-5 sm:grid-cols-2 xl:grid-cols-4">
        {tile(text('الزيارات الوقائية المنفذة', 'Preventive visits done'), n(data.preventive_visits_done), [
          data.visits_expected_to_date === null ? text('لم يُتفق على عدد زيارات.', 'No number of visits was agreed.') : text(`المتوقع حتى الآن: ${n(data.visits_expected_to_date)}`, `Expected so far: ${n(data.visits_expected_to_date)}`),
          ...(data.visits_agreed_total === null ? [] : [text(`المتفق عليه لمدة العقد: ${n(data.visits_agreed_total)}`, `Agreed for the whole contract: ${n(data.visits_agreed_total)}`)]),
        ], data.visits_agreed_total ? data.preventive_visits_done / data.visits_agreed_total : null)}
        {time(text('متوسط زمن الاستجابة', 'Average response time'), data.response)}
        {time(text('متوسط زمن الإصلاح', 'Average repair time'), data.repair)}
        {tile(text('الأعطال', 'Faults'), n(data.faults), [text(`زارتها الشركة: ${n(data.faults_visited)}`, `Visited by the company: ${n(data.faults_visited)}`), text(`إجمالي سجلات العمل: ${n(data.records_total)}`, `Work records in total: ${n(data.records_total)}`)])}
      </div>
      <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{text('الفترة', 'Period')}: {formatDay(data.period_from, language)} – {formatDay(data.period_to, language)}</p>
    </Card>
  )
}
