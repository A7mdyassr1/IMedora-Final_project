import LoadingState from '../../../components/ui/loading-state'
import { useMemo, useState } from 'react'
import { BadgeCheck, CalendarClock, ClipboardCheck, FileSearch, Plus, RotateCw, Search } from 'lucide-react'
import { Link } from 'react-router-dom'

import PageHeader from '../../../components/layout/PageHeader'
import { ArchivedBadge, IncludeArchivedSwitch } from '../../../components/ui/ArchivedDevices'
import { onLiveDevices } from '../../../utils/liveDevices'
import { getQAStatusLabel, getQATypeLabel, qaTypes } from '../data/qaLabels'
import QAStatusBadge from '../components/QAStatusBadge'
import { useQAData, useQACaller } from '../hooks/useQAData'
import type { QARecordType, QAStatus } from '../../../types/qualityAssurance.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { displayDeviceName } from '../../../locales/displayLabels'

const PAGE_SIZE = 10

function formatDate(value: string | null | undefined, locale: string): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(new Date(value))
}

function SummaryCard({ label, count, icon: Icon, tone }: { label: string; count: number | string; icon: typeof ClipboardCheck; tone: string }) {
  return <article className="flex min-w-0 items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]">
    <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${tone}`}><Icon size={18} aria-hidden="true" /></span>
    <div className="min-w-0"><p className="text-xs font-semibold text-slate-500">{label}</p><p className="mt-1 text-2xl font-extrabold tabular-nums text-[#173b50]">{count}</p></div>
  </article>
}

export default function QualityAssurancePage() {
  const { language, text } = useLanguage()
  const locale = getLanguageLocale(language)
  const { canRead, canWrite } = useQACaller()
  const { records: allRecords, due, loading, error, retry } = useQAData()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState<QAStatus | ''>('')
  const [recordType, setRecordType] = useState<QARecordType | ''>('')
  const [page, setPage] = useState(1)
  const [includeArchived, setIncludeArchived] = useState(false)
  // The cards count the records of the list below, so the two always agree.
  const records = useMemo(() => includeArchived ? allRecords : onLiveDevices(allRecords), [allRecords, includeArchived])
  const withStatus = (value: QAStatus) => records.filter((record) => record.status === value).length
  const inputClass = 'h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100'
  const filteredRecords = useMemo(() => {
    const term = query.trim().toLocaleLowerCase()
    return records.filter((record) => (!status || record.status === status) && (!recordType || record.record_type === recordType) &&
      (!term || `${record.id} ${record.device.name} ${displayDeviceName(record.device.name, language)} ${record.device.device_code} ${record.findings ?? ''}`.toLocaleLowerCase().includes(term)))
  }, [language, records, query, status, recordType])
  const pageCount = Math.max(1, Math.ceil(filteredRecords.length / PAGE_SIZE))
  const pageRecords = filteredRecords.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
  const dir = getLanguageDirection(language)

  if (!canRead) return <main dir={dir} className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">{text('لا تملك صلاحية الاطلاع على سجلات ضمان الجودة.', 'You do not have permission to view quality assurance records.')}</main>

  return <main dir={dir} className="mx-auto min-h-full w-full max-w-[1600px] space-y-6 pb-10 text-slate-800">
    <PageHeader
      section={text('الجودة والمتابعة', 'Quality & compliance')}
      current={text('ضمان الجودة', 'Quality assurance')}
      title={text('ضمان الجودة', 'Quality assurance')}
      description={text('تابع نتائج الفحوصات والمعايرة والامتثال للأجهزة الطبية.', 'Track inspection, calibration, and compliance results for medical devices.')}
      actions={canWrite ? <Link to="/quality-assurance/records/new" className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white transition hover:bg-[#0e7560]"><Plus size={18} aria-hidden="true" />{text('تسجيل فحص جديد', 'Record new check')}</Link> : undefined}
    />

    <IncludeArchivedSwitch checked={includeArchived} onChange={(checked) => { setIncludeArchived(checked); setPage(1) }} />

    <section aria-label={text('ملخص سجلات ضمان الجودة', 'Quality assurance summary')} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <SummaryCard label={text('إجمالي السجلات', 'Total records')} count={loading ? '—' : records.length} icon={ClipboardCheck} tone="bg-sky-50 text-sky-700" />
      <SummaryCard label={text('قيد الانتظار', 'Pending')} count={loading ? '—' : withStatus('pending')} icon={CalendarClock} tone="bg-amber-50 text-amber-800" />
      <SummaryCard label={text('نتيجة ناجحة', 'Passed')} count={loading ? '—' : withStatus('pass')} icon={BadgeCheck} tone="bg-emerald-50 text-emerald-700" />
      <SummaryCard label={text('نتيجة غير ناجحة', 'Failed')} count={loading ? '—' : withStatus('fail')} icon={FileSearch} tone="bg-rose-50 text-rose-700" />
    </section>

    {due.length > 0 && <section className="overflow-hidden rounded-2xl border border-amber-200 bg-white shadow-sm" aria-labelledby="qa-due-heading">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-100 bg-amber-50/70 px-4 py-4 sm:px-5"><div><h2 id="qa-due-heading" className="font-extrabold text-[#173b50]">{text('فحوصات موعدها مستحق', 'Due QA checks')}</h2><p className="mt-1 text-xs text-slate-600">{text('تعرض أحدث نتيجة لكل جهاز ونوع فحص، وفق مواعيد المتابعة المسجلة.', 'Shows the latest result per device and check type according to scheduled follow-up dates.')}</p></div><span className="rounded-full bg-white px-3 py-1 text-xs font-bold text-amber-900">{due.length}</span></div>
      <ul className="grid gap-3 p-3 sm:grid-cols-2 xl:grid-cols-3">{due.map((item) => <li key={item.id} className="flex min-w-0 items-center justify-between gap-3 rounded-xl border border-slate-200 p-3"><div className="min-w-0"><p className="truncate text-sm font-bold text-slate-800">{displayDeviceName(item.device.name, language)}</p><p className="mt-1 text-xs text-slate-500">{getQATypeLabel(item.record_type, language)} · {formatDate(item.next_due_date, locale)}</p><p className={`mt-1 text-xs font-bold ${item.due_status === 'overdue' ? 'text-rose-700' : 'text-amber-800'}`}>{item.due_status === 'overdue' ? text('متأخر', 'Overdue') : text('موعده قريب', 'Due soon')}</p></div><Link to={`/quality-assurance/records/${encodeURIComponent(item.id)}`} className="shrink-0 text-xs font-bold text-teal-800 underline">{text('عرض', 'View')}</Link></li>)}</ul>
    </section>}

    <section className="min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.025]" aria-labelledby="qa-records-heading">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5"><div><h2 id="qa-records-heading" className="font-extrabold text-[#173b50]">{text('سجلات ضمان الجودة', 'Quality assurance records')}</h2><p className="mt-1 text-xs text-slate-500">{text('سجلات الفحص والمعايرة والامتثال المحفوظة ضمن نطاق صلاحيتك.', 'Inspection, calibration, and compliance records within your authorized scope.')}</p></div><span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">{loading ? '—' : text(`${filteredRecords.length} سجل`, `${filteredRecords.length} record(s)`)}</span></div>
      <div className="grid min-w-0 gap-3 border-b border-slate-100 p-3 sm:grid-cols-[minmax(220px,1fr)_minmax(150px,210px)_minmax(150px,210px)_auto] sm:items-end sm:p-4">
        <label className="min-w-0 text-xs font-semibold text-slate-600">{text('البحث في السجلات', 'Search records')}<span className="relative mt-1 block"><Search size={16} aria-hidden="true" className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-slate-400" /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1) }} placeholder={text('اسم الجهاز أو رمزه أو رقم السجل', 'Device name, code, or record ID')} className={`${inputClass} ps-9`} /></span></label>
        <label className="min-w-0 text-xs font-semibold text-slate-600">{text('النتيجة', 'Result')}<select value={status} onChange={(event) => { setStatus(event.target.value as QAStatus | ''); setPage(1) }} className={`${inputClass} mt-1`}><option value="">{text('كل النتائج', 'All results')}</option>{(['pending', 'pass', 'fail'] as QAStatus[]).map((value) => <option key={value} value={value}>{getQAStatusLabel(value, language)}</option>)}</select></label>
        <label className="min-w-0 text-xs font-semibold text-slate-600">{text('نوع السجل', 'Record type')}<select value={recordType} onChange={(event) => { setRecordType(event.target.value as QARecordType | ''); setPage(1) }} className={`${inputClass} mt-1`}><option value="">{text('كل الأنواع', 'All types')}</option>{qaTypes.map((value) => <option key={value} value={value}>{getQATypeLabel(value, language)}</option>)}</select></label>
        {(query || status || recordType) && <button type="button" onClick={() => { setQuery(''); setStatus(''); setRecordType(''); setPage(1) }} className="h-10 whitespace-nowrap rounded-lg border border-slate-200 px-3 text-xs font-bold text-slate-600 transition hover:bg-slate-50">{text('مسح الفلاتر', 'Clear filters')}</button>}
      </div>
      {loading ? <LoadingState label={text('جارٍ تحميل سجلات ضمان الجودة...', 'Loading quality assurance records...')} />
        : error ? <div role="alert" className="flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-rose-800"><span>{error}</span><button type="button" onClick={retry} className="inline-flex items-center gap-1 font-bold underline"><RotateCw size={14} />{text('إعادة المحاولة', 'Retry')}</button></div>
          : filteredRecords.length === 0 ? <div className="px-5 py-12 text-center"><FileSearch size={24} className="mx-auto mb-2 text-slate-400" aria-hidden="true" /><p className="text-sm font-bold text-slate-700">{records.length ? text('لا توجد سجلات تطابق البحث أو الفلاتر.', 'No records match your search or filters.') : text('لا توجد سجلات ضمان جودة محفوظة حتى الآن.', 'No quality assurance records saved yet.')}</p>{records.length === 0 && canWrite && <Link to="/quality-assurance/records/new" className="mt-4 inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-bold text-white"><Plus size={16} />{text('تسجيل فحص جديد', 'Record new check')}</Link>}</div>
            : <>
              <div className="hidden overflow-x-auto xl:block"><table className="w-full min-w-[900px] table-fixed text-start text-sm"><thead className="bg-slate-50 text-xs font-bold text-slate-500"><tr><th className="w-[13%] px-4 py-3">{text('رقم السجل', 'Record ID')}</th><th className="w-[23%] px-4 py-3">{text('الجهاز', 'Device')}</th><th className="w-[12%] px-4 py-3">{text('النوع', 'Type')}</th><th className="w-[13%] px-4 py-3">{text('النتيجة', 'Result')}</th><th className="w-[15%] px-4 py-3">{text('تاريخ الفحص', 'Check date')}</th><th className="w-[13%] px-4 py-3">{text('موعد المتابعة', 'Next due')}</th><th className="px-4 py-3">{text('الإجراء', 'Action')}</th></tr></thead><tbody className="divide-y divide-slate-100">{pageRecords.map((record) => {
                const devName = displayDeviceName(record.device.name, language)
                return <tr key={record.id} className="transition-colors hover:bg-slate-50/70"><td dir="ltr" title={record.id} className="px-4 py-3 text-start font-mono text-xs text-slate-500">{record.id.slice(0, 8).toUpperCase()}</td><td className="px-4 py-3"><p className="truncate font-bold text-slate-800" title={devName}>{devName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[11px] text-slate-400">{record.device.device_code}</p>{record.device.is_archived && <ArchivedBadge />}</td><td className="px-4 py-3 text-xs text-slate-600">{getQATypeLabel(record.record_type, language)}</td><td className="px-4 py-3"><QAStatusBadge status={record.status} /></td><td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">{formatDate(record.performed_at, locale)}</td><td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">{formatDate(record.next_due_date, locale)}</td><td className="px-4 py-3"><Link to={`/quality-assurance/records/${encodeURIComponent(record.id)}`} className="inline-flex min-h-8 items-center justify-center whitespace-nowrap rounded-md border border-slate-200 px-2.5 text-xs font-bold text-[#173b50] hover:bg-slate-50">{text('عرض التفاصيل', 'View details')}</Link></td></tr>
              })}</tbody></table></div>
              <ul className="space-y-3 p-3 xl:hidden">{pageRecords.map((record) => {
                const devName = displayDeviceName(record.device.name, language)
                return <li key={record.id} className="rounded-xl border border-slate-200 p-4"><div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><p dir="ltr" title={record.id} className="text-start font-mono text-[11px] text-slate-400">{record.id.slice(0, 8).toUpperCase()}</p><p className="mt-1 break-words text-sm font-bold text-slate-800">{devName}</p><p dir="ltr" className="mt-0.5 text-start font-mono text-[11px] text-slate-500">{record.device.device_code}</p>{record.device.is_archived && <ArchivedBadge />}</div><QAStatusBadge status={record.status} /></div><dl className="mt-3 grid grid-cols-2 gap-3 text-xs"><div><dt className="text-slate-400">{text('نوع السجل', 'Record type')}</dt><dd className="mt-1 text-slate-700">{getQATypeLabel(record.record_type, language)}</dd></div><div><dt className="text-slate-400">{text('تاريخ الفحص', 'Check date')}</dt><dd className="mt-1 text-slate-700">{formatDate(record.performed_at, locale)}</dd></div><div><dt className="text-slate-400">{text('موعد المتابعة', 'Next due')}</dt><dd className="mt-1 text-slate-700">{formatDate(record.next_due_date, locale)}</dd></div></dl><Link to={`/quality-assurance/records/${encodeURIComponent(record.id)}`} className="mt-3 inline-flex min-h-9 w-full items-center justify-center rounded-lg border border-slate-200 px-3 text-xs font-bold text-[#173b50]">{text('عرض التفاصيل', 'View details')}</Link></li>
              })}</ul>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-xs text-slate-500"><span>{text(`الصفحة ${page} من ${pageCount}`, `Page ${page} of ${pageCount}`)}</span><div className="flex gap-2"><button type="button" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-70">{text('السابق', 'Previous')}</button><button type="button" disabled={page >= pageCount} onClick={() => setPage((value) => Math.min(pageCount, value + 1))} className="h-9 rounded-lg border border-slate-200 px-3 font-bold text-slate-700 disabled:opacity-70">{text('التالي', 'Next')}</button></div></div>
            </>}
    </section>
  </main>
}
