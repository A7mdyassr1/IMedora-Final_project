import type { DeviceStatus, RiskLevel } from '../types/device.types'
import type { InventoryStockStatus } from '../types/inventory.types'
import type { QARecordType, QAStatus } from '../types/qualityAssurance.types'
import type { TicketPriority, TicketStatus } from '../types/ticket.types'

export const DEVICE_STATUS_LABELS: Record<DeviceStatus, string> = {
  active: 'يعمل',
  under_maintenance: 'تحت الصيانة',
  out_of_service: 'خارج الخدمة',
  decommissioned: 'مؤرشف',
}

export const DEVICE_STATUS_ANALYTICS_LABELS: Record<Exclude<DeviceStatus, 'decommissioned'>, string> = {
  active: 'يعمل بكفاءة',
  under_maintenance: 'تحت الصيانة',
  out_of_service: 'خارج الخدمة',
}

export const TICKET_STATUS_LABELS: Record<TicketStatus, string> = {
  open: 'مفتوح',
  assigned: 'مسند',
  in_progress: 'قيد التنفيذ',
  waiting_for_parts: 'بانتظار قطع الغيار',
  resolved: 'تم الحل',
  closed: 'مغلق',
  cancelled: 'ملغي',
}

export const OPEN_TICKET_STATUSES = new Set<TicketStatus>([
  'open',
  'assigned',
  'in_progress',
  'waiting_for_parts',
])

export const TICKET_PRIORITY_LABELS: Record<TicketPriority, string> = {
  low: 'منخفضة',
  medium: 'متوسطة',
  high: 'مرتفعة',
  critical: 'حرجة',
}

export const RISK_LEVEL_LABELS: Record<RiskLevel, string> = {
  low: 'منخفض',
  medium: 'متوسط',
  high: 'مرتفع',
  critical: 'حرج',
}

export const QA_STATUS_LABELS: Record<QAStatus, string> = {
  pending: 'قيد الانتظار',
  pass: 'ناجح',
  fail: 'غير ناجح',
}

export const QA_TYPE_LABELS: Record<QARecordType, string> = {
  inspection: 'فحص',
  calibration: 'معايرة',
  compliance: 'امتثال',
}

export const INVENTORY_STATUS_LABELS: Record<InventoryStockStatus, string> = {
  available: 'متوفر',
  low_stock: 'مخزون منخفض',
  out_of_stock: 'نفد المخزون',
}

export function formatMaintenanceTypeLabel(name: string): string {
  const normalized = name.trim().toLowerCase()
  if (normalized === 'preventive') return 'صيانة وقائية'
  if (normalized === 'corrective') return 'صيانة تصحيحية'
  return name
}
