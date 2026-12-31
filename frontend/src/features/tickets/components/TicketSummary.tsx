import { ClipboardList, CircleDot, UserRoundCheck, Siren } from 'lucide-react'

import type { Ticket } from '../../../types/ticket.types'
import { summarizeTickets } from '../data/ticketSelectors'
import { useLanguage } from '../../../locales/languageStore'

interface TicketSummaryProps {
  tickets: Ticket[]
}

const summaries = [
  { key: 'total', ar: 'إجمالي البلاغات', en: 'Total tickets', icon: ClipboardList, tint: 'bg-teal-50 text-teal-700' },
  { key: 'open', ar: 'البلاغات المفتوحة', en: 'Open tickets', icon: CircleDot, tint: 'bg-sky-50 text-sky-700' },
  { key: 'assigned', ar: 'البلاغات المسندة', en: 'Assigned tickets', icon: UserRoundCheck, tint: 'bg-emerald-50 text-emerald-700' },
  { key: 'critical', ar: 'أولوية حرجة', en: 'Critical priority', icon: Siren, tint: 'bg-rose-50 text-rose-700' },
] as const

export default function TicketSummary({ tickets }: TicketSummaryProps) {
  const { text } = useLanguage()
  const values = summarizeTickets(tickets)

  return (
    <section aria-label={text('ملخص البلاغات', 'Ticket summary')} className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
      {summaries.map(({ key, ar, en, icon: Icon, tint }) => (
        <article key={key} className="flex min-w-0 items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5">
          <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-xl ${tint}`}>
            <Icon size={20} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-slate-500">{text(ar, en)}</p>
            <p className="mt-1 text-2xl font-extrabold leading-none text-[#173b50]" aria-live="polite">{values[key]}</p>
          </div>
        </article>
      ))}
    </section>
  )
}
