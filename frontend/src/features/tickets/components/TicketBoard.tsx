import { CalendarDays, UserRound, UserRoundCheck, Wrench } from 'lucide-react'
import { Link } from 'react-router-dom'

import { TICKET_STATUSES, type Ticket, type TicketPriority, type TicketStatus } from '../../../types/ticket.types'
import { getTicketPriorityLabel, getTicketStatusLabel } from '../data/ticketLabels'
import { getTicketDisplayDescription } from '../data/ticketSelectors'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection, getLanguageLocale } from '../../../locales/direction.utils'
import { displayDemoPersonName, displayDepartmentName, displayDeviceName } from '../../../locales/displayLabels'

interface TicketBoardProps {
  tickets: Ticket[]
  representedStatuses: TicketStatus[]
}

const statusColumnStyles: Record<TicketStatus, string> = {
  open: 'border-blue-200 bg-blue-50',
  assigned: 'border-green-200 bg-green-50',
  in_progress: 'border-purple-200 bg-purple-50',
  waiting_for_parts: 'border-orange-200 bg-orange-50',
  resolved: 'border-teal-200 bg-teal-50',
  closed: 'border-slate-200 bg-slate-50',
  cancelled: 'border-red-200 bg-red-50',
}

const statusCardStyles: Record<TicketStatus, string> = {
  open: 'bg-blue-50',
  assigned: 'bg-green-50',
  in_progress: 'bg-purple-50',
  waiting_for_parts: 'bg-orange-50',
  resolved: 'bg-teal-50',
  closed: 'bg-slate-50',
  cancelled: 'bg-red-50',
}

const statusAccentStyles: Record<TicketStatus, string> = {
  open: 'border-s-blue-600',
  assigned: 'border-s-green-600',
  in_progress: 'border-s-purple-600',
  waiting_for_parts: 'border-s-orange-600',
  resolved: 'border-s-teal-600',
  closed: 'border-s-slate-500',
  cancelled: 'border-s-red-600',
}

const statusDotStyles: Record<TicketStatus, string> = {
  open: 'bg-blue-600',
  assigned: 'bg-green-600',
  in_progress: 'bg-purple-600',
  waiting_for_parts: 'bg-orange-600',
  resolved: 'bg-teal-600',
  closed: 'bg-slate-500',
  cancelled: 'bg-red-600',
}

const statusBadgeStyles: Record<TicketStatus, string> = {
  open: 'bg-blue-100 text-blue-900',
  assigned: 'bg-green-100 text-green-900',
  in_progress: 'bg-purple-100 text-purple-900',
  waiting_for_parts: 'bg-orange-100 text-orange-900',
  resolved: 'bg-teal-100 text-teal-900',
  closed: 'bg-slate-100 text-slate-800',
  cancelled: 'bg-red-100 text-red-900',
}

const priorityStyles: Record<TicketPriority, string> = {
  low: 'bg-[#dcecff] text-[#285e91] ring-1 ring-inset ring-[#c7def5]',
  medium: 'bg-[#EDE7F8] text-[#5a4683] ring-1 ring-inset ring-[#dcd0ef]',
  high: 'bg-[#FFE9CC] text-[#934b0b] ring-1 ring-inset ring-[#f5d1a6]',
  critical: 'bg-[#FDE8E8] text-[#a13f45] ring-1 ring-inset ring-[#f3caca]',
}

function formatDate(value: string, locale: string): string | null {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return null
  return new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric' }).format(date)
}

function assigneeLabel(ticket: Ticket, text: (ar: string, en: string) => string): string {
  if (ticket.assignees.every((assignee) => assignee.role === 'technician')) return text('الفني المسند إليه', 'Assigned technician')
  if (ticket.assignees.every((assignee) => assignee.role === 'biomedical_engineer')) return text('المهندس المسند إليه', 'Assigned engineer')
  return text('المكلّف بالبلاغ', 'Ticket assignee')
}

function TicketCard({ ticket }: { ticket: Ticket }) {
  const { language, text } = useLanguage()
  const description = getTicketDisplayDescription(ticket, language)
  const createdDate = formatDate(ticket.created_at, getLanguageLocale(language))
  const assigneeNames = ticket.assignees
    .map((assignee) => displayDemoPersonName(assignee.name, language))
    .filter(Boolean)

  return (
    <Link
      to={`/tickets/${encodeURIComponent(ticket.id)}`}
      aria-label={`${ticket.number}: ${description}`}
      className={`block overflow-hidden rounded-2xl border border-s-[5px] border-[#cbd9df] p-4 shadow-[0_4px_14px_rgba(23,59,80,0.11)] transition-shadow hover:shadow-[0_7px_18px_rgba(23,59,80,0.16)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-700 focus-visible:ring-offset-2 sm:p-5 ${statusAccentStyles[ticket.status]} ${statusCardStyles[ticket.status]}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <span className="rounded-lg border border-white/80 bg-white/80 px-2.5 py-1.5 text-xs font-extrabold tracking-wide text-[#173b50] shadow-sm" dir="ltr">
            {ticket.number}
          </span>
        </div>
        <span className={`shrink-0 rounded-full px-3 py-1.5 text-[11px] font-extrabold ${priorityStyles[ticket.priority]}`}>
          {getTicketPriorityLabel(ticket.priority, language)}
        </span>
      </div>

      <div className="mt-3.5">
        <h3 className="line-clamp-3 text-lg font-extrabold leading-7 text-[#173b50] sm:text-xl">
          {description}
        </h3>
      </div>

      <div className="mt-3.5 rounded-xl border border-white/90 bg-white/75 px-3.5 py-3 shadow-sm shadow-slate-900/[0.035]">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[#e2f2ec] text-[#0e7560]">
            <Wrench size={16} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <span className="min-w-0 flex-1 text-sm font-extrabold leading-6 text-[#173b50]">{displayDeviceName(ticket.device.name, language)}</span>
              <span className="shrink-0 rounded-full bg-[#edf1f3] px-2.5 py-1 text-[10px] font-bold text-slate-700" dir="ltr">
                {ticket.device.device_code}
              </span>
            </div>
            {ticket.device.department_name.trim() && (
              <p className="mt-1 text-[11px] text-slate-600">
                <span className="font-bold text-slate-500">{text('القسم', 'Department')}</span>
                <span className="mx-1.5 text-slate-400" aria-hidden="true">·</span>
                {displayDepartmentName(ticket.device.department_name, language)}
              </p>
            )}
          </div>
        </div>
      </div>

      <footer className="mt-3.5 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
        <div className={`grid min-w-0 flex-1 gap-x-4 gap-y-2 ${assigneeNames.length > 0 ? 'grid-cols-2' : 'grid-cols-1'}`}>
          {ticket.reported_by.name.trim() && (
            <div className="min-w-0">
              <p className="flex items-center gap-1 text-[10px] font-bold text-slate-500">
                <UserRound size={12} aria-hidden="true" />{text('مقدّم البلاغ', 'Reported by')}
              </p>
              <p className="mt-0.5 truncate text-xs font-semibold text-slate-800">{displayDemoPersonName(ticket.reported_by.name, language)}</p>
            </div>
          )}
          {assigneeNames.length > 0 && (
            <div className="min-w-0">
              <p className="flex items-center gap-1 text-[10px] font-bold text-slate-500">
              <UserRoundCheck size={12} aria-hidden="true" />{assigneeLabel(ticket, text)}
              </p>
              <p className="mt-0.5 truncate text-xs font-semibold text-slate-800">{assigneeNames.join(language === 'ar' ? '، ' : ', ')}</p>
            </div>
          )}
        </div>

        {createdDate && (
          <p className="flex shrink-0 items-center gap-1.5 text-[10px] text-slate-600">
            <CalendarDays size={13} className="text-slate-500" aria-hidden="true" />
            <span className="font-semibold">{text('تاريخ البلاغ', 'Created')}</span>
            <time className="font-bold text-slate-700" dateTime={ticket.created_at}>{createdDate}</time>
          </p>
        )}
      </footer>
    </Link>
  )
}

export default function TicketBoard({ tickets, representedStatuses }: TicketBoardProps) {
  const { language, text } = useLanguage()
  const orderedStatuses = TICKET_STATUSES.filter((status) => representedStatuses.includes(status))

  if (orderedStatuses.length === 0) return null

  return (
    <section dir={getLanguageDirection(language)} aria-label={text('لوحة البلاغات حسب الحالة', 'Tickets grouped by status')} className="grid min-w-0 grid-cols-1 items-start gap-3.5 lg:grid-cols-2 lg:gap-4">
      {orderedStatuses.map((status) => {
        const statusTickets = tickets.filter((ticket) => ticket.status === status)
        return (
          <section key={status} aria-labelledby={`ticket-column-${status}`} className={`min-w-0 rounded-2xl border p-3 sm:p-3.5 ${statusColumnStyles[status]}`}>
            <header className="mb-3 flex items-center justify-between gap-3 px-1 py-1">
              <div className="flex min-w-0 items-center gap-2.5">
                <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${statusDotStyles[status]}`} aria-hidden="true" />
                <h2 id={`ticket-column-${status}`} className={`rounded-full px-3 py-1.5 text-xs font-extrabold ${statusBadgeStyles[status]}`}>
              {getTicketStatusLabel(status, language)}
                </h2>
              </div>
              <span className="grid h-7 min-w-7 place-items-center rounded-full bg-white px-2 text-xs font-extrabold text-[#173b50] shadow-sm" aria-label={`${text('عدد البلاغات', 'Ticket count')}: ${statusTickets.length}`}>
                {statusTickets.length}
              </span>
            </header>

            {statusTickets.length ? (
              <div className="space-y-3">
                {statusTickets.map((ticket) => <TicketCard key={ticket.id} ticket={ticket} />)}
              </div>
            ) : (
              <div className="rounded-xl bg-white/70 px-4 py-4 text-center text-xs text-slate-600">
                {text('لا توجد بلاغات في هذه الحالة', 'No tickets in this status')}
              </div>
            )}
          </section>
        )
      })}
    </section>
  )
}
