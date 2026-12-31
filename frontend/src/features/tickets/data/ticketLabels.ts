import type { TicketPriority, TicketStatus } from '../../../types/ticket.types'
import type { Language } from '../../../locales/translations'

export const ticketStatusLabels: Record<TicketStatus, string> = {
  open: 'مفتوحة',
  assigned: 'مسندة',
  in_progress: 'قيد التنفيذ',
  waiting_for_parts: 'بانتظار قطع الغيار',
  resolved: 'محلولة',
  closed: 'مغلقة',
  cancelled: 'ملغاة',
}

export const ticketPriorityLabels: Record<TicketPriority, string> = {
  low: 'منخفضة',
  medium: 'متوسطة',
  high: 'مرتفعة',
  critical: 'حرجة',
}

const ticketStatusLabelsEn: Record<TicketStatus, string> = {
  open: 'Open', assigned: 'Assigned', in_progress: 'In progress', waiting_for_parts: 'Waiting for parts',
  resolved: 'Resolved', closed: 'Closed', cancelled: 'Cancelled',
}

const ticketPriorityLabelsEn: Record<TicketPriority, string> = {
  low: 'Low', medium: 'Medium', high: 'High', critical: 'Critical',
}

export function getTicketStatusLabel(status: TicketStatus, language: Language) {
  return language === 'ar' ? ticketStatusLabels[status] : ticketStatusLabelsEn[status]
}

export function getTicketPriorityLabel(priority: TicketPriority, language: Language) {
  return language === 'ar' ? ticketPriorityLabels[priority] : ticketPriorityLabelsEn[priority]
}
