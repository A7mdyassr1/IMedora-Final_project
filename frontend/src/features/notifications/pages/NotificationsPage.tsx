import { useState } from 'react'
import { Bell, CheckCheck, RotateCw } from 'lucide-react'

import PageHeader from '../../../components/layout/PageHeader'
import type { NotificationCategory, NotificationListFilter } from '../../../types/notification.types'
import { useLanguage } from '../../../locales/languageStore'
import { getLanguageDirection } from '../../../locales/direction.utils'
import NotificationItemCard from '../components/NotificationItemCard'
import { useNotifications } from '../hooks/useNotifications'

export default function NotificationsPage() {
  const { language, text } = useLanguage()
  const [filter, setFilter] = useState<NotificationListFilter>('all')
  const [category, setCategory] = useState<NotificationCategory | 'all'>('all')
  const [actionError, setActionError] = useState<string | null>(null)

  const categoryOptions: Array<{ value: NotificationCategory | 'all'; label: string }> = [
    { value: 'all', label: text('كل التصنيفات', 'All categories') },
    { value: 'ticket', label: text('البلاغات', 'Tickets') },
    { value: 'maintenance', label: text('الصيانة', 'Maintenance') },
    { value: 'quality_assurance', label: text('ضمان الجودة', 'Quality assurance') },
    { value: 'risk', label: text('إدارة المخاطر', 'Risk management') },
    { value: 'inventory', label: text('المخزون', 'Inventory') },
  ]

  const {
    caller,
    items,
    total,
    unreadCount,
    loading,
    error,
    actionBusy,
    retry,
    markAsRead,
    markAllAsRead,
  } = useNotifications({ filter, category, pageSize: 50 })

  const visibleCategoryOptions =
    caller?.role === 'department_user'
      ? categoryOptions.filter((opt) => opt.value === 'all' || opt.value === 'ticket')
      : categoryOptions

  async function handleMarkAsRead(id: string) {
    setActionError(null)
    try {
      await markAsRead(id)
    } catch {
      setActionError(text('تعذر تحديث حالة الإشعار. يرجى المحاولة مرة أخرى.', 'Could not update notification status. Please try again.'))
    }
  }

  async function handleMarkAllAsRead() {
    setActionError(null)
    try {
      await markAllAsRead()
    } catch {
      setActionError(text('تعذر تحديد جميع الإشعارات كمقروءة. يرجى المحاولة مرة أخرى.', 'Could not mark all notifications as read. Please try again.'))
    }
  }

  return (
    <main
      dir={getLanguageDirection(language)}
      className="mx-auto flex min-h-full w-full max-w-[1600px] flex-col gap-5 pb-10 text-slate-800 sm:gap-6"
    >
      <PageHeader
        section={text('إدارة النظام', 'System management')}
        current={text('الإشعارات', 'Notifications')}
        title={text('الإشعارات والتنبيهات', 'Notifications & alerts')}
        description={text('متابعة تنبيهات البلاغات ومواعيد الصيانة وضمان الجودة والمخاطر والمخزون ضمن نطاق صلاحياتك.', 'Monitor ticket alerts, maintenance schedules, QA, risk, and inventory notifications within your scope.')}
        actions={
          <button
            type="button"
            disabled={loading || actionBusy || unreadCount === 0}
            onClick={() => void handleMarkAllAsRead()}
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#149978] px-4 text-sm font-bold text-white transition hover:bg-[#0e7560] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <CheckCheck size={17} aria-hidden="true" />
            <span>{text('تحديد الكل كمقروء', 'Mark all as read')}</span>
          </button>
        }
      />

      <section
        aria-label={text('ملخص وفلاتر الإشعارات', 'Notification summary and filters')}
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm shadow-slate-900/[0.02]"
      >
        <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label={text('تصفية حسب القراءة', 'Filter by read status')}>
          <button
            type="button"
            role="tab"
            aria-selected={filter === 'all'}
            onClick={() => setFilter('all')}
            className={`inline-flex h-10 items-center gap-2 rounded-lg px-4 text-xs font-bold transition ${
              filter === 'all'
                ? 'bg-[#173b50] text-white'
                : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <span>{text('الكل', 'All')}</span>
            <span className="rounded-full bg-black/10 px-2 py-0.5 tabular-nums text-[11px]">
              {loading ? '—' : filter === 'all' ? total : '•'}
            </span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={filter === 'unread'}
            onClick={() => setFilter('unread')}
            className={`inline-flex h-10 items-center gap-2 rounded-lg px-4 text-xs font-bold transition ${
              filter === 'unread'
                ? 'bg-[#173b50] text-white'
                : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <span>{text('غير المقروءة', 'Unread')}</span>
            <span
              className={`rounded-full px-2 py-0.5 tabular-nums text-[11px] ${
                unreadCount > 0
                  ? 'bg-teal-100 text-teal-900'
                  : 'bg-slate-100 text-slate-600'
              }`}
            >
              {loading ? '—' : unreadCount}
            </span>
          </button>
        </div>

        <label className="flex items-center gap-2 text-xs font-bold text-slate-600">
          <span>{text('التصنيف', 'Category')}</span>
          <select
            value={category}
            onChange={(event) => setCategory(event.target.value as NotificationCategory | 'all')}
            className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700 outline-none transition focus:border-teal-600 focus:ring-2 focus:ring-teal-100"
          >
            {visibleCategoryOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </section>

      {actionError && (
        <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {actionError}
        </p>
      )}

      {loading ? (
        <div
          role="status"
          aria-live="polite"
          className="flex min-h-48 flex-col items-center justify-center rounded-2xl border border-slate-200 bg-white text-center shadow-sm"
        >
          <span className="mb-3 h-8 w-8 animate-spin rounded-full border-2 border-teal-100 border-t-teal-700" aria-hidden="true" />
          <span className="text-sm font-semibold text-slate-600">{text('جارٍ تحميل الإشعارات...', 'Loading notifications...')}</span>
        </div>
      ) : error ? (
        <section
          role="alert"
          className="flex min-h-48 flex-col items-center justify-center rounded-2xl border border-rose-200 bg-rose-50/70 px-5 text-center"
        >
          <p className="text-sm font-semibold text-rose-800">{error}</p>
          <button
            type="button"
            onClick={retry}
            className="mt-4 inline-flex h-10 items-center gap-2 rounded-lg bg-[#149978] px-4 text-sm font-semibold text-white transition hover:bg-[#0e7560]"
          >
            <RotateCw size={16} aria-hidden="true" />
            <span>{text('إعادة المحاولة', 'Retry')}</span>
          </button>
        </section>
      ) : items.length === 0 ? (
        <section className="rounded-2xl border border-dashed border-slate-300 bg-white px-5 py-14 text-center">
          <span className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-2xl bg-teal-50 text-teal-700">
            <Bell size={23} aria-hidden="true" />
          </span>
          <h2 className="text-base font-extrabold text-[#173b50]">
            {filter === 'unread' ? text('لا توجد إشعارات غير مقروءة', 'No unread notifications') : text('لا توجد إشعارات مطابقة', 'No matching notifications')}
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            {filter === 'unread'
              ? text('تمت قراءة جميع التنبيهات الحالية ضمن نطاق حسابك.', 'All current alerts in your account scope have been read.')
              : text('ستظهر هنا التنبيهات المرتبطة بالأجهزة والبلاغات والصيانة والجودة والمخزون.', 'Alerts related to devices, tickets, maintenance, QA, and inventory will appear here.')}
          </p>
        </section>
      ) : (
        <section aria-label={text('قائمة الإشعارات', 'Notifications list')} className="space-y-3">
          {items.map((item) => (
            <NotificationItemCard
              key={item.id}
              notification={item}
              busy={actionBusy}
              onMarkAsRead={(id) => void handleMarkAsRead(id)}
            />
          ))}
        </section>
      )}
    </main>
  )
}
