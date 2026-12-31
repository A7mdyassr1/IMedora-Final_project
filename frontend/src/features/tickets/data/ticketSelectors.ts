import { TICKET_STATUSES, type Ticket, type TicketPriority, type TicketStatus } from '../../../types/ticket.types'
import { type Language } from '../../../locales/translations'
import { displayDemoTicketText, displayDeviceName } from '../../../locales/displayLabels'

export function getTicketDisplayDescription(ticket: Ticket, language: Language = 'ar'): string {
  return displayDemoTicketText(ticket.description, language)
}

export interface TicketListFilters {
  search: string
  priority: TicketPriority | 'all'
  status: TicketStatus | 'all'
}

export function filterTickets(
  tickets: Ticket[],
  filters: TicketListFilters,
  language: Language = 'ar',
): Ticket[] {
  const query = filters.search.trim().toLocaleLowerCase(language === 'en' ? 'en' : 'ar')
  return tickets.filter((ticket) => {
    if (filters.status !== 'all' && ticket.status !== filters.status) return false
    if (filters.priority !== 'all' && ticket.priority !== filters.priority) return false
    if (query) {
      const searchable = [
        ticket.number,
        getTicketDisplayDescription(ticket, language),
        ticket.device.name,
        displayDeviceName(ticket.device.name, language),
        ticket.device.device_code,
      ]
        .join(' ')
        .toLocaleLowerCase(language === 'en' ? 'en' : 'ar')
      if (!searchable.includes(query)) return false
    }
    return true
  })
}

export function getRepresentedTicketStatuses(tickets: Ticket[]): TicketStatus[] {
  return TICKET_STATUSES.filter((status) => tickets.some((ticket) => ticket.status === status))
}

export function summarizeTickets(tickets: Ticket[]) {
  return {
    total: tickets.length,
    open: tickets.filter((ticket) => ticket.status === 'open').length,
    assigned: tickets.filter((ticket) => ticket.status === 'assigned').length,
    critical: tickets.filter((ticket) => ticket.priority === 'critical').length,
  }
}
