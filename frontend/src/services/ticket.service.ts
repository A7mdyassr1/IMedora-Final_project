import type {
  PaginatedTicketResponse, TicketAttachment, TicketDetail, TicketPersonRef, TicketService,
} from '../types/ticket.types'
import { apiBlob, apiGet, apiGetAll, apiSend, apiUpload } from './apiClient'
import { emitDomainEvent } from './domainEvents'

const path = (ticketId: string) => `/tickets/${encodeURIComponent(ticketId)}`

async function changed(request: Promise<TicketDetail>): Promise<TicketDetail> {
  const ticket = await request
  emitDomainEvent('tickets', 'notifications')
  return ticket
}

/** The backend applies the caller's scope from the access token; `caller` is only used where noted. */
export const ticketService: TicketService = {
  listTickets: (filters) => apiGet<PaginatedTicketResponse>('/tickets', { ...filters, include_deleted: filters.include_deleted || undefined }),
  getTicket: (ticketId) => apiGet<TicketDetail>(path(ticketId)),
  createTicket: (input) => changed(apiSend('POST', '/tickets', input)),
  async uploadAttachment(ticketId, file) {
    const attachment = await apiUpload<TicketAttachment>(`${path(ticketId)}/attachments`, file)
    emitDomainEvent('tickets', 'attachments')
    return attachment
  },
  getAttachmentBlob: (attachmentId) => apiBlob(`/attachments/${encodeURIComponent(attachmentId)}`),
  async listAssignableStaff(ticketId, caller) {
    // Technicians may only take a ticket themselves; the staff list is for engineers and administrators.
    if (caller.role === 'technician') return [{ id: caller.user_id, name: caller.full_name, role: caller.role }]
    const ticket = await apiGet<TicketDetail>(path(ticketId))
    const staff = await apiGetAll<{ id: string; full_name: string; role: string }>('/staff', { hospital_id: ticket.hospital_id })
    return staff.map<TicketPersonRef>((person) => ({ id: person.id, name: person.full_name, role: person.role }))
  },
  assignTicket: (ticketId, userId) => changed(apiSend('POST', `${path(ticketId)}/assignments`, { user_id: userId })),
  unassignTicket: (ticketId, userId) => changed(apiSend('DELETE', `${path(ticketId)}/assignments/${encodeURIComponent(userId)}`)),
  changeStatus: (ticketId, status) => changed(apiSend('PATCH', `${path(ticketId)}/status`, { status })),
  updatePriority: (ticketId, priority) => changed(apiSend('PATCH', path(ticketId), { priority })),
}
export type { TicketService } from '../types/ticket.types'
