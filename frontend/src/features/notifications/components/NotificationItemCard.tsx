import { createElement } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowUpLeft,
  ArrowUpRight,
  BadgeCheck,
  Bell,
  Box,
  Check,
  ClipboardCheck,
  ShieldAlert,
  Wrench,
} from 'lucide-react'

import type {
  NotificationCategory,
  NotificationItem,
  NotificationSeverity,
} from '../../../types/notification.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageLocale } from '../../../locales/direction.utils'
import { lookup } from '../../../utils/lookup'
import { displayNotificationMessage, displayNotificationTitle } from '../../../locales/displayLabels'

const categoryIcons: Record<NotificationCategory, typeof Bell> = {
  ticket: ClipboardCheck,
  maintenance: Wrench,
  quality_assurance: BadgeCheck,
  risk: ShieldAlert,
  inventory: Box,
  system: Bell,
}

const severityStyles: Record<NotificationSeverity, string> = {
  critical: 'bg-rose-50 text-rose-700 ring-rose-200',
  warning: 'bg-amber-50 text-amber-800 ring-amber-200',
  success: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  info: 'bg-sky-50 text-sky-700 ring-sky-200',
}

function getCategoryLabel(category: NotificationCategory, isEn: boolean): string {
  const ar: Record<NotificationCategory, string> = {
    ticket: 'البلاغات',
    maintenance: 'الصيانة',
    quality_assurance: 'ضمان الجودة',
    risk: 'إدارة المخاطر',
    inventory: 'المخزون',
    system: 'النظام',
  }
  const en: Record<NotificationCategory, string> = {
    ticket: 'Tickets',
    maintenance: 'Maintenance',
    quality_assurance: 'Quality assurance',
    risk: 'Risk management',
    inventory: 'Inventory',
    system: 'System',
  }
  return isEn ? en[category] : ar[category]
}

function formatTimestamp(value: string, locale: string, fallback: string): string {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return fallback
  return new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

interface NotificationItemCardProps {
  notification: NotificationItem
  onMarkAsRead: (id: string) => void
  busy?: boolean
  compact?: boolean
  onNavigate?: () => void
}

function NotificationItemCard({
  notification,
  onMarkAsRead,
  busy = false,
  compact = false,
  onNavigate,
}: NotificationItemCardProps) {
  const { language, text } = useLanguage()
  const isEn = language === 'en'
  const locale = getLanguageLocale(language)
  const icon = notification.severity === 'critical' ? AlertTriangle : lookup(categoryIcons, notification.category, 'notification category') ?? Bell
  const ArrowIcon = language === 'ar' ? ArrowUpLeft : ArrowUpRight

  return (
    <article
      className={`rounded-xl border transition ${
        notification.is_read
          ? 'border-slate-200 bg-white'
          : 'border-[#bae5dc] bg-[#f4fbf9]'
      } ${compact ? 'p-3' : 'p-4 shadow-sm shadow-slate-900/[0.02]'}`}
    >
      <div className="flex items-start gap-3">
        <span
          className={`grid shrink-0 place-items-center rounded-xl ring-1 ring-inset ${
            compact ? 'h-9 w-9' : 'h-10 w-10'
          } ${lookup(severityStyles, notification.severity, 'notification severity') ?? ''}`}
        >
          {createElement(icon, { size: compact ? 16 : 18, 'aria-hidden': true })}
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-bold text-slate-600">
                {getCategoryLabel(notification.category, isEn)}
              </span>
              {!notification.is_read && (
                <span className="inline-flex items-center gap-1 rounded-full bg-teal-100 px-2 py-0.5 text-xs font-bold text-teal-900">
                  <span className="h-1.5 w-1.5 rounded-full bg-[#117d64]" aria-hidden="true" />
                  {text('جديد', 'New')}
                </span>
              )}
            </div>

            <time
              dateTime={notification.created_at}
              className="text-xs text-slate-500"
            >
              {formatTimestamp(notification.created_at, locale, text('غير محدد', 'Not set'))}
            </time>
          </div>

          <h3 className={`mt-1.5 break-words font-extrabold text-[#173b50] ${compact ? 'text-xs' : 'text-sm'}`}>
            {displayNotificationTitle(notification.title, language)}
          </h3>
          <p className={`mt-1 break-words leading-5 text-slate-600 ${compact ? 'line-clamp-2 text-xs' : 'text-sm'}`}>
            {displayNotificationMessage(notification.message, language)}
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {notification.link_path && (
              <Link
                to={notification.link_path}
                onClick={() => {
                  if (!notification.is_read) onMarkAsRead(notification.id)
                  onNavigate?.()
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-bold text-[#173b50] transition hover:border-teal-300 hover:bg-teal-50"
              >
                <span>{text('عرض التفاصيل', 'View details')}</span>
                <ArrowIcon size={14} aria-hidden="true" />
              </Link>
            )}

            {!notification.is_read && (
              <button
                type="button"
                disabled={busy}
                onClick={() => onMarkAsRead(notification.id)}
                className="inline-flex items-center gap-1 rounded-lg bg-[#117d64] px-2.5 py-1.5 text-xs font-bold text-white transition hover:bg-[#0e7560] disabled:opacity-70"
              >
                <Check size={14} aria-hidden="true" />
                <span>{text('تحديد كمقروء', 'Mark as read')}</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </article>
  )
}

export default NotificationItemCard
