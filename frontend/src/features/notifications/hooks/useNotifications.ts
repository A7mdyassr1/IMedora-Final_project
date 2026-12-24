import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router-dom'

import { useAuth } from '../../auth/context/AuthContext'
import { useLanguage } from '../../../locales/languageStore'
import {
  notificationService,
  type NotificationCallerContext,
  type NotificationCategory,
  type NotificationItem,
  type NotificationListFilter,
} from '../../../services/notification.service'

interface UseNotificationsOptions {
  filter?: NotificationListFilter
  category?: NotificationCategory | 'all'
  pageSize?: number
}

export function useNotifications(options: UseNotificationsOptions = {}) {
  const { user } = useAuth()
  const { text } = useLanguage()
  const location = useLocation()
  const filter = options.filter ?? 'all'
  const category = options.category ?? 'all'
  const pageSize = options.pageSize ?? 20

  const caller = useMemo<NotificationCallerContext | null>(
    () =>
      user
        ? {
            user_id: user.id,
            full_name: user.full_name,
            organization_id: user.organization_id,
            hospital_id: user.hospital_id,
            department_id: user.department_id,
            role: user.role,
          }
        : null,
    [user],
  )

  const [state, setState] = useState<{
    key: string
    items: NotificationItem[]
    total: number
    unreadCount: number
    hasError: boolean
  } | null>(null)
  const [reloadTick, setReloadTick] = useState(0)
  const [actionBusy, setActionBusy] = useState(false)

  const requestKey = `${caller?.user_id ?? ''}:${caller?.role ?? ''}:${caller?.hospital_id ?? ''}:${filter}:${category}:${pageSize}:${location.pathname}:${reloadTick}`
  const loading = Boolean(caller) && state?.key !== requestKey
  const items = state?.key === requestKey ? state.items : []
  const total = state?.key === requestKey ? state.total : 0
  const unreadCount = state?.key === requestKey ? state.unreadCount : 0
  const error = state?.key === requestKey && state.hasError
    ? text('تعذر تحميل الإشعارات. يرجى المحاولة مرة أخرى.', 'Could not load notifications. Please try again.')
    : null

  const retry = useCallback(() => {
    setReloadTick((tick) => tick + 1)
  }, [])

  useEffect(() => {
    const unsubscribe = notificationService.subscribe?.(() => {
      setReloadTick((tick) => tick + 1)
    })

    function handleWindowFocus() {
      setReloadTick((tick) => tick + 1)
    }

    window.addEventListener('focus', handleWindowFocus)
    return () => {
      unsubscribe?.()
      window.removeEventListener('focus', handleWindowFocus)
    }
  }, [])

  useEffect(() => {
    if (!caller) return
    let active = true

    notificationService
      .listNotifications({ filter, category, page: 1, page_size: pageSize }, caller)
      .then((result) => {
        if (!active) return
        setState({
          key: requestKey,
          items: result.items,
          total: result.total,
          unreadCount: result.unread_count,
          hasError: false,
        })
      })
      .catch(() => {
        if (!active) return
        setState({
          key: requestKey,
          items: [],
          total: 0,
          unreadCount: 0,
          hasError: true,
        })
      })

    return () => {
      active = false
    }
  }, [caller, filter, category, pageSize, requestKey])

  const markAsRead = useCallback(
    async (notificationId: string) => {
      if (!caller || actionBusy) return
      setActionBusy(true)
      try {
        await notificationService.markAsRead(notificationId, caller)
        setReloadTick((tick) => tick + 1)
      } finally {
        setActionBusy(false)
      }
    },
    [caller, actionBusy],
  )

  const markAllAsRead = useCallback(async () => {
    if (!caller || actionBusy) return
    setActionBusy(true)
    try {
      await notificationService.markAllAsRead(caller)
      setReloadTick((tick) => tick + 1)
    } finally {
      setActionBusy(false)
    }
  }, [caller, actionBusy])

  return {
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
  }
}
