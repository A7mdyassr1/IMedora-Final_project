import LoadingState from '../../../components/ui/loading-state'
import { useMemo, useState } from 'react'
import { AlertTriangle, ClipboardList, RotateCw } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import ReportButton from '../../../components/ui/ReportButton'
import { useAuth } from '../../auth/context/AuthContext'
import { useTickets } from '../hooks/useTickets'
import TicketBoard from '../components/TicketBoard'
import TicketFilters from '../components/TicketFilters'
import TicketSummary from '../components/TicketSummary'
import type { TicketCallerContext } from '../../../types/ticket.types'
import { filterTickets, getRepresentedTicketStatuses, type TicketListFilters } from '../data/ticketSelectors'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'

const initialFilters: TicketListFilters = { search: '', priority: 'all', status: 'all' }

function TicketsPage() {
  const { user } = useAuth()
  const { language, text } = useLanguage()
  const caller = useMemo<TicketCallerContext | null>(() => user ? ({
    user_id: user.id,
    full_name: user.full_name,
    organization_id: user.organization_id,
    hospital_id: user.hospital_id,
    department_id: user.department_id,
    role: user.role,
  }) : null, [user])
  const { tickets, loading, error, retry } = useTickets(caller)
  const [filters, setFilters] = useState<TicketListFilters>(initialFilters)

  const filteredTickets = useMemo(() => filterTickets(tickets, filters, language), [filters, language, tickets])

  const representedStatuses = useMemo(
    () => getRepresentedTicketStatuses(tickets),
    [tickets],
  )

  function resetFilters() {
    setFilters({ ...initialFilters })
  }

  return (
    <main dir={getLanguageDirection(language)} className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6">
      <PageHeader
        section={text('إدارة الأجهزة والصيانة', 'Devices and maintenance')}
        current={text('البلاغات', 'Tickets')}
        title={text('إدارة البلاغات', 'Ticket management')}
        description={text('تابع بلاغات الأجهزة الطبية حسب حالتها وأولويتها من مكان واحد.', 'Track medical device tickets by status and priority in one place.')}
        actions={<ReportButton type="tickets" title={text('تقرير طلبات الصيانة', 'Maintenance requests report')} period excel filters={{ search: filters.search.trim(), priority: filters.priority === 'all' ? undefined : [filters.priority], ticket_status: filters.status === 'all' ? undefined : [filters.status] }} />}
      />

      <div className="flex items-center gap-2 self-start rounded-full border border-[#dcefe9] bg-[#eff9f5] px-3 py-1.5 text-xs font-bold text-[#0e7560]">
        <ClipboardList size={16} aria-hidden="true" />
        {text('البلاغات', 'Tickets')}
      </div>

      <TicketFilters value={filters} onChange={setFilters} onReset={resetFilters} />

      {loading && (
        <LoadingState label={text('جارٍ تحميل البلاغات...', 'Loading tickets...')} className="rounded-2xl border border-slate-200 bg-white shadow-sm shadow-slate-900/[0.03]" />
      )}

      {!loading && error && (
        <section role="alert" className="flex min-h-44 flex-col items-center justify-center rounded-2xl border border-rose-200 bg-rose-50/70 px-5 text-center">
          <AlertTriangle size={24} className="mb-2 text-rose-600" aria-hidden="true" />
          <p className="text-sm font-semibold text-rose-800">{error}</p>
          <button type="button" onClick={retry} className="mt-4 inline-flex h-10 items-center gap-2 rounded-lg bg-[#117d64] px-4 text-sm font-semibold text-white transition hover:bg-[#0e7560] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-600 focus-visible:ring-offset-2">
            <RotateCw size={16} aria-hidden="true" />
            {text('إعادة المحاولة', 'Retry')}
          </button>
        </section>
      )}

      {!loading && !error && (
        <>
          <TicketSummary tickets={filteredTickets} />

          {tickets.length === 0 ? (
            <section className="rounded-2xl border border-dashed border-slate-300 bg-white px-5 py-14 text-center" aria-live="polite">
              <span className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-2xl bg-teal-50 text-teal-700">
                <ClipboardList size={24} aria-hidden="true" />
              </span>
              <h2 className="text-base font-bold text-[#173b50]">{text('لا توجد بلاغات حتى الآن', 'No tickets yet')}</h2>
              <p className="mt-1 text-sm text-slate-500">{text('ستظهر البلاغات المتاحة لك هنا.', 'Tickets available to you will appear here.')}</p>
            </section>
          ) : (
            <>
              {filteredTickets.length === 0 && (
                <section role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                  <span>{text('لا توجد نتائج تطابق البحث أو عوامل التصفية.', 'No results match your search or filters.')}</span>
                  <button type="button" onClick={resetFilters} className="font-bold text-teal-800 underline decoration-teal-300 underline-offset-4 hover:text-teal-950">{text('مسح الفلاتر', 'Clear filters')}</button>
                </section>
              )}
              <TicketBoard tickets={filteredTickets} representedStatuses={representedStatuses} />
            </>
          )}
        </>
      )}
    </main>
  )
}

export default TicketsPage
