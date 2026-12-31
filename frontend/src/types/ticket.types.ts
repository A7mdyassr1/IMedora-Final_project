import type { UserRole } from './auth.types'

export const TICKET_STATUSES = [
  'open',
  'assigned',
  'in_progress',
  'waiting_for_parts',
  'resolved',
  'closed',
  'cancelled',
] as const

export type TicketStatus = (typeof TICKET_STATUSES)[number]

export const TICKET_PRIORITIES = ['low', 'medium', 'high', 'critical'] as const

export type TicketPriority = (typeof TICKET_PRIORITIES)[number]

export const TICKET_CATEGORIES = [
  'Device not working',
  'Abnormal reading',
  'Physical damage',
  'Alarm/problem',
  'Power issue',
  'Other',
] as const

export type TicketCategory = (typeof TICKET_CATEGORIES)[number]

export type TicketTimelineKind =
  | 'created'
  | 'assigned'
  | 'unassigned'
  | 'work_performed'
  | 'status_changed'
  | 'priority_changed'
  | 'deleted'

export type TicketSortField = 'created_at' | 'updated_at' | 'priority' | 'status'
export type TicketSortOrder = 'asc' | 'desc'

/** Backend PersonRef. Department users may receive a null id and role label for staff. */
export interface TicketPersonRef {
  id: string | null
  name: string
  role: string
}

export interface TicketDevice {
  id: string
  device_code: string
  name: string
  department_id: string
  department_name: string
}

/** Currently active assignment as returned on a ticket response. */
export interface TicketAssignment extends TicketPersonRef {
  assigned_at: string
}

export interface TicketTimelineItem {
  at: string
  kind: TicketTimelineKind
  status: TicketStatus
  message: string
  actor: string | null
}

export interface TicketAttachment {
  id: string
  file_name: string | null
  mime_type: string | null
  file_size_bytes: number | null
  /** API download path, never a storage location. */
  file_url: string
  uploaded_by: TicketPersonRef
  created_at: string
}

/** List response shape. `number` is computed by the backend from `id`. */
export interface Ticket {
  id: string
  number: string
  status: TicketStatus
  priority: TicketPriority
  category: TicketCategory
  description: string
  device: TicketDevice
  hospital_id: string
  reported_by: TicketPersonRef
  assignees: TicketAssignment[]
  is_deleted: boolean
  created_at: string
  updated_at: string
  resolved_at: string | null
}

/** GET /tickets/{id} and POST /tickets return this detail shape. */
export interface TicketDetail extends Ticket {
  timeline: TicketTimelineItem[]
  attachments: TicketAttachment[]
}

/** POST /tickets. Reporter, hospital, organization and initial status are server-derived. */
export interface TicketCreate {
  device_id: string
  category: TicketCategory
  description: string
  priority?: TicketPriority | null
}

/** PATCH /tickets/{id}; priority is the only editable ticket field. */
export interface TicketUpdate {
  priority: TicketPriority
}

/** PATCH /tickets/{id}/status; open and assigned remain assignment-driven. */
export interface TicketStatusUpdate {
  status: TicketStatus
}

/** GET /tickets filters and pagination/sort parameters. */
export interface TicketFilters {
  status?: TicketStatus[]
  priority?: TicketPriority[]
  hospital_id?: string
  department_id?: string
  device_id?: string
  reported_by?: string
  assigned_to?: 'me' | string
  created_from?: string
  created_to?: string
  q?: string
  include_deleted?: boolean
  sort?: TicketSortField
  order?: TicketSortOrder
  page?: number
  page_size?: number
}

export interface PaginatedTicketResponse {
  items: Ticket[]
  total: number
  page: number
  page_size: number
}

/** The signed-in user, for showing or hiding actions. The backend takes identity and scope from the token. */
export interface TicketCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  department_id: string | null
  role: UserRole
}

/** Public ticket service boundary. Assignment authorization and assignment-derived status changes are enforced by the adapter. */
export interface TicketService {
  listTickets(filters: TicketFilters, caller: TicketCallerContext): Promise<PaginatedTicketResponse>
  getTicket(ticketId: string, caller: TicketCallerContext): Promise<TicketDetail>
  createTicket(input: TicketCreate, caller: TicketCallerContext): Promise<TicketDetail>
  uploadAttachment(ticketId: string, file: File, caller: TicketCallerContext): Promise<TicketAttachment>
  getAttachmentBlob(attachmentId: string, caller: TicketCallerContext): Promise<Blob>
  listAssignableStaff(ticketId: string, caller: TicketCallerContext): Promise<TicketPersonRef[]>
  assignTicket(ticketId: string, assigneeId: string, caller: TicketCallerContext): Promise<TicketDetail>
  unassignTicket(ticketId: string, assigneeId: string, caller: TicketCallerContext): Promise<TicketDetail>
  changeStatus(ticketId: string, status: TicketStatus, caller: TicketCallerContext): Promise<TicketDetail>
  updatePriority(ticketId: string, priority: TicketPriority, caller: TicketCallerContext): Promise<TicketDetail>
}
