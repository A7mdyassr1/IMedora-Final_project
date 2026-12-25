import { Search, SlidersHorizontal, X } from 'lucide-react'

import { TICKET_PRIORITIES, TICKET_STATUSES } from '../../../types/ticket.types'
import { getTicketPriorityLabel, getTicketStatusLabel } from '../data/ticketLabels'
import type { TicketListFilters } from '../data/ticketSelectors'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'

interface TicketFiltersProps {
  value: TicketListFilters
  onChange: (value: TicketListFilters) => void
  onReset: () => void
}

const selectClassName = 'h-11 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-sm text-slate-700 outline-none transition focus:border-teal-600 focus:bg-white focus:ring-2 focus:ring-teal-600/10'

export default function TicketFilters({ value, onChange, onReset }: TicketFiltersProps) {
  const { language, text } = useLanguage()
  return (
    <section aria-label={text('البحث وتصفية البلاغات', 'Search and filter tickets')} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.03] sm:p-5" dir={getLanguageDirection(language)}>
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-teal-50 text-teal-700">
            <SlidersHorizontal size={18} aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-sm font-bold text-[#173b50]">{text('البحث والتصفية', 'Search and filters')}</h2>
            <p className="text-xs text-slate-500">{text('ابحث في بيانات البلاغات المعروضة', 'Search the displayed ticket data')}</p>
          </div>
        </div>
        <button type="button" onClick={onReset} className="inline-flex shrink-0 items-center gap-1.5 text-xs font-semibold text-teal-700 transition hover:text-teal-900">
          <X size={14} aria-hidden="true" />
          {text('مسح الفلاتر', 'Clear filters')}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(16rem,2fr)_minmax(10rem,1fr)_minmax(10rem,1fr)]">
        <label className="relative block min-w-0">
          <span className="mb-1.5 block text-xs font-semibold text-slate-600">{text('البحث', 'Search')}</span>
          <Search size={18} aria-hidden="true" className={`pointer-events-none absolute ${language === 'ar' ? 'right-3' : 'left-3'} bottom-[13px] text-slate-400`} />
          <input
            type="search"
            value={value.search}
            onChange={(event) => onChange({ ...value, search: event.target.value })}
            placeholder={text('رقم البلاغ أو وصف المشكلة أو الجهاز', 'Ticket number, issue description, or device')}
            aria-label={text('البحث في البلاغات', 'Search tickets')}
            className={`h-11 w-full rounded-xl border border-slate-200 bg-slate-50 ${language === 'ar' ? 'pr-10 pl-3' : 'pl-10 pr-3'} text-sm text-slate-700 outline-none transition placeholder:text-slate-400 focus:border-teal-600 focus:bg-white focus:ring-2 focus:ring-teal-600/10`}
          />
        </label>

        <label className="block min-w-0">
          <span className="mb-1.5 block text-xs font-semibold text-slate-600">{text('الأولوية', 'Priority')}</span>
          <select
            value={value.priority}
            onChange={(event) => onChange({ ...value, priority: event.target.value as TicketListFilters['priority'] })}
            className={selectClassName}
          >
            <option value="all">{text('كل الأولويات', 'All priorities')}</option>
            {TICKET_PRIORITIES.map((priority) => <option key={priority} value={priority}>{getTicketPriorityLabel(priority, language)}</option>)}
          </select>
        </label>

        <label className="block min-w-0">
          <span className="mb-1.5 block text-xs font-semibold text-slate-600">{text('الحالة', 'Status')}</span>
          <select
            value={value.status}
            onChange={(event) => onChange({ ...value, status: event.target.value as TicketListFilters['status'] })}
            className={selectClassName}
          >
            <option value="all">{text('كل الحالات', 'All statuses')}</option>
            {TICKET_STATUSES.map((status) => <option key={status} value={status}>{getTicketStatusLabel(status, language)}</option>)}
          </select>
        </label>
      </div>
    </section>
  )
}
