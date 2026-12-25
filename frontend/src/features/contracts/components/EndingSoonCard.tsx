import { Link } from 'react-router-dom'
import { CalendarClock } from 'lucide-react'

import ReportButton from '../../../components/ui/ReportButton'
import { Notice } from '../../../components/ui/form'
import { useLoad } from '../../../hooks/useLoad'
import { useLanguage } from '../../../locales/languageStore'
import { apiErrorText } from '../../../locales/apiErrors'
import { contractService } from '../../../services/contract.service'
import { formatDay } from '../../../utils/format'
import { companyName } from '../labels'
import { DaysRemaining } from './bits'

/** Dashboard: contracts whose notice period has started. */
export default function EndingSoonCard() {
  const { language, text } = useLanguage()
  const { data, error } = useLoad('ending', () => contractService.list({ status: ['expiring_soon'], page_size: 5, sort: 'end_date', order: 'asc' }), ['contracts'])
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5" aria-labelledby="ending-soon-title">
      <div className="flex flex-wrap items-center justify-between gap-2"><h2 id="ending-soon-title" className="flex items-center gap-2 text-base font-extrabold text-[#173b50]"><CalendarClock size={20} className="text-amber-700" aria-hidden="true" />{text('عقود تنتهي قريبًا', 'Contracts ending soon')}{Boolean(data?.total) && ` (${data?.total})`}</h2>
        <span className="flex flex-wrap items-center gap-3">{Boolean(data?.total) && <ReportButton type="contracts" title={text('العقود التي تنتهي قريبًا', 'Contracts ending soon')} excel filters={{ contract_status: ['expiring_soon'] }} />}<Link to="/maintenance/contracts?status=expiring_soon" className="text-xs font-bold text-teal-800 hover:underline">{text('عرض العقود', 'View contracts')}</Link></span></div>
      {error ? <div className="mt-3"><Notice tone="error">{apiErrorText(error, language)}</Notice></div> : !data ? <div className="skeleton mt-3 h-10 rounded-lg" role="status" aria-label={text('جارٍ التحميل...', 'Loading...')} />
        : !data.total ? <p className="mt-3 text-sm text-slate-500">{text('لا توجد عقود تنتهي قريبًا.', 'No contract is ending soon.')}</p>
        : <ul className="mt-2 divide-y divide-slate-100">{data.items.map((c) => <li key={c.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 text-sm"><Link to={`/maintenance/contracts/${c.id}`} className="min-w-0 font-bold text-teal-800 hover:underline"><span dir="auto">{c.title}</span> <span className="font-normal text-slate-500">· {companyName(c.company, language)}</span></Link><span className="text-xs text-slate-600">{formatDay(c.end_date, language)} · <DaysRemaining days={c.days_remaining} /></span></li>)}</ul>}
    </section>
  )
}
