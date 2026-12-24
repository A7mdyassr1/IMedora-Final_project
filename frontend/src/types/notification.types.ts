import type { UserRole } from './auth.types'

export type NotificationCategory =
  | 'ticket'
  | 'maintenance'
  | 'quality_assurance'
  | 'risk'
  | 'inventory'
  | 'system'

export type NotificationSeverity = 'info' | 'warning' | 'critical' | 'success'

export type NotificationEntityType =
  | 'ticket'
  | 'device'
  | 'maintenance_schedule'
  | 'maintenance_record'
  | 'qa_record'
  | 'risk_assessment'
  | 'inventory'

export type NotificationListFilter = 'all' | 'unread'

export interface NotificationItem {
  id: string
  dedupe_key: string
  organization_id: string
  hospital_id: string | null
  recipient_user_id: string | null
  allowed_roles: UserRole[]
  category: NotificationCategory
  severity: NotificationSeverity
  title: string
  message: string
  entity_type: NotificationEntityType | null
  entity_id: string | null
  link_path: string | null
  is_read: boolean
  read_at: string | null
  created_at: string
}

export interface NotificationListParams {
  filter?: NotificationListFilter
  category?: NotificationCategory | 'all'
  page?: number
  page_size?: number
}

export interface NotificationPage {
  items: NotificationItem[]
  total: number
  unread_count: number
  page: number
  page_size: number
}

/** The signed-in user, for showing or hiding actions. The backend takes identity and scope from the token. */
export interface NotificationCallerContext {
  user_id: string
  full_name: string
  organization_id: string
  hospital_id: string
  department_id: string | null
  role: UserRole
}

export interface NotificationService {
  listNotifications(
    params: NotificationListParams,
    caller: NotificationCallerContext,
  ): Promise<NotificationPage>
  getUnreadCount(caller: NotificationCallerContext): Promise<number>
  markAsRead(notificationId: string, caller: NotificationCallerContext): Promise<NotificationItem>
  markAllAsRead(caller: NotificationCallerContext): Promise<{ updated: number }>
  subscribe?(listener: () => void): () => void
  notifyDomainUpdated?(): void
}
