import type {
  NotificationCallerContext, NotificationCategory, NotificationItem, NotificationService, NotificationSeverity,
} from '../types/notification.types'
import { getNotificationPreferences } from '../features/settings/context/preferencesStore'
import { apiGet, apiGetAll, apiSend } from './apiClient'
import { emitDomainEvent, subscribeDomainEvents } from './domainEvents'

export interface ApiNotification {
  id: string
  type: string | null
  title: string
  body: string | null
  related_ticket_id: string | null
  is_read: boolean
  read_at: string | null
  created_at: string
}

const CATEGORY: Record<string, NotificationCategory> = {
  ticket_created: 'ticket',
  ticket_assigned: 'ticket',
  ticket_status_changed: 'ticket',
  ticket_resolved: 'ticket',
  maintenance_due: 'maintenance',
  qa_due: 'quality_assurance',
  risk_level_changed: 'risk',
  part_low_stock: 'inventory',
}
const SEVERITY: Record<string, NotificationSeverity> = {
  ticket_resolved: 'success',
  device_alert: 'warning',
  maintenance_due: 'warning',
  qa_due: 'warning',
  risk_level_changed: 'warning',
  part_low_stock: 'warning',
}

export function toNotificationItem(item: ApiNotification, caller: NotificationCallerContext): NotificationItem {
  const type = item.type ?? ''
  return {
    id: item.id,
    dedupe_key: item.id,
    organization_id: caller.organization_id,
    hospital_id: caller.hospital_id,
    recipient_user_id: caller.user_id,
    allowed_roles: [caller.role],
    category: CATEGORY[type] ?? 'system',
    severity: SEVERITY[type] ?? 'info',
    title: item.title,
    message: item.body ?? '',
    entity_type: item.related_ticket_id ? 'ticket' : null,
    entity_id: item.related_ticket_id,
    // Only tickets are linked by the backend. A low part is on the purchase list.
    link_path: item.related_ticket_id ? `/tickets/${encodeURIComponent(item.related_ticket_id)}` : type === 'part_low_stock' ? '/inventory/purchase-list' : null,
    is_read: item.is_read,
    read_at: item.read_at,
    created_at: item.created_at,
  }
}

/** The switches of Settings > Notifications (saved in this browser). */
function shownByPreferences(item: NotificationItem): boolean {
  const preferences = getNotificationPreferences()
  switch (item.category) {
    case 'ticket': return preferences.ticketAssignments
    case 'maintenance': return /overdue/i.test(`${item.title} ${item.message}`) ? preferences.overdueMaintenance : preferences.maintenanceReminders
    case 'quality_assurance': return preferences.qaReminders
    case 'risk': return preferences.riskAlerts
    default: return preferences.systemNotifications
  }
}

export const notificationService: NotificationService = {
  async listNotifications(params, caller) {
    const page = params.page ?? 1
    const page_size = params.page_size ?? 20
    const unread_only = params.filter === 'unread' || undefined
    const category = params.category ?? 'all'
    const everythingShown = Object.values(getNotificationPreferences()).every(Boolean)
    if (category === 'all' && everythingShown) {
      const result = await apiGet<{ items: ApiNotification[]; total: number; unread_count: number }>(
        '/notifications', { unread_only, page, page_size })
      return { ...result, items: result.items.map((item) => toNotificationItem(item, caller)), page, page_size }
    }
    // The API cannot filter by category or by this browser's preferences.
    const shown = (await apiGetAll<ApiNotification>('/notifications'))
      .map((item) => toNotificationItem(item, caller))
      .filter(shownByPreferences)
    const matching = shown.filter((item) =>
      (category === 'all' || item.category === category) && (!unread_only || !item.is_read))
    return {
      items: matching.slice((page - 1) * page_size, page * page_size),
      total: matching.length,
      unread_count: shown.filter((item) => !item.is_read).length,
      page,
      page_size,
    }
  },
  async getUnreadCount(caller) {
    return (await this.listNotifications({ page: 1, page_size: 1 }, caller)).unread_count
  },
  async markAsRead(notificationId, caller) {
    const item = await apiSend<ApiNotification>('PATCH', `/notifications/${encodeURIComponent(notificationId)}/read`)
    emitDomainEvent('notifications')
    return toNotificationItem(item, caller)
  },
  async markAllAsRead() {
    const result = await apiSend<{ updated: number }>('POST', '/notifications/read-all')
    emitDomainEvent('notifications')
    return result
  },
  subscribe: (listener) => subscribeDomainEvents(['notifications'], listener),
  notifyDomainUpdated: () => emitDomainEvent('notifications'),
}
export type {
  NotificationCallerContext, NotificationCategory, NotificationEntityType, NotificationItem, NotificationListFilter,
  NotificationListParams, NotificationPage, NotificationService, NotificationSeverity,
} from '../types/notification.types'
